"""Chat rooms (web/chat.py): joining and leaving as players move, names,
limits, mutes, and the long poll, alone and through the server."""

import json
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from cli.render import Labels
from cli.savefile import Session
from web import chat
from web.chat import ChatError, Hub
from web.server import App, Games, serve

ROOT = Path(__file__).resolve().parent.parent
LABELS = Labels.load(ROOT / "labels" / "prototype-labels.json")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def hub(**kw):
    c = Clock()
    return Hub(clock=c, wait_clock=c, **kw), c


def kinds(events):
    return [(e["kind"], e["name"]) + ((e["text"],) if "text" in e else ()) for e in events]


def test_players_join_and_part_as_they_move():
    h, _ = hub(names={"a": "Ann", "b": "Bo"})
    h.poll("a", "town", 0, wait=0)
    h.poll("b", "town", 0, wait=0)
    out = h.poll("a", "town", 0, wait=0)
    assert kinds(out["events"]) == [("join", "Ann"), ("join", "Bo")]
    assert out["members"] == ["Ann", "Bo"]
    seen = out["seq"]
    h.moved("b", "place-2")  # Bo enters a place: parts town, joins that room
    out = h.poll("a", "town", seen, wait=0)
    assert kinds(out["events"]) == [("part", "Bo")] and out["events"][0]["why"] == "moved"
    assert out["members"] == ["Ann"]
    there = h.poll("b", "place-2", 0, wait=0)
    assert kinds(there["events"]) == [("join", "Bo")] and there["members"] == ["Bo"]
    h.moved("b", "place-2")  # the same room again: nothing new
    assert h.poll("b", "place-2", there["seq"], wait=0)["events"] == []


def test_a_player_without_a_page_open_isnt_moved_into_rooms():
    h, _ = hub(names={"a": "Ann"})
    h.moved("a", "place-1")
    assert h.poll("a", "town", 0, wait=0)["members"] == ["Ann"]  # joins where the page is, on its poll


def test_idle_pages_leave_and_closed_pages_quit():
    h, clock = hub(names={"a": "Ann", "b": "Bo"})
    h.poll("a", "town", 0, wait=0)
    h.poll("b", "town", 0, wait=0)
    clock.t += chat.IDLE_SECONDS - 1
    h.poll("a", "town", 0, wait=0)
    clock.t += 2  # Bo hasn't asked for IDLE_SECONDS + 1
    out = h.poll("a", "town", 0, wait=0)
    assert out["members"] == ["Ann"] and out["events"][-1]["why"] == "idle"
    h.leave("a")
    h.poll("b", "town", 0, wait=0)
    assert h.poll("b", "town", 0, wait=0)["events"][-2]["why"] == "quit"


def test_without_a_name_you_read_but_arent_listed_and_cant_speak():
    h, _ = hub(names={"a": "Ann"})
    h.poll("a", "town", 0, wait=0)
    h.say("a", "town", "hello")
    out = h.poll("z", "town", 0, wait=0)
    assert out["name"] is None and out["members"] == ["Ann"]
    assert kinds(out["events"]) == [("join", "Ann"), ("say", "Ann", "hello")]
    with pytest.raises(ChatError, match="/nick"):
        h.say("z", "town", "hi")


def test_names_are_checked_and_unique_ignoring_case():
    h, _ = hub(names={"a": "Ann"})
    for bad in ["ab", "x" * 17, "9lives", "has space", "dot.dot", "Admin", "OWNER", "", None, 5]:
        with pytest.raises(ChatError):
            h.claim("b", bad)
    with pytest.raises(ChatError, match="taken"):
        h.claim("b", "ann")
    assert h.claim("a", "ANN") == "ANN"  # your own name, in another case, is fine
    h.poll("a", "town", 0, wait=0)
    assert h.claim("a", "Annie") == "Annie"
    out = h.poll("a", "town", 0, wait=0)
    assert kinds(out["events"])[-1] == ("nick", "ANN", "Annie") and out["members"] == ["Annie"]
    assert h.claim("b", "Ann") == "Ann"  # the old name is free again
    h.release("b", None)
    assert h.name("b") is None


def test_lines_are_checked_and_rate_limited():
    h, clock = hub(names={"a": "Ann"})
    for bad in ["", "   ", "x" * (chat.TEXT_CHARS + 1), "bell\x07", None, 3]:
        with pytest.raises(ChatError):
            h.say("a", "town", bad)
    for k in range(chat.BURST):
        h.say("a", "town", f"line {k}")
    with pytest.raises(ChatError, match="Slow down"):
        h.say("a", "town", "one too many")
    clock.t += chat.BURST_SECONDS
    assert h.say("a", "town", "  trimmed  ")["text"] == "trimmed"
    assert h.say("a", "town", "/me waves")["kind"] == "me"
    with pytest.raises(ChatError, match="No such command"):
        h.say("a", "town", "/kick Bo")


def test_rooms_keep_only_recent_lines():
    h, clock = hub(names={"a": "Ann"})
    for k in range(chat.HISTORY + 5):
        clock.t += chat.BURST_SECONDS
        h.say("a", "town", f"line {k}")
    events = h.poll("a", "town", 0, wait=0)["events"]
    lines = [e for e in events if e["kind"] == "say"]
    assert len(lines) == chat.HISTORY and lines[-1]["text"] == f"line {chat.HISTORY + 4}"
    assert kinds(events)[0] == ("join", "Ann")  # kept apart, so the lines didn't push it out


def test_comings_and_goings_never_push_lines_out():
    names = {f"p{k}": f"Player{k}" for k in range(chat.HISTORY + 10)}
    h, clock = hub(names={"a": "Ann", **names})
    h.poll("a", "town", 0, wait=0)
    h.say("a", "town", "still here?")
    for k in range(chat.HISTORY + 10):  # a busy town: many join and leave
        h.poll(f"p{k}", "town", 0, wait=0)
        h.leave(f"p{k}")
    events = h.poll("a", "town", 0, wait=0)["events"]
    assert ("say", "Ann", "still here?") in kinds(events)
    assert len([e for e in events if e["kind"] in chat.PRESENCE]) == chat.HISTORY
    assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)  # one timeline


def test_friends_sort_first_and_are_looked_up_by_name():
    h, _ = hub(names={"a": "Ann", "b": "bo", "c": "Cy", "d": "Dee"})
    for a in "abcd":
        h.poll(a, "town", 0, wait=0)
    assert h.poll("a", "town", 0, wait=0)["members"] == ["Ann", "bo", "Cy", "Dee"]
    out = h.poll("a", "town", 0, wait=0, friends=lambda: frozenset({"d", "b", "gone", "x"}))
    assert out["members"] == ["bo", "Dee", "Ann", "Cy"]  # friends first, each part by name
    assert out["friends"] == ["bo", "Dee"]  # unknown or nameless accounts aren't listed
    assert h.lookup("DEE") == "d"
    for bad in ["Zed", "", None, 5]:
        with pytest.raises(ChatError, match="Nobody"):
            h.lookup(bad)


def test_only_the_owner_mutes_and_mutes_are_kept(tmp_path):
    path = tmp_path / "chat-mutes.json"
    h, _ = hub(names={"own": "Boss", "a": "Ann"}, owners=("own",), mutes_path=path)
    with pytest.raises(ChatError, match="Only the owner"):
        h.say("a", "town", "/mute Boss")
    with pytest.raises(ChatError, match="can't be muted"):
        h.say("own", "town", "/mute Boss")
    with pytest.raises(ChatError, match="Nobody"):
        h.say("own", "town", "/mute Zed")
    line = h.say("own", "town", "/mute ann")
    assert line["kind"] == "mute" and line["text"] == "Ann" and line["op"] is True
    with pytest.raises(ChatError, match="muted"):
        h.say("a", "town", "hi")
    assert json.loads(path.read_text()) == {"muted": ["a"]}
    again, _ = hub(names={"own": "Boss", "a": "Ann"}, owners=("own",), mutes_path=path)
    assert again.poll("a", "town", 0, wait=0)["muted"] is True
    again.say("own", "town", "/unmute Ann")
    assert again.say("a", "town", "thanks")["kind"] == "say"


def test_a_poll_waits_for_a_line_and_wakes_when_one_comes():
    h = Hub(names={"a": "Ann", "b": "Bo"})
    seq = h.poll("a", "town", 0, wait=0)["seq"]
    h.poll("b", "town", 0, wait=0)
    seq = h.poll("a", "town", seq, wait=0)["seq"]
    got = {}
    t = threading.Thread(target=lambda: got.update(h.poll("a", "town", seq, wait=5)))
    t.start()
    time.sleep(0.1)
    started = time.monotonic()
    h.say("b", "town", "ping")
    t.join(2)
    assert not t.is_alive() and time.monotonic() - started < 1
    assert kinds(got["events"]) == [("say", "Bo", "ping")]


def test_a_waiting_poll_reports_friends_as_they_are_when_it_returns():
    h = Hub(names={"a": "Ann", "b": "Bob"})
    seq = h.poll("a", "town", 0, wait=0)["seq"]
    friends = set()
    got = {}
    t = threading.Thread(target=lambda: got.update(h.poll("a", "town", seq, wait=5, friends=lambda: frozenset(friends))))
    t.start()
    time.sleep(0.1)
    friends.add("b")  # starred while the poll waits
    h.poll("b", "town", 0, wait=0)  # Bob joins, which wakes it
    t.join(2)
    assert not t.is_alive() and got["friends"] == ["Bob"] and got["members"] == ["Bob", "Ann"]


def test_a_waiting_poll_follows_its_player_to_a_new_room():
    h = Hub(names={"a": "Ann"})
    seq = h.poll("a", "town", 0, wait=0)["seq"]
    got = {}
    t = threading.Thread(target=lambda: got.update(h.poll("a", "town", seq, wait=5)))
    t.start()
    time.sleep(0.1)
    h.moved("a", "place-0")
    t.join(2)
    assert not t.is_alive() and got["room"] == "place-0" and kinds(got["events"]) == [("join", "Ann")]


def test_chat_over_http_follows_the_game(config, tmp_path):
    app = App(Session.new(config, tmp_path / "save.json", "chat-test"), LABELS)
    server = serve(app, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path):
        return json.loads(urllib.request.urlopen(base + path).read())

    def post(path, body):
        req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    try:
        out = get("/api/chat?wait=0")
        assert out["room"] == "town" and out["room_name"] == "Town" and out["name"] is None and out["owner"]
        assert "Pick a name" in post("/api/chat", {"text": "hi"})["error"]
        assert post("/api/chat", {"text": "/nick Ann"}) == {"ok": True, "name": "Ann"}
        assert json.loads((tmp_path / "save.profile.json").read_text())["name"] == "Ann"
        assert post("/api/chat", {"text": "hello"})["line"]["text"] == "hello"
        assert not post("/api/chat", {"text": "hi", "extra": 1})["ok"]
        out = get("/api/chat?room=town&since=0&wait=0")
        assert kinds(out["events"]) == [("join", "Ann"), ("say", "Ann", "hello")] and out["members"] == ["Ann"]
        # Entering a place moves you to its room.
        post("/api/act", {"log_len": 0, "i": 0})  # the starter
        post("/api/act", {"log_len": 1, "i": 0})  # enter the first place
        out = get(f"/api/chat?room=town&since={out['seq']}&wait=0")
        assert out["room"] == "place-0" and out["room_name"] == LABELS.location(0)
        assert kinds(out["events"]) == [("join", "Ann")]
        for bad in ["since=-1", "wait=99", "since=x"]:
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(f"{base}/api/chat?{bad}")
        assert post("/api/chat/leave", {}) == {"ok": True}
        # The name is in the profile, so a restarted server knows it's taken.
        again = App(Session.load(config, tmp_path / "save.json"), LABELS)
        assert again.profile["name"] == "Ann"
    finally:
        server.shutdown()
        server.server_close()


def test_starring_a_friend_over_http(config, tmp_path):
    app = App(Session.new(config, tmp_path / "save.json", "chat-test"), LABELS)
    games = Games.single(app, "me")
    games.chat.claim("me", "Ann")
    games.chat.claim("a-0123456789ab", "Bob")  # another player, known to the chat
    server = serve(games, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(body):
        req = urllib.request.Request(base + "/api/chat/friend", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    def stored():
        return json.loads((tmp_path / "save.profile.json").read_text())["friends"]

    try:
        assert post({"name": "bob", "on": True}) == {"ok": True, "friends": ["Bob"]}
        assert stored() == ["a-0123456789ab"]  # by account id, so a new name keeps the star
        assert "Already" in post({"name": "Bob", "on": True})["error"]
        assert "friends" not in app.view()  # nobody else's account id goes to the page
        out = json.loads(urllib.request.urlopen(base + "/api/chat?wait=0").read())
        assert out["friends"] == ["Bob"]
        games.chat.claim("a-0123456789ab", "Bobby")
        out = json.loads(urllib.request.urlopen(base + "/api/chat?wait=0").read())
        assert out["friends"] == ["Bobby"]
        assert post({"name": "Bobby", "on": False}) == {"ok": True, "friends": []}
        assert stored() == []
        assert "Not one" in post({"name": "Bobby", "on": False})["error"]
        assert post({"name": "ann", "on": True})["error"] == "That's you."
        assert "Nobody" in post({"name": "Zed", "on": True})["error"]
        for bad in [{"name": "Bobby"}, {"name": "Bobby", "on": 1}, {"name": "Bobby", "on": True, "x": 1}, []]:
            assert not post(bad)["ok"], bad
        # Only the star endpoint changes friends; /api/profile refuses them.
        assert app.handle("POST", "/api/profile", {"friends": ["x"]})[0] == 400
    finally:
        server.shutdown()
        server.server_close()


def test_friends_in_the_profile_are_checked_strictly():
    from web import profile
    assert profile.check_friends(["a-0123456789ab", "player"]) == ["a-0123456789ab", "player"]
    for bad in [None, "a-1", ["a-1", "a-1"], [""], ["has space"], [5], ["x" * 65],
                [f"a-{k}" for k in range(profile.MAX_FRIENDS + 1)]]:
        with pytest.raises(ValueError):
            profile.check_friends(bad)


def test_deleting_an_account_drops_it_from_everyones_stars(config, tmp_path):
    class Store:
        def __init__(self):
            self.accounts = {"a-1": {}, "a-2": {}, "a-3": {}}

        def get(self, account_id):
            return self.accounts.get(account_id)

        def remove(self, account_id):
            del self.accounts[account_id]

    def opener(account_id):
        path = tmp_path / f"{account_id}.json"
        session = Session.load(config, path) if path.exists() else Session.new(config, path, account_id)
        return App(session, LABELS)

    store = Store()
    games = Games(opener, store=store)
    one, two = games.get("a-1"), games.get("a-2")
    one.set_friend("a-3", True)
    two.set_friend("a-3", True)
    two.set_friend("a-1", True)
    del games.apps["a-2"]  # a-2 isn't open when a-3 goes
    games.delete("a-3")
    assert one.profile["friends"] == []  # open: dropped at once
    assert json.loads((tmp_path / "a-2.profile.json").read_text())["friends"] == ["a-3", "a-1"]
    assert games.get("a-2").profile["friends"] == ["a-1"]  # closed: dropped when next opened
    assert json.loads((tmp_path / "a-2.profile.json").read_text())["friends"] == ["a-1"]

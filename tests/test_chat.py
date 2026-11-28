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
from web.server import App, serve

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
    lines = h.poll("a", "town", 0, wait=0)["events"]
    assert len(lines) == chat.HISTORY and lines[-1]["text"] == f"line {chat.HISTORY + 4}"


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

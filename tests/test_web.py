"""The handheld server: its API, its view, and that it plays through the real save path."""

import base64
import hashlib
import http.client
import json
import random
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import pytest

from cli.render import Labels
from cli.savefile import Session
from engine.actions import Search, UseMove
from engine.legal import legal_actions
from engine.state import state_hash
from web.server import COOKIE, App, serve, session_token
from web.view import action_notes, battle_outcome, depth_band, view

ROOT = Path(__file__).resolve().parent.parent
LABELS = Labels.load(ROOT / "labels" / "prototype-labels.json")


@pytest.fixture
def app(config, tmp_path):
    return App(Session.new(config, tmp_path / "save.json", "web-test"), LABELS)


def act(app, i=0):
    return app.handle("POST", "/api/act", {"log_len": app.view()["log_len"], "i": i})


def test_setup_view_lists_the_starters(app, config):
    v = app.view()
    assert v["phase"] == "setup" and v["log_len"] == 0
    assert [a["species"]["id"] for a in v["actions"]] == list(config.progression.starter_species)
    json.dumps(v)  # plain JSON


def test_choose_starter_then_enter(app, config):
    status, out = act(app, 0)
    assert status == 200 and out["ok"] and out["view"]["phase"] == "town"
    assert out["view"]["party"][0]["level"] == 5
    assert [a["kind"] for a in out["view"]["actions"]] == ["enter"] * len(config.locations)
    status, out = act(app, 0)
    assert out["view"]["phase"] == "dive_idle" and out["view"]["location"] == 0
    assert [a["kind"] for a in out["view"]["actions"]] == ["search", "step_down", "bank", "exit"]


def test_stale_and_bad_requests_are_refused(app):
    status, out = app.handle("POST", "/api/act", {"log_len": 5, "i": 0})
    assert status == 409 and not out["ok"]
    status, out = app.handle("POST", "/api/act", {"log_len": 0, "i": 99})
    assert status == 400
    status, out = app.handle("POST", "/api/act", {"log_len": 0, "i": True})
    assert status == 400
    status, out = app.handle("POST", "/api/act", [1, 2])
    assert status == 400
    status, _ = app.handle("GET", "/api/nope", None)
    assert status == 404
    assert app.view()["log_len"] == 0  # nothing was played


def test_party_and_prepare(app):
    act(app, 0)
    v = app.view()
    cid = v["party"][0]["id"]
    status, out = app.handle("POST", "/api/party", {"log_len": v["log_len"], "ids": [cid]})
    assert status == 200 and out["notes"] == ["Party set."]
    known = out["view"]["party"][0]["known"]
    status, out = app.handle("POST", "/api/prepare", {"log_len": out["view"]["log_len"], "creature": cid, "moves": [known[0]["id"]]})
    assert status == 200 and out["view"]["party"][0]["prepared"] == [known[0]["id"]]
    # The engine still validates: an unknown creature is refused, not clamped.
    status, out = app.handle("POST", "/api/party", {"log_len": out["view"]["log_len"], "ids": [999]})
    assert status == 400 and "not allowed" in out["error"]
    status, out = app.handle("POST", "/api/party", {"log_len": out["view"]["log_len"], "ids": "1"})
    assert status == 400


def test_random_play_keeps_view_and_save_consistent(app, config, tmp_path):
    """Play a few hundred random legal actions; every view is JSON and the save replays."""
    rng = random.Random(7)
    seen = set()
    for _ in range(400):
        v = app.view()
        seen.add(v["phase"])
        json.dumps(v)
        if v["phase"] == "dive_idle" and v["depth"] < 3 and rng.random() < 0.5:
            i = next(a["i"] for a in v["actions"] if a["kind"] in ("step_down", "search"))
        else:
            i = rng.randrange(len(v["actions"]))
        status, out = act(app, i)
        assert status == 200, out
        if v["battle"] and out["view"]["battle"] is None:
            assert out["outcome"] in ("win", "caught", "loss")
        else:
            assert out["outcome"] is None
    assert {"town", "dive_idle", "battle"} <= seen
    again = Session.load(config, tmp_path / "save.json")
    assert state_hash(again.state) == state_hash(app.session.state)


def test_move_actions_carry_type_effect(app, config):
    act(app, 0)
    act(app, 0)  # enter
    for _ in range(200):
        v = app.view()
        if v["phase"] == "battle":
            break
        act(app, 0)  # search
    assert v["phase"] == "battle"
    moves = [a for a in v["actions"] if a["kind"] == "use_move" and a["move"]["kind"] == "damage"]
    assert moves and all(a["effect"] in ("2x", "1x", "1/2x") for a in moves)


def test_action_notes_name_the_move(config):
    from tests.helpers import Game

    g = Game(config, "notes")
    g.play(legal_actions(config, g.state)[0])
    g.play(legal_actions(config, g.state)[0])
    while g.state.phase != "battle":
        g.play(Search())
    before = g.state
    move = next(a for a in legal_actions(config, before) if type(a) is UseMove)
    after = g.play(move)
    notes = action_notes(config, LABELS, before, after, move)
    assert notes and LABELS.species(before.bank[0].species) in notes[0]
    assert action_notes(config, LABELS, before, after, Search()) == []
    assert battle_outcome(before, before) is None


def test_depth_bands():
    assert [depth_band(d) for d in (0, 1, 3, 4, 7, 8, 15, 16, 31, 32, 256)] == [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]


def test_http_round_trip(app):
    server = serve(app, "127.0.0.1", 0)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode()
        assert "app.js" in page
        assert urllib.request.urlopen(base + "/assets/species/1.png").read().startswith(b"\x89PNG")
        v = json.loads(urllib.request.urlopen(base + "/api/view").read())
        req = urllib.request.Request(base + "/api/act", data=json.dumps({"log_len": v["log_len"], "i": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(req).read())
        assert out["view"]["phase"] == "town"
        for bad in ("/assets/../../config/prototype.json", "/../engine/rules.py", "/nope.html"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + bad)
            assert e.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_no_names_in_saves(app, tmp_path):
    act(app, 0)
    act(app, 0)
    text = (tmp_path / "save.json").read_text()
    for name in LABELS.raw["species"].values():
        assert name not in text


# ---------------------------------------------------------------------------
# The assist tools beside the game


def _to_battle(app):
    act(app, 0)
    act(app, 0)
    for _ in range(200):
        if app.view()["phase"] == "battle":
            return app.view()
        act(app, 0)
    raise AssertionError("no encounter")


def test_tools_are_in_every_view(app):
    v = app.view()
    assert set(v["tools"]) == {"map", "battle", "dex", "trainer", "proof", "types"}
    assert v["tools"]["map"] is None and v["tools"]["battle"] is None  # nothing to search yet
    v = _to_battle(app)
    for lm in v["tools"]["map"]["locations"]:
        for row in lm["rows"]:
            assert 999_990 <= sum(t["ppm"] for t in row["tiers"]) <= 1_000_000
    assert v["tools"]["battle"]["yours"] and v["tools"]["battle"]["theirs"]
    assert any(d["status"] == "owned" for d in v["tools"]["dex"])
    assert any(d["status"] == "seen" for d in v["tools"]["dex"]) or v["battle"]["wild"]["species"] == v["party"][0]["species"]


def test_damage_ranges_bound_real_rolls(app, config):
    """The calculator's min, max and crit bound what the engine's dice actually do."""
    from engine import battle
    from engine.dice import Roller
    from engine.state import fighters
    from tests.helpers import ctx
    from web.tools import move_calc

    _to_battle(app)
    state = app.session.state
    me, wild = fighters(state)[state.battle.active], state.battle.wild
    for move_id in me.prepared + (config.battle.basic_strike.id,):
        calc = move_calc(config, LABELS, me, wild, move_id)
        if "min" not in calc:
            continue
        m = config.battle.basic_strike if move_id == config.battle.basic_strike.id else config.moves_by_id[move_id]
        for i in range(300):
            r = Roller(ctx(i, f"calc{move_id}"))
            d = battle.damage(config, me, wild, m, r, "x/")
            assert calc["min"] <= d <= calc["crit"]
        assert calc["min"] <= calc["max"] <= calc["crit"]


def test_history_matches_a_fresh_replay(app, config):
    from web.tools import History

    rng = random.Random(3)
    for _ in range(250):
        v = app.view()
        act(app, rng.randrange(len(v["actions"])))
    fresh = History.from_log(config, app.session.seed, app.session.log)
    assert fresh == app.history
    t = app.view()["tools"]["trainer"]
    assert t["battles"] == t["wins"] + t["catches"] + t["losses"] > 0


def test_verify_replays_the_save_and_catches_tampering(app, tmp_path):
    _to_battle(app)
    status, out = app.handle("POST", "/api/verify", {})
    assert status == 200 and out["verify"]["ok"] and out["verify"]["replayed"] == app.view()["log_len"]
    path = tmp_path / "save.json"
    text = path.read_text()
    path.write_text(text.replace('"type":"search"', '"type":"enter"', 1))
    status, out = app.handle("POST", "/api/verify", {})
    assert status == 200 and not out["verify"]["ok"]


def test_site_and_handheld_pages_are_served(app):
    server = serve(app, "127.0.0.1", 0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        site = urllib.request.urlopen(base + "/").read().decode()
        assert "panels.js" in site and "toolBody" in site
        handheld = urllib.request.urlopen(base + "/handheld.html").read().decode()
        assert "dpad" in handheld and "panels.js" not in handheld
        for asset in ("/site.css", "/panels.js", "/app.js", "/style.css"):
            assert urllib.request.urlopen(base + asset).status == 200
    finally:
        server.shutdown()
        server.server_close()


def test_map_lists_every_location_and_depth_with_the_engine_odds(app, config):
    from engine.encounter import encounter_level, rarity_weights

    act(app, 0)
    v = app.view()
    m = v["tools"]["map"]
    assert m["current"] is None and m["here"] is None  # in town
    assert [l["id"] for l in m["locations"]] == [loc.id for loc in config.locations]
    for lm, loc in zip(m["locations"], config.locations):
        assert [r["depth"] for r in lm["rows"]] == list(range(loc.useful_depth + 1)) + [loc.max_depth]
        assert [t["species"] for t in lm["tiers"]] == [list(p) for p in loc.tiers]
    # Town offers one enter per location, labelled by name.
    enters = [a for a in v["actions"] if a["kind"] == "enter"]
    assert [a["location"]["id"] for a in enters] == [loc.id for loc in config.locations]
    assert [a["label"] for a in enters] == [LABELS.location(loc.id) for loc in config.locations]

    loc = config.locations[1]
    act(app, next(a["i"] for a in enters if a["location"]["id"] == loc.id))
    for _ in range(3):
        v = app.view()
        if v["phase"] != "dive_idle":
            break
        act(app, next(a["i"] for a in v["actions"] if a["kind"] == "step_down"))
    state = app.session.state
    v = app.view()
    m = v["tools"]["map"]
    assert v["location"] == loc.id and v["location_name"] == LABELS.location(loc.id)
    assert m["current"] == loc.id and m["here"] == state.depth and m["chain"] == state.chain
    lm = m["locations"][1]
    assert lm["deepest"] == app.history.deepest_at[loc.id] >= state.depth
    for r in lm["rows"]:
        assert r["level"] == encounter_level(config, loc, r["depth"], state.chain)
        w = rarity_weights(config, loc, r["depth"], state.chain)
        assert [t["ppm"] for t in r["tiers"]] == [x * 1_000_000 // sum(w) for x in w]
    # Other locations are shown with the fresh chain you'd start them with.
    assert m["locations"][0]["chain"] == 0


def test_the_map_counts_what_is_left_and_the_odds_of_something_new(config):
    from dataclasses import replace

    from engine.actions import ChooseStarter
    from engine.encounter import rarity_weights
    from engine.state import new_creature
    from web.tools import History, location_map, new_find_ppm

    from .helpers import Game

    g = Game(config, "finds-test")
    g.play(ChooseStarter(config.progression.starter_species[0]))
    loc = config.locations[0]
    # Own every common and uncommon here; rare and above are left.
    owned = [sp for t in (0, 1) for sp in loc.tiers[t]]
    bank = tuple(new_creature(config, k, sp, 5, False) for k, sp in enumerate(owned))
    state = replace(g.state, bank=bank, next_id=len(bank))
    lm = location_map(config, LABELS, state, History(), loc)
    species = set(loc.species)
    assert lm["total"] == len(species) and lm["found"] == len(set(owned) & species)
    assert [(m["tier"], m["count"]) for m in lm["missing"]] == [(t, len(loc.tiers[t])) for t in range(2, len(loc.tiers)) if loc.tiers[t]]
    for r in lm["rows"]:
        w = rarity_weights(config, loc, r["depth"], 0)
        shares = [x * 1_000_000 // sum(w) for x in w]
        expect = sum(shares[t] for t in range(2, len(loc.tiers)) if loc.tiers[t])
        if loc.trainers and r["depth"] >= loc.trainers.min_depth:
            expect = expect * (1_000_000 - loc.trainers.share_ppm) // 1_000_000
        assert r["new_ppm"] == expect
    assert lm["new_from"] == next(r["depth"] for r in lm["rows"] if r["new_ppm"])
    # Owning everything leaves nothing new anywhere.
    everything = tuple(new_creature(config, k, sp, 5, False) for k, sp in enumerate(loc.species))
    done = location_map(config, LABELS, replace(state, bank=everything, next_id=len(everything)), History(), loc)
    assert done["found"] == done["total"] and done["missing"] == [] and done["new_from"] is None
    assert all(r["new_ppm"] == 0 for r in done["rows"])
    # Within a tier, one missing species of two is half that tier's share.
    two = next(t for t in range(len(loc.tiers)) if len(loc.tiers[t]) >= 2)
    shares = [0] * len(loc.tiers)
    shares[two] = 600_000
    pool = loc.tiers[two]
    got = new_find_ppm(loc, 0, shares, set(pool[1:]))
    assert got == 600_000 * 1 // len(pool)


def test_fit_depth_is_the_deepest_depth_at_or_below_your_best_level(app, config):
    from engine.encounter import encounter_level
    from engine.state import fighters

    act(app, 0)  # choose a starter
    m = app.view()["tools"]["map"]
    best = max(c.level for c in fighters(app.session.state))
    assert m["best_level"] == best
    for lm, loc in zip(m["locations"], config.locations):
        levels = {d: encounter_level(config, loc, d, 0) for d in [*range(loc.useful_depth + 1), loc.max_depth]}
        fits = [d for d, lv in levels.items() if lv <= best]
        assert lm["fit_depth"] == (max(fits) if fits else None)
        if lm["fit_depth"] is not None and lm["fit_depth"] < loc.useful_depth:
            assert levels[lm["fit_depth"] + 1] > best  # one step deeper is above your best
    # A fresh starter fits the gentlest place and none of the hardest.
    assert m["locations"][0]["fit_depth"] is not None
    assert m["locations"][-1]["fit_depth"] is None


def test_fit_depth_needs_a_party():
    from engine.state import initial_state
    from web.tools import fit_depth

    assert fit_depth([{"depth": 0, "level": 1}], initial_state()) is None


def test_save_log_pages_through_the_file_on_disk(app, tmp_path):
    rng = random.Random(11)
    for _ in range(60):
        v = app.view()
        act(app, rng.randrange(len(v["actions"])))
    s = app.session
    status, out = app.handle("GET", "/api/log", None, {})
    assert status == 200 and out["ok"]
    page = out["log"]
    assert page["total"] == len(s.log) == 60 and (page["start"], page["end"]) == (35, 60)
    assert page["head"] == s.head and page["seed"] == s.seed.hex()
    assert [e["index"] for e in page["entries"]] == list(range(59, 34, -1))  # newest first
    text = (tmp_path / "save.json").read_text()
    for e in page["entries"]:
        assert e["json"] in text  # the exact bytes stored in the file
        assert e["links"] and e["gloss"]
    # Each entry's hash is the next one's prev_hash, all the way down to genesis.
    seen = []
    before = None
    while True:
        status, out = app.handle("GET", "/api/log", None, {} if before is None else {"before": str(before), "count": "7"})
        seen += out["log"]["entries"]
        before = out["log"]["start"]
        if before == 0:
            break
    seen.reverse()
    assert [e["index"] for e in seen] == list(range(60))
    prev = out["log"]["genesis"]
    for e in seen:
        assert json.loads(e["json"])["prev_hash"] == prev
        prev = e["hash"]
    assert prev == s.head

    for bad in ({"before": "61"}, {"count": "0"}, {"count": "201"}, {"before": "-1"}, {"before": "x"}, {"count": "²"}):
        status, out = app.handle("GET", "/api/log", None, bad)
        assert status == 400 and not out["ok"], bad


def test_save_log_shows_a_tampered_entry_as_unlinked(app, tmp_path):
    _to_battle(app)
    path = tmp_path / "save.json"
    path.write_text(path.read_text().replace('"location":0', '"location":1', 1))  # entry #1, the enter
    entries = app.handle("GET", "/api/log", None, {"count": "200"})[1]["log"]["entries"]
    assert [e["index"] for e in entries if not e["links"]] == [2]  # the entry after the edited one


def test_save_log_over_http(app):
    act(app, 0)
    act(app, 0)
    server = serve(app, "127.0.0.1", 0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        out = json.loads(urllib.request.urlopen(base + "/api/log?before=1&count=5").read())
        assert [e["index"] for e in out["log"]["entries"]] == [0]
        assert out["log"]["entries"][0]["gloss"].startswith("Choose ")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/api/log?count=abc")
        assert e.value.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_wild_dex_status_marks_new_seen_and_caught(app, config):
    """The first battle with a species is "new", later ones "seen", and "caught" once you own one."""
    from web.tools import wild_dex_status

    act(app, 0)
    act(app, 0)  # enter
    assert "dex" not in (app.view()["battle"] or {})
    met = set()
    statuses = []
    for _ in range(3000):
        state = app.session.state
        v = app.view()
        if v["phase"] == "town":
            act(app, next(a["i"] for a in v["actions"] if a["kind"] == "enter"))
            continue
        if v["phase"] == "dive_idle":
            act(app, next(a["i"] for a in v["actions"] if a["kind"] == "search"))
            state = app.session.state
            if state.battle is None:
                continue
            species = state.battle.wild.species
            owned = any(c.species == species for c in state.bank + state.carry)
            want = "caught" if owned else "seen" if species in met else "new"
            got = app.view()["battle"]["wild"]["dex"]
            assert got == want == wild_dex_status(state, app.history)
            statuses.append(got)
            met.add(species)
            continue
        # In battle: try to catch, otherwise fight or switch.
        kinds = [a["kind"] for a in v["actions"]]
        pick = kinds.index("catch") if "catch" in kinds else 0
        act(app, pick)
        if len(set(statuses)) == 3:
            break
    assert {"new", "seen", "caught"} <= set(statuses)


def test_a_password_gates_every_request_but_the_health_check_and_sign_in(app):
    server = serve(app, "127.0.0.1", 0, password="hunter22")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def req(method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def basic(password, user="me"):
        return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}

    def login(password, next_="/handheld.html?a=1&b=2"):
        form = urlencode({"password": password, "next": next_})
        return req("POST", "/login", {"Content-Type": "application/x-www-form-urlencoded"}, form)

    try:
        assert req("GET", "/healthz")[0] == 200
        # Signed out: pages go to the sign-in page and remember where they were; the rest is refused.
        status, headers, _ = req("GET", "/handheld.html?a=1&b=2")
        assert status == 303 and headers["Location"] == "/login?next=/handheld.html%3Fa%3D1%26b%3D2"
        status, _, page = req("GET", "/login?next=/handheld.html")
        assert status == 200 and b'name="password"' in page and b'value="/handheld.html"' in page
        status, _, data = req("GET", "/api/view")
        assert status == 401 and json.loads(data)["login"] is True
        assert req("POST", "/api/verify", body=b"{}")[0] == 401
        assert req("GET", "/app.js")[0] == 401
        # A wrong password is refused, and sets no cookie.
        status, headers, page = login("wrong")
        assert status == 401 and "Set-Cookie" not in headers and b"not the password" in page
        # The right one sets the session cookie and goes back.
        status, headers, _ = login("hunter22")
        assert status == 303 and headers["Location"] == "/handheld.html?a=1&b=2"
        cookie = headers["Set-Cookie"]
        assert cookie.startswith(f"{COOKIE}={session_token('hunter22')};") and "HttpOnly" in cookie
        assert "Secure" not in cookie  # plain http here; behind https it's Secure
        jar = {"Cookie": f"{COOKIE}={session_token('hunter22')}"}
        assert req("GET", "/api/view", jar)[0] == 200
        assert req("GET", "/handheld.html", jar)[0] == 200
        assert req("GET", "/api/view", {"Cookie": f"{COOKIE}={session_token('other')}"})[0] == 401
        # Only same-site paths are returned to.
        assert login("hunter22", "https://elsewhere.example/")[1]["Location"] == "/"
        assert login("hunter22", "//elsewhere.example/")[1]["Location"] == "/"
        # Basic auth still works, for scripts.
        assert req("GET", "/api/view", basic("hunter22"))[0] == 200
        assert req("GET", "/", basic("hunter22", user=""))[0] == 200
        assert req("GET", "/api/view", basic("wrong"))[0] == 401
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(ValueError):
        serve(app, "127.0.0.1", 0, password="")


def test_the_account_lists_what_is_stored_and_serves_only_its_own_files(app, config, tmp_path):
    from web import account

    for _ in range(25):
        act(app)
    a = app.account()
    s = app.session
    assert a["account"] == "save" and a["dice"] == "mock" and a["actions"] == len(s.log)
    assert a["head"] == s.head and a["genesis"] == s.genesis
    assert len(a["bank"]) == len(s.state.bank) and a["bank"][0]["sprite"].startswith("assets/species/")
    names = [f["name"] for f in a["files"]]
    assert names == [s.path.name, account.STATE_FILE]
    # Raw: the save byte for byte, the computed state, and nothing else.
    data, _ = account.raw_file(s, s.path.name)
    assert data == s.path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == a["files"][0]["sha256"]
    state_bytes, _ = account.raw_file(s, account.STATE_FILE)
    assert hashlib.sha256(state_bytes.rstrip(b"\n")).hexdigest() == a["state_hash"]
    (tmp_path / "secret.json").write_text("{}")
    for name in ("secret.json", "../secret.json", "/etc/passwd", ""):
        assert account.raw_file(s, name) is None
    # An archived save beside it is listed too.
    s.path.with_name(f"{s.path.stem}-ruleset-0123abcd.json").write_text("{}")
    assert any(f["kind"] == "archived save" for f in app.account()["files"])


def test_the_account_page_and_files_over_http(app):
    server = serve(app, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/account.html") as r:
            assert b"Your account" in r.read()
        with urllib.request.urlopen(base + "/api/account") as r:
            name = json.load(r)["files"][0]["name"]
        with urllib.request.urlopen(base + f"/api/account/file?name={name}&download=1") as r:
            assert r.headers["Content-Disposition"] == f'attachment; filename="{name}"'
            assert r.read() == app.session.path.read_bytes()
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/api/account/file?name=../config/prototype.json")
        assert e.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


# --------------------------------------------------------------------------- the avatar


def test_the_avatar_is_kept_beside_the_save_and_checked_strictly(app, tmp_path):
    from web import account, profile

    first = app.view()["avatar"]
    assert first == profile.default("save") == profile.default("save")  # the same account, the same start
    assert profile.default("someone-else") != first
    assert app.handle("GET", "/api/profile", None)[1]["parts"] == dict(profile.FIELDS)
    mine = {name: n - 1 for name, n in profile.FIELDS}
    status, out = app.handle("POST", "/api/profile", {"avatar": mine})
    assert status == 200 and out["avatar"] == mine and app.view()["avatar"] == mine
    path = tmp_path / "save.profile.json"
    assert json.loads(path.read_text()) == {"avatar": mine, "teams": [], "favourites": [], "name": None, "friends": []}
    # A fresh server reads it back; it isn't part of the save.
    again = App(Session.load(app.session.config, tmp_path / "save.json"), LABELS)
    assert again.view()["avatar"] == mine
    assert "avatar" not in (tmp_path / "save.json").read_text()
    # Shown with the account's other files, and served raw.
    kinds = {f["name"]: f["kind"] for f in app.account()["files"]}
    assert kinds["save.profile.json"] == "profile"
    assert account.raw_file(app.session, "save.profile.json")[0] == path.read_bytes()
    # Refused, not clamped: out of range, missing, extra, wrong type.
    bad = [
        {**mine, "skin": 6}, {**mine, "hair": -1}, {k: v for k, v in mine.items() if k != "hat"},
        {**mine, "wings": 1}, {**mine, "jacket": True}, {**mine, "jacket": "1"}, None, [],
    ]
    for b in bad:
        status, out = app.handle("POST", "/api/profile", {"avatar": b})
        assert status == 400 and not out["ok"], b
    assert app.view()["avatar"] == mine


def test_teams_and_favourites_are_kept_in_the_profile_and_checked_strictly(app, tmp_path):
    from web import profile

    act(app, 0)  # the starter, creature 0, is banked and in the party
    v = app.view()
    assert v["teams"] == [] and v["favourites"] == []
    log_len = v["log_len"]
    team = {"name": "Day one", "ids": [0]}
    status, out = app.handle("POST", "/api/profile", {"teams": [team], "favourites": [0]})
    assert status == 200 and out["teams"] == [team] and out["favourites"] == [0]
    assert app.view()["log_len"] == log_len  # not an action: the save is untouched
    # Each part changes on its own; the others stay.
    status, out = app.handle("POST", "/api/profile", {"favourites": []})
    assert out["teams"] == [team] and out["favourites"] == []
    # An older profile file, with just an avatar, still loads.
    path = tmp_path / "save.profile.json"
    path.write_text(json.dumps({"avatar": v["avatar"]}))
    again = App(Session.load(app.session.config, tmp_path / "save.json"), LABELS)
    assert again.view()["teams"] == [] and again.view()["avatar"] == v["avatar"]
    # Refused, not fixed up.
    slots = app.session.config.party.fighter_slots
    bad = [
        {"teams": [{"name": "Ghosts", "ids": [7]}]},  # a creature you don't own
        {"favourites": [0, 0]}, {"favourites": [99]}, {"favourites": [-1]}, {"favourites": "0"},
        {"teams": [{"name": "", "ids": [0]}]}, {"teams": [{"name": " A", "ids": [0]}]},
        {"teams": [{"name": "x" * (profile.TEAM_NAME_CHARS + 1), "ids": [0]}]},
        {"teams": [{"name": "A", "ids": []}]}, {"teams": [{"name": "A", "ids": [0], "lead": 0}]},
        {"teams": [{"name": "A", "ids": [0]}, {"name": "A", "ids": [0]}]},
        {"teams": [{"name": f"T{k}", "ids": [0]} for k in range(profile.MAX_TEAMS + 1)]},
        {"teams": [{"name": "Big", "ids": list(range(slots + 1))}]},
        {"pets": []}, {},
        {"name": "Somebody"},  # the chat name changes with /nick, which checks nobody else has it
    ]
    for b in bad:
        status, out = app.handle("POST", "/api/profile", b)
        assert status == 400 and not out["ok"], b
    assert app.view()["teams"] == [team] and app.view()["favourites"] == []
    with pytest.raises(ValueError):  # more fighters than a party holds, even if you owned them all
        profile.check_teams([{"name": "Big", "ids": list(range(slots + 1))}], slots)
    assert app.view()["profile_limits"] == {"teams": profile.MAX_TEAMS, "team_name": profile.TEAM_NAME_CHARS}


def test_the_client_draws_the_same_avatar_parts_the_server_keeps():
    import shutil
    import subprocess

    from web import profile

    node = shutil.which("node")
    if node is None:
        pytest.skip("node isn't installed")
    script = (ROOT / "web" / "static" / "avatar.js").read_text() + """
    const a = {}; for (const p of Avatar.PARTS) a[p.key] = 0;
    const px = Avatar.pixels(a);
    console.log(JSON.stringify({parts: Avatar.PARTS.map((p) => [p.key, p.options.length]), size: [px.length, px[0].length]}));
    """
    out = subprocess.run([node, "-e", "const window = globalThis;\n" + script], capture_output=True, text=True, check=True)
    got = json.loads(out.stdout)
    assert [tuple(p) for p in got["parts"]] == list(profile.FIELDS)
    assert got["size"] == [16, 16]


def test_a_single_local_game_has_no_account_to_delete(app, tmp_path):
    server = serve(app, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/account/delete"
    req = urllib.request.Request(url, json.dumps({"confirm": "delete"}).encode(), {"Content-Type": "application/json"})
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 400 and "one local game" in json.loads(e.value.read())["error"]
        assert json.loads(urllib.request.urlopen(url.replace("/api/account/delete", "/api/account")).read())["deletable"] is False
    finally:
        server.shutdown()
        server.server_close()

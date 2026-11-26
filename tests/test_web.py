"""The handheld server: its API, its view, and that it plays through the real save path."""

import json
import random
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from cli.render import Labels
from cli.savefile import Session
from engine.actions import Search, UseMove
from engine.legal import legal_actions
from engine.state import state_hash
from web.server import App, serve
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


def test_choose_starter_then_enter(app):
    status, out = act(app, 0)
    assert status == 200 and out["ok"] and out["view"]["phase"] == "town"
    assert out["view"]["party"][0]["level"] == 5
    status, out = act(app, 0)
    assert out["view"]["phase"] == "dive_idle"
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

"""The turnaround depth (sim/turnaround.py) and how the web server serves it."""

import time
from dataclasses import replace
from pathlib import Path

import pytest

from cli.render import Labels
from cli.savefile import Session
from engine.actions import ChooseStarter, Enter
from engine.state import new_creature, state_hash
from sim.turnaround import home_chance, round_trip, trip_start, turnaround
from web.estimates import Estimates
from web.server import App

from .helpers import Game

ROOT = Path(__file__).resolve().parent.parent
LABELS = Labels.load(ROOT / "labels" / "prototype-labels.json")
TRIALS = 40  # enough to test the logic; the server uses 200


def diving(config, location=0, level=None):
    g = Game(config, "turnaround-test")
    g.play(ChooseStarter(config.progression.starter_species[0]))
    if level is not None:  # a stronger (or weaker) version of the same party
        c = g.state.bank[0]
        g.state = replace(g.state, bank=(new_creature(config, c.id, c.species, level, False),))
    g.play(Enter(location))
    return g.state


def test_turnaround_is_within_the_risk_and_deterministic(config):
    s = diving(config)
    t = turnaround(config, s, 5, TRIALS)
    assert t == turnaround(config, s, 5, TRIALS)
    assert t.loss_pct <= 5 and 0 <= t.depth <= config.locations[0].useful_depth
    if not t.capped:  # one step deeper is over the risk
        start = trip_start(config, s)
        losses = sum(not round_trip(config, start, t.depth + 1, k) for k in range(TRIALS))
        assert losses > TRIALS * 5 // 100


def test_more_risk_never_means_a_shallower_turnaround(config):
    s = diving(config)
    depths = [turnaround(config, s, r, TRIALS).depth for r in (1, 5, 20, 50)]
    assert depths == sorted(depths)


def test_a_stronger_party_turns_back_deeper(config):
    # Even a Lv40 fighter alone can't go everywhere: on a long trip it runs out
    # of charges and is down to its basic strike, so this compares, not caps.
    weak, strong = (turnaround(config, diving(config, level=lv), 5, TRIALS) for lv in (5, 40))
    assert strong.depth > weak.depth


def test_a_weak_party_in_a_hard_place_should_stay_at_the_entrance(config):
    t = turnaround(config, diving(config, location=5, level=1), 5, TRIALS)
    assert t.depth == 0 and not t.capped


def test_the_estimate_leaves_the_real_state_alone(config):
    s = diving(config)
    h = state_hash(s)
    turnaround(config, s, 5, TRIALS)
    home_chance(config, replace(s, depth=3), TRIALS)
    assert state_hash(s) == h


def test_home_chance_is_certain_at_the_entrance(config):
    s = diving(config)
    assert home_chance(config, s, TRIALS) == 100
    assert 0 <= home_chance(config, replace(s, depth=6), TRIALS) <= 100


def test_bad_risk_is_refused(config):
    with pytest.raises(ValueError):
        turnaround(config, diving(config), 0, TRIALS)


def test_estimates_queue_then_cache():
    e = Estimates()
    calls = []
    assert e.get("k", lambda: calls.append(1) or 42) is None
    for _ in range(200):
        if e.get("k", lambda: 0) == 42:
            break
        time.sleep(0.01)
    assert e.get("k", lambda: 0) == 42 and calls == [1]


def test_estimates_survive_a_failing_job():
    e = Estimates()
    e.get("bad", lambda: 1 // 0)
    for _ in range(200):
        out = e.get("bad", lambda: 0)
        if out is not None:
            break
        time.sleep(0.01)
    assert "error" in out


def test_the_endpoint_works_then_answers(config, tmp_path):
    app = App(Session.new(config, tmp_path / "save.json", "turn-test"), LABELS)
    status, out = app.handle("GET", "/api/turnaround", None, {"risk": "5"})
    assert status == 200 and out["status"] == "none"  # no party yet
    app.handle("POST", "/api/act", {"log_len": 0, "i": 0})  # starter
    v = app.view()
    enter = next(a for a in v["actions"] if a["kind"] == "enter")
    app.handle("POST", "/api/act", {"log_len": v["log_len"], "i": enter["i"]})
    for bad in ("0", "51", "x", "-1"):
        assert app.handle("GET", "/api/turnaround", None, {"risk": bad})[0] == 400
    deadline = time.time() + 60
    while True:
        status, out = app.handle("GET", "/api/turnaround", None, {"risk": "5"})
        if out["status"] != "working" or time.time() > deadline:
            break
        time.sleep(0.1)
    assert out["status"] == "ready" and out["risk"] == 5 and out["trials"] == 200
    assert 0 <= out["depth"] <= out["useful_depth"] and out["loss_pct"] <= 5

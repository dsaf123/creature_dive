"""The playtest report: replaying a save gives counts that agree with the log."""

import random
from collections import Counter

import pytest

from cli.savefile import Session
from engine.actions import Bank, Enter, Search, StepDown, StepUp
from engine.legal import legal_actions
from sim.playtest import analyze, battle_result, load, main, simulate_from
from tests.helpers import Game


def play_randomly(config, account: str, n: int, seed: int) -> Game:
    """A player who searches, steps down a little, banks, and sometimes leaves."""
    rng = random.Random(seed)
    g = Game(config, account)
    for _ in range(n):
        legal = legal_actions(config, g.state)
        kinds = {type(a): a for a in legal}
        if g.state.phase == "dive_idle":
            if g.state.depth > 0 and (g.state.carry or rng.random() < 0.3):
                action = kinds[StepUp]
            elif Bank in kinds and g.state.carry and rng.random() < 0.5:
                action = kinds[Bank]
            elif StepDown in kinds and g.state.depth < 2 and rng.random() < 0.2:
                action = kinds[StepDown]
            elif rng.random() < 0.9:
                action = kinds[Search]
            else:
                action = rng.choice(legal)
        elif g.state.phase == "town" and rng.random() < 0.8:
            action = rng.choice([a for a in legal if type(a) is Enter])
        else:
            action = rng.choice(legal)
        g.play(action)
    return g


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_counts_agree_with_the_log(config, seed):
    g = play_randomly(config, f"pt{seed}", 400, seed)
    p, state = analyze(config, "t", g.seed, g.log)
    assert state == g.state

    random_entries = [e for e in g.log if e.dice_round is not None]
    assert sum(p.random_by_kind.values()) == len(random_entries)
    assert p.random_by_kind == Counter(type(e.action).NAME for e in random_entries)
    assert p.actions == len(g.log)

    battles = [e for e in p.encounters]
    assert battles, "the random player should meet something"
    assert sum(d.battles for d in p.dives) == len(battles)
    results = Counter(e.result for e in battles if e.result)
    assert results["win"] == sum(d.wins for d in p.dives)
    assert results["caught"] == sum(d.caught for d in p.dives)
    assert results["loss"] == sum(d.outcome == "loss" for d in p.dives)
    assert sum(d.turns for d in p.dives) == sum(e.turns for e in battles)
    for d in p.dives:
        assert d.outcome in ("banked", "loss", "open")
        assert d.banked == sum(d.banked_by_tier)
        assert d.random_actions <= d.actions
    # Every creature banked was carried home by a banking trip.
    assert sum(t.carried for t in p.trips if t.outcome == "bank") == sum(d.banked for d in p.dives)
    assert sum(t.outcome == "loss" for t in p.trips) == results["loss"]
    assert len(state.bank) >= sum(d.banked for d in p.dives)
    # Battle turns are random actions taken in a battle by whoever was active.
    in_battle = sum(n for k, n in p.random_by_kind.items() if k in ("use_move", "catch", "switch"))
    assert sum(r.turns for r in p.roles.values()) <= in_battle == sum(e.turns for e in battles)
    assert sum(r.catches for r in p.roles.values()) == results["caught"]
    assert sum(r.wins for r in p.roles.values()) == results["win"]


def test_battle_result():
    from engine.state import initial_state

    s = initial_state()
    assert battle_result(s, s) is None


def test_scripted_comparison_starts_from_the_players_party(config):
    g = play_randomly(config, "ptsim", 200, 5)
    p, _ = analyze(config, "t", g.seed, g.log)
    assert p.town_before
    loc, town = next(iter(p.town_before.items()))
    assert town.phase == "town"
    recs = simulate_from(config, town, loc, "push_to_depth:2", 2, 2, "t")
    assert recs and all(r.location == loc and r.outcome in ("banked", "loss", "timeout") for r in recs)


def test_other_rulesets_are_skipped_and_the_command_runs(config, tmp_path, capsys, raw):
    s = Session.new(config, tmp_path / "mine.json", "pt-cli")
    for a in play_randomly(config, "pt-cli", 120, 9).log:
        s.play(a.action)
    assert load(config, tmp_path / "mine.json")[0] is not None

    from engine.config import load_config

    raw["locations"][0]["encounter_chance_ppm"] = 650_000  # anything but the live value
    other = load_config(raw)
    Session.new(other, tmp_path / "old.json", "pt-old")
    loaded, why = load(config, tmp_path / "old.json")
    assert loaded is None and other.ruleset_hash[:8] in why

    main([str(tmp_path / "mine.json"), str(tmp_path / "old.json"), "--sim-sessions", "1", "--sim-dives", "1",
          "--out", str(tmp_path / "out")])
    out = capsys.readouterr().out
    assert "skipped old.json" in out
    for heading in ("1. PUSH OR BANK", "2. PARTY ROLES", "3. DEPTH, CHAINS AND WEAR", "4. RANDOM ACTIONS"):
        assert heading in out
    assert (tmp_path / "out" / "trips.csv").exists() and (tmp_path / "out" / "battles.csv").exists()

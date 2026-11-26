"""The simulator: every strategy runs and its records are consistent."""

import pytest

from sim.report import percentile, summarize
from sim.runner import run_session
from sim.strategies import DEFAULT_STRATEGIES, parse_strategy
from sim.teams import TEAMS, start_state


@pytest.mark.parametrize("strategy", DEFAULT_STRATEGIES)
def test_strategy_runs(config, strategy):
    records = run_session(config, parse_strategy(strategy), "catchers_1", 10, 2, 0, 4000)
    assert records
    for r in records:
        assert r.outcome in ("banked", "loss", "timeout")
        assert r.random_actions <= r.actions
        assert r.turns <= r.random_actions
        assert r.banked == sum(r.banked_by_tier)
        assert r.wins + r.caught + (r.outcome == "loss") == r.battles
        if r.outcome == "loss":
            assert r.banked == 0 or strategy.startswith("farm")


def test_greedy_always_loses(config):
    records = run_session(config, parse_strategy("greedy"), "all_damage", 10, 3, 0, 4000)
    assert all(r.outcome == "loss" and r.banked == 0 for r in records)


@pytest.mark.parametrize("team", list(TEAMS))
def test_teams_build(config, team):
    state, opening = start_state(config, team, 10)
    assert state.phase == "town" and len(state.party) >= 1


def test_strategy_parsing():
    assert parse_strategy("push_to_depth:8").param == 8
    for bad in ("push_to_depth", "fly:3"):
        with pytest.raises(ValueError):
            parse_strategy(bad)


def test_report():
    assert percentile([5, 1, 3, 2, 4], 50) == 3
    assert percentile([5, 1, 3, 2, 4], 90) == 5
    rows = [
        {"strategy": "s", "team": "t", "session": 0, "outcome": "loss", "random_actions": 10, "banked": 0,
         "max_depth": 3, "caught": 1, "lost_carry": 1, "max_chain": 2, "turns": 5, "avg_level_end": 10},
        {"strategy": "s", "team": "t", "session": 0, "outcome": "banked", "random_actions": 10, "banked": 2,
         "banked_t0": 2, "max_depth": 1, "caught": 2, "lost_carry": 0, "max_chain": 2, "turns": 5, "avg_level_end": 10},
    ]
    (s,) = summarize(rows, ("strategy", "team"))
    assert s["loss_rate"] == 50 and s["banked_per_100_random"] == 10 and s["random_per_session"] == 20


def test_progression_starter_levels(config):
    from sim.progression import play_starter

    out = play_starter(config, config.progression.starter_species[0], 0, "shallow", 30)
    assert out["wins"] + out["losses"] == 30
    assert out["levels"][25] > config.progression.starter_level


def test_progression_overrides():
    import json
    from pathlib import Path

    import pytest as _pytest

    from sim.progression import with_overrides

    raw = json.loads((Path(__file__).resolve().parent.parent / "config" / "prototype.json").read_text())
    out = with_overrides(raw, {"progression.stat_level_divisor": 20, "species.0.base.hp": 1})
    assert out["progression"]["stat_level_divisor"] == 20 and out["species"][0]["base"]["hp"] == 1
    assert raw["species"][0]["base"]["hp"] != 1  # the original is untouched
    with _pytest.raises(KeyError):
        with_overrides(raw, {"progression.typo": 1})

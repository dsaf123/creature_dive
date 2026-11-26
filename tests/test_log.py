from dataclasses import replace

import pytest

from engine import canonical
from engine.actions import ChooseStarter, Enter, Search, StepDown
from engine.dice import MockDice, account_seed
from engine.errors import LogError
from engine.log import (
    Entry, Save, entry_from_obj, entry_hash, entry_obj, genesis_hash, load_save, replay,
    save_from_obj, save_obj,
)
from engine.state import state_hash

from .helpers import Game, tweaked


@pytest.fixture
def config(frozen):
    """Hand-worked numbers here use the golden vectors' frozen ruleset, so new content doesn't move them."""
    return frozen


def _game(config):
    g = Game(config)
    for a in (ChooseStarter(2), Enter(0), StepDown(), StepDown()):
        if g.state.phase != "dive_idle" and a.NAME == "step_down":
            break
        g.play(a)
    return g


@pytest.fixture
def quiet():
    return tweaked(frozen=True, **{"locations.0.encounter_chance_ppm": 0})


def test_genesis(config):
    seed = account_seed("x")
    want = canonical.hash_obj({"ruleset_hash": config.ruleset_hash, "seed": seed.hex()})
    assert genesis_hash(config.ruleset_hash, seed) == want


def test_entries_chain(quiet):
    g = _game(quiet)
    assert g.log[0].prev_hash == genesis_hash(quiet.ruleset_hash, g.seed)
    for a, b in zip(g.log, g.log[1:]):
        assert b.prev_hash == entry_hash(a)
    assert [e.dice_round for e in g.log] == [None, None, 2, 3]


def test_entry_shape(quiet):
    g = _game(quiet)
    assert entry_obj(g.log[0]) == {
        "index": 0,
        "prev_hash": g.log[0].prev_hash,
        "action": {"type": "choose_starter", "species_id": 2},
    }
    assert entry_obj(g.log[2])["dice_round"] == 2
    for e in g.log:
        assert entry_from_obj(entry_obj(e)) == e


def test_replay_matches_play(quiet):
    g = _game(quiet)
    state, head = replay(quiet, g.seed, g.log, MockDice())
    assert state == g.state and head == g.head


def test_replay_detects_tampering(quiet):
    g = _game(quiet)
    dice = MockDice()
    bad_index = list(g.log)
    bad_index[1] = replace(bad_index[1], index=5)
    bad_prev = list(g.log)
    bad_prev[2] = replace(bad_prev[2], prev_hash="0" * 64)
    no_round = list(g.log)
    no_round[2] = replace(no_round[2], dice_round=None)
    wrong_round = list(g.log)
    wrong_round[2] = replace(wrong_round[2], dice_round=7)
    extra_round = list(g.log)
    extra_round[1] = replace(extra_round[1], dice_round=1)
    for log in (bad_index, bad_prev, no_round, wrong_round, extra_round):
        with pytest.raises(LogError):
            replay(quiet, g.seed, log, dice)


def test_replay_depends_on_seed(config):
    a, b = Game(config, "alice"), Game(config, "bob")
    for g in (a, b):
        g.play(ChooseStarter(1))
        g.play(Enter(0))
        for _ in range(5):
            if g.state.phase == "dive_idle":
                g.play(Search())
    assert a.head != b.head


def test_save_round_trip(quiet):
    g = _game(quiet)
    save = Save(ruleset_hash=quiet.ruleset_hash, seed=g.seed.hex(), log=tuple(g.log))
    text = canonical.encode(save_obj(save)).decode()
    again = save_from_obj(canonical.parse(text))
    assert again == save
    state, head = load_save(quiet, again, MockDice())
    assert state_hash(state) == state_hash(g.state)


def test_save_needs_matching_ruleset(quiet, config):
    g = _game(quiet)
    save = Save(ruleset_hash=quiet.ruleset_hash, seed=g.seed.hex(), log=tuple(g.log))
    with pytest.raises(LogError):
        load_save(config, save, MockDice())


def test_entry_rejects_bad_hex():
    with pytest.raises(LogError):
        Entry(index=0, prev_hash="ABC", action=Enter(0))

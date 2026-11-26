from dataclasses import replace

import pytest

from engine.errors import EngineError, RangeError
from engine.state import (
    Creature, State, attack, initial_state, learned_moves, max_hp, new_creature, pool_max,
    speed, stat, state_hash, state_obj, xp_for_level,
)


@pytest.fixture
def config(frozen):
    """Hand-worked numbers here use the golden vectors' frozen ruleset, so new content doesn't move them."""
    return frozen


def test_initial_state():
    s = initial_state()
    assert s.phase == "setup" and s.bank == () and s.battle is None
    assert state_obj(s) == {"phase": "setup", "next_id": 0, "bank": [], "party": [], "carry": [], "depth": 0, "chain": 0}


def test_stat_formula(frozen):
    config = frozen  # hand-worked numbers: pinned to the frozen ruleset
    assert stat(config, 50, 5) == 55
    assert stat(config, 45, 49) == 45 + 45 * 49 // 50
    assert stat(config, 40, 50) == 80


def test_new_creature(frozen):
    config = frozen
    c = new_creature(config, 7, 1, 5, False)
    assert c.level == 5 and c.xp == xp_for_level(config, 5) == 250
    assert c.known == (1, 11)  # learned at levels 1 and 4
    assert c.prepared == (1, 11)
    assert c.hp == max_hp(config, c) == 45 + 45 * 5 // 50
    assert c.pool == pool_max(config, c) == 31
    assert attack(config, c) == 66 and speed(config, c) == 55


def test_prepared_is_newest_four(config):
    sp = config.species_by_id[13]
    assert learned_moves(sp, 30) == (7, 13, 8, 14, 4)
    c = new_creature(config, 0, 13, 30, False)
    assert c.prepared == (13, 8, 14, 4)


def test_state_is_frozen(config):
    s = initial_state()
    with pytest.raises(Exception):
        s.depth = 3


def test_stored_values_are_u32(config):
    c = new_creature(config, 0, 1, 5, False)
    with pytest.raises(RangeError):
        replace(c, hp=-1)
    with pytest.raises(RangeError):
        replace(c, xp=2**32)
    with pytest.raises(RangeError):
        replace(initial_state(), chain=2**32)


def test_phase_and_battle_agree():
    with pytest.raises(EngineError):
        replace(initial_state(), phase="battle")
    with pytest.raises(EngineError):
        replace(initial_state(), phase="nowhere")


def test_state_hash_changes_with_state(config):
    a = initial_state()
    assert state_hash(a) == state_hash(initial_state())
    assert state_hash(a) != state_hash(replace(a, chain=1))

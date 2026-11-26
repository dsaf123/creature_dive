from dataclasses import replace

import pytest

from engine.actions import (
    Bank, Catch, ChooseStarter, Enter, Exit, PrepareMoves, Search, SetParty, StepDown,
    StepUp, Switch, UseMove,
)
from engine.errors import InvalidAction
from engine.rules import is_random, step
from engine.state import initial_state, new_creature, state_hash

from .helpers import ctx, tweaked


@pytest.fixture
def config(frozen):
    """Hand-worked numbers here use the golden vectors' frozen ruleset, so new content doesn't move them."""
    return frozen

QUIET = {"locations.0.encounter_chance_ppm": 0}


@pytest.fixture
def quiet():
    return tweaked(frozen=True, **QUIET)


def town(config):
    return step(config, initial_state(), ChooseStarter(1), None)


def dive(config):
    return step(config, town(config), Enter(0), None)


def test_choose_starter(config):
    s = town(config)
    assert s.phase == "town" and s.next_id == 1 and s.party == (0,)
    assert s.bank[0].species == 1 and s.bank[0].level == 5 and not s.bank[0].shiny


def test_starter_must_be_listed(config):
    with pytest.raises(InvalidAction):
        step(config, initial_state(), ChooseStarter(14), None)


def test_setup_allows_nothing_else(config):
    for a in (Enter(0), SetParty((0,)), Bank()):
        with pytest.raises(InvalidAction):
            step(config, initial_state(), a, None)


def _with_two(config):
    s = town(config)
    extra = new_creature(config, 1, 5, 3, False)
    return replace(s, bank=s.bank + (extra,), next_id=2)


def test_set_party(config):
    s = _with_two(config)
    assert step(config, s, SetParty((1, 0)), None).party == (1, 0)
    for bad in ((), (0, 0), (0, 9), tuple(range(9))):
        with pytest.raises(InvalidAction):
            step(config, s, SetParty(bad), None)


def test_set_party_only_in_town(config):
    with pytest.raises(InvalidAction):
        step(config, dive(config), SetParty((0,)), None)


def test_prepare_moves(config):
    s = town(config)
    t = step(config, s, PrepareMoves(0, (11,)), None)
    assert t.bank[0].prepared == (11,)
    for bad in ((), (1, 1), (2,), (1, 11, 2, 3, 4)):
        with pytest.raises(InvalidAction):
            step(config, s, PrepareMoves(0, bad), None)


def test_prepare_moves_in_dive_only_for_party(config):
    s = _with_two(config)
    d = step(config, s, Enter(0), None)
    step(config, d, PrepareMoves(0, (1,)), None)
    with pytest.raises(InvalidAction):
        step(config, d, PrepareMoves(1, (9,)), None)


def test_enter_restores(config):
    s = town(config)
    hurt = replace(s.bank[0], hp=1, pool=0, bleed=2)
    s = replace(s, bank=(hurt,))
    d = step(config, s, Enter(0), None)
    assert d.phase == "dive_idle" and d.depth == 0 and d.chain == 0
    assert d.bank[0] == replace(hurt, hp=town(config).bank[0].hp, pool=town(config).bank[0].pool, bleed=0)


def test_step_down_and_up(quiet):
    d = dive(quiet)
    d1 = step(quiet, d, StepDown(), ctx(1))
    assert d1.depth == 1 and d1.phase == "dive_idle"
    d0 = step(quiet, d1, StepUp(), ctx(2))
    assert d0.depth == 0
    with pytest.raises(InvalidAction):
        step(quiet, d0, StepUp(), ctx(3))
    deep = replace(d, depth=256)
    with pytest.raises(InvalidAction):
        step(quiet, deep, StepDown(), ctx(4))


def test_search_without_encounter(quiet):
    d = dive(quiet)
    assert step(quiet, d, Search(), ctx()) == d


def test_bank(config):
    d = dive(config)
    caught = new_creature(config, 1, 6, 3, True)
    hurt = replace(d.bank[0], hp=0, pool=2)
    d = replace(d, bank=(hurt,), carry=(caught,), next_id=2, chain=4)
    b = step(config, d, Bank(), None)
    assert b.carry == () and [c.id for c in b.bank] == [0, 1]
    assert b.bank[0].hp == town(config).bank[0].hp and b.bank[0].pool == town(config).bank[0].pool
    assert b.chain == 4  # banking keeps the chain
    with pytest.raises(InvalidAction):
        step(config, replace(d, depth=1), Bank(), None)


def test_exit(config):
    d = replace(dive(config), chain=5)
    t = step(config, d, Exit(), None)
    assert t.phase == "town" and t.chain == 0
    with pytest.raises(InvalidAction):
        step(config, replace(d, depth=1), Exit(), None)
    with pytest.raises(InvalidAction):
        step(config, replace(d, carry=(new_creature(config, 1, 6, 3, False),)), Exit(), None)


def test_dice_must_match_randomness(config):
    d = dive(config)
    with pytest.raises(InvalidAction):
        step(config, d, Search(), None)
    with pytest.raises(InvalidAction):
        step(config, d, Bank(), ctx())


def test_is_random(config):
    d = dive(config)
    for a in (Search(), StepDown(), StepUp(), UseMove(1), Catch(), Switch(1)):
        assert is_random(d, a)
    for a in (Bank(), Exit(), Enter(0), SetParty((0,)), PrepareMoves(0, (1,)), ChooseStarter(1)):
        assert not is_random(d, a)


def test_invalid_action_leaves_state(config):
    d = dive(config)
    before = state_hash(d)
    with pytest.raises(InvalidAction):
        step(config, d, StepUp(), ctx())
    assert state_hash(d) == before

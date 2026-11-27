"""Trainer battles and items (spec Appendix B), with scripted dice.

The config is the golden vectors' frozen ruleset plus a trainers section on
location 0 and an items section, so the hand-worked numbers here don't move
when config/prototype.json is tuned.
"""

from dataclasses import replace

import pytest

from engine import battle
from engine.actions import Catch, Search, UseItem, UseMove
from engine.config import ConfigError
from engine.encounter import encounter_level, search
from engine.errors import InvalidAction
from engine.intmath import ppm
from engine.legal import legal_actions
from engine.rules import is_random, step
from engine.state import Battle, ItemCount, State, max_hp, new_creature, pool_max, state_obj

from .helpers import ctx, tweaked
from .test_battle import FakeRoller

TRAINERS = {
    "min_depth": 2,
    "share_ppm": 500_000,
    "team_size_weights": [500_000, 500_000, 0],
    "tier_weights": [1_000_000, 0, 0, 0, 0],
    "level_below_wild": 1,
    "xp_ppm": 1_500_000,
    "item_chance_ppm": 500_000,
    "item_weights": [1, 1, 1, 1, 1],
}
ITEMS = {
    "max_stack": 3,
    "kinds": [
        {"id": 1, "effect": "heal", "amount_ppm": 300_000},
        {"id": 2, "effect": "heal", "amount_ppm": 700_000},
        {"id": 3, "effect": "revive", "amount_ppm": 250_000},
        {"id": 4, "effect": "charges", "amount_ppm": 500_000},
        {"id": 5, "effect": "cure", "amount_ppm": 0},
    ],
}


def make_config(**changes):
    trainers = dict(TRAINERS, **changes.pop("trainers", {}))
    items = dict(ITEMS, **changes.pop("items", {}))
    return tweaked(frozen=True, **{"locations.0.trainers": trainers, "items": items}, **changes)


@pytest.fixture(scope="module")
def config():
    return make_config()


def diving(config, party=((1, 5), (2, 5)), depth=3, chain=4, items=None):
    bank = tuple(new_creature(config, i, sp, lvl, False) for i, (sp, lvl) in enumerate(party))
    return State(
        phase="dive_idle", next_id=len(bank), bank=bank, party=tuple(c.id for c in bank),
        carry=(), depth=depth, chain=chain, location=0, items=items,
    )


def trainer_fight(config, foes, **kw):
    """A trainer battle in progress. foes: list of (species, level); the first is out."""
    s = diving(config, **kw)
    team = tuple(new_creature(config, s.next_id, sp, lvl, False) for sp, lvl in foes)
    return replace(s, phase="battle", battle=Battle(wild=team[0], active=0, turn=0, bench=team[1:]))


def p0(s):
    return s.bank[s.party[s.battle.active]] if s.battle else s.bank[0]


# ---------------------------------------------------------------------------
# Config


def test_trainers_and_items_are_optional(frozen):
    assert all(loc.trainers is None for loc in frozen.locations) and frozen.items is None


def test_adding_trainers_changes_the_ruleset_hash(config, frozen):
    assert config.ruleset_hash != frozen.ruleset_hash


@pytest.mark.parametrize("changes, message", [
    ({"trainers": {"tier_weights": [1, 0]}}, "one entry per rarity tier"),
    ({"trainers": {"team_size_weights": [0, 0]}}, "every team size weight is 0"),
    ({"trainers": {"level_below_wild": 3}}, "level 0 or lower"),  # base 2 + 2 // 2 = 3
    ({"trainers": {"item_weights": [1, 1]}}, "one entry per item kind"),
    ({"trainers": {"item_weights": [0, 0, 0, 0, 0]}}, "every item weight is 0"),
    ({"trainers": {"min_depth": 300}}, "deeper than max_depth"),
    ({"items": {"kinds": [{"id": 1, "effect": "cure", "amount_ppm": 5}]}}, "cure needs amount_ppm 0"),
    ({"items": {"kinds": [{"id": 1, "effect": "heal", "amount_ppm": 0}]}}, "needs amount_ppm >= 1"),
    ({"items": {"kinds": [{"id": 1, "effect": "revive", "amount_ppm": 1}]}}, "at 0 HP"),
    ({"items": {"kinds": [{"id": 1, "effect": "heal", "amount_ppm": 1}] * 2}}, "duplicate item id"),
])
def test_bad_trainer_and_item_configs_are_rejected(changes, message):
    if "items" in changes and "trainers" not in changes:
        n = len(changes["items"]["kinds"])
        changes["trainers"] = {"item_weights": [1] * n}
    with pytest.raises(ConfigError, match=message):
        make_config(**changes)


# ---------------------------------------------------------------------------
# Encounters


def test_no_trainer_roll_above_min_depth(config):
    r = FakeRoller()
    s = search(config, diving(config, depth=1), r)
    assert "trainer" not in r.labels and not s.battle.trainer


def test_a_trainer_miss_falls_through_to_a_wild_creature(config):
    r = FakeRoller({"trainer": 999_999})
    s = search(config, diving(config, depth=2), r)
    assert r.labels[:3] == ["encounter", "trainer", "rarity"]
    assert s.battle.bench is None and "bench" not in state_obj(s)["battle"]


def test_a_trainer_team(config):
    r = FakeRoller({"trainer/size": 500_000, "trainer/1/species": 3})
    s = search(config, diving(config, depth=6, chain=10), r)
    assert r.labels == [
        "encounter", "trainer", "trainer/size",
        "trainer/0/tier", "trainer/0/species", "trainer/1/tier", "trainer/1/species",
    ]
    level = encounter_level(config, config.locations[0], 6, 10) - 1
    team = (s.battle.wild,) + s.battle.bench
    assert [c.species for c in team] == [1, 4]
    assert all(c.level == level and not c.shiny and c.id == s.next_id for c in team)
    assert s.phase == "battle" and s.battle.trainer and s.next_id == 2


def test_trainer_battles_have_no_catch(config):
    s = trainer_fight(config, [(1, 2)])
    assert Catch() not in legal_actions(config, s)
    with pytest.raises(InvalidAction):
        step(config, s, Catch(), ctx())


# ---------------------------------------------------------------------------
# Battles


def test_the_next_foe_comes_out_and_the_turn_ends(config):
    s = trainer_fight(config, [(1, 2), (3, 4)])
    s = replace(s, battle=replace(s.battle, wild=replace(s.battle.wild, hp=1)))
    r = FakeRoller()
    t = battle.turn(config, s, UseMove(1), r)
    assert t.phase == "battle" and t.battle.turn == 1
    assert (t.battle.wild.species, t.battle.wild.level) == (3, 4) and t.battle.bench == ()
    assert p0(t).xp == p0(s).xp + ppm(2 * 10, 1_500_000)
    assert t.chain == s.chain and p0(t).hp == p0(s).hp  # the new foe didn't act
    assert not any("wild" in label for label in r.labels)


def test_a_trainer_win_keeps_the_chain_and_can_give_an_item(config):
    s = trainer_fight(config, [(1, 2)], chain=4)
    s = replace(s, battle=replace(s.battle, wild=replace(s.battle.wild, hp=1)))
    t = battle.turn(config, s, UseMove(1), FakeRoller({"item": 0, "item/pick": 3}))
    assert t.phase == "dive_idle" and t.battle is None and t.chain == 4
    assert t.items == (ItemCount(4, 1),)
    assert p0(t).xp == p0(s).xp + ppm(2 * 10, 1_500_000)


def test_no_item_on_a_failed_item_roll(config):
    s = trainer_fight(config, [(1, 2)])
    s = replace(s, battle=replace(s.battle, wild=replace(s.battle.wild, hp=1)))
    r = FakeRoller({"item": 500_000})
    t = battle.turn(config, s, UseMove(1), r)
    assert t.items is None and "t1/item/pick" not in r.labels


def test_a_full_stack_gets_nothing(config):
    s = trainer_fight(config, [(1, 2)], items=(ItemCount(1, 3),))
    s = replace(s, battle=replace(s.battle, wild=replace(s.battle.wild, hp=1)))
    t = battle.turn(config, s, UseMove(1), FakeRoller({"item": 0, "item/pick": 0}))
    assert t.items == (ItemCount(1, 3),)


def test_a_trainer_loss_is_a_normal_loss_and_keeps_items(config):
    s = trainer_fight(config, [(3, 2)], party=((1, 5),), depth=7, items=(ItemCount(2, 1),))
    s = replace(s, bank=(replace(s.bank[0], hp=1),), carry=(new_creature(config, 9, 6, 3, False),))
    t = battle.turn(config, s, UseMove(1), FakeRoller({"player/accuracy": 999_999}))
    assert t.phase == "dive_idle" and t.depth == 0 and t.chain == 0 and t.carry == ()
    assert t.items == (ItemCount(2, 1),)


def test_a_foe_bleeding_out_after_your_fighter_fell_forces_a_switch(config):
    s = trainer_fight(config, [(3, 2), (1, 2)], items=(ItemCount(1, 1),))
    s = replace(s, battle=replace(s.battle, wild=replace(s.battle.wild, hp=1, bleed=2)))
    s = replace(s, bank=(replace(s.bank[0], hp=1), replace(s.bank[1], hp=5)))
    t = battle.turn(config, s, UseItem(1, 1), FakeRoller())
    assert t.bank[0].hp == 0  # the foe's hit knocked out the active fighter
    assert t.phase == "battle_forced_switch" and t.battle.wild.species == 1 and t.battle.bench == ()
    assert t.bank[0].xp == s.bank[0].xp  # no XP for a fainted active fighter


# ---------------------------------------------------------------------------
# Items


def test_items_out_of_battle_take_no_dice(config):
    s = diving(config, items=(ItemCount(1, 2),))
    s = replace(s, bank=(replace(s.bank[0], hp=3),) + s.bank[1:])
    a = UseItem(1, 0)
    assert a in legal_actions(config, s) and not is_random(s, a)
    with pytest.raises(InvalidAction):
        step(config, s, a, ctx())
    t = step(config, s, a, None)
    mh = max_hp(config, s.bank[0])
    assert t.bank[0].hp == 3 + ppm(mh, 300_000) and t.items == (ItemCount(1, 1),)


def test_heal_caps_at_max_hp_and_the_last_item_empties_the_list(config):
    s = diving(config, items=(ItemCount(2, 1),))
    mh = max_hp(config, s.bank[0])
    s = replace(s, bank=(replace(s.bank[0], hp=mh - 1),) + s.bank[1:])
    t = step(config, s, UseItem(2, 0), None)
    assert t.bank[0].hp == mh and t.items is None and "items" not in state_obj(t)


def test_uses_that_would_do_nothing_are_invalid(config):
    s = diving(config, items=(ItemCount(1, 1), ItemCount(3, 1), ItemCount(4, 1), ItemCount(5, 1)))
    assert legal_actions(config, s) == legal_actions(config, replace(s, items=None))  # all full and healthy
    for a in (UseItem(1, 0), UseItem(3, 0), UseItem(4, 0), UseItem(5, 0), UseItem(2, 0), UseItem(1, 9)):
        with pytest.raises(InvalidAction):
            step(config, s, a, None)


def test_revive_and_charges(config):
    s = diving(config, items=(ItemCount(3, 1), ItemCount(4, 1)))
    s = replace(s, bank=(replace(s.bank[0], hp=0), replace(s.bank[1], pool=0)))
    assert UseItem(1, 0) not in legal_actions(config, s)
    assert {UseItem(3, 0), UseItem(4, 1)} <= set(legal_actions(config, s))
    t = step(config, s, UseItem(3, 0), None)
    assert t.bank[0].hp == ppm(max_hp(config, s.bank[0]), 250_000)
    t = step(config, t, UseItem(4, 1), None)
    assert t.bank[1].pool == ppm(pool_max(config, s.bank[1]), 500_000) and t.items is None


def test_an_item_in_battle_uses_the_turn(config):
    s = trainer_fight(config, [(3, 2)], items=(ItemCount(5, 1),))
    s = replace(s, bank=(replace(s.bank[0], bleed=2, stunned=True),) + s.bank[1:])
    a = UseItem(5, 0)
    assert is_random(s, a)
    r = FakeRoller()
    t = battle.turn(config, s, a, r)
    assert not p0(t).stunned and p0(t).bleed == 0 and t.items is None
    assert t.battle.wild.hp == s.battle.wild.hp  # you didn't attack
    assert p0(t).hp < p0(s).hp and "t1/wild/move" in r.labels  # the foe still acted


def test_items_work_in_wild_battles_too(config):
    s = diving(config, items=(ItemCount(1, 1),))
    w = new_creature(config, s.next_id, 3, 2, False)
    s = replace(s, phase="battle", battle=Battle(wild=w, active=0, turn=0))
    s = replace(s, bank=(replace(s.bank[0], hp=4),) + s.bank[1:])
    assert {Catch(), UseItem(1, 0)} <= set(legal_actions(config, s))


def test_no_items_in_town_or_a_forced_switch(config):
    s = diving(config, items=(ItemCount(1, 1),))
    s = replace(s, bank=(replace(s.bank[0], hp=0), replace(s.bank[1], hp=3)))
    town = replace(s, phase="town", location=None, depth=0)
    with pytest.raises(InvalidAction):
        step(config, town, UseItem(1, 1), None)
    w = new_creature(config, s.next_id, 3, 2, False)
    forced = replace(s, phase="battle_forced_switch", battle=Battle(wild=w, active=0, turn=1))
    assert not any(type(a) is UseItem for a in legal_actions(config, forced))


def test_the_live_config_spawns_trainers_and_drops_items():
    """End to end through step(): the prototype config really produces both."""
    from engine.config import parse_config
    from .conftest import CONFIG_PATH
    from .helpers import Game
    from engine.actions import ChooseStarter, Enter, StepDown, StepUp, Bank

    live = parse_config(CONFIG_PATH.read_text())
    seen_trainer = got_item = False
    for i in range(40):
        g = Game(live, f"trainer-e2e-{i}")
        g.play(ChooseStarter(live.progression.starter_species[0]))
        g.play(Enter(0))
        for n in range(300):
            s = g.state
            if s.phase in ("battle", "battle_forced_switch"):
                seen_trainer |= s.battle.trainer
                moves = [a for a in legal_actions(live, s) if type(a) is not Catch]
                g.play(moves[0])
            elif s.depth < live.locations[0].trainers.min_depth + 1:
                g.play(StepDown())
            else:
                g.play(Search())
            got_item |= g.state.items is not None
        if seen_trainer and got_item:
            break
    assert seen_trainer and got_item

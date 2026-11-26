"""Battle rules, with scripted dice so every branch is exercised exactly."""

from dataclasses import replace

import pytest

from engine import battle
from engine.actions import Catch, Search, Switch, UseMove
from engine.errors import InvalidAction
from engine.rules import step
from engine.state import (
    Battle, State, attack, defense, max_hp, new_creature, pool_max, speed, xp_for_level,
)

from .helpers import ctx, tweaked


@pytest.fixture
def config(frozen):
    """Hand-worked numbers here use the golden vectors' frozen ruleset, so new content doesn't move them."""
    return frozen

DEFAULTS = {"accuracy": 0, "crit": -1, "spread": -1, "stun": -1, "bleed": -1, "catch": -1, "move": 0}


class FakeRoller:
    """Scripted rolls. Unlisted labels use DEFAULTS: always hit, no crit,
    full spread, no status, failed catch, first wild move. -1 means n - 1."""

    def __init__(self, script=None):
        self.script = dict(script or {})
        self.labels = []

    def roll(self, label, n):
        assert label not in self.labels, f"label reused: {label}"
        self.labels.append(label)
        suffix = label.split("/", 1)[1] if label.startswith("t") and "/" in label else label
        v = self.script.get(label, self.script.get(suffix, DEFAULTS.get(label.rsplit("/", 1)[-1], 0)))
        v = n - 1 if v == -1 else v
        assert 0 <= v < n
        return v

    def chance(self, label, p):
        return self.roll(label, 1_000_000) < p


def fight(config, party, wild, carry=(), active=0, chain=2, depth=3):
    """party: list of (species, level); wild: (species, level)."""
    bank = tuple(new_creature(config, i, sp, lvl, False) for i, (sp, lvl) in enumerate(party))
    w = new_creature(config, len(bank), wild[0], wild[1], False)
    return State(
        phase="battle", next_id=len(bank), bank=bank, party=tuple(c.id for c in bank),
        carry=tuple(carry), depth=depth, chain=chain, location=0, battle=Battle(wild=w, active=active, turn=0),
    )


def p0(s):
    return s.bank[s.party[s.battle.active]] if s.battle else s.bank[0]


def wild(s):
    return s.battle.wild


# ---------------------------------------------------------------------------
# Damage


def test_damage_formula(frozen):
    config = frozen  # hand-worked numbers: pinned to the frozen ruleset
    s = fight(config, [(1, 5)], (2, 2))
    a, d = p0(s), wild(s)
    assert (attack(config, a), defense(config, d)) == (66, 72)
    # raw = 35 * 66 // 138 = 16; T0 vs T1 is 2x; no crit; spread 1,000,000.
    assert battle.damage(config, a, d, config.moves_by_id[1], FakeRoller(), "x/") == 32
    # Spread 850,000: 32 * 850_000 // 1e6 = 27.
    assert battle.damage(config, a, d, config.moves_by_id[1], FakeRoller({"x/spread": 0}), "x/") == 27
    # Crit: 32 * 1.5 = 48.
    assert battle.damage(config, a, d, config.moves_by_id[1], FakeRoller({"x/crit": 0}), "x/") == 48


def test_type_chart_and_minimum(config):
    s = fight(config, [(1, 5)], (4, 2))  # T0 attacker vs T3 defender: resisted
    a, d = p0(s), wild(s)
    raw = 35 * attack(config, a) // (attack(config, a) + defense(config, d))
    assert battle.damage(config, a, d, config.moves_by_id[1], FakeRoller(), "x/") == raw // 2
    basic = config.battle.basic_strike
    raw = 15 * attack(config, a) // (attack(config, a) + defense(config, d))
    assert battle.damage(config, a, d, basic, FakeRoller(), "x/") == raw  # typeless: 1x
    # Damage is never below 1, even with the smallest spread.
    weak = tweaked(frozen=True, **{"battle.spread_min_ppm": 0})
    assert battle.damage(weak, a, d, basic, FakeRoller({"x/spread": 0}), "x/") == 1


def test_same_type_bonus(config):
    stab = tweaked(frozen=True, **{"battle.same_type_bonus_ppm": 1_500_000})
    s = fight(stab, [(1, 5)], (2, 2))
    assert battle.damage(stab, p0(s), wild(s), stab.moves_by_id[1], FakeRoller(), "x/") == 48
    assert battle.damage(stab, p0(s), wild(s), stab.battle.basic_strike, FakeRoller(), "x/") == 7


# ---------------------------------------------------------------------------
# Turn structure


def test_faster_acts_first_and_trainer_wins_ties(config):
    s = fight(config, [(1, 5)], (2, 2))  # player SPD 55, wild SPD 26
    r = FakeRoller()
    battle.turn(config, s, UseMove(1), r)
    assert r.labels[0] == "t1/player/accuracy"
    s = fight(config, [(2, 5)], (3, 2))  # player SPD 27, wild SPD 88
    r = FakeRoller()
    battle.turn(config, s, UseMove(3), r)
    assert r.labels[:2] == ["t1/wild/move", "t1/wild/accuracy"]
    s = fight(config, [(1, 2)], (1, 2))  # equal speed
    r = FakeRoller()
    battle.turn(config, s, UseMove(1), r)
    assert r.labels[0] == "t1/player/accuracy"


def test_turn_counter_and_labels(config):
    s = fight(config, [(2, 30)], (2, 2))
    t1 = battle.turn(config, s, UseMove(3), FakeRoller({"accuracy": 999_999}))
    assert t1.battle.turn == 1 and t1.phase == "battle"
    r = FakeRoller({"accuracy": 999_999})
    battle.turn(config, t1, UseMove(3), r)
    assert all(label.startswith("t2/") for label in r.labels)


def test_miss_still_pays(config):
    s = fight(config, [(1, 5)], (2, 2))
    s = replace(s, bank=(replace(p0(s), known=(1, 11, 2), prepared=(2,)),))
    t = battle.turn(config, s, UseMove(2), FakeRoller({"player/accuracy": 999_999, "wild/accuracy": 999_999}))
    assert p0(t).pool == p0(s).pool - 3
    assert wild(t).hp == wild(s).hp


def test_win_gives_xp_and_chain(config):
    s = fight(config, [(1, 5)], (2, 2))
    s = replace(s, battle=replace(s.battle, wild=replace(wild(s), hp=1)))
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    assert t.phase == "dive_idle" and t.battle is None and t.chain == 3
    assert p0(t).xp == p0(s).xp + 2 * 10


def test_level_up(config):
    s = fight(config, [(1, 9)], (2, 30))
    hurt = replace(p0(s), hp=20, pool=5)
    s = replace(s, bank=(hurt,), battle=replace(s.battle, wild=replace(wild(s), hp=1)))
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    c = p0(t)
    # 810 + 300 XP = 1110: reaches level 10 (1000) but not 11 (1210).
    assert c.xp == xp_for_level(config, 9) + 300 and c.level == 10
    assert c.known == (1, 11, 2) and c.prepared == hurt.prepared
    assert c.hp == 20 + max_hp(config, c) - max_hp(config, hurt)
    assert c.pool == 5 - 1 + pool_max(config, c) - pool_max(config, hurt)


def test_multi_level_and_cap(config):
    c = new_creature(config, 0, 1, 5, False)
    up = battle.gain_xp(config, c, 1000)  # 1250 XP -> level 11
    assert up.level == 11 and up.known == (1, 11, 2)
    top = battle.gain_xp(config, new_creature(config, 0, 1, 50, False), 999)
    assert top.level == 50 and top.xp == 25_000 + 999


def test_statuses_clear_when_battle_ends(config):
    s = fight(config, [(1, 5), (2, 5)], (2, 2))
    s = replace(s, bank=(replace(s.bank[0], bleed=2), replace(s.bank[1], stunned=True)))
    s = replace(s, battle=replace(s.battle, wild=replace(wild(s), hp=1)))
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    assert all(not c.stunned and c.bleed == 0 and c.stun_guard == 0 for c in t.bank)


# ---------------------------------------------------------------------------
# Move availability


def test_basic_strike_only_when_nothing_usable(config):
    s = fight(config, [(1, 5)], (2, 2))
    assert UseMove(0) not in battle.player_moves(config, s)
    with pytest.raises(InvalidAction):
        battle.turn(config, s, UseMove(0), FakeRoller())
    broke = replace(s, bank=(replace(p0(s), pool=0),))
    assert battle.player_moves(config, broke) == [UseMove(0)]
    battle.turn(config, broke, UseMove(0), FakeRoller())


def test_revive_without_a_fainted_ally_unlocks_basic_strike(config):
    s = fight(config, [(4, 20), (1, 5)], (2, 2))
    only_revive = replace(p0(s), prepared=(16,))
    s = replace(s, bank=(only_revive, s.bank[1]))
    assert battle.player_moves(config, s) == [UseMove(0)]
    fainted = replace(s, bank=(only_revive, replace(s.bank[1], hp=0)))
    assert battle.player_moves(config, fainted) == [UseMove(16, 1)]


def test_unprepared_or_unaffordable_moves_are_invalid(config):
    s = fight(config, [(1, 5)], (2, 2))
    for bad in (UseMove(3), UseMove(1, 0), UseMove(99)):
        with pytest.raises(InvalidAction):
            battle.turn(config, s, bad, FakeRoller())
    poor = replace(s, bank=(replace(p0(s), prepared=(2,), pool=2),))
    assert battle.player_moves(config, poor) == [UseMove(0)]


def test_heal_and_revive(config):
    s = fight(config, [(4, 20), (1, 5), (2, 5)], (2, 2))
    healer = replace(p0(s), prepared=(15, 16))
    hurt = replace(s.bank[1], hp=10)
    down = replace(s.bank[2], hp=0)
    s = replace(s, bank=(healer, hurt, down))
    opts = battle.player_moves(config, s)
    assert set(opts) == {UseMove(15, 0), UseMove(15, 1), UseMove(16, 2)}
    with pytest.raises(InvalidAction):
        battle.turn(config, s, UseMove(15, 2), FakeRoller())  # heal on a fainted fighter
    with pytest.raises(InvalidAction):
        battle.turn(config, s, UseMove(16, 1), FakeRoller())  # revive on a standing fighter
    quiet = {"wild/accuracy": 999_999}
    t = battle.turn(config, s, UseMove(15, 1), FakeRoller(quiet))
    mh = max_hp(config, hurt)
    assert t.bank[1].hp == 10 + mh * 250_000 // 1_000_000
    assert t.bank[0].pool == healer.pool - 4
    t = battle.turn(config, s, UseMove(16, 2), FakeRoller(quiet))
    assert t.bank[2].hp == max_hp(config, down) * 250_000 // 1_000_000
    full = battle.turn(config, s, UseMove(15, 0), FakeRoller(quiet))
    assert full.bank[0].hp == max_hp(config, healer)  # no overheal


def test_wild_move_choice(config):
    s = fight(config, [(1, 5)], (4, 20))  # wild knows 7, 15, 16 at level 20
    w = wild(s)
    assert w.prepared == (7, 15, 16)
    assert battle.wild_moves(config, w) == [7, 15]  # revive is never usable
    assert battle.wild_moves(config, replace(w, pool=2)) == [7]
    assert battle.wild_moves(config, replace(w, pool=0)) == []
    r = FakeRoller({"wild/move": 1})
    t = battle.turn(config, s, UseMove(1), r)
    assert wild(t).pool == w.pool - 4  # it used its heal on itself


# ---------------------------------------------------------------------------
# Stun


def test_stun_hits_slower_target_this_turn(config):
    s = fight(config, [(6, 10)], (2, 10))  # stunner SPD 72 vs 30
    s = replace(s, bank=(replace(p0(s), prepared=(13,)),))
    r = FakeRoller({"player/stun": 0})
    t = battle.turn(config, s, UseMove(13), r)
    assert "t1/wild/accuracy" not in r.labels  # the wild skipped its action
    assert not wild(t).stunned and wild(t).stun_guard == 1  # immune during turn 2
    # Turn 2: the stun lands on the roll but can't apply.
    r2 = FakeRoller({"player/stun": 0})
    t2 = battle.turn(config, t, UseMove(13), r2)
    assert "t2/wild/accuracy" in r2.labels
    assert not wild(t2).stunned and wild(t2).stun_guard == 0
    # Turn 3: it can be stunned again.
    t3 = battle.turn(config, t2, UseMove(13), FakeRoller({"player/stun": 0}))
    assert wild(t3).stun_guard == 1


def test_stun_from_slower_attacker_hits_next_turn(config):
    s = fight(config, [(3, 10)], (6, 10))  # player SPD 102 vs stunner 72
    wild_stunner = replace(wild(s), prepared=(13,))
    s = replace(s, battle=replace(s.battle, wild=wild_stunner))
    t = battle.turn(config, s, UseMove(5), FakeRoller({"wild/stun": 0}))
    assert p0(t).stunned  # the player already acted this turn
    r = FakeRoller({"wild/stun": 0})
    t2 = battle.turn(config, t, UseMove(5), r)
    assert "t2/player/accuracy" not in r.labels
    assert not p0(t2).stunned and p0(t2).stun_guard == 1
    # The wild's stun later in turn 2 can't land: the player skipped this turn.
    assert "t2/wild/stun" in r.labels


def test_no_stun_lock(config):
    """Two stunners against one target: it never loses two actions in a row."""
    s = fight(config, [(2, 10)], (6, 10))
    s = replace(s, battle=replace(s.battle, wild=replace(wild(s), prepared=(13,), pool=100)))
    skipped = []
    for n in range(1, 9):
        r = FakeRoller({"wild/stun": 0})
        s = battle.turn(config, s, UseMove(3), r)
        skipped.append(f"t{n}/player/accuracy" not in r.labels)
    assert any(skipped)
    assert not any(a and b for a, b in zip(skipped, skipped[1:]))


def test_stun_frozen_on_bench(config):
    s = fight(config, [(1, 5), (2, 5)], (2, 2))
    s = replace(s, bank=(replace(s.bank[0], stunned=True), s.bank[1]))
    t = battle.turn(config, s, Switch(1), FakeRoller({"wild/accuracy": 999_999}))
    assert t.battle.active == 1 and t.bank[0].stunned


# ---------------------------------------------------------------------------
# Bleed


def test_bleed_ticks_same_turn_for_three_turns(config):
    s = fight(config, [(7, 10)], (2, 10))  # bleeder is faster
    s = replace(s, bank=(replace(p0(s), prepared=(14,)),))
    quiet = {"player/bleed": 0, "wild/accuracy": 999_999}
    t = battle.turn(config, s, UseMove(14), FakeRoller(quiet))
    tick = max(1, max_hp(config, wild(s)) * 62_500 // 1_000_000)
    assert wild(t).bleed == 2 and wild(t).hp == wild(s).hp - tick
    miss = {"player/accuracy": 999_999, "wild/accuracy": 999_999}
    t2 = battle.turn(config, t, UseMove(14), FakeRoller(miss))
    t3 = battle.turn(config, t2, UseMove(14), FakeRoller(miss))
    t4 = battle.turn(config, t3, UseMove(14), FakeRoller(miss))
    assert wild(t3).bleed == 0 and wild(t3).hp == wild(s).hp - 3 * tick
    assert wild(t4).hp == wild(t3).hp


def test_bleed_refreshes(config):
    s = fight(config, [(7, 10)], (2, 10))
    s = replace(s, bank=(replace(p0(s), prepared=(14,)),))
    s = replace(s, battle=replace(s.battle, wild=replace(wild(s), bleed=1)))
    t = battle.turn(config, s, UseMove(14), FakeRoller({"player/bleed": 0, "wild/accuracy": 999_999}))
    assert wild(t).bleed == 2  # reset to 3, then ticked once


def test_bleed_double_knockout_is_a_loss(config):
    s = fight(config, [(1, 5)], (2, 2), carry=[new_creature(config, 9, 6, 3, False)])
    s = replace(
        s,
        bank=(replace(p0(s), hp=1, bleed=2),),
        battle=replace(s.battle, wild=replace(wild(s), hp=1, bleed=2)),
    )
    t = battle.turn(config, s, UseMove(1), FakeRoller({"player/accuracy": 999_999, "wild/accuracy": 999_999}))
    assert t.phase == "dive_idle" and t.carry == () and t.chain == 0 and t.depth == 0


def test_no_xp_for_a_fainted_active(config):
    s = fight(config, [(1, 5), (2, 5)], (3, 2))  # wild is faster
    s = replace(
        s,
        bank=(replace(s.bank[0], hp=1), s.bank[1]),
        battle=replace(s.battle, wild=replace(wild(s), hp=1, bleed=1)),
    )
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    assert t.phase == "dive_idle" and t.chain == 3
    assert t.bank[0].hp == 0 and t.bank[0].xp == s.bank[0].xp


# ---------------------------------------------------------------------------
# Switching, forced switches and loss


def test_switch_uses_the_turn(config):
    s = fight(config, [(1, 5), (2, 5)], (2, 2))
    r = FakeRoller()
    t = battle.turn(config, s, Switch(1), r)
    assert t.battle.active == 1
    assert not any("player/" in label for label in r.labels)
    assert t.bank[1].hp < s.bank[1].hp and t.bank[0].hp == s.bank[0].hp
    for bad in (Switch(0), Switch(2)):
        with pytest.raises(InvalidAction):
            battle.turn(config, s, bad, FakeRoller())


def test_forced_switch(config):
    s = fight(config, [(1, 5), (2, 5), (3, 5)], (3, 2))  # wild faster
    s = replace(s, bank=(replace(s.bank[0], hp=1), s.bank[1], replace(s.bank[2], hp=0)))
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    assert t.phase == "battle_forced_switch" and t.battle.turn == 1
    assert battle.battle_actions(config, t) == [Switch(1)]
    with pytest.raises(InvalidAction):
        step(config, t, Switch(1), ctx())  # the forced switch takes no dice
    with pytest.raises(InvalidAction):
        step(config, t, Switch(2), None)
    with pytest.raises(InvalidAction):
        step(config, t, UseMove(1), ctx())
    u = step(config, t, Switch(1), None)
    assert u.phase == "battle" and u.battle.active == 1 and u.battle.turn == 1


def test_loss(config):
    s = fight(config, [(1, 5)], (3, 2), carry=[new_creature(config, 9, 6, 3, False)], depth=12, chain=7)
    s = replace(s, bank=(replace(p0(s), hp=1),))
    t = battle.turn(config, s, UseMove(1), FakeRoller())
    assert t.phase == "dive_idle" and t.depth == 0 and t.chain == 0 and t.carry == ()
    assert t.bank[0].hp == max_hp(config, t.bank[0]) and t.battle is None


def test_loss_to_town():
    config = tweaked(frozen=True, after_loss="town")
    s = fight(config, [(1, 5)], (3, 2))
    s = replace(s, bank=(replace(p0(s), hp=1),))
    assert battle.turn(config, s, UseMove(1), FakeRoller()).phase == "town"


# ---------------------------------------------------------------------------
# Catching


def test_catch_chance(config):
    s = fight(config, [(1, 5)], (2, 2))
    assert battle.catch_chance(config, s) == 300_000
    w = wild(s)
    half = replace(s, battle=replace(s.battle, wild=replace(w, hp=w.hp // 2)))
    mh = max_hp(config, w)
    assert battle.catch_chance(config, half) == 300_000 + 400_000 * (mh - w.hp // 2) // mh
    for n, bonus in ((1, 100_000), (2, 150_000), (3, 175_000), (4, 175_000)):
        party = [(5, 5)] * n + [(1, 5)]
        assert battle.catch_chance(config, fight(config, party, (2, 2))) == 300_000 + bonus
    two = fight(config, [(5, 5), (8, 5)], (2, 2))
    two = replace(two, bank=(two.bank[0], replace(two.bank[1], hp=0)))
    assert battle.catch_chance(config, two) == 400_000  # fainted catchers don't count
    capped = tweaked(frozen=True, **{"catch.cap_ppm": 400_000})
    stacked = fight(capped, [(5, 5)] * 3, (2, 2))
    assert battle.catch_chance(capped, stacked) == 400_000  # the cap


def test_catch_success(config):
    s = fight(config, [(1, 5)], (2, 2))
    s = replace(s, battle=replace(s.battle, wild=replace(wild(s), hp=3, bleed=2)))
    r = FakeRoller({"catch": 0})
    t = battle.turn(config, s, Catch(), r)
    assert r.labels == ["t1/catch"]
    assert t.phase == "dive_idle" and t.chain == 3 and t.next_id == s.next_id + 1
    caught = t.carry[0]
    assert caught.id == s.next_id and caught.hp == max_hp(config, caught) and caught.bleed == 0
    assert p0(t).xp == p0(s).xp


def test_catch_failure_lets_wild_act(config):
    s = fight(config, [(1, 5)], (2, 2))
    r = FakeRoller()
    t = battle.turn(config, s, Catch(), r)
    assert t.phase == "battle" and t.carry == ()
    assert "t1/wild/accuracy" in r.labels and p0(t).hp < p0(s).hp


def test_catch_needs_a_free_slot(config):
    full = [new_creature(config, 10 + i, 6, 3, False) for i in range(8)]
    s = fight(config, [(1, 5)], (2, 2), carry=full)
    assert Catch() not in battle.battle_actions(config, s)
    with pytest.raises(InvalidAction):
        battle.turn(config, s, Catch(), FakeRoller())


def test_full_turn_through_step(config):
    """step() with real dice gives a valid next state."""
    s = fight(config, [(1, 5)], (2, 2))
    t = step(config, s, UseMove(1), ctx(3))
    assert t.phase in ("battle", "dive_idle")
    with pytest.raises(InvalidAction):
        step(config, s, Search(), ctx(3))

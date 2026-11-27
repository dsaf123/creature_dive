"""Property tests for the invariants in spec §5.

Hypothesis draws a list of integers. A small policy turns each integer into
an action: usually a legal one, sometimes a party or move change, and
sometimes an arbitrary (often invalid) action. Every step is checked
against the invariants.
"""

from dataclasses import replace

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from engine import canonical
from engine.actions import (
    Bank, Catch, Enter, Exit, PrepareMoves, Search, SetParty, StepDown, StepUp, Switch, UseItem, UseMove,
)
from engine.battle import damage
from engine.encounter import rarity_weights
from engine.errors import InvalidAction
from engine.legal import legal_actions
from engine.log import append, replay
from engine.rules import is_random, step
from engine.state import (
    BATTLE_PHASES, fighters, max_hp, new_creature, pool_max, state_hash,
)
from engine.dice import MockDice, account_seed

from .conftest import CONFIG_PATH
from .helpers import Game, ctx
from engine.config import parse_config

CONFIG = parse_config(CONFIG_PATH.read_text())
SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def arbitrary_action(config, n: int):
    """Any action shape, mostly invalid in the current state."""
    mids = [0] + [m.id for m in config.moves]
    pick = n % 13
    k = n // 13
    return [
        Search(), StepDown(), StepUp(), Bank(), Exit(), Enter(k % 5), Catch(),
        Switch(k % 10), UseMove(mids[k % len(mids)]), UseMove(mids[k % len(mids)], k % 10),
        SetParty((k % 7,)), PrepareMoves(k % 7, (mids[k % len(mids)],)), UseItem(k % 7, k % 10),
    ][pick]


def choose(config, state, n: int):
    """Turn an integer into an action. Returns (action, expect_valid)."""
    if n % 17 == 0:
        return arbitrary_action(config, n // 17), False
    if state.phase == "town" and n % 3 == 0 and len(state.bank) > 1:
        ids = [c.id for c in state.bank]
        size = 1 + (n // 3) % min(len(ids), config.party.fighter_slots)
        start = (n // 7) % len(ids)
        return SetParty(tuple((ids[start:] + ids[:start])[:size])), True
    if state.phase in ("town", "dive_idle") and n % 11 == 0:
        c = fighters(state)[(n // 11) % len(state.party)]
        size = 1 + (n // 13) % min(len(c.known), config.party.prepared_moves)
        return PrepareMoves(c.id, c.known[-size:]), True
    legal = legal_actions(config, state)
    if state.phase == "dive_idle":
        # Lean toward carrying creatures home so banks and parties grow.
        if state.carry and state.depth > 0 and n % 2 == 0:
            return StepUp(), True
        if state.carry and state.depth == 0:
            return Bank(), True
    return legal[(n // 17) % len(legal)], True


def battle_lost(before, after) -> bool:
    """Whether this step ended a battle in a loss.

    A wild win or catch grows the chain, and a loss resets it to 0. A trainer
    win leaves both the chain and the depth as they were, and a loss sends
    you to depth 0 (trainers never appear at depth 0 in this config).
    """
    if before.phase not in BATTLE_PHASES or after.battle is not None:
        return False
    if before.battle.trainer:
        assert before.depth > 0
        return (after.chain, after.depth) != (before.chain, before.depth)
    return after.chain == 0


def check_invariants(config, before, action, after):
    # Ranges
    for c in after.bank + after.carry + ((after.battle.wild,) if after.battle else ()):
        assert 0 <= c.hp <= max_hp(config, c)
        assert 0 <= c.pool <= pool_max(config, c)
        assert len(c.prepared) <= config.party.prepared_moves
        assert set(c.prepared) <= set(c.known)
    if after.location is None:
        assert after.depth == 0
    else:
        assert 0 <= after.depth <= config.locations_by_id[after.location].max_depth
    # The location only changes by entering from town or leaving for town, and
    # a new location always starts a fresh chain at depth 0.
    if after.location != before.location:
        assert (before.phase == "town" and type(action) is Enter) or after.phase == "town"
        assert after.chain == 0 and after.depth == 0
    assert len(after.carry) <= config.party.carry_slots
    assert len(after.party) <= config.party.fighter_slots
    assert all(c.id < after.next_id for c in after.bank + after.carry)
    assert [c.id for c in after.bank] == sorted({c.id for c in after.bank})

    lost = battle_lost(before, after)
    # Depth changes by at most 1, except on a loss (Appendix A.1.2).
    if not lost:
        assert abs(after.depth - before.depth) <= 1
    # A loss empties carry slots and resets the chain.
    if lost:
        assert after.carry == () and after.chain == 0 and after.depth == 0
    # A trainer battle never offers a catch, and a trainer win keeps the carry.
    if before.battle is not None and before.battle.trainer:
        assert Catch() not in legal_actions(config, before)
        if after.battle is None and not lost:
            assert after.carry == before.carry
    # Items: sorted, positive, never over the stack cap, and only ever gained
    # from a trainer win or spent one at a time by use_item.
    held = {i.item: i.count for i in after.items or ()}
    had = {i.item: i.count for i in before.items or ()}
    assert all(1 <= n <= config.items.max_stack for n in held.values())
    if type(action) is UseItem:
        assert held.get(action.item_id, 0) == had[action.item_id] - 1
    elif not (before.battle is not None and before.battle.trainer and after.battle is None):
        assert held == had
    else:
        assert sum(held.values()) - sum(had.values()) in (0, 1)

    # Banked creatures are never removed.
    before_ids = {c.id: c.species for c in before.bank}
    after_ids = {c.id: c.species for c in after.bank}
    assert all(after_ids.get(i) == sp for i, sp in before_ids.items())

    # A fainted fighter stays fainted until a bank, a revive, a loss or enter().
    if type(action) in (Bank, Enter) or lost:
        return
    revived = None
    if type(action) is UseMove and action.move_id in config.moves_by_id:
        if config.moves_by_id[action.move_id].kind == "revive":
            revived = before.party[action.target]
    if type(action) is UseItem and config.items_by_id[action.item_id].effect == "revive":
        revived = before.party[action.slot]
    after_by_id = {c.id: c for c in after.bank}
    for c in before.bank:
        if c.fainted and c.id != revived:
            assert after_by_id[c.id].fainted


def run(config, account, choices):
    g = Game(config, account)
    seen_loss = seen_forced = False
    seen = set()
    for n in choices:
        action, expect_valid = choose(config, g.state, n)
        before = g.state
        before_hash = state_hash(before)
        try:
            g.play(action)
        except InvalidAction:
            assert not expect_valid, f"a legal action was refused: {action}"
            assert state_hash(before) == before_hash  # input unchanged
            continue
        check_invariants(config, before, action, g.state)
        seen_forced |= g.state.phase == "battle_forced_switch"
        seen_loss |= battle_lost(before, g.state)
        if before.battle is not None and before.battle.trainer:
            seen.add("trainer")
        if type(action) is UseItem:
            seen.add("item")
    run.seen = seen
    return g, seen_loss, seen_forced


@SETTINGS
@given(account=st.text(min_size=0, max_size=12), choices=st.lists(st.integers(0, 2**20), max_size=400))
def test_invariants_hold_and_replay_is_deterministic(account, choices):
    g, _, _ = run(CONFIG, account, choices)
    state, head = replay(CONFIG, g.seed, g.log, MockDice())
    assert state_hash(state) == state_hash(g.state) and head == g.head
    again, head2 = replay(CONFIG, account_seed(account), tuple(g.log), MockDice())
    assert state_hash(again) == state_hash(state) and head2 == head


def test_long_runs_reach_losses_and_forced_switches():
    """The property policy really does exercise the rare branches."""
    import random

    rng = random.Random(0)
    losses = forced = 0
    seen = set()
    for i in range(12):
        _, lost, f = run(CONFIG, f"long{i}", [rng.randrange(2**20) for _ in range(1500)])
        losses += lost
        forced += f
        seen |= run.seen
    assert losses > 0 and forced > 0
    assert seen == {"trainer", "item"}


@SETTINGS
@given(account=st.text(max_size=8), choices=st.lists(st.integers(0, 2**20), max_size=200), probe=st.integers(0, 2**20))
def test_invalid_actions_raise_and_legal_actions_are_exact(account, choices, probe):
    g, _, _ = run(CONFIG, account, choices)
    s = g.state
    legal = set(legal_actions(CONFIG, s))
    for k in range(probe % 50, probe % 50 + 40):
        a = arbitrary_action(CONFIG, k)
        if type(a) in (SetParty, PrepareMoves):
            continue
        h = state_hash(s)
        try:
            step(CONFIG, s, a, ctx(k) if is_random(s, a) else None)
            assert a in legal, f"{a} was accepted but isn't listed as legal"
        except InvalidAction:
            assert a not in legal, f"{a} is listed as legal but was refused"
            assert state_hash(s) == h


# ---------------------------------------------------------------------------
# Formula properties

json_values = st.recursive(
    st.booleans() | st.integers(0, 2**63 - 1) | st.text(st.characters(min_codepoint=0x20, max_codepoint=0x7E, exclude_characters='"\\')),
    lambda inner: st.lists(inner) | st.dictionaries(st.text(st.characters(min_codepoint=0x61, max_codepoint=0x7A)), inner),
    max_leaves=20,
)


@given(json_values)
def test_canonical_round_trip(x):
    encoded = canonical.encode(x)
    assert canonical.encode(canonical.parse(encoded.decode())) == encoded


@given(st.integers(0, 300), st.integers(0, 10_000))
def test_rarity_weights_match_floor_form(depth, chain):
    loc = CONFIG.locations[depth % len(CONFIG.locations)]
    w = rarity_weights(CONFIG, loc, depth, chain)
    d = min(depth, loc.useful_depth)
    for t in (0, 1):  # unboosted tiers
        w0, w1 = loc.weights_shallow[t], loc.weights_deep[t]
        assert w[t] == w0 + (w1 - w0) * d // loc.useful_depth
    assert sum(w) > 0


species_ids = st.sampled_from([s.id for s in CONFIG.species])
levels = st.integers(1, 50)


@given(species_ids, levels, species_ids, levels, st.sampled_from([0] + [m.id for m in CONFIG.moves if m.kind == "damage"]), st.integers(0, 2**16))
def test_damage_is_positive_and_bounded(a_sp, a_lv, d_sp, d_lv, move_id, k):
    attacker = new_creature(CONFIG, 0, a_sp, a_lv, False)
    defender = new_creature(CONFIG, 1, d_sp, d_lv, False)
    m = CONFIG.battle.basic_strike if move_id == 0 else CONFIG.moves_by_id[move_id]
    from engine.dice import Roller

    dealt = damage(CONFIG, attacker, defender, m, Roller(ctx(k)), "p/")
    assert 1 <= dealt <= m.power * 2 * 3 // 2  # at most power x 2 (type) x 1.5 (crit)

"""Battle turns (spec §3.5, Appendix A).

A turn resolves in this order:
  1. the trainer action (a switch, a catch or an item),
  2. the moves, faster creature first (the trainer wins ties),
  3. end of turn: bleed ticks (player side, then wild side), then the stun
     immunity countdown for the two active creatures,
  4. the next phase: battle, or battle_forced_switch if the active fighter
     fainted.
The battle ends the moment the wild creature faints, a catch succeeds or
the last fighter faints. Nothing later in that turn resolves. In a trainer
battle, a foe fainting with more on the bench brings the next one out and
ends the turn the same way. A trainer battle has no catch.

Roll labels are "t{n}/catch", "t{n}/wild/move", "t{n}/item", "t{n}/item/pick" and
"t{n}/{side}/{accuracy|crit|spread|stun|bleed}", where n is the battle turn
(counting from 1) and side is the creature that acts.
"""

from dataclasses import replace

from .actions import Catch, Switch, UseItem, UseMove
from .config import BasicStrike, Config, Move
from .dice import Roller
from .errors import EngineError, InvalidAction
from .encounter import pick_weighted
from .intmath import PPM, add, div, mul, ppm, sub
from .items import apply_item, give_item, item_options
from .state import (
    Creature, State, attack, clear_status, defense, fighter, fighters, location_of, max_hp, pool_max,
    restored, speed, species_of, with_creature, with_party, xp_for_level,
)

PLAYER = "player"
WILD = "wild"


# ---------------------------------------------------------------------------
# Which moves can be used


def _move(config: Config, move_id: int) -> Move | BasicStrike:
    if move_id == config.battle.basic_strike.id:
        return config.battle.basic_strike
    return config.moves_by_id[move_id]


def _kind(m: Move | BasicStrike) -> str:
    return "damage" if type(m) is BasicStrike else m.kind


def _player_targets(state: State, m: Move) -> list[int | None]:
    """The valid targets for a player's move. None means no target."""
    if m.kind in ("damage", "status"):
        return [None]
    want_fainted = m.kind == "revive"
    return [slot for slot, c in enumerate(fighters(state)) if c.fainted == want_fainted]


def player_moves(config: Config, state: State) -> list[UseMove]:
    """Every use_move the active fighter may submit this turn."""
    c = fighter(state, state.battle.active)
    options = []
    for move_id in c.prepared:
        m = config.moves_by_id[move_id]
        if m.cost > c.pool:
            continue
        options.extend(UseMove(move_id, target) for target in _player_targets(state, m))
    if not options:
        options.append(UseMove(config.battle.basic_strike.id))
    return options


def wild_moves(config: Config, c: Creature) -> list[int]:
    """The wild creature's usable prepared moves, in prepared order.

    Its heal targets itself. Its revive never has a target.
    """
    return [
        move_id
        for move_id in c.prepared
        if config.moves_by_id[move_id].cost <= c.pool and config.moves_by_id[move_id].kind != "revive"
    ]


def switch_options(state: State) -> list[Switch]:
    return [
        Switch(slot)
        for slot, c in enumerate(fighters(state))
        if slot != state.battle.active and not c.fainted
    ]


def battle_actions(config: Config, state: State) -> list:
    """Every valid action in the battle and battle_forced_switch phases."""
    if state.phase == "battle_forced_switch":
        return switch_options(state)
    if state.phase != "battle":
        return []
    out: list = player_moves(config, state) + switch_options(state)
    if not state.battle.trainer and len(state.carry) < config.party.carry_slots:
        out.append(Catch())
    return out + item_options(config, state)


# ---------------------------------------------------------------------------
# Reading and writing the two sides


def _get(state: State, side: str) -> Creature:
    return state.battle.wild if side == WILD else fighter(state, state.battle.active)


def _put(state: State, side: str, c: Creature) -> State:
    if side == WILD:
        return replace(state, battle=replace(state.battle, wild=c))
    return with_creature(state, c)


def _other(side: str) -> str:
    return WILD if side == PLAYER else PLAYER


def _lose_hp(c: Creature, amount: int) -> Creature:
    """HP can't drop below 0. Fainting clears statuses."""
    hp = c.hp - amount if amount < c.hp else 0
    c = replace(c, hp=hp)
    return clear_status(c) if c.fainted else c


# ---------------------------------------------------------------------------
# Formulas


def catch_chance(config: Config, state: State) -> int:
    k = config.catch
    wild = state.battle.wild
    mh = max_hp(config, wild)
    p = add(k.base_ppm[species_of(config, wild).rarity], div(mul(k.hp_bonus_ppm, sub(mh, wild.hp)), mh))
    catchers = sum(1 for c in fighters(state) if not c.fainted and species_of(config, c).catcher)
    term = k.catcher_first_bonus_ppm
    for _ in range(min(catchers, k.catcher_max)):
        p = add(p, term)
        term = div(term, k.catcher_decay_divisor)
    return min(p, k.cap_ppm)


def damage(
    config: Config, attacker: Creature, defender: Creature, m: Move | BasicStrike, roller: Roller, prefix: str
) -> int:
    b = config.battle
    atk, dfn = attack(config, attacker), defense(config, defender)
    x = max(1, div(mul(m.power, atk), add(atk, dfn)))
    if type(m) is Move:
        x = ppm(x, b.type_chart_ppm[m.type][species_of(config, defender).type])
        if m.type == species_of(config, attacker).type:
            x = ppm(x, b.same_type_bonus_ppm)
    if roller.chance(prefix + "crit", b.crit_chance_ppm):
        x = ppm(x, b.crit_multiplier_ppm)
    spread = add(b.spread_min_ppm, roller.roll(prefix + "spread", sub(b.spread_max_ppm, b.spread_min_ppm) + 1))
    return max(1, ppm(x, spread))


def gain_xp(config: Config, c: Creature, amount: int) -> Creature:
    """Add XP and apply every level-up it reaches, up to the level cap."""
    xp = add(c.xp, amount)
    level = c.level
    while level < config.progression.level_cap and xp_for_level(config, level + 1) <= xp:
        level += 1
    if level == c.level:
        return replace(c, xp=xp)
    species = species_of(config, c)
    new_moves = tuple(
        e.move for e in species.learnset if c.level < e.level <= level and e.move not in c.known
    )
    grown = replace(c, xp=xp, level=level, known=c.known + new_moves)
    hp_gain = sub(max_hp(config, grown), max_hp(config, c))
    pool_gain = sub(pool_max(config, grown), pool_max(config, c))
    return replace(grown, hp=add(c.hp, hp_gain), pool=add(c.pool, pool_gain))


# ---------------------------------------------------------------------------
# Ending a battle


def _end(config: Config, state: State, **changes) -> State:
    state = with_party(state, clear_status)
    return replace(state, phase="dive_idle", battle=None, **changes)


def _award_xp(config: Config, state: State) -> State:
    """XP to the active fighter (if it's standing) for the foe that just fainted."""
    foe = state.battle.wild
    active = fighter(state, state.battle.active)
    if active.fainted:
        return state
    amount = mul(foe.level, config.progression.xp_per_enemy_level)
    if state.battle.trainer:
        amount = ppm(amount, location_of(config, state).trainers.xp_ppm)
    return with_creature(state, gain_xp(config, active, amount))


def _win(config: Config, state: State, roller: Roller, prefix: str) -> State:
    trainer = state.battle.trainer
    state = _award_xp(config, state)
    if not trainer:
        return _end(config, state, chain=add(state.chain, 1))
    # A trainer win leaves the chain as it was, and may give an item.
    t = location_of(config, state).trainers
    if roller.chance(prefix + "item", t.item_chance_ppm):
        k = pick_weighted(roller, prefix + "item/pick", t.item_weights)
        state = give_item(config, state, config.items.kinds[k].id)
    return _end(config, state)


def _next_foe(config: Config, state: State) -> State:
    """A trainer's creature fainted and another is left: it comes out at once.

    The turn ends here, as it would if the battle had ended.
    """
    state = _award_xp(config, state)
    b = state.battle
    battle = replace(b, wild=b.bench[0], bench=b.bench[1:], turn=add(b.turn, 1))
    phase = "battle_forced_switch" if fighter(state, b.active).fainted else "battle"
    return replace(state, phase=phase, battle=battle)


def _caught(config: Config, state: State) -> State:
    wild = state.battle.wild
    if wild.id != state.next_id:
        raise EngineError("the wild creature's id isn't the next id")
    return _end(
        config,
        state,
        carry=state.carry + (restored(config, wild),),
        next_id=add(state.next_id, 1),
        chain=add(state.chain, 1),
    )


def _loss(config: Config, state: State) -> State:
    state = with_party(state, lambda c: restored(config, c))
    if config.after_loss == "town":
        return replace(state, phase="town", location=None, battle=None, carry=(), chain=0, depth=0)
    return replace(state, phase="dive_idle", battle=None, carry=(), chain=0, depth=0)


def _all_fainted(state: State) -> bool:
    return all(c.fainted for c in fighters(state))


def _after_damage(config: Config, state: State, roller: Roller, prefix: str) -> State | None:
    """Faint checks. Returns the state to stop at if the battle ended or the
    turn ended because a trainer's next creature came out."""
    if state.battle.wild.fainted:
        if state.battle.bench:
            return _next_foe(config, state)
        return _win(config, state, roller, prefix)
    if _all_fainted(state):
        return _loss(config, state)
    return None


# ---------------------------------------------------------------------------
# One creature's action


def _act(config: Config, state: State, side: str, chosen: UseMove | None, roller: Roller, prefix: str):
    """Resolve one side's move. Returns (state, ended)."""
    actor = _get(state, side)
    if actor.fainted:
        return state, False
    if actor.stunned:
        actor = replace(actor, stunned=False, stun_guard=config.battle.stun_immune_turns + 1)
        return _put(state, side, actor), False

    if side == WILD:
        usable = wild_moves(config, actor)
        if usable:
            move_id = usable[roller.roll(prefix + "wild/move", len(usable))]
        else:
            move_id = config.battle.basic_strike.id
        target = None
    else:
        move_id, target = chosen.move_id, chosen.target
    m = _move(config, move_id)
    kind = _kind(m)

    state = _put(state, side, replace(actor, pool=sub(actor.pool, m.cost)))
    label = prefix + side + "/"
    if not roller.chance(label + "accuracy", m.accuracy_ppm):
        return state, False

    foe_side = _other(side)
    if kind == "damage":
        dealt = damage(config, _get(state, side), _get(state, foe_side), m, roller, label)
        state = _put(state, foe_side, _lose_hp(_get(state, foe_side), dealt))
        ended = _after_damage(config, state, roller, prefix)
        if ended is not None:
            return ended, True
        if _get(state, foe_side).fainted:
            return state, False
    if kind in ("damage", "status") and type(m) is Move:
        foe = _get(state, foe_side)
        if m.stun_chance_ppm and roller.chance(label + "stun", m.stun_chance_ppm) and foe.stun_guard == 0:
            foe = replace(foe, stunned=True)
        if m.bleed_chance_ppm and roller.chance(label + "bleed", m.bleed_chance_ppm):
            foe = replace(foe, bleed=config.battle.bleed_turns)
        return _put(state, foe_side, foe), False

    if kind in ("heal", "revive"):
        if side == WILD:
            get = lambda s: s.battle.wild
            put = lambda s, c: replace(s, battle=replace(s.battle, wild=c))
        else:
            get = lambda s: fighter(s, target)
            put = with_creature
        t = get(state)
        mh = max_hp(config, t)
        amount = ppm(mh, m.heal_ppm)
        if kind == "heal":
            if t.fainted:
                raise EngineError("a heal reached a fainted target")
            t = replace(t, hp=min(add(t.hp, amount), mh))
        else:
            if not t.fainted:
                raise EngineError("a revive reached a target that hasn't fainted")
            t = replace(t, hp=amount)
        return put(state, t), False
    return state, False


# ---------------------------------------------------------------------------
# End of turn


def _bleed_tick(config: Config, state: State, side: str) -> State:
    c = _get(state, side)
    if c.fainted or c.bleed == 0:
        return state
    loss = max(1, ppm(max_hp(config, c), config.battle.bleed_tick_ppm))
    c = replace(c, bleed=c.bleed - 1)
    return _put(state, side, _lose_hp(c, loss))


def _end_of_turn(config: Config, state: State, roller: Roller, prefix: str) -> tuple[State, bool]:
    for side in (PLAYER, WILD):
        state = _bleed_tick(config, state, side)
        ended = _after_damage(config, state, roller, prefix)
        if ended is not None:
            return ended, True
    for side in (PLAYER, WILD):
        c = _get(state, side)
        if c.stun_guard > 0:
            state = _put(state, side, replace(c, stun_guard=c.stun_guard - 1))
    return state, False


# ---------------------------------------------------------------------------
# Entry points


def turn(config: Config, state: State, action, roller: Roller) -> State:
    """One random battle turn: use_move, switch, catch or use_item."""
    if action not in battle_actions(config, state):
        raise InvalidAction(f"{action!r} isn't valid now")
    n = state.battle.turn + 1
    prefix = f"t{n}/"

    if type(action) is Switch:
        state = replace(state, battle=replace(state.battle, active=action.slot))
    elif type(action) is Catch:
        if roller.chance(prefix + "catch", catch_chance(config, state)):
            return _caught(config, state)
    elif type(action) is UseItem:
        state = apply_item(config, state, action)

    player_first = speed(config, _get(state, PLAYER)) >= speed(config, state.battle.wild)
    order = (PLAYER, WILD) if player_first else (WILD, PLAYER)
    for side in order:
        if side == PLAYER and type(action) is not UseMove:
            continue
        state, ended = _act(config, state, side, action if side == PLAYER else None, roller, prefix)
        if ended:
            return state

    state, ended = _end_of_turn(config, state, roller, prefix)
    if ended:
        return state
    phase = "battle_forced_switch" if _get(state, PLAYER).fainted else "battle"
    return replace(state, phase=phase, battle=replace(state.battle, turn=n))


def forced_switch(config: Config, state: State, action: Switch) -> State:
    """The free switch after the active fighter fainted. Uses no dice."""
    if action not in switch_options(state):
        raise InvalidAction(f"{action!r} isn't valid now")
    return replace(state, phase="battle", battle=replace(state.battle, active=action.slot))

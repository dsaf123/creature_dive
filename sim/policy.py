"""A shared battle policy: simple, readable heuristics, the same for every strategy.

Ratios are compared with integer cross-multiplication.
"""

from engine.actions import Catch, Switch, UseItem, UseMove
from engine.battle import catch_chance
from engine.config import Config
from engine.legal import legal_actions
from engine.state import State, fighter, fighters, max_hp, species_of


def _below(config, c, num, den) -> bool:
    """c.hp / max_hp < num / den."""
    return c.hp * den < max_hp(config, c) * num


def _hp_key(config, c):
    return c.hp * 1000 // max_hp(config, c)


def _effect(config, a) -> str:
    return config.items_by_id[a.item_id].effect


def idle_item(config: Config, state: State):
    """Out of battle, use an item only to bring back a fainted fighter or patch
    one below half HP. Above depth 0 only: banking at depth 0 is free."""
    if state.depth == 0:
        return None
    items = [a for a in legal_actions(config, state) if type(a) is UseItem]
    for a in items:
        if _effect(config, a) == "revive":
            return a
    for a in items:
        if _effect(config, a) == "heal" and _below(config, fighters(state)[a.slot], 1, 2):
            return a
    return None


def battle_action(config: Config, state: State, catch_threshold_ppm: int = 400_000):
    legal = legal_actions(config, state)
    if state.phase == "battle_forced_switch":
        return max(legal, key=lambda a: _hp_key(config, fighters(state)[a.slot]))

    b = state.battle
    me = fighter(state, b.active)
    wild = b.wild
    moves = [a for a in legal if type(a) is UseMove]

    if Catch() in legal and catch_chance(config, state) >= catch_threshold_ppm:
        return Catch()

    def kind(a):
        m = config.moves_by_id.get(a.move_id)
        return m.kind if m else "basic"

    revives = [a for a in moves if kind(a) == "revive"]
    if revives and not _below(config, me, 1, 2):
        return revives[0]

    heals = [a for a in moves if kind(a) == "heal"]
    if heals:
        target = min(heals, key=lambda a: _hp_key(config, fighters(state)[a.target]))
        if _below(config, fighters(state)[target.target], 2, 5):
            return target

    if _below(config, me, 1, 4):
        heal_items = [a for a in legal if type(a) is UseItem and a.slot == b.active and _effect(config, a) == "heal"]
        if heal_items:
            return max(heal_items, key=lambda a: config.items_by_id[a.item_id].amount_ppm)

    if _below(config, me, 1, 5):
        switches = [a for a in legal if type(a) is Switch and not _below(config, fighters(state)[a.slot], 3, 5)]
        if switches:
            return max(switches, key=lambda a: _hp_key(config, fighters(state)[a.slot]))

    for a in moves:
        m = config.moves_by_id.get(a.move_id)
        if m and m.kind == "status" and m.bleed_chance_ppm and wild.bleed == 0 and not _below(config, wild, 2, 5):
            return a
        if m and m.kind == "status" and m.stun_chance_ppm and not wild.stunned and wild.stun_guard == 0 and b.turn % 2 == 0:
            return a

    damaging = [a for a in moves if kind(a) in ("damage", "basic")]
    if damaging:
        wild_type = species_of(config, wild).type
        chart = config.battle.type_chart_ppm

        def expected(a):
            if kind(a) == "basic":
                return config.battle.basic_strike.power * config.battle.basic_strike.accuracy_ppm
            m = config.moves_by_id[a.move_id]
            return m.power * chart[m.type][wild_type] // 1_000_000 * m.accuracy_ppm

        return max(damaging, key=lambda a: (expected(a), -_cost(config, a)))
    return legal[0]


def _cost(config, a) -> int:
    m = config.moves_by_id.get(a.move_id)
    return m.cost if m else 0

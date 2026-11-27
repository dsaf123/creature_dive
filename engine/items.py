"""Items: which uses are valid, and what each effect does (Appendix B).

An item is used on one fighter slot. A use is valid only if it would do
something: a heal needs a fighter that hasn't fainted and is below max HP,
a revive needs a fainted fighter, a charge refill needs a fighter that
hasn't fainted and is below its full pool, and a cure needs a fighter that
hasn't fainted and is stunned or bleeding. Using an item spends one.
"""

from dataclasses import replace

from .actions import UseItem
from .config import Config, ItemKind
from .errors import EngineError, InvalidAction
from .intmath import add, ppm, sub
from .state import Creature, State, fighter, fighters, item_count, max_hp, pool_max, with_creature, with_item_count


def _fits(config: Config, kind: ItemKind, c: Creature) -> bool:
    if kind.effect == "revive":
        return c.fainted
    if c.fainted:
        return False
    if kind.effect == "heal":
        return c.hp < max_hp(config, c)
    if kind.effect == "charges":
        return c.pool < pool_max(config, c)
    if kind.effect == "cure":
        return c.stunned or c.bleed > 0
    raise EngineError(f"unknown item effect {kind.effect!r}")


def item_options(config: Config, state: State) -> list[UseItem]:
    """Every valid use_item, held items in id order, then fighter slots in order."""
    out = []
    for held in state.items or ():
        kind = config.items_by_id.get(held.item)
        if kind is None:
            raise EngineError(f"held item {held.item} isn't in the config")
        out.extend(UseItem(held.item, slot) for slot, c in enumerate(fighters(state)) if _fits(config, kind, c))
    return out


def apply_item(config: Config, state: State, a: UseItem) -> State:
    """Spend one item on a fighter. Raises if the use isn't valid."""
    kind = config.items_by_id.get(a.item_id)
    if kind is None:
        raise InvalidAction(f"item {a.item_id} doesn't exist")
    have = item_count(state, a.item_id)
    if have == 0:
        raise InvalidAction(f"you hold no item {a.item_id}")
    c = fighter(state, a.slot)
    if not _fits(config, kind, c):
        raise InvalidAction(f"item {a.item_id} would do nothing for fighter slot {a.slot}")
    if kind.effect == "heal":
        mh = max_hp(config, c)
        c = replace(c, hp=min(add(c.hp, max(1, ppm(mh, kind.amount_ppm))), mh))
    elif kind.effect == "revive":
        c = replace(c, hp=ppm(max_hp(config, c), kind.amount_ppm))
    elif kind.effect == "charges":
        pm = pool_max(config, c)
        c = replace(c, pool=min(add(c.pool, max(1, ppm(pm, kind.amount_ppm))), pm))
    else:  # cure
        c = replace(c, stunned=False, bleed=0)
    state = with_creature(state, c)
    return with_item_count(state, a.item_id, sub(have, 1))


def give_item(config: Config, state: State, item_id: int) -> State:
    """Add one item, unless that stack is already full (then nothing is given)."""
    have = item_count(state, item_id)
    if have >= config.items.max_stack:
        return state
    return with_item_count(state, item_id, add(have, 1))

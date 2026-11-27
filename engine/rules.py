"""The transition function: new_state = step(config, state, action, dice).

`dice` is a RollContext for a random action and None for every other
action. Passing the wrong one is an error. `step` never mutates its inputs;
an invalid action raises and the caller still holds the unchanged state.
"""

from dataclasses import replace

from . import battle
from .actions import (
    Action, Bank, Catch, ChooseStarter, Enter, Exit, PrepareMoves, Search,
    SetParty, StepDown, StepUp, Switch, UseItem, UseMove,
)
from .config import Config
from .dice import RollContext, Roller
from .encounter import search
from .errors import InvalidAction
from .items import apply_item
from .state import (
    State, banked, location_of, new_creature, restored, with_creature, with_party,
)


def is_random(state: State, action: Action) -> bool:
    """Whether an action uses dice. A switch is free in battle_forced_switch.
    An item is random only in battle, where the foe still acts."""
    if type(action) in (Search, StepDown, StepUp, UseMove, Catch):
        return True
    if type(action) is Switch:
        return state.phase != "battle_forced_switch"
    if type(action) is UseItem:
        return state.phase == "battle"
    return False


def _phase(state: State, *phases: str) -> None:
    if state.phase not in phases:
        raise InvalidAction(f"not allowed in phase {state.phase}")


def _distinct(values: tuple, what: str) -> None:
    if len(set(values)) != len(values):
        raise InvalidAction(f"{what} must be distinct")


def _choose_starter(config: Config, state: State, a: ChooseStarter, roller) -> State:
    _phase(state, "setup")
    if a.species_id not in config.progression.starter_species:
        raise InvalidAction(f"species {a.species_id} isn't a starter")
    c = new_creature(config, state.next_id, a.species_id, config.progression.starter_level, False)
    return replace(state, phase="town", next_id=state.next_id + 1, bank=(c,), party=(c.id,))


def _set_party(config: Config, state: State, a: SetParty, roller) -> State:
    _phase(state, "town")
    if not 1 <= len(a.creature_ids) <= config.party.fighter_slots:
        raise InvalidAction(f"a party has 1 to {config.party.fighter_slots} fighters")
    _distinct(a.creature_ids, "party creatures")
    for cid in a.creature_ids:
        banked(state, cid)
    return replace(state, party=a.creature_ids)


def _prepare_moves(config: Config, state: State, a: PrepareMoves, roller) -> State:
    _phase(state, "town", "dive_idle")
    if state.phase == "dive_idle" and a.creature_id not in state.party:
        raise InvalidAction("during a dive, only party fighters can prepare moves")
    c = banked(state, a.creature_id)
    if not 1 <= len(a.move_ids) <= config.party.prepared_moves:
        raise InvalidAction(f"prepare 1 to {config.party.prepared_moves} moves")
    _distinct(a.move_ids, "prepared moves")
    for m in a.move_ids:
        if m not in c.known:
            raise InvalidAction(f"creature {c.id} doesn't know move {m}")
    return with_creature(state, replace(c, prepared=a.move_ids))


def _enter(config: Config, state: State, a: Enter, roller) -> State:
    _phase(state, "town")
    if a.location not in config.locations_by_id:
        raise InvalidAction(f"location {a.location} doesn't exist")
    state = with_party(state, lambda c: restored(config, c))
    return replace(state, phase="dive_idle", location=a.location, depth=0, chain=0)


def _step_down(config: Config, state: State, a: StepDown, roller) -> State:
    _phase(state, "dive_idle")
    if state.depth >= location_of(config, state).max_depth:
        raise InvalidAction("already at max depth")
    return search(config, replace(state, depth=state.depth + 1), roller)


def _step_up(config: Config, state: State, a: StepUp, roller) -> State:
    _phase(state, "dive_idle")
    if state.depth == 0:
        raise InvalidAction("already at depth 0")
    return search(config, replace(state, depth=state.depth - 1), roller)


def _search(config: Config, state: State, a: Search, roller) -> State:
    _phase(state, "dive_idle")
    return search(config, state, roller)


def _bank(config: Config, state: State, a: Bank, roller) -> State:
    _phase(state, "dive_idle")
    if state.depth != 0:
        raise InvalidAction("banking is only allowed at depth 0")
    state = replace(state, bank=state.bank + state.carry, carry=())
    return with_party(state, lambda c: restored(config, c))


def _exit(config: Config, state: State, a: Exit, roller) -> State:
    _phase(state, "dive_idle")
    if state.depth != 0:
        raise InvalidAction("exiting is only allowed at depth 0")
    if state.carry:
        raise InvalidAction("bank your carried creatures before exiting")
    return replace(state, phase="town", location=None, chain=0)


def _use_move(config: Config, state: State, a: UseMove, roller) -> State:
    _phase(state, "battle")
    return battle.turn(config, state, a, roller)


def _catch(config: Config, state: State, a: Catch, roller) -> State:
    _phase(state, "battle")
    return battle.turn(config, state, a, roller)


def _switch(config: Config, state: State, a: Switch, roller) -> State:
    _phase(state, "battle", "battle_forced_switch")
    if state.phase == "battle_forced_switch":
        return battle.forced_switch(config, state, a)
    return battle.turn(config, state, a, roller)


def _use_item(config: Config, state: State, a: UseItem, roller) -> State:
    _phase(state, "dive_idle", "battle")
    if state.phase == "battle":
        return battle.turn(config, state, a, roller)
    return apply_item(config, state, a)


HANDLERS = {
    ChooseStarter: _choose_starter,
    SetParty: _set_party,
    PrepareMoves: _prepare_moves,
    Enter: _enter,
    StepDown: _step_down,
    StepUp: _step_up,
    Search: _search,
    Bank: _bank,
    Exit: _exit,
    UseMove: _use_move,
    Catch: _catch,
    Switch: _switch,
    UseItem: _use_item,
}


def step(config: Config, state: State, action: Action, dice: RollContext | None) -> State:
    handler = HANDLERS.get(type(action))
    if handler is None:
        raise InvalidAction(f"not an action: {action!r}")
    if is_random(state, action):
        if type(dice) is not RollContext:
            raise InvalidAction(f"{action.NAME} is random and needs dice")
        roller = Roller(dice)
    else:
        if dice is not None:
            raise InvalidAction(f"{action.NAME} isn't random and takes no dice")
        roller = None
    return handler(config, state, action, roller)

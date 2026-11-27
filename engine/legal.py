"""Enumerating valid actions.

`legal_actions` lists every valid action in the current state, except
set_party and prepare_moves, whose arguments are combinatorial. Front ends
build those two themselves; step() still validates them.
"""

from .actions import Bank, ChooseStarter, Enter, Exit, Search, StepDown, StepUp
from .battle import battle_actions
from .config import Config
from .items import item_options
from .state import State, location_of


def legal_actions(config: Config, state: State) -> list:
    if state.phase == "setup":
        return [ChooseStarter(s) for s in config.progression.starter_species]
    if state.phase == "town":
        return [Enter(loc.id) for loc in config.locations]
    if state.phase == "dive_idle":
        out: list = [Search()]
        if state.depth < location_of(config, state).max_depth:
            out.append(StepDown())
        if state.depth > 0:
            out.append(StepUp())
        if state.depth == 0:
            out.append(Bank())
            if not state.carry:
                out.append(Exit())
        return out + item_options(config, state)
    return battle_actions(config, state)

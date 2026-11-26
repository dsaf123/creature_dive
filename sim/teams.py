"""Team compositions for the simulator.

Every team but "starter" begins from a constructed town state with the
listed species at a given level. Such sessions measure the dive loop but
aren't replayable saves, since a real save always starts from
choose_starter. The "starter" team plays the real opening.
"""

from engine.actions import ChooseStarter
from engine.config import Config
from engine.rules import step
from engine.state import State, initial_state, new_creature

# Species ids refer to the placeholder content in config/prototype.json.
# Roles: 1 damage, 2 tank, 3 fast, 4 healer, 5 catcher, 6 stunner, 7 bleeder,
# 8 catcher, 9 tank, 10 damage, 11 healer, 12 fast.
TEAMS: dict[str, tuple[int, ...]] = {
    "all_damage": (1, 10, 12, 3),
    "tank_2_healers": (9, 4, 11, 10),
    "catchers_0": (1, 10, 2, 4),
    "catchers_1": (5, 10, 2, 4),
    "catchers_2": (5, 8, 2, 4),
    "catchers_3": (5, 8, 5, 4),
    "status": (6, 7, 2, 4),
    "starter": (),
}


def start_state(config: Config, team: str, level: int) -> tuple[State, list]:
    """The session's opening state, and the logged actions that produced it."""
    if team == "starter":
        species = config.progression.starter_species[0]
        return step(config, initial_state(), ChooseStarter(species), None), [ChooseStarter(species)]
    species = TEAMS[team]
    bank = tuple(new_creature(config, i, sp, level, False) for i, sp in enumerate(species))
    state = State(
        phase="town", next_id=len(bank), bank=bank, party=tuple(c.id for c in bank),
        carry=(), depth=0, chain=0,
    )
    return state, []

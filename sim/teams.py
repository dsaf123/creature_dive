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

# Species ids refer to the roster in config/prototype.json (docs/proposals/biome-roster.md).
# Roles: 2 Pouchling catcher, 3 Loamback tank, 4 Fernhart healer, 5 Glimmerwick stunner,
# 8 Yipmound catcher, 11 Dashprong fast, 14 Slipwhisker damage, 16 Blushbill healer,
# 20 Haypip catcher, 23 Cragram damage, 28 Scrubtusk bleeder.
TEAMS: dict[str, tuple[int, ...]] = {
    "all_damage": (14, 23, 28, 11),
    "tank_2_healers": (3, 4, 16, 14),
    "catchers_0": (14, 23, 3, 4),
    "catchers_1": (2, 23, 3, 4),
    "catchers_2": (2, 8, 3, 4),
    "catchers_3": (2, 8, 20, 4),
    "status": (5, 28, 3, 4),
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

"""Searching: the encounter roll, rarity, species, level and shiny (spec §3.4)."""

from dataclasses import replace

from .config import Config, Location
from .dice import Roller
from .errors import ConfigError, EngineError
from .intmath import PPM, add, div, mul, ppm
from .state import Battle, State, fighters, location_of, new_creature


def rarity_weights(config: Config, loc: Location, depth: int, chain: int) -> tuple[int, ...]:
    u = loc.useful_depth
    d = min(depth, u)
    # w0 + (w1 - w0) * d // u, written so every intermediate is non-negative.
    weights = [
        div(add(mul(w0, u - d), mul(w1, d)), u)
        for w0, w1 in zip(loc.weights_shallow, loc.weights_deep)
    ]
    boost = add(PPM, min(mul(chain, config.chain.rarity_boost_per_step_ppm), config.chain.rarity_boost_max_ppm))
    for t in config.chain.boosted_tiers:
        weights[t] = ppm(weights[t], boost)
    if depth == loc.max_depth:
        t = loc.max_depth_bonus_tier
        weights[t] = ppm(weights[t], loc.max_depth_bonus_ppm)
    return tuple(weights)


def encounter_level(config: Config, loc: Location, depth: int, chain: int) -> int:
    d = min(depth, loc.useful_depth)
    level = add(add(loc.base_level, div(d, loc.depth_level_divisor)), div(chain, config.chain.level_divisor))
    return min(level, config.progression.level_cap)


def shiny_ppm(config: Config, chain: int) -> int:
    c = config.chain
    return min(add(c.shiny_base_ppm, mul(c.shiny_per_step_ppm, chain)), c.shiny_max_ppm)


def pick_weighted(roller: Roller, label: str, weights: tuple[int, ...]) -> int:
    total = 0
    for w in weights:
        total = add(total, w)
    if total == 0:
        raise EngineError("every rarity weight is 0")
    r = roller.roll(label, total)
    for i, w in enumerate(weights):
        if r < w:
            return i
        r -= w
    raise EngineError("unreachable: weighted roll fell off the end")


def search(config: Config, state: State, roller: Roller) -> State:
    """Search at the current depth. Starts a battle if there's an encounter."""
    loc = location_of(config, state)
    if not roller.chance("encounter", loc.encounter_chance_ppm):
        return state
    tier = pick_weighted(roller, "rarity", rarity_weights(config, loc, state.depth, state.chain))
    pool = loc.tiers[tier]
    if not pool:
        raise ConfigError(f"rarity tier {tier} was picked but has no species")
    species_id = pool[roller.roll("species", len(pool))]
    level = encounter_level(config, loc, state.depth, state.chain)
    shiny = roller.chance("shiny", shiny_ppm(config, state.chain))
    wild = new_creature(config, state.next_id, species_id, level, shiny)
    active = next((i for i, c in enumerate(fighters(state)) if not c.fainted), None)
    if active is None:
        raise EngineError("an encounter started with every fighter fainted")
    return replace(state, phase="battle", battle=Battle(wild=wild, active=active, turn=0))

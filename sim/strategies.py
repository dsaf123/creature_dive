"""Dive strategies. A strategy decides what to do in dive_idle.

Each decision is one of "down", "search" or "return". Once a strategy says
"return", the runner climbs to depth 0 and banks, which ends the dive.

Written as name:param, for example push_to_depth:8 or bank_below_hp:40.
"""

from dataclasses import dataclass

from engine.config import Config
from engine.encounter import encounter_level
from engine.state import State, fighters, location_of, max_hp


@dataclass
class DiveInfo:
    catches: int = 0
    battles: int = 0
    target: int | None = None  # a depth a strategy fixed at the start of the dive


def fit_depth(config: Config, state: State) -> int | None:
    """The deepest depth whose wild level is at or below your best fighter's
    level, at the current chain (the web client's "fit" marker). Below the
    useful depth nothing changes, so the answer is at most the useful depth.
    None if even depth 0 is above your best fighter."""
    loc = location_of(config, state)
    best = max(c.level for c in fighters(state))
    fits = [d for d in range(loc.useful_depth + 1) if encounter_level(config, loc, d, state.chain) <= best]
    return max(fits) if fits else None


class Strategy:
    name = "base"

    def __init__(self, param: int | None = None):
        self.param = param

    @property
    def label(self) -> str:
        return self.name if self.param is None else f"{self.name}:{self.param}"

    def decide(self, config: Config, state: State, info: DiveInfo) -> str:
        raise NotImplementedError


class BankAfterNCatches(Strategy):
    name = "bank_after_n_catches"

    def decide(self, config, state, info):
        if info.catches >= self.param or len(state.carry) >= config.party.carry_slots:
            return "return"
        return "down" if state.depth < location_of(config, state).max_depth else "search"


class PushToDepth(Strategy):
    name = "push_to_depth"

    def decide(self, config, state, info):
        return "down" if state.depth < self.param else "return"


class BankBelowHp(Strategy):
    """Return once the party's total HP is below param percent of its maximum."""

    name = "bank_below_hp"

    def decide(self, config, state, info):
        team = fighters(state)
        hp = sum(c.hp for c in team)
        mh = sum(max_hp(config, c) for c in team)
        if hp * 100 < mh * self.param or len(state.carry) >= config.party.carry_slots:
            return "return"
        return "down" if state.depth < location_of(config, state).max_depth else "search"


class BankAfterKFaints(Strategy):
    name = "bank_after_k_faints"

    def decide(self, config, state, info):
        if sum(1 for c in fighters(state) if c.fainted) >= self.param or len(state.carry) >= config.party.carry_slots:
            return "return"
        return "down" if state.depth < location_of(config, state).max_depth else "search"


class DiveToFit(Strategy):
    """Walk straight down to the fit depth worked out at the start of the dive,
    then turn straight round and walk back up to bank. No extra searches.
    With a fit depth of 0 (or none), search once at depth 0 and bank."""

    name = "dive_to_fit"

    def decide(self, config, state, info):
        if info.target is None:
            info.target = fit_depth(config, state) or 0
        if info.target == 0:
            return "return" if info.battles else "search"
        return "down" if state.depth < info.target else "return"


class Greedy(Strategy):
    """Always step down. The dive only ends in a loss (or the action cap)."""

    name = "greedy"

    def decide(self, config, state, info):
        return "down" if state.depth < location_of(config, state).max_depth else "search"


class FarmDepth0(Strategy):
    """Search at depth 0 and bank after every battle; stop after param battles.

    Banking is free at depth 0 and keeps the chain. This is the intended
    opening loop in a new place (a decided rule), so this strategy measures
    how far it carries a party, not whether it should exist.
    """

    name = "farm_depth0"

    def decide(self, config, state, info):
        return "return" if info.battles >= self.param else "search"


STRATEGIES = {
    cls.name: cls
    for cls in (BankAfterNCatches, PushToDepth, BankBelowHp, BankAfterKFaints, DiveToFit, Greedy, FarmDepth0)
}
NEEDS_PARAM = {"bank_after_n_catches", "push_to_depth", "bank_below_hp", "bank_after_k_faints", "farm_depth0"}


def parse_strategy(text: str) -> Strategy:
    name, _, param = text.partition(":")
    if name not in STRATEGIES:
        raise ValueError(f"unknown strategy {name!r}; choose from {sorted(STRATEGIES)}")
    if name in NEEDS_PARAM and not param:
        raise ValueError(f"{name} needs a parameter, for example {name}:3")
    return STRATEGIES[name](int(param) if param else None)


DEFAULT_STRATEGIES = [
    "bank_after_n_catches:1",
    "bank_after_n_catches:3",
    "push_to_depth:4",
    "push_to_depth:8",
    "push_to_depth:16",
    "bank_below_hp:50",
    "bank_below_hp:25",
    "bank_after_k_faints:1",
    "bank_after_k_faints:2",
    "greedy",
    "farm_depth0:30",
]

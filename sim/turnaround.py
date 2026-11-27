"""Turnaround depth: how deep your party can go and still get back.

The turnaround depth is the deepest depth d where a round trip (bank at
depth 0, walk straight down to d, turn round, walk straight back up) ends in
a loss at most `risk_pct` percent of the time. The party starts the trip
fully restored, as it is after a bank, at the current chain, holding the
items you hold. It fights with the simulator's shared battle policy and
uses items the way that policy does.

Every trip runs through the real engine (`step`) with its own practice
dice: hashes of "turnaround/<trial>/<action>". They say nothing about the
public dice your real actions will get, so the estimate predicts no real
roll. Trial t uses the same practice dice at every depth (common random
numbers), so comparing depths isn't swamped by noise.

This is a reading aid built from public rules and your own party, not a
rule. The engine never sees it.
"""

import hashlib
from dataclasses import dataclass, replace

from engine.actions import StepDown, StepUp
from engine.config import Config
from engine.dice import RollContext
from engine.rules import is_random, step
from engine.state import BATTLE_PHASES, State, location_of, restored, with_party

from .policy import battle_action, idle_item

TRIALS = 200


def _dice(trial: int, n: int) -> RollContext:
    d = hashlib.sha256(f"turnaround/{trial}/{n}".encode()).digest()
    return RollContext(seed=d, log_head=d, dice_value=d)


def _lost(before: State, after: State) -> bool:
    """A loss: a battle ended with the chain reset and you sent to depth 0.

    A trainer win keeps chain and depth, and a wild win or catch grows the
    chain, so neither can look like this unless you were already at depth 0
    with chain 0, which a round trip below depth 0 never is mid-battle.
    """
    if before.phase not in BATTLE_PHASES or after.battle is not None:
        return False
    if before.battle.trainer:
        return (after.chain, after.depth) != (before.chain, before.depth)
    return after.chain != before.chain + 1 and len(after.carry) <= len(before.carry)


def trip_start(config: Config, state: State) -> State:
    """The party as it would set out: at depth 0, restored, nothing in battle."""
    start = with_party(replace(state, phase="dive_idle", battle=None, depth=0), lambda c: restored(config, c))
    return start


def round_trip(config: Config, start: State, depth: int, trial: int, max_actions: int = 4000) -> bool:
    """Play one round trip to `depth` and back. True if the party gets home."""
    s, n, going_down = start, 0, depth > 0
    while n < max_actions:
        if s.phase in BATTLE_PHASES:
            a = battle_action(config, s)
        else:
            if s.depth == 0 and not going_down:
                return True
            a = idle_item(config, s)
            if a is None:
                if going_down and s.depth < depth:
                    a = StepDown()
                else:
                    going_down = False
                    a = StepUp()
        after = step(config, s, a, _dice(trial, n) if is_random(s, a) else None)
        if _lost(s, after):
            return False
        s, n = after, n + 1
    return False  # a trip that never ends counts as a loss


def home_trip(config: Config, state: State, trial: int, max_actions: int = 4000) -> bool:
    """From where you are now, with your party as it is, walk straight up. True if you get home."""
    s, n = state, 0
    while n < max_actions:
        if s.phase in BATTLE_PHASES:
            a = battle_action(config, s)
        else:
            if s.depth == 0:
                return True
            a = idle_item(config, s) or StepUp()
        after = step(config, s, a, _dice(trial, n) if is_random(s, a) else None)
        if _lost(s, after):
            return False
        s, n = after, n + 1
    return False


@dataclass(frozen=True)
class Turnaround:
    depth: int  # the turnaround depth (0: even one step down is over the risk)
    risk_pct: int
    loss_pct: int  # the estimated loss % of a round trip to `depth`
    trials: int
    capped: bool  # every depth down to the useful depth is within the risk


def _loss_count(config: Config, start: State, depth: int, trials: int, give_up_above: int) -> int:
    """Losses in `trials` round trips. Stops early once losses pass give_up_above."""
    losses = 0
    for t in range(trials):
        if not round_trip(config, start, depth, t):
            losses += 1
            if losses > give_up_above:
                break
    return losses


def turnaround(config: Config, state: State, risk_pct: int = 5, trials: int = TRIALS) -> Turnaround:
    """The deepest depth, down to the useful depth, whose round trip loses at
    most risk_pct percent of the time.

    The search stops at the location's useful depth: below it the wild
    level and rarity no longer change, so going deeper only adds steps.
    Loss grows with depth (more steps, higher wild levels), so double the
    depth until a trip is too risky, then bisect.
    """
    if not 1 <= risk_pct <= 99:
        raise ValueError("risk_pct must be 1 to 99")
    bottom = location_of(config, state).useful_depth
    start = trip_start(config, state)
    allowed = trials * risk_pct // 100
    counts: dict[int, int] = {0: 0}

    def safe(d: int) -> bool:
        if d not in counts:
            counts[d] = _loss_count(config, start, d, trials, allowed)
        return counts[d] <= allowed

    ok, bad, d = 0, None, 1
    while True:
        d = min(d, bottom)
        if not safe(d):
            bad = d
            break
        ok = d
        if d == bottom:
            break
        d *= 2
    while bad is not None and bad - ok > 1:
        mid = (ok + bad) // 2
        if safe(mid):
            ok = mid
        else:
            bad = mid
    # A depth that passed ran every trial, so its count is exact.
    return Turnaround(depth=ok, risk_pct=risk_pct, loss_pct=100 * counts[ok] // trials, trials=trials,
                      capped=bad is None)


def home_chance(config: Config, state: State, trials: int = TRIALS) -> int:
    """Percent of practice trips that get home walking straight up from here, as you are."""
    if state.phase != "dive_idle":
        raise ValueError("only out of battle")
    return 100 * sum(home_trip(config, state, t) for t in range(trials)) // trials

"""Run sessions of dives through the real engine and record what happened.

Every action goes through engine.log.append, so rolls come from the same
hash-chained log a real save would build.
"""

from dataclasses import asdict, dataclass, field

from engine.actions import Bank, Enter, Exit, Search, StepDown, StepUp
from engine.config import Config
from engine.dice import MockDice, account_seed
from engine.log import append, genesis_hash
from engine.state import BATTLE_PHASES, State, fighters, species_of

from .policy import battle_action, idle_item
from .strategies import DiveInfo, FarmDepth0, Strategy
from .teams import start_state


@dataclass
class DiveRecord:
    strategy: str
    team: str
    level: int
    session: int
    dive: int
    location: int = 0
    outcome: str = ""  # banked, loss or timeout
    max_depth: int = 0
    loss_depth: int = -1
    battles: int = 0
    wins: int = 0
    caught: int = 0
    banked: int = 0
    lost_carry: int = 0
    banked_shiny: int = 0
    trainer_battles: int = 0
    trainer_wins: int = 0
    items_gained: int = 0
    items_used: int = 0
    turns: int = 0  # battle turns (each one random)
    random_actions: int = 0  # timestamps
    actions: int = 0
    max_chain: int = 0
    end_chain: int = 0
    avg_level_start: int = 0
    avg_level_end: int = 0
    banked_by_tier: list = field(default_factory=list)

    def row(self) -> dict:
        d = asdict(self)
        tiers = d.pop("banked_by_tier")
        for t, n in enumerate(tiers):
            d[f"banked_t{t}"] = n
        return d


class Runner:
    def __init__(self, config: Config, account: str, state: State):
        self.config = config
        self.seed = account_seed(account)
        self.state = state
        self.head = genesis_hash(config.ruleset_hash, self.seed)
        self.index = 0
        self.dice = MockDice()
        self.random = 0

    def play(self, action) -> bool:
        """Play one action. Returns whether it was random."""
        p = append(self.config, self.seed, self.state, self.head, self.index, action, self.dice)
        self.state, self.head = p.state, p.head
        self.index += 1
        is_random = p.entry.dice_round is not None
        self.random += is_random
        return is_random


def _avg_level(state: State) -> int:
    team = fighters(state)
    return sum(c.level for c in team) // len(team)


def run_dive(r: Runner, strategy: Strategy, rec: DiveRecord, max_actions: int) -> None:
    config = r.config
    tiers = config.tiers
    rec.banked_by_tier = [0] * tiers
    start_index, start_random = r.index, r.random
    r.play(Enter(rec.location))
    rec.avg_level_start = _avg_level(r.state)
    info = DiveInfo()
    returning = False
    banked_battles = 0

    def bank() -> None:
        for c in r.state.carry:
            rec.banked_by_tier[species_of(config, c).rarity] += 1
            rec.banked_shiny += c.shiny
        rec.banked += len(r.state.carry)
        r.play(Bank())

    while True:
        if r.index - start_index > max_actions:
            rec.outcome = "timeout"
            break
        s = r.state
        if s.phase in BATTLE_PHASES:
            action = battle_action(config, s)
            was_turn = r.play(action)
            rec.turns += was_turn
            rec.items_used += type(action).__name__ == "UseItem"
            after = r.state
            rec.max_chain = max(rec.max_chain, after.chain)
            if after.battle is None:
                info.battles += 1
                rec.battles += 1
                held = lambda st: sum(i.count for i in st.items or ())
                rec.items_gained += max(0, held(after) - held(s))
                if s.battle.trainer:
                    # A trainer win leaves the chain and depth as they were.
                    rec.trainer_battles += 1
                    if (after.chain, after.depth) == (s.chain, s.depth):
                        rec.trainer_wins += 1
                        rec.wins += 1
                        continue
                    rec.outcome = "loss"
                    rec.loss_depth = s.depth
                    rec.lost_carry = len(s.carry)
                    break
                if len(after.carry) > len(s.carry):
                    info.catches += 1
                    rec.caught += 1
                elif after.chain == s.chain + 1:
                    rec.wins += 1
                else:
                    rec.outcome = "loss"
                    rec.loss_depth = s.depth
                    rec.lost_carry = len(s.carry)
                    break
            continue

        if isinstance(strategy, FarmDepth0) and info.battles > banked_battles:
            banked_battles = info.battles
            bank()
            continue

        item = idle_item(config, s)
        if item is not None:
            r.play(item)
            rec.items_used += 1
            continue

        decision = "return" if returning else strategy.decide(config, s, info)
        if decision == "return":
            returning = True
            if s.depth > 0:
                r.play(StepUp())
            else:
                bank()
                rec.outcome = "banked"
                break
        elif decision == "down":
            r.play(StepDown())
        else:
            r.play(Search())
        rec.max_depth = max(rec.max_depth, r.state.depth)
        rec.max_chain = max(rec.max_chain, r.state.chain)

    rec.end_chain = r.state.chain
    rec.avg_level_end = _avg_level(r.state)
    if r.state.phase == "dive_idle" and r.state.depth == 0 and not r.state.carry:
        r.play(Exit())
    rec.actions = r.index - start_index
    rec.random_actions = r.random - start_random


def run_session(
    config: Config, strategy: Strategy, team: str, level: int, dives: int, session: int, max_actions: int,
    location: int = 0,
) -> list[DiveRecord]:
    state, opening = start_state(config, team, level)
    where = f"/loc{location}" if location else ""  # location 0 keeps its old accounts
    r = Runner(config, f"sim/{strategy.label}/{team}/{level}/{session}{where}", state)
    if opening:  # the real opening: replay it through the log from the initial state
        from engine.state import initial_state

        r.state = initial_state()
        for a in opening:
            r.play(a)
    records = []
    for d in range(dives):
        rec = DiveRecord(strategy=strategy.label, team=team, level=level, session=session, dive=d, location=location)
        run_dive(r, strategy, rec, max_actions)
        records.append(rec)
        if rec.outcome == "timeout":
            break
    return records

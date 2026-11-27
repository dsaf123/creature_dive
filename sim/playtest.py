"""Measure real play: replay saves and report on the prototype's four questions.

    python -m sim.playtest                        # every save in saves/ made with this ruleset
    python -m sim.playtest saves/player.json      # one save
    python -m sim.playtest --sim-sessions 0       # skip the scripted comparison

A save is the action log, so replaying it rebuilds every state the player
saw, roll for roll. Nothing is tracked while playing; this reads only the log.
The report answers the prototype questions in the design doc:

1. Push or bank: how deep each trip went, what it carried home, and what
   it lost.
2. Party roles: what each creature did in battle.
3. Depth, chains and wear: what was met at each depth, how long chains
   lasted and what broke them, and how worn the party was entering each
   battle.
4. Random actions: how many timestamps the play needed, and of what kind.

It then runs the simulator's scripted strategies from the player's own party
(the town state before their latest dive in each location), so real and
scripted play share one table. Writes CSVs to --out.

A save made with another ruleset can't be replayed under this config (its
rolls are seeded by the ruleset hash), so it is skipped and named.
"""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from engine import canonical
from engine.actions import Bank, Catch, Enter, Exit, Switch, UseMove
from engine.config import Config, parse_config
from engine.dice import MockDice
from engine.errors import EngineError
from engine.log import append, genesis_hash, save_from_obj
from engine.state import State, fighters, initial_state, max_hp, pool_max, species_of

from .report import RARITY, SUMMARY_COLUMNS, mean, percentile, summarize, table, write_csv
from .runner import DiveRecord, Runner, run_dive
from .strategies import parse_strategy

ROOT = Path(__file__).resolve().parent.parent
DEPTH_BUCKETS = ((0, 0), (1, 3), (4, 7), (8, 15), (16, 31), (32, 1 << 32))
COMPARE_STRATEGIES = ("farm_depth0:10", "push_to_depth:2", "push_to_depth:4", "push_to_depth:8", "bank_below_hp:50", "dive_to_fit")


def bucket(depth: int) -> str:
    for lo, hi in DEPTH_BUCKETS:
        if lo <= depth <= hi:
            return str(lo) if lo == hi else f"{lo}+" if hi >= 1 << 32 else f"{lo}-{hi}"
    raise ValueError(depth)


def party_wear(config: Config, state: State) -> tuple[int, int]:
    """The party's HP and charges as whole percentages of their maximums."""
    team = fighters(state)
    hp = sum(c.hp for c in team) * 100 // max(1, sum(max_hp(config, c) for c in team))
    pool = sum(c.pool for c in team) * 100 // max(1, sum(pool_max(config, c) for c in team))
    return hp, pool


def battle_result(before: State, after: State) -> str | None:
    """How a battle ended on this action: caught, win or loss. None if it goes on."""
    if before.battle is None or after.battle is not None:
        return None
    if len(after.carry) > len(before.carry):
        return "caught"
    if before.battle.trainer:
        # A trainer win leaves the chain and depth as they were (spec B.3).
        return "win" if (after.chain, after.depth) == (before.chain, before.depth) else "loss"
    return "win" if after.chain == before.chain + 1 else "loss"


def avg_level(state: State) -> int:
    team = fighters(state)
    return sum(c.level for c in team) // len(team) if team else 0


# ---------------------------------------------------------------------------
# Records


@dataclass
class Trip:
    """From depth 0 with a fresh party (enter, bank or a loss) to the next bank, loss or exit."""

    save: str
    dive: int
    location: int
    start: int  # log index where it began
    outcome: str = "open"  # bank, loss, exit or open
    max_depth: int = 0
    battles: int = 0
    carried: int = 0  # carry when it ended (banked, or lost on a loss)
    carry_slots: int = 0
    chain_end: int = 0
    hp_end: int = 100  # party HP % when it ended (before a bank restores it)
    pool_end: int = 100
    random_actions: int = 0


@dataclass
class Encounter:
    save: str
    location: int
    depth: int
    chain: int
    species: int
    rarity: int
    level: int
    party_level: int
    shiny: bool
    battles_since_rest: int  # battles since the party was last restored
    hp_pct: int  # party HP % entering the battle
    pool_pct: int
    result: str = ""  # win, caught or loss
    turns: int = 0
    trainer: bool = False  # a trainer battle (its rarity is the first foe's)


@dataclass
class Role:
    """What one creature did in battle while it was the active fighter."""

    creature: int
    species: int
    level: int = 0
    turns: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    healed: int = 0  # HP it restored to the party (any target)
    wins: int = 0  # battles won with it active
    faints: int = 0
    switched_in: int = 0
    catch_tries: int = 0
    catches: int = 0
    moves: Counter = field(default_factory=Counter)


@dataclass
class ChainBreak:
    save: str
    length: int
    cause: str  # loss or exit


@dataclass
class Playtest:
    save: str
    actions: int = 0
    random_by_kind: Counter = field(default_factory=Counter)
    dives: list = field(default_factory=list)
    trips: list = field(default_factory=list)
    encounters: list = field(default_factory=list)
    roles: dict = field(default_factory=dict)
    breaks: list = field(default_factory=list)
    town_before: dict = field(default_factory=dict)  # location -> town state before the latest enter there


# ---------------------------------------------------------------------------
# Replay


class _Replay:
    def __init__(self, config: Config, name: str):
        self.config = config
        self.p = Playtest(save=name)
        self.dive: DiveRecord | None = None
        self.trip: Trip | None = None
        self.encounter: Encounter | None = None
        self.since_rest = 0

    # dives and trips

    def _open_dive(self, state: State) -> None:
        self.dive = DiveRecord(strategy="you", team=self.p.save, level=avg_level(state), session=0,
                               dive=len(self.p.dives), location=state.location)
        self.dive.banked_by_tier = [0] * self.config.tiers
        self.dive.avg_level_start = avg_level(state)
        self.p.dives.append(self.dive)
        self._open_trip(state, self.p.actions)

    def _open_trip(self, state: State, index: int) -> None:
        self.trip = Trip(save=self.p.save, dive=self.dive.dive, location=state.location, start=index,
                         carry_slots=self.config.party.carry_slots)
        self.p.trips.append(self.trip)
        self.since_rest = 0

    def _close_trip(self, before: State, outcome: str) -> None:
        t = self.trip
        t.outcome, t.carried, t.chain_end = outcome, len(before.carry), before.chain
        t.hp_end, t.pool_end = party_wear(self.config, before)
        self.trip = None
        if outcome == "exit" and t.battles == 0 and t.max_depth == 0:
            self.p.trips.remove(t)  # banked, then left: no trip to speak of

    def _close_dive(self, state: State, outcome: str) -> None:
        d = self.dive
        d.outcome = outcome
        d.end_chain = state.chain
        d.avg_level_end = avg_level(state)
        self.dive = None

    # one action

    def step(self, index: int, before: State, after: State, action, random: bool) -> None:
        config, p = self.config, self.p
        p.actions += 1
        if random:
            p.random_by_kind[type(action).NAME] += 1
        if type(action) is Enter:
            p.town_before[action.location] = before
            self._open_dive(after)
            self._count(after, random)
            return
        if self.dive is None:  # town and setup actions
            return
        self._count(after, random)
        d, t = self.dive, self.trip

        if after.chain < before.chain:
            cause = "loss" if before.battle is not None else "exit" if type(action) is Exit else type(action).NAME
            p.breaks.append(ChainBreak(p.save, before.chain, cause))

        if before.battle is None and after.battle is not None:
            self._start_battle(before, after)
        elif before.battle is not None:
            self._battle_action(before, after, action, random)
            if after.battle is None:
                if self._end_battle(before, after) == "loss":
                    return

        if type(action) is Bank:
            for c in before.carry:
                d.banked_by_tier[species_of(config, c).rarity] += 1
                d.banked_shiny += c.shiny
            d.banked += len(before.carry)
            self._close_trip(before, "bank")
            self._open_trip(after, index + 1)
        elif type(action) is Exit:
            self._close_trip(before, "exit")
            self._close_dive(after, "banked")

    def _count(self, after: State, random: bool) -> None:
        d = self.dive
        d.actions += 1
        d.random_actions += random
        d.max_depth = max(d.max_depth, after.depth)
        d.max_chain = max(d.max_chain, after.chain)
        if self.trip is not None:
            self.trip.random_actions += random
            self.trip.max_depth = max(self.trip.max_depth, after.depth)

    # battles

    def _start_battle(self, before: State, after: State) -> None:
        w = after.battle.wild
        hp, pool = party_wear(self.config, after)
        self.encounter = Encounter(
            save=self.p.save, location=after.location, depth=after.depth, chain=after.chain, species=w.species,
            rarity=species_of(self.config, w).rarity, level=w.level, party_level=avg_level(after), shiny=w.shiny,
            battles_since_rest=self.since_rest, hp_pct=hp, pool_pct=pool, trainer=after.battle.trainer,
        )
        self.p.encounters.append(self.encounter)
        self.dive.battles += 1
        self.trip.battles += 1
        self.since_rest += 1

    def _role(self, c) -> Role:
        r = self.p.roles.get(c.id)
        if r is None:
            r = self.p.roles[c.id] = Role(creature=c.id, species=c.species)
        r.level = c.level
        return r

    def _battle_action(self, before: State, after: State, action, random: bool) -> None:
        team_before = {c.id: c for c in fighters(before)}
        active = fighters(before)[before.battle.active]
        role = self._role(active)
        self.encounter.turns += random
        self.dive.turns += random
        if type(action) is Switch:
            self._role(fighters(before)[action.slot]).switched_in += 1
        if type(action) is UseMove:
            role.moves[action.move_id] += 1
        if type(action) is Catch:
            role.catch_tries += 1
            if after.battle is None and len(after.carry) > len(before.carry):
                role.catches += 1
        if type(action) is not Switch:
            role.turns += random
        result = battle_result(before, after)
        wild_after = after.battle.wild.hp if after.battle is not None else 0 if result == "win" else None
        if wild_after is not None:
            role.damage_dealt += max(0, before.battle.wild.hp - wild_after)
        lost = result == "loss"
        for c in fighters(after):
            b = team_before.get(c.id)
            if b is None:
                continue
            if after.battle is None and lost:
                # A loss restores the party; everyone standing went down this turn.
                self._role(c).damage_taken += b.hp
                continue
            self._role(c).damage_taken += max(0, b.hp - c.hp)
            if after.battle is not None:
                role.healed += max(0, c.hp - b.hp)
            if b.hp > 0 and c.hp == 0:
                self._role(c).faints += 1

    def _end_battle(self, before: State, after: State) -> str:
        e, d = self.encounter, self.dive
        e.result = battle_result(before, after)
        if e.result == "caught":
            d.caught += 1
        elif e.result == "win":
            d.wins += 1
            self._role(fighters(before)[before.battle.active]).wins += 1
        else:
            for c in fighters(before):
                if c.hp > 0:
                    self._role(c).faints += 1
            d.loss_depth = before.depth
            d.lost_carry = len(before.carry)
            self._close_trip(before, "loss")
            self._close_dive(after, "loss")
            if after.phase == "dive_idle":  # depth0_restored: the next dive starts here
                self._open_dive(after)
        self.encounter = None
        return e.result

    def finish(self, state: State) -> Playtest:
        if self.trip is not None:
            self._close_trip(state, "open")
        if self.dive is not None:
            self._close_dive(state, "open")
        return self.p


def analyze(config: Config, name: str, seed: bytes, log) -> tuple[Playtest, State]:
    """Replay a log from the start and record what the player did."""
    rep = _Replay(config, name)
    state, head, dice = initial_state(), genesis_hash(config.ruleset_hash, seed), MockDice()
    for i, entry in enumerate(log):
        played = append(config, seed, state, head, i, entry.action, dice)
        if played.entry != entry:
            raise EngineError(f"entry {i} doesn't replay")
        rep.step(i, state, played.state, entry.action, entry.dice_round is not None)
        state, head = played.state, played.head
    return rep.finish(state), state


def load(config: Config, path: Path):
    """(seed, log) for a save made with this ruleset, or None with the reason."""
    raw = canonical.parse(path.read_text())
    made_with = raw.get("ruleset_hash") if type(raw) is dict else None
    if made_with != config.ruleset_hash:
        return None, f"made with ruleset {str(made_with)[:8]}, this config is {config.ruleset_hash[:8]}"
    save = save_from_obj(raw)
    return (bytes.fromhex(save.seed), save.log), ""


# ---------------------------------------------------------------------------
# The scripted comparison


def simulate_from(config: Config, town: State, location: int, strategy: str, sessions: int, dives: int,
                  label: str, max_actions: int = 4000) -> list[DiveRecord]:
    """Scripted dives starting from the player's own town state."""
    out = []
    for s in range(sessions):
        r = Runner(config, f"playtest-sim/{label}/{strategy}/{location}/{s}", town)
        for d in range(dives):
            rec = DiveRecord(strategy=strategy, team=label, level=avg_level(r.state), session=s, dive=d, location=location)
            run_dive(r, parse_strategy(strategy), rec, max_actions)
            out.append(rec)
            if rec.outcome == "timeout":
                break
    return out


# ---------------------------------------------------------------------------
# The report


class Names:
    def __init__(self, path: Path | None):
        self.raw = json.loads(path.read_text()) if path and path.exists() else {}

    def get(self, group: str, i: int) -> str:
        return self.raw.get(group, {}).get(str(i), f"{group[:-1] if group.endswith('s') else group}#{i}")


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}%" if d else "-"


def report(config: Config, tests: list[Playtest], names: Names, compare: list[dict]) -> str:
    out = []
    dives = [d for p in tests for d in p.dives]
    trips = [t for p in tests for t in p.trips]
    encs = [e for p in tests for e in p.encounters]
    breaks = [b for p in tests for b in p.breaks]
    actions = sum(p.actions for p in tests)
    random_by = sum((p.random_by_kind for p in tests), Counter())
    random_total = sum(random_by.values())
    banked = sum(d.banked for d in dives)
    out.append(f"ruleset {config.ruleset_hash[:16]}  saves: {', '.join(p.save for p in tests)}")
    out.append(f"{actions} actions, {random_total} random, {len(dives)} dives, {len(trips)} trips, "
               f"{len(encs)} battles, {banked} creatures banked")

    # 1. Push or bank
    out.append("\n1. PUSH OR BANK. A trip runs from a fresh party at depth 0 to the next bank, loss or exit.\n")
    done = [t for t in trips if t.outcome != "open"]
    by = Counter(t.outcome for t in done)
    out.append(f"   trips: {len(done)} ended ({by['bank']} banked, {by['loss']} lost, {by['exit']} exited)"
               + (f", {len(trips) - len(done)} still open" if len(trips) > len(done) else ""))
    banks = [t for t in done if t.outcome == "bank"]
    if banks:
        full = sum(t.carried >= t.carry_slots for t in banks)
        empty = sum(t.carried == 0 for t in banks)
        out.append(f"   banks: carry full {full}, partial {len(banks) - full - empty}, empty {empty}; "
                   f"median carried {percentile([t.carried for t in banks], 50)}/{banks[0].carry_slots}")
        out.append(f"   party HP when banking: median {percentile([t.hp_end for t in banks], 50)}%, "
                   f"lowest {min(t.hp_end for t in banks)}%; charges median {percentile([t.pool_end for t in banks], 50)}%")
    rows = []
    for lo, hi in DEPTH_BUCKETS:
        ts = [t for t in done if lo <= t.max_depth <= hi]
        if not ts:
            continue
        lost = [t for t in ts if t.outcome == "loss"]
        rows.append({"depth": bucket(lo), "trips": len(ts), "banked": sum(t.outcome == "bank" for t in ts),
                     "lost": len(lost), "loss": 100 * len(lost) / len(ts),
                     "home": mean([t.carried for t in ts if t.outcome == "bank"]),
                     "dropped": sum(t.carried for t in lost), "battles": mean([t.battles for t in ts])})
    if rows:
        out.append("\n   By the deepest point of the trip:\n")
        out.append(_indent(table(rows, [("depth", "deepest", ""), ("trips", "trips", "d"), ("banked", "banked", "d"),
                                        ("lost", "lost", "d"), ("loss", "loss%", ".0f"), ("home", "carried home", ".1f"),
                                        ("dropped", "creatures lost", "d"), ("battles", "battles/trip", ".1f")])))

    # 2. Party roles
    out.append("\n2. PARTY ROLES. Battle work done while each creature was the active fighter.\n")
    roles = [(p.save, r) for p in tests for r in p.roles.values()]
    roles.sort(key=lambda sr: -(sr[1].turns + sr[1].switched_in))
    many = len(tests) > 1
    turns_total = sum(r.turns for _, r in roles) or 1
    rrows = []
    for save, r in roles:
        if not (r.turns or r.switched_in or r.damage_taken):
            continue
        top = ", ".join(f"{names.get('moves', m)} {n}" for m, n in r.moves.most_common(2))
        sp = config.species_by_id[r.species]
        who = (f"{save} " if many else "") + f"#{r.creature} {names.get('species', r.species)}"
        rrows.append({"who": who + (" (catcher)" if sp.catcher else ""),
                      "lv": r.level, "share": 100 * r.turns / turns_total, "dealt": r.damage_dealt, "taken": r.damage_taken,
                      "healed": r.healed, "wins": r.wins, "faints": r.faints, "in": r.switched_in,
                      "catch": f"{r.catches}/{r.catch_tries}", "top": top})
    if rrows:
        out.append(_indent(table(rrows, [("who", "creature", ""), ("lv", "lv", "d"), ("share", "turn%", ".0f"),
                                         ("dealt", "dealt", "d"), ("taken", "taken", "d"), ("healed", "healed", "d"),
                                         ("wins", "KOs", "d"), ("faints", "faints", "d"), ("in", "switch in", "d"),
                                         ("catch", "catches", ""), ("top", "most used", "")])))
    else:
        out.append("   no battles yet")

    # 3. Depth, chains and wear
    out.append("\n3. DEPTH, CHAINS AND WEAR.\n")
    erows = []
    for lo, hi in DEPTH_BUCKETS:
        es = [e for e in encs if lo <= e.depth <= hi]
        if not es:
            continue
        wild = [e for e in es if not e.trainer]
        mix = Counter(e.rarity for e in wild)
        row = {"depth": bucket(lo), "battles": len(es), "lvl": mean([e.level - e.party_level for e in es]),
               "loss": 100 * sum(e.result == "loss" for e in es) / len(es), "turns": mean([e.turns for e in es]),
               "trainer": 100 * (len(es) - len(wild)) / len(es)}
        for t, n in enumerate(RARITY):
            row[n] = 100 * mix[t] / max(1, len(wild))
        erows.append(row)
    if erows:
        out.append("   What you met, by depth (wild level is relative to your party's average):\n")
        out.append(_indent(table(erows, [("depth", "depth", ""), ("battles", "battles", "d"), ("lvl", "wild-you lv", "+.1f"),
                                         ("loss", "loss%", ".0f"), ("turns", "turns", ".1f"), ("trainer", "trainer%", ".0f")]
                                 + [(n, n[:5] + "%", ".0f") for n in RARITY])))
        out.append("   (the rarity columns count wild creatures only)")
    chains = [d.max_chain for d in dives]
    if chains:
        out.append(f"\n   chains: longest per dive median {percentile(chains, 50)}, p90 {percentile(chains, 90)}, "
                   f"best {max(chains)}")
    if breaks:
        causes = Counter(b.cause for b in breaks)
        out.append("   chains broken: " + ", ".join(f"{c} {n} (median length {percentile([b.length for b in breaks if b.cause == c], 50)})"
                                             for c, n in causes.most_common()))
    wrows = []
    for k in range(5):
        es = [e for e in encs if (e.battles_since_rest == k if k < 4 else e.battles_since_rest >= 4)]
        if es:
            wrows.append({"k": str(k) if k < 4 else "4+", "battles": len(es), "hp": mean([e.hp_pct for e in es]),
                          "pool": mean([e.pool_pct for e in es]), "loss": 100 * sum(e.result == "loss" for e in es) / len(es)})
    if wrows:
        out.append("\n   Wear: the party entering a battle, by battles since it was last restored (enter or bank):\n")
        out.append(_indent(table(wrows, [("k", "battles since rest", ""), ("battles", "battles", "d"), ("hp", "HP%", ".0f"),
                                         ("pool", "charges%", ".0f"), ("loss", "loss%", ".0f")])))

    # 4. Random actions
    out.append("\n4. RANDOM ACTIONS (each needs a timestamp).\n")
    out.append(f"   {random_total} of {actions} actions ({pct(random_total, actions)}): "
               + ", ".join(f"{k} {n}" for k, n in random_by.most_common()))
    finished = [d for d in dives if d.outcome != "open"]
    if finished:
        out.append(f"   per finished dive: median {percentile([d.random_actions for d in finished], 50)}, "
                   f"p90 {percentile([d.random_actions for d in finished], 90)}")
    if encs:
        out.append(f"   per battle: {mean([e.turns for e in encs]):.1f} turns")
    if banked:
        out.append(f"   per creature banked: {random_total / banked:.1f}")

    # The comparison
    if compare:
        out.append("\nYOU AND THE SCRIPTED STRATEGIES, from your party before your latest dive in each place.")
        out.append("A 'dive' ends at a loss or an exit. Yours bank many times per dive; farm_depth0 does too.\n")
        out.append(table(compare, SUMMARY_COLUMNS))
    return "\n".join(out)


def _indent(text: str) -> str:
    return "\n".join("   " + line for line in text.splitlines())


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m sim.playtest", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("saves", nargs="*", type=Path, help="save files (default: saves/*.json)")
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--labels", type=Path, default=ROOT / "labels" / "prototype-labels.json")
    ap.add_argument("--sim-sessions", type=int, default=20, help="scripted sessions per strategy (0 to skip)")
    ap.add_argument("--sim-dives", type=int, default=3)
    ap.add_argument("--strategies", default=",".join(COMPARE_STRATEGIES))
    ap.add_argument("--out", type=Path, default=ROOT / "sim_out" / "playtest")
    args = ap.parse_args(argv)

    config = parse_config(args.config.read_text())
    paths = args.saves or sorted((ROOT / "saves").glob("*.json"))
    tests = []
    for path in paths:
        try:
            loaded, why = load(config, path)
        except (EngineError, OSError, ValueError) as e:
            print(f"skipped {path.name}: {e}")
            continue
        if loaded is None:
            print(f"skipped {path.name}: {why}")
            continue
        p, _ = analyze(config, path.stem, *loaded)
        tests.append(p)
    if not tests:
        raise SystemExit("no saves made with this ruleset")

    compare = []
    strategies = [s for s in args.strategies.split(",") if s]
    for s in strategies:
        parse_strategy(s)
    sim_rows = []
    if args.sim_sessions:
        for p in tests:
            for loc, town in sorted(p.town_before.items()):
                for s in strategies:
                    sim_rows += [r.row() for r in simulate_from(config, town, loc, s, args.sim_sessions, args.sim_dives, p.save)]
    you = [d.row() for p in tests for d in p.dives if d.outcome != "open"]
    if sim_rows and you:
        compare = summarize(you + sim_rows, ("location", "strategy", "team"))
        order = {"you": -1} | {s: i for i, s in enumerate(strategies)}
        compare.sort(key=lambda r: (r["location"], r["team"], order.get(r["strategy"], 99)))

    names = Names(args.labels)
    print(report(config, tests, names, compare))
    write_csv(args.out / "dives.csv", [d.row() for p in tests for d in p.dives])
    write_csv(args.out / "trips.csv", [asdict(t) for p in tests for t in p.trips])
    write_csv(args.out / "battles.csv", [asdict(e) for p in tests for e in p.encounters])
    write_csv(args.out / "roles.csv", [asdict(r) | {"moves": dict(r.moves)} for p in tests for r in p.roles.values()])
    if compare:
        write_csv(args.out / "compare.csv", compare)
    print(f"\nWrote CSVs to {args.out}")


if __name__ == "__main__":
    main()

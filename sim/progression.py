"""How fast does a lone starter level? A focused measurement for tuning progression.

    python -m sim.progression                          # current config, both plans
    python -m sim.progression --set progression.stat_level_divisor=20
    python -m sim.progression --plan matched --battles 300

Each session chooses a starter and plays it solo. It fights every wild
creature (a catch gives no XP), and it climbs back and banks once its HP is
below half. The "shallow" plan stays at depth 0; the "matched" plan dives
to where wild creatures are about one level below the starter. Every
action goes through the real log path, like the rest of the simulator.

Reported per starter: median level after N battles, the median number of
battles to reach level 10, the loss rate in the first 25 battles and over
the whole run, and battle turns (each one a timestamp) per battle.
"""

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from engine.actions import Bank, ChooseStarter, Enter, Search, StepDown, StepUp
from engine.config import Config, load_config
from engine.state import BATTLE_PHASES, fighters, initial_state, max_hp

from .policy import battle_action
from .runner import Runner

ROOT = Path(__file__).resolve().parent.parent
CHECKS = (10, 25, 50, 100, 200)
NEVER_CATCH = 2_000_000  # above any catch chance


def with_overrides(raw: dict, overrides: dict) -> dict:
    """A copy of a raw config with dotted-path overrides, e.g. {"species.2.base.hp": 60}."""
    raw = copy.deepcopy(raw)
    for path, value in overrides.items():
        node = raw
        parts = path.split(".")
        for p in parts[:-1]:
            node = node[int(p)] if isinstance(node, list) else node[p]
        last = parts[-1]
        if isinstance(node, list):
            node[int(last)] = value
        elif last not in node:
            raise KeyError(f"{path}: no such key")
        else:
            node[last] = value
    return raw


def _target_depth(config: Config, location: int, level: int, plan: str) -> int:
    if plan == "shallow":
        return 0
    loc = config.locations_by_id[location]
    return min(max(0, (level - 1 - loc.base_level) * loc.depth_level_divisor), loc.useful_depth)


def play_starter(config: Config, species: int, session: int, plan: str, battles_max: int, location: int = 0) -> dict:
    where = f"/loc{location}" if location else ""  # location 0 keeps its old accounts
    r = Runner(config, f"progression/{species}/{plan}/{session}{where}", initial_state())
    r.play(ChooseStarter(species))
    r.play(Enter(location))
    out = {"levels": {}, "wins": 0, "losses": 0, "early_losses": 0, "turns": 0, "to10": None}
    battles = 0
    while battles < battles_max:
        s = r.state
        if s.phase in BATTLE_PHASES:
            r.play(battle_action(config, s, catch_threshold_ppm=NEVER_CATCH))
            out["turns"] += 1
            if r.state.battle is None:
                battles += 1
                won = r.state.chain == s.chain + 1
                out["wins" if won else "losses"] += 1
                out["early_losses"] += (not won) and battles <= 25
                level = fighters(r.state)[0].level
                if level >= 10 and out["to10"] is None:
                    out["to10"] = battles
                if battles in CHECKS:
                    out["levels"][battles] = level
            continue
        me = fighters(s)[0]
        if me.hp * 2 < max_hp(config, me):
            r.play(StepUp() if s.depth > 0 else Bank())
            continue
        target = _target_depth(config, location, me.level, plan)
        r.play(StepDown() if s.depth < target else StepUp() if s.depth > target else Search())
    return out


def _job(args) -> tuple[int, dict]:
    raw, species, session, plan, battles, location = args
    return species, play_starter(load_config(raw), species, session, plan, battles, location)


def _median(values: list):
    v = sorted(values)
    return v[len(v) // 2] if v else None


def report(raw: dict, plan: str, sessions: int, battles: int, processes: int | None, location: int = 0) -> str:
    config = load_config(raw)
    if location not in config.locations_by_id:
        raise SystemExit(f"unknown location {location}; choose from {[l.id for l in config.locations]}")
    starters = config.progression.starter_species
    jobs = [(raw, sp, s, plan, battles, location) for sp in starters for s in range(sessions)]
    with ProcessPoolExecutor(max_workers=processes) as pool:
        results = list(pool.map(_job, jobs))
    checks = [c for c in CHECKS if c <= battles]
    lines = [f"location {location}, plan {plan}: {sessions} sessions x {battles} battles per starter (ruleset {config.ruleset_hash[:16]})",
             f"  {'starter':>7}  {'median level after ' + str(checks) + ' battles':<42} {'to L10':>6} {'loss first 25':>13} {'loss all':>8} {'turns/battle':>12}"]
    for sp in starters:
        rs = [o for x, o in results if x == sp]
        fights = sum(o["wins"] + o["losses"] for o in rs)
        levels = [_median([o["levels"][c] for o in rs]) for c in checks]
        to10 = _median([o["to10"] if o["to10"] is not None else battles + 1 for o in rs])
        lines.append(
            f"  {sp:>7}  {str(levels):<42} {('>' + str(battles)) if to10 > battles else str(to10):>6} "
            f"{100 * sum(o['early_losses'] for o in rs) / (min(25, battles) * len(rs)):>12.0f}% "
            f"{100 * sum(o['losses'] for o in rs) / fights:>7.0f}% {sum(o['turns'] for o in rs) / fights:>12.1f}"
        )
    return "\n".join(lines)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m sim.progression", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="override a config value (JSON value)")
    ap.add_argument("--plan", choices=["shallow", "matched", "both"], default="both")
    ap.add_argument("--sessions", type=int, default=24, help="sessions per starter")
    ap.add_argument("--battles", type=int, default=200, help="battles per session")
    ap.add_argument("--processes", type=int, default=0, help="worker processes (0 = one per CPU)")
    ap.add_argument("--location", type=int, default=0, help="location id to level in")
    args = ap.parse_args(argv)
    overrides = {}
    for item in args.set:
        key, _, value = item.partition("=")
        overrides[key] = json.loads(value)
    raw = with_overrides(json.loads(args.config.read_text()), overrides)
    plans = ["shallow", "matched"] if args.plan == "both" else [args.plan]
    for plan in plans:
        print(report(raw, plan, args.sessions, args.battles, args.processes or None, args.location))


if __name__ == "__main__":
    main()

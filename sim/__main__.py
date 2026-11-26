"""Run the dive simulator.

    python -m sim                         # default strategies x teams, plus the depth sweep
    python -m sim --sessions 10 --dives 3 # a quick run
    python -m sim --strategies greedy,push_to_depth:8 --teams catchers_1

Writes dives.csv, summary.csv and depth_sweep.csv to --out and prints the
summary tables. "rand" columns count random actions: each one needs a
timestamp.
"""

import argparse
import time
from pathlib import Path

from engine.config import parse_config

from .report import MIX_COLUMNS, SUMMARY_COLUMNS, SWEEP_COLUMNS, summarize, table, write_csv
from .jobs import run_jobs
from .strategies import DEFAULT_STRATEGIES, parse_strategy
from .teams import TEAMS

ROOT = Path(__file__).resolve().parent.parent

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m sim", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--strategies", default=",".join(DEFAULT_STRATEGIES), help="comma list of name[:param]")
    ap.add_argument("--teams", default=",".join(TEAMS), help=f"comma list from {list(TEAMS)}")
    ap.add_argument("--level", type=int, default=10, help="starting level of built teams")
    ap.add_argument("--sessions", type=int, default=40, help="sessions per strategy and team")
    ap.add_argument("--dives", type=int, default=5, help="dives per session (levels carry over)")
    ap.add_argument("--max-actions", type=int, default=4000, help="action cap per dive")
    ap.add_argument("--sweep-depths", default="1,2,3,4,6,8,12,16,24,32", help="push_to_depth targets for the depth view")
    ap.add_argument("--sweep-teams", default="catchers_1,tank_2_healers,all_damage")
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--processes", type=int, default=0, help="worker processes (0 = one per CPU)")
    ap.add_argument("--locations", default="0", help="comma list of location ids to dive in, or 'all'")
    ap.add_argument("--out", type=Path, default=ROOT / "sim_out")
    args = ap.parse_args(argv)

    import os

    processes = args.processes or os.cpu_count() or 1
    strategies = [s for s in args.strategies.split(",") if s]
    teams = [t for t in args.teams.split(",") if t]
    for s in strategies:
        parse_strategy(s)
    for t in teams:
        if t not in TEAMS:
            raise SystemExit(f"unknown team {t!r}; choose from {list(TEAMS)}")
    cfg = str(args.config)
    config = parse_config(args.config.read_text())
    if args.locations == "all":
        locations = [loc.id for loc in config.locations]
    else:
        locations = [int(x) for x in args.locations.split(",") if x]
    for loc in locations:
        if loc not in config.locations_by_id:
            raise SystemExit(f"unknown location {loc}; choose from {[l.id for l in config.locations]}")
    started = time.time()

    jobs = [(cfg, s, t, args.level, args.sessions, args.dives, args.max_actions, loc)
            for loc in locations for s in strategies for t in teams]
    rows = run_jobs(jobs, processes)
    summary = summarize(rows, ("location", "strategy", "team"))
    order = {s: i for i, s in enumerate(strategies)}
    summary.sort(key=lambda r: (locations.index(r["location"]), order[r["strategy"]], teams.index(r["team"])))
    write_csv(args.out / "dives.csv", rows)
    write_csv(args.out / "summary.csv", summary)

    print(f"ruleset {config.ruleset_hash[:16]}  level {args.level}  {args.sessions} sessions x {args.dives} dives")
    print(f"{len(rows)} dives simulated\n")
    print(table(summary, SUMMARY_COLUMNS))
    print("\nRarity mix of banked creatures:\n")
    print(table(summary, MIX_COLUMNS))

    if not args.no_sweep:
        depths = [int(d) for d in args.sweep_depths.split(",") if d]
        sweep_teams = [t for t in args.sweep_teams.split(",") if t]
        jobs = [
            (cfg, f"push_to_depth:{d}", t, args.level, args.sessions, args.dives, args.max_actions, loc)
            for loc in locations
            for t in sweep_teams
            for d in depths
        ]
        sweep_rows = run_jobs(jobs, processes)
        sweep = summarize(sweep_rows, ("location", "team", "strategy"))
        sweep.sort(key=lambda r: (locations.index(r["location"]), sweep_teams.index(r["team"]), int(r["strategy"].split(":")[1])))
        write_csv(args.out / "depth_sweep.csv", sweep)
        print("\nOutcomes by target depth (push_to_depth:x):\n")
        print(table(sweep, SWEEP_COLUMNS))

    print(f"\nWrote CSVs to {args.out} in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()

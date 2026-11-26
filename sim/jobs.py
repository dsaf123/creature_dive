"""Work units for the simulator's process pool. Importable, so workers can find them."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from engine.config import parse_config

from .runner import run_session
from .strategies import parse_strategy

_CONFIG: dict = {}


def job(args) -> list[dict]:
    config_path, strategy, team, level, sessions, dives, max_actions, location = args
    if config_path not in _CONFIG:
        _CONFIG[config_path] = parse_config(Path(config_path).read_text())
    config = _CONFIG[config_path]
    rows = []
    for s in range(sessions):
        for rec in run_session(config, parse_strategy(strategy), team, level, dives, s, max_actions, location):
            rows.append(rec.row())
    return rows


def run_jobs(jobs, processes: int) -> list[dict]:
    rows: list[dict] = []
    if processes == 1:
        for j in jobs:
            rows.extend(job(j))
        return rows
    with ProcessPoolExecutor(max_workers=processes) as pool:
        for part in pool.map(job, jobs):
            rows.extend(part)
    return rows

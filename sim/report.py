"""Aggregate dive records into the summary and the depth sweep."""

import csv
from collections import defaultdict
from pathlib import Path

RARITY = ["common", "uncommon", "rare", "epic", "legendary"]


def percentile(values: list, p: int):
    """Nearest-rank percentile."""
    if not values:
        return 0
    v = sorted(values)
    k = max(0, min(len(v) - 1, (p * len(v) + 99) // 100 - 1))
    return v[k]


def mean(values: list) -> float:
    return sum(values) / len(values) if values else 0.0


def summarize(rows: list[dict], keys: tuple[str, ...]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    out = []
    for key, rs in groups.items():
        dives = len(rs)
        sessions = defaultdict(int)
        for r in rs:
            sessions[r["session"]] += r["random_actions"]
        banked = sum(r["banked"] for r in rs)
        random_total = sum(r["random_actions"] for r in rs)
        tiers = [sum(r.get(f"banked_t{t}", 0) for r in rs) for t in range(5)]
        row = dict(zip(keys, key))
        row.update(
            dives=dives,
            loss_rate=100 * sum(r["outcome"] == "loss" for r in rs) / dives,
            timeouts=sum(r["outcome"] == "timeout" for r in rs),
            depth_mean=mean([r["max_depth"] for r in rs]),
            depth_p50=percentile([r["max_depth"] for r in rs], 50),
            depth_p90=percentile([r["max_depth"] for r in rs], 90),
            banked_per_dive=banked / dives,
            rare_plus_per_dive=sum(tiers[2:]) / dives,
            caught_per_dive=mean([r["caught"] for r in rs]),
            lost_carry_per_dive=mean([r["lost_carry"] for r in rs]),
            chain_p50=percentile([r["max_chain"] for r in rs], 50),
            chain_p90=percentile([r["max_chain"] for r in rs], 90),
            turns_per_dive=mean([r["turns"] for r in rs]),
            random_per_dive=random_total / dives,
            random_per_session=mean(list(sessions.values())),
            banked_per_100_random=100 * banked / random_total if random_total else 0.0,
            level_end=mean([r["avg_level_end"] for r in rs]),
        )
        for t, name in enumerate(RARITY):
            row[f"mix_{name}"] = 100 * tiers[t] / banked if banked else 0.0
        out.append(row)
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})


def table(rows: list[dict], columns: list[tuple[str, str, str]]) -> str:
    """columns: (key, header, format)."""
    cells = [[h for _, h, _ in columns]]
    for r in rows:
        cells.append([format(r[k], f) for k, _, f in columns])
    widths = [max(len(row[i]) for row in cells) for i in range(len(columns))]
    lines = []
    for n, row in enumerate(cells):
        lines.append("  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(row, widths))))
        if n == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


SUMMARY_COLUMNS = [
    ("location", "loc", "d"),
    ("strategy", "strategy", ""),
    ("team", "team", ""),
    ("loss_rate", "loss%", ".1f"),
    ("depth_mean", "depth", ".1f"),
    ("depth_p90", "d.p90", "d"),
    ("banked_per_dive", "bank/dive", ".2f"),
    ("rare_plus_per_dive", "rare+/dive", ".2f"),
    ("chain_p50", "chain.p50", "d"),
    ("chain_p90", "chain.p90", "d"),
    ("turns_per_dive", "turns", ".1f"),
    ("random_per_dive", "rand/dive", ".1f"),
    ("random_per_session", "rand/sess", ".0f"),
    ("banked_per_100_random", "bank/100r", ".2f"),
    ("level_end", "lvl", ".1f"),
]

MIX_COLUMNS = [("location", "loc", "d"), ("strategy", "strategy", ""), ("team", "team", "")] + [
    (f"mix_{n}", n[:5] + "%", ".1f") for n in RARITY
]

SWEEP_COLUMNS = [
    ("location", "loc", "d"),
    ("team", "team", ""),
    ("strategy", "target", ""),
    ("loss_rate", "loss%", ".1f"),
    ("banked_per_dive", "bank/dive", ".2f"),
    ("rare_plus_per_dive", "rare+/dive", ".2f"),
    ("lost_carry_per_dive", "lost/dive", ".2f"),
    ("random_per_dive", "rand/dive", ".1f"),
    ("banked_per_100_random", "bank/100r", ".2f"),
]

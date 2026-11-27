"""The cost record: one JSON line per posting, and the report built from it.

Each line has what the test network charged (in test coins, worth nothing),
the measured gas, and what the same posting would have cost on Base's real
network at that moment, in wei and micro-dollars. From the arrival times of
the commitments, the report also projects what every posting mode would
cost for the same play, and how that cost is shared as more people play.
"""

import json
import threading
from pathlib import Path

# Posting periods compared in the projection, in seconds. A Base block is 2 s.
PROJECTIONS = (("Every block (2 s)", 2), ("Every 12 s", 12), ("Every 5 min", 300), ("Every hour", 3600))
PLAYERS = (1, 10, 100, 1000)
SESSION_GAP = 600  # seconds without a commitment that end a session of play
HOURS_PER_MONTH = 730


class CostRecord:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def add(self, network: str, mode: str, posting: dict, arrivals: list[int], real: dict | None) -> dict:
        row = {
            "time": posting["block_time"],
            "network": network,
            "mode": mode,
            "tx": posting["tx"],
            "block": posting["block"],
            "commitments": len(arrivals),
            "arrivals": sorted(arrivals),
            "gas_used": posting["gas_used"],
            "gas_price_wei": posting["gas_price_wei"],
            "l2_fee_wei": posting["l2_fee_wei"],
            "l1_fee_wei": posting["l1_fee_wei"],
            "fee_wei": posting["fee_wei"],
            "real": real,
        }
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps(row, sort_keys=True) + "\n")
        return row

    def rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]


def play_seconds(times: list[int]) -> int:
    """Time spent playing: commitments closer than SESSION_GAP belong to one
    session; each session counts from its first commitment to its last, plus
    a minute so a one-action session isn't free."""
    if not times:
        return 0
    times = sorted(times)
    total, start, last = 0, times[0], times[0]
    for t in times[1:]:
        if t - last > SESSION_GAP:
            total += last - start + 60
            start = t
        last = t
    return total + last - start + 60


def _median(values: list[int]) -> int:
    values = sorted(values)
    return values[len(values) // 2] if values else 0


def report(rows: list[dict], hosting_usd_micro_month: int = 0, explorer: str = "") -> dict:
    priced = [r for r in rows if isinstance(r.get("real"), dict) and "fee_usd_micro" in r["real"]]
    arrivals = sorted(t for r in rows for t in r["arrivals"])
    seconds = play_seconds(arrivals)
    commitments = sum(r["commitments"] for r in rows)
    real_total = sum(r["real"]["fee_usd_micro"] for r in priced)
    # Today's price for one posting: the median of the last 20 priced ones.
    per_posting = _median([r["real"]["fee_usd_micro"] for r in priced[-20:]])
    waits = [r["time"] - a for r in rows if r["mode"] != "receipts" for a in r["arrivals"]]

    projections = []
    for name, period in PROJECTIONS:
        postings = len({t // period for t in arrivals})
        ceiling_hour = 3600 // period * per_posting  # every slot posted
        # A short session would otherwise extrapolate to more postings an hour than there are slots.
        per_hour_one = min(postings * 3600 * per_posting // seconds, ceiling_hour) if seconds else 0
        shared = []
        for n in PLAYERS:
            # n players like you: n times your postings, but never more than one per slot.
            hour = min(n * per_hour_one, ceiling_hour) if per_hour_one else 0
            shared.append({"players": n, "per_player_hour_usd_micro": hour // n})
        projections.append({
            "name": name,
            "period_s": period,
            "postings": postings,
            "per_hour_usd_micro": per_hour_one,
            "always_on_month_usd_micro": ceiling_hour * HOURS_PER_MONTH,
            "shared": shared,
        })

    recent = [
        {"time": r["time"], "mode": r["mode"], "commitments": r["commitments"], "gas_used": r["gas_used"],
         "test_fee_wei": r["fee_wei"], "real_usd_micro": (r["real"] or {}).get("fee_usd_micro"),
         "tx": r["tx"], "url": f"{explorer}/tx/{r['tx']}" if explorer else ""}
        for r in rows[-25:]
    ][::-1]

    return {
        "postings": len(rows),
        "commitments": commitments,
        "play_seconds": seconds,
        "first": rows[0]["time"] if rows else None,
        "last": rows[-1]["time"] if rows else None,
        "modes": sorted({r["mode"] for r in rows}),
        "test_fee_wei": sum(r["fee_wei"] for r in rows),
        "gas_per_posting": _median([r["gas_used"] for r in rows]),
        "real": {
            "total_usd_micro": real_total,
            "per_posting_usd_micro": per_posting,
            "per_commitment_usd_micro": real_total // commitments if commitments else 0,
            "per_play_hour_usd_micro": real_total * 3600 // seconds if seconds else 0,
            "eth_usd_e8": priced[-1]["real"]["eth_usd_e8"] if priced else None,
            "gas_price_wei": priced[-1]["real"]["gas_price_wei"] if priced else None,
        },
        "wait_s": {"median": _median(waits), "max": max(waits) if waits else 0},
        "hosting_usd_micro_month": hosting_usd_micro_month,
        "projections": projections,
        "recent": recent,
    }


def usd(micro: int | None) -> str:
    """Micro-dollars as text, with enough places for fractions of a cent."""
    if micro is None:
        return "?"
    if micro == 0:
        return "$0"
    if micro >= 10_000_000:
        return f"${micro / 1e6:,.0f}"
    if micro >= 10_000:
        return f"${micro / 1e6:,.2f}"
    return f"${micro / 1e6:.6f}".rstrip("0")

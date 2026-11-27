"""drand quicknet: a public round every 3 seconds, signed by the League of
Entropy. A round's 32-byte randomness is SHA-256 of its signature.

We check that relation on every round. Checking the BLS signature itself
needs a pairing library, so it's left to a later verifier; every signature is
kept in the cache so that check can still be made.
"""

import hashlib
import json
import threading
import time
from pathlib import Path

from . import net

CHAIN_HASH = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"
GENESIS = 1692803367
PERIOD = 3
BASE_URL = "https://api.drand.sh"


def round_time(r: int) -> int:
    """The unix time at which round r is published."""
    if r < 1:
        raise ValueError("drand rounds start at 1")
    return GENESIS + (r - 1) * PERIOD


def first_round_at_or_after(t: int) -> int:
    """The first round published at or after unix time t."""
    if t <= GENESIS:
        return 1
    return -(-(t - GENESIS) // PERIOD) + 1


def latest_round_at(t: int) -> int:
    """The newest round published at or before unix time t."""
    return (t - GENESIS) // PERIOD + 1


def check(r: int, beacon: dict) -> bytes:
    """The round's 32-byte randomness, after checking it matches the signature."""
    if beacon.get("round") != r:
        raise ValueError(f"drand returned round {beacon.get('round')} for {r}")
    sig = bytes.fromhex(beacon["signature"])
    randomness = bytes.fromhex(beacon["randomness"])
    if hashlib.sha256(sig).digest() != randomness or len(randomness) != 32:
        raise ValueError(f"drand round {r}: randomness isn't SHA-256 of the signature")
    return randomness


def fetch(r: int) -> dict:
    return net.get_json(f"{BASE_URL}/{CHAIN_HASH}/public/{r}")


class Drand:
    """A DiceSource over quicknet with an on-disk cache, so replays never need
    the network. value() waits for a round that's due within a few seconds."""

    def __init__(self, cache: Path | None = None, fetcher=fetch, clock=time.time, sleep=time.sleep):
        self.cache_path = cache
        self.fetcher = fetcher
        self.clock = clock
        self.sleep = sleep
        self.lock = threading.Lock()
        self.rounds: dict[int, dict] = {}
        if cache is not None and cache.exists():
            for line in cache.read_text().splitlines():
                if line.strip():
                    b = json.loads(line)
                    check(b["round"], b)
                    self.rounds[b["round"]] = b

    def beacon(self, r: int) -> dict:
        with self.lock:
            if r in self.rounds:
                return self.rounds[r]
        wait = round_time(r) - self.clock()
        if wait > 30:
            raise ValueError(f"drand round {r} isn't due for {wait:.0f} s")
        if wait > 0:
            self.sleep(wait)
        last = None
        for attempt in range(20):
            try:
                b = self.fetcher(r)
                check(r, b)
                break
            except Exception as e:  # not published yet, or a network blip
                last = e
                self.sleep(0.5 + 0.25 * attempt)
        else:
            raise RuntimeError(f"couldn't fetch drand round {r}: {last}")
        b = {"round": r, "randomness": b["randomness"], "signature": b["signature"]}
        with self.lock:
            self.rounds[r] = b
            if self.cache_path is not None:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                with self.cache_path.open("a") as f:
                    f.write(json.dumps(b, sort_keys=True) + "\n")
        return b

    def value(self, round_: int) -> bytes:
        return check(round_, self.beacon(round_))

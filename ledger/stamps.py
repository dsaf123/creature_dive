"""Timestamped public dice for a save, and checking them.

A random action's commitment is SHA-256 of the canonical JSON of its entry
without the dice round: {"index", "prev_hash", "action"}. prev_hash chains
back to the save's genesis, which names the ruleset and the account seed,
so commitments form one linear chain per save.

Once the relay has timestamped the commitment at time t, the action's dice
round is assigned, never chosen: the first drand round published at or after
t + k. The stamps (one per random action, plus one for the genesis) are kept
beside the save in <save>.stamps.json.
"""

import os
import threading
import time
from pathlib import Path

from engine import canonical
from engine.actions import action_obj
from engine.errors import LogError

from . import drand, merkle
from .relay import check_receipt


def commitment(index: int, prev_hash: str, action) -> str:
    return canonical.hash_obj({"index": index, "prev_hash": prev_hash, "action": action_obj(action)})


def stamps_path(save_path: Path) -> Path:
    return save_path.with_name(save_path.stem + ".stamps.json")


def dice_round(time: int, k: int) -> int:
    return drand.first_round_at_or_after(time + k)


# The smallest safe k for each way of timestamping. A block's time can trail
# the moment its posting was sent by up to a block (2 s on Base), so a round
# k = 1 s after it might already be public. A receipt's time is the second
# the relay signed it, so the round 1 s later can't be out yet.
MIN_K = {"block": 2, "interval": 2, "receipts": 1}


def schedule_of(k) -> tuple[tuple[int, int], ...]:
    """The k schedule: ((from_time, k), ...), sorted by time, starting at 0.

    k is the margin between a timestamp and its dice round. It's fixed by the
    timestamp's own time, never chosen per stamp: a free choice would let
    whoever writes the stamp wait for two rounds and keep the better dice.
    Lowering k adds an entry from a future time, so stamps made before it
    keep their old k and still check. A plain integer is one k for all time.
    """
    if type(k) is int:
        k = [{"from": 0, "k": k}]
    out = tuple((e["from"], e["k"]) for e in k)
    if not out or out[0][0] != 0 or any(a[0] >= b[0] for a, b in zip(out, out[1:])):
        raise ValueError("the k schedule starts at time 0 and its times rise")
    if any(type(t) is not int or type(v) is not int or v < 1 for t, v in out):
        raise ValueError("k schedule entries are integers, with k at least 1")
    return out


def k_at(schedule: tuple[tuple[int, int], ...], time: int) -> int:
    k = schedule[0][1]
    for start, v in schedule:
        if time >= start:
            k = v
    return k


class FixedRounds:
    """A RoundAssigner from stamps: index -> the round its stamp assigned."""

    def __init__(self, rounds: dict[int, int]):
        self.rounds = rounds

    def assign(self, entry_index: int) -> int:
        if entry_index not in self.rounds:
            raise LogError(f"random entry {entry_index} has no timestamp")
        return self.rounds[entry_index]


class PublicDice:
    """What a Session needs to play with public dice: drand, the relay, and k."""

    def __init__(self, relay, dice: drand.Drand, k, relays=()):
        self.relay = relay
        self.dice = dice
        self.relays = set(relays)  # earlier relay addresses whose receipts still count
        self.schedule = schedule_of(k)
        self.timing = threading.local()  # how long this thread's last stamp took (not saved)

    def stamp(self, index: int, prev_hash: str, action) -> dict:
        c = commitment(index, prev_hash, action)
        start = time.time()
        s = self.relay.timestamp(bytes.fromhex(c))
        k = k_at(self.schedule, s["time"])
        self.timing.last = {"asked": start, "posted": time.time()}
        return {"index": index, "dice_round": dice_round(s["time"], k), "k": k, **s}

    def stamp_genesis(self, genesis: str) -> dict:
        return self.relay.timestamp(bytes.fromhex(genesis))

    # What cli.savefile.Session asks of it, so that module never imports ledger/.
    def has_stamps(self, path: Path) -> bool:
        return stamps_path(path).exists()

    def load_stamps(self, path: Path) -> dict:
        return load(path)

    def write_stamps(self, path: Path, data: dict) -> None:
        write(path, data)

    def rounds(self, data: dict) -> "FixedRounds":
        return rounds_of(data)

    def check(self, data: dict, log, genesis: str) -> list[str]:
        relay = getattr(self.relay, "address", None)
        relays = self.relays | {relay} if relay else None
        return check(data, log, genesis, self.schedule, relays=relays)


def load(path: Path) -> dict:
    p = stamps_path(path)
    if not p.exists():
        return {}
    return canonical.parse(p.read_text())


def write(path: Path, data: dict) -> None:
    p = stamps_path(path)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(canonical.encode(data) + b"\n")
    os.replace(tmp, p)


def rounds_of(data: dict) -> FixedRounds:
    return FixedRounds({s["index"]: s["dice_round"] for s in data.get("stamps", [])})


def check(data: dict, log, genesis: str, k, chain=None, relays: set[str] | None = None) -> list[str]:
    """Problems with a save's stamps (empty when all is well).

    Offline it checks that every random entry has a stamp whose commitment
    matches the entry, whose dice round is the one assigned from its time
    (with the k the schedule sets for that time), and
    whose proof holds: a Merkle path to the posted root, or a relay
    signature. With `chain` (a ledger.chain.Chain) it also reads each posting
    back from the test network and checks its bytes and block time. With
    `relays`, a receipt must be signed by one of those relay addresses.
    """
    schedule = schedule_of(k) if type(k) is not tuple else k
    problems = []
    by_index = {s["index"]: s for s in data.get("stamps", [])}
    g = data.get("genesis")
    if not g or g.get("commitment") != genesis:
        problems.append("the genesis isn't timestamped")
    first_time = g["time"] if g else None
    for entry in log:
        s = by_index.pop(entry.index, None)
        if entry.dice_round is None:
            if s is not None:
                problems.append(f"entry {entry.index} isn't random but has a stamp")
            continue
        if s is None:
            problems.append(f"entry {entry.index} has no stamp")
            continue
        if s["commitment"] != commitment(entry.index, entry.prev_hash, entry.action):
            problems.append(f"entry {entry.index}: the stamp is for another commitment")
        want = k_at(schedule, s["time"])
        if s.get("k") != want:
            problems.append(f"entry {entry.index}: stamped with k = {s.get('k')}, not {want}")
        elif want < MIN_K.get(s["mode"], max(MIN_K.values())):
            problems.append(f"entry {entry.index}: k = {want} is too small for {s['mode']} timestamps")
        if s["dice_round"] != dice_round(s["time"], want) or entry.dice_round != s["dice_round"]:
            problems.append(f"entry {entry.index}: the dice round isn't the one assigned by its timestamp")
        if first_time is not None and s["time"] < first_time:
            problems.append(f"entry {entry.index} is timestamped before the save began")
        problems += [f"entry {entry.index}: {p}" for p in _proof_problems(s, chain, relays)]
    for index in by_index:
        problems.append(f"a stamp for entry {index}, which isn't in the log")
    if g:
        problems += [f"genesis: {p}" for p in _proof_problems(g, chain, relays)]
    return problems


def _proof_problems(s: dict, chain, relays: set[str] | None = None) -> list[str]:
    c = bytes.fromhex(s["commitment"])
    if s["mode"] == "receipts":
        if relays is not None and s["relay"] not in relays:
            return [f"the receipt is signed by {s['relay']}, not this game's relay"]
        if not check_receipt(s, s["relay"]):
            return ["the relay's receipt doesn't check out"]
        return []
    if not merkle.verify(c, s["proof"], bytes.fromhex(s["root"])):
        return ["the Merkle proof doesn't reach the posted root"]
    if chain is None:
        return []
    tx = chain.call("eth_getTransactionByHash", s["tx"])
    if tx is None:
        return [f"posting {s['tx']} isn't on {chain.network}"]
    if tx["input"][2:] != (b"cdv1" + bytes.fromhex(s["root"])).hex():
        return [f"posting {s['tx']} doesn't carry the root"]
    block = chain.block(int(tx["blockNumber"], 16))
    if int(block["timestamp"], 16) != s["time"]:
        return [f"posting {s['tx']} landed at another time"]
    return []

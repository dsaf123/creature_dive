"""The relay: gathers commitments and timestamps them on the ledger.

Three modes, so their costs can be compared (docs/proposals/anchoring-cost.md):

- "block" (the decided rule until 2026-11-27): post as soon as anything is
  waiting, one posting in flight at a time, so at most one root per block.
  A commitment's time is the block's timestamp.
- "interval": post every `interval` seconds when anything is waiting. Same
  proof as "block", fewer postings, longer waits.
- "receipts" (option C; the owner chose it on 2026-11-27 so play feels
  quicker): the relay signs a receipt at once and appends it to its own
  hash-chained log, and posts that log's head every `window` seconds, at
  start-up and at shutdown. A commitment's time is the receipt's time, and
  the relay is trusted until the next posting.

Every posting is written to the cost record.
"""

import hashlib
import json
import threading
import time
from pathlib import Path

from eth_account import Account
from eth_account.messages import encode_defunct

from . import drand, merkle
from .costs import CostRecord

MODES = ("block", "interval", "receipts")


def receipt_hash(entry: dict) -> bytes:
    body = {k: entry[k] for k in ("seq", "prev", "commitment", "time", "latest_round")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).digest()


def check_receipt(entry: dict, relay_address: str) -> bool:
    """Whether a receipt is signed by the relay and its time fits its round."""
    h = receipt_hash(entry)
    if h.hex() != entry["entry"]:
        return False
    if drand.round_time(entry["latest_round"]) > entry["time"]:
        return False
    signer = Account.recover_message(encode_defunct(primitive=h), signature=bytes.fromhex(entry["signature"]))
    return signer == relay_address


class Relay:
    def __init__(
        self,
        poster,
        mode: str = "block",
        interval: int = 12,
        window: int = 3600,
        record: CostRecord | None = None,
        estimate=None,
        log_path: Path | None = None,
        clock=time.time,
    ):
        if mode not in MODES:
            raise ValueError(f"relay mode must be one of {MODES}")
        self.poster = poster
        self.mode = mode
        self.interval = interval
        self.window = window
        self.record = record
        self.estimate = estimate
        self.log_path = log_path
        self.clock = clock
        self.network = poster.chain.network
        self.cond = threading.Condition()
        self.pending: list[dict] = []
        self.receipts: list[dict] = []  # receipts mode: the relay's own log
        self.posted_upto = 0
        self.error: str | None = None
        self.post_lock = threading.Lock()  # one posting of the receipt log at a time
        self._load_log()
        threading.Thread(target=self._work, daemon=True).start()

    # ------------------------------------------------------------------ public

    def timestamp(self, commitment: bytes, timeout: float = 300) -> dict:
        """Timestamp a 32-byte commitment; blocks until it has a time."""
        if len(commitment) != 32:
            raise ValueError("a commitment is 32 bytes")
        if self.mode == "receipts":
            return self._receipt(commitment)
        slot = {"commitment": commitment, "arrived": int(self.clock()), "done": threading.Event()}
        with self.cond:
            self.pending.append(slot)
            self.cond.notify_all()
        if not slot["done"].wait(timeout):
            raise TimeoutError("the relay didn't post in time")
        if "error" in slot:
            raise RuntimeError(f"the relay couldn't post: {slot['error']}")
        return slot["stamp"]

    @property
    def address(self) -> str:
        return self.poster.address

    def flush(self) -> None:
        """Receipts mode: post the log's head now if any receipt isn't posted
        yet (at shutdown, so a stopped server doesn't leave them unposted)."""
        if self.mode != "receipts":
            return
        with self.cond:
            new = self.receipts[self.posted_upto :]
        if new:
            self._post_receipts(new)

    def status(self) -> dict:
        with self.cond:
            return {
                "mode": self.mode,
                "network": self.network,
                "address": self.poster.address,
                "waiting": len(self.pending) + len(self.receipts) - self.posted_upto,
                "error": self.error,
            }

    # ------------------------------------------------------------------ receipts mode

    def _load_log(self) -> None:
        if self.log_path is None or not self.log_path.exists():
            return
        for line in self.log_path.read_text().splitlines():
            row = json.loads(line)
            if row["kind"] == "receipt":
                self.receipts.append(row)
            elif row["kind"] == "posted":
                self.posted_upto = row["upto"]

    def _append_log(self, row: dict) -> None:
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a") as f:
                f.write(json.dumps(row, sort_keys=True) + "\n")

    def _receipt(self, commitment: bytes) -> dict:
        with self.cond:
            now = int(self.clock())
            entry = {
                "seq": len(self.receipts),
                "prev": self.receipts[-1]["entry"] if self.receipts else "00" * 32,
                "commitment": commitment.hex(),
                "time": now,
                "latest_round": drand.latest_round_at(now),
            }
            h = receipt_hash(entry)
            entry["entry"] = h.hex()
            entry["signature"] = self.poster.account.sign_message(encode_defunct(primitive=h)).signature.hex()
            entry["relay"] = self.poster.address
            self.receipts.append({"kind": "receipt", **entry})
            self._append_log({"kind": "receipt", **entry})
        return {"mode": "receipts", "network": self.network, **entry}

    # ------------------------------------------------------------------ the worker

    def _work(self) -> None:
        last_post = self.clock()
        if self.mode == "receipts" and len(self.receipts) > self.posted_upto:
            last_post -= self.window  # left unposted when the server last stopped: post them now
        while True:
            with self.cond:
                if self.mode == "block":
                    while not self.pending:
                        self.cond.wait()
                else:
                    period = self.interval if self.mode == "interval" else self.window
                    self.cond.wait(max(0.0, last_post + period - self.clock()))
                    if self.clock() < last_post + period:
                        continue
                    last_post = self.clock()
                batch, self.pending = self.pending, []
                new_receipts = self.receipts[self.posted_upto :] if self.mode == "receipts" else []
            try:
                if self.mode == "receipts":
                    if new_receipts:
                        self._post_receipts(new_receipts)
                elif batch:
                    self._post_batch(batch)
                self.error = None
            except Exception as e:  # keep serving; waiters get the error
                self.error = str(e)
                for slot in batch:
                    slot["error"] = str(e)
                    slot["done"].set()
                if self.mode == "block":
                    time.sleep(2)

    def _post_batch(self, batch: list[dict]) -> None:
        items = [s["commitment"] for s in batch]
        root = merkle.root(items)
        posting = self.poster.post(root)
        for i, slot in enumerate(batch):
            slot["stamp"] = {
                "mode": self.mode,
                "network": self.network,
                "commitment": slot["commitment"].hex(),
                "time": posting["block_time"],
                "tx": posting["tx"],
                "block": posting["block"],
                "root": root.hex(),
                "proof": merkle.proof(items, i),
            }
            slot["done"].set()
        self._note(posting, [s["arrived"] for s in batch])

    def _post_receipts(self, new: list[dict]) -> None:
        with self.post_lock:
            with self.cond:
                new = [r for r in new if r["seq"] >= self.posted_upto]
            if new:
                self._post_head(new)

    def _post_head(self, new: list[dict]) -> None:
        head = bytes.fromhex(new[-1]["entry"])
        posting = self.poster.post(head)
        upto = new[-1]["seq"] + 1
        with self.cond:
            self.posted_upto = upto
            self._append_log({"kind": "posted", "upto": upto, "head": head.hex(), "tx": posting["tx"],
                              "block": posting["block"], "block_time": posting["block_time"]})
        self._note(posting, [r["time"] for r in new])

    def _note(self, posting: dict, arrivals: list[int]) -> None:
        if self.record is None:
            return
        real = None
        if self.estimate is not None:
            try:
                real = self.estimate.estimate(posting["gas_used"], bytes.fromhex(posting["raw"]))
            except Exception as e:  # the record still has the measured gas
                real = {"error": str(e)}
        self.record.add(self.network, self.mode, posting, arrivals, real)

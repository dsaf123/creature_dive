"""Public dice: sources, round assignment and roll derivation.

A dice source maps a round number to 32 bytes. Each random action gets one
dice round. Every roll in that action is derived from
(seed, log_head, dice_value, label), so rolls never depend on each other or
on how many other rolls happened.
"""

import hashlib
from dataclasses import dataclass
from typing import Protocol

from .errors import EngineError, RangeError

U64 = 1 << 64


def u64_be(x: int) -> bytes:
    if type(x) is not int or not 0 <= x < U64:
        raise RangeError(f"not a u64: {x!r}")
    return x.to_bytes(8, "big")


def u32_be(x: int) -> bytes:
    if type(x) is not int or not 0 <= x < (1 << 32):
        raise RangeError(f"not a u32: {x!r}")
    return x.to_bytes(4, "big")


def account_seed(account_id: str) -> bytes:
    """seed = SHA256(utf8("account:" + account_id))."""
    return hashlib.sha256(("account:" + account_id).encode("utf-8")).digest()


class DiceSource(Protocol):
    def value(self, round_: int) -> bytes:
        """The 32-byte dice value for a round."""
        ...


class MockDice:
    """value(round) = SHA256(b"mock-dice" || u64_be(round))."""

    def value(self, round_: int) -> bytes:
        return hashlib.sha256(b"mock-dice" + u64_be(round_)).digest()


class RoundAssigner(Protocol):
    def assign(self, entry_index: int) -> int:
        """The dice round for the random action at this log index."""
        ...


class IndexRounds:
    """Prototype assignment: dice_round = entry index."""

    def assign(self, entry_index: int) -> int:
        return entry_index


@dataclass(frozen=True, slots=True)
class RollContext:
    """Everything a random action's rolls are derived from."""

    seed: bytes
    log_head: bytes
    dice_value: bytes

    def __post_init__(self) -> None:
        for name in ("seed", "log_head", "dice_value"):
            v = getattr(self, name)
            if type(v) is not bytes or len(v) != 32:
                raise RangeError(f"{name} must be 32 bytes")


def roll(ctx: RollContext, label: str, n: int) -> int:
    """A uniform integer in [0, n), by rejection sampling."""
    if type(n) is not int or not 1 <= n < U64:
        raise RangeError(f"roll bound out of range: {n!r}")
    limit = (U64 // n) * n
    prefix = ctx.seed + ctx.log_head + ctx.dice_value + label.encode("utf-8")
    counter = 0
    while True:
        h = hashlib.sha256(prefix + u32_be(counter)).digest()
        x = int.from_bytes(h[0:8], "big")
        if x < limit:
            return x % n
        counter += 1


class Roller:
    """Rolls for one action. It refuses to reuse a label within the action."""

    __slots__ = ("_ctx", "_used")

    def __init__(self, ctx: RollContext) -> None:
        self._ctx = ctx
        self._used: set[str] = set()

    def roll(self, label: str, n: int) -> int:
        if label in self._used:
            raise EngineError(f"roll label reused within an action: {label}")
        self._used.add(label)
        return roll(self._ctx, label, n)

    def chance(self, label: str, ppm_value: int) -> bool:
        """True with probability ppm_value / 1,000,000."""
        return self.roll(label, 1_000_000) < ppm_value

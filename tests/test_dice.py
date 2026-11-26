import hashlib
from collections import Counter

import pytest

from engine.dice import IndexRounds, MockDice, RollContext, Roller, account_seed, roll
from engine.errors import EngineError, RangeError


def ctx(tag: bytes = b"x") -> RollContext:
    h = lambda s: hashlib.sha256(tag + s).digest()
    return RollContext(seed=h(b"seed"), log_head=h(b"head"), dice_value=h(b"dice"))


def test_mock_dice():
    d = MockDice()
    assert d.value(5) == hashlib.sha256(b"mock-dice" + (5).to_bytes(8, "big")).digest()
    assert len(d.value(0)) == 32
    with pytest.raises(RangeError):
        d.value(-1)


def test_seed():
    assert account_seed("alice") == hashlib.sha256(b"account:alice").digest()


def test_index_rounds():
    assert IndexRounds().assign(17) == 17


def test_roll_matches_reference():
    c = ctx()
    label, n = "t1/player/accuracy", 1_000_000
    h = hashlib.sha256(c.seed + c.log_head + c.dice_value + label.encode() + (0).to_bytes(4, "big")).digest()
    x = int.from_bytes(h[:8], "big")
    limit = (2**64 // n) * n
    assert x < limit  # this input needs no rejection
    assert roll(c, label, n) == x % n


def test_roll_rejection_path():
    # With n just above 2^63, about half of all draws are rejected.
    n = 2**63 + 1
    results = {roll(ctx(bytes([i])), "r", n) for i in range(50)}
    assert all(0 <= r < n for r in results)


def test_roll_bounds():
    c = ctx()
    assert roll(c, "one", 1) == 0
    for bad in (0, 2**64, -1):
        with pytest.raises(RangeError):
            roll(c, "bad", bad)


def test_roll_roughly_uniform():
    c = ctx()
    counts = Counter(roll(c, f"u{i}", 6) for i in range(6000))
    assert set(counts) == set(range(6))
    assert all(850 < v < 1150 for v in counts.values())


def test_roller_refuses_reused_label():
    r = Roller(ctx())
    r.roll("a", 10)
    with pytest.raises(EngineError):
        r.roll("a", 10)


def test_context_needs_32_bytes():
    with pytest.raises(RangeError):
        RollContext(seed=b"short", log_head=bytes(32), dice_value=bytes(32))

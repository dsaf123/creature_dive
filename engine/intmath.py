"""Checked integer arithmetic.

Stored values live in [0, 2^32). Intermediate values live in [0, 2^63).
Every helper raises RangeError instead of wrapping, so a port to a
fixed-width language behaves exactly the same way.
"""

from .errors import RangeError

U32 = 1 << 32
I63 = 1 << 63
PPM = 1_000_000


def _int(x: object) -> int:
    if type(x) is not int:
        raise RangeError(f"expected an int, got {type(x).__name__}")
    return x


def wide(x: object) -> int:
    """Check that x is a valid intermediate value: 0 <= x < 2^63."""
    x = _int(x)
    if not 0 <= x < I63:
        raise RangeError(f"intermediate value out of range: {x}")
    return x


def u32(x: object) -> int:
    """Check that x is a valid stored value: 0 <= x < 2^32."""
    x = _int(x)
    if not 0 <= x < U32:
        raise RangeError(f"stored value out of range: {x}")
    return x


def add(a: int, b: int) -> int:
    return wide(wide(a) + wide(b))


def sub(a: int, b: int) -> int:
    """a - b. The result must not be negative."""
    return wide(wide(a) - wide(b))


def mul(a: int, b: int) -> int:
    return wide(wide(a) * wide(b))


def div(a: int, b: int) -> int:
    """Floor division a // b, with b > 0."""
    wide(a)
    if wide(b) == 0:
        raise RangeError("division by zero")
    return a // b


def mul_div(a: int, b: int, c: int) -> int:
    """(a * b) // c, with the product checked."""
    return div(mul(a, b), c)


def ppm(x: int, m: int) -> int:
    """Apply a ppm multiplier: x * m // 1_000_000."""
    return mul_div(x, m, PPM)

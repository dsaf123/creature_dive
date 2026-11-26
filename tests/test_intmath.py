import pytest

from engine import intmath as im
from engine.errors import RangeError


def test_bounds():
    assert im.u32(0) == 0
    assert im.u32(2**32 - 1) == 2**32 - 1
    for bad in (-1, 2**32, True, "1"):
        with pytest.raises(RangeError):
            im.u32(bad)
    assert im.wide(2**63 - 1) == 2**63 - 1
    with pytest.raises(RangeError):
        im.wide(2**63)


def test_arithmetic():
    assert im.add(2, 3) == 5
    assert im.sub(5, 3) == 2
    assert im.mul(6, 7) == 42
    assert im.div(7, 2) == 3
    assert im.mul_div(10, 3, 4) == 7
    assert im.ppm(1000, 1_500_000) == 1500
    assert im.ppm(3, 333_333) == 0


def test_errors():
    with pytest.raises(RangeError):
        im.sub(1, 2)
    with pytest.raises(RangeError):
        im.mul(2**32, 2**31)
    with pytest.raises(RangeError):
        im.div(1, 0)

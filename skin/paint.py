"""Small pixel-painting helpers shared by the sprite, town and landscape painters."""

import functools
import random

Pixel = tuple[int, int, int, int]
CLEAR: Pixel = (0, 0, 0, 0)

# 4x4 ordered dithering, so two colours blend without inventing a third.
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def blank(w: int, h: int, fill: Pixel = CLEAR) -> list[list[Pixel]]:
    return [[fill] * w for _ in range(h)]


@functools.cache
def _lattice(ix: int, iy: int, salt: int) -> float:
    return random.Random(f"creature_dive/noise/{salt}/{ix}/{iy}").random()


def value_noise(x: float, y: float, cell: float, salt: int) -> float:
    """Smooth noise in [0, 1): bilinear interpolation over a random lattice."""
    gx, gy = x / cell, y / cell
    ix, iy = int(gx // 1), int(gy // 1)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    top = _lattice(ix, iy, salt) * (1 - fx) + _lattice(ix + 1, iy, salt) * fx
    bottom = _lattice(ix, iy + 1, salt) * (1 - fx) + _lattice(ix + 1, iy + 1, salt) * fx
    return top * (1 - fy) + bottom * fy


def mix(a: Pixel, b: Pixel, t: float) -> Pixel:
    t = max(0.0, min(1.0, t))
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def dithered(a: Pixel, b: Pixel, t: float, x: int, y: int) -> Pixel:
    return b if t * 16 > BAYER[y % 4][x % 4] + 0.5 else a


def gradient(img, y0: int, y1: int, top: Pixel, bottom: Pixel, steps: int = 4) -> None:
    colours = [mix(top, bottom, k / steps) for k in range(steps + 1)]
    for y in range(max(0, y0), min(len(img), y1)):
        f = (y - y0) / max(1, y1 - y0 - 1) * steps
        k = min(steps - 1, int(f))
        for x in range(len(img[0])):
            img[y][x] = dithered(colours[k], colours[k + 1], f - k, x, y)

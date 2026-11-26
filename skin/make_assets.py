"""Generate the prototype skin: creature sprites, type icons and backgrounds.

    python -m skin.make_assets            # write skin/assets/
    python -m skin.make_assets --check    # exit 1 if the files on disk differ

Every image comes from the config (species id, type, rarity, base stats)
and a fixed text seed, so the same config always gives the same pixels.
This is presentation only: the engine never reads these files, and a
different skin can replace all of them without changing how anything plays.
"""

import argparse
import colorsys
import functools
import json
import math
import random
import sys
from pathlib import Path

from engine.config import Config, Species, parse_config

from . import png

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "assets"

SPRITE = 32
SCREEN_W, SCREEN_H = 240, 160

# Hue per type (0..1): Ember, Moss, Gale, Brine, Quartz, Spark.
TYPE_HUE = [0.035, 0.29, 0.48, 0.6, 0.78, 0.135]
TYPE_SAT = [0.85, 0.6, 0.45, 0.7, 0.45, 0.9]
TYPE_LIGHT = [0.55, 0.45, 0.62, 0.5, 0.6, 0.58]

Pixel = tuple[int, int, int, int]
CLEAR: Pixel = (0, 0, 0, 0)


def rgb(h: float, l: float, s: float, a: int = 255) -> Pixel:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return (round(r * 255), round(g * 255), round(b * 255), a)


def blank(w: int, h: int, fill: Pixel = CLEAR) -> list[list[Pixel]]:
    return [[fill] * w for _ in range(h)]


# ---------------------------------------------------------------------------
# Creature shapes. Every shape test takes (dx, y): dx is the distance from
# the vertical centre line, so every creature is mirror-symmetric.


def ellipse(ox: float, cy: float, rx: float, ry: float):
    return lambda dx, y: ((dx - ox) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0


def diamond(ox: float, cy: float, rx: float, ry: float):
    return lambda dx, y: abs(dx - ox) / rx + abs(y - cy) / ry <= 1.0


def triangle(ox: float, base_y: float, half_w: float, tip_y: float, tip_dx: float = 0.0):
    """A triangle with its base centred at (ox, base_y) and its tip at (ox + tip_dx, tip_y)."""

    def inside(dx, y):
        lo, hi = sorted((base_y, tip_y))
        if not lo <= y <= hi:
            return False
        t = (y - base_y) / (tip_y - base_y)  # 0 at the base, 1 at the tip
        centre = ox + tip_dx * t
        return abs(dx - centre) <= half_w * (1 - t) + 0.35

    return inside


def rect(ox: float, x_half: float, y0: float, y1: float):
    return lambda dx, y: abs(dx - ox) <= x_half and y0 <= y <= y1


class Body:
    """The measured parts of a creature, so features can attach to them."""

    def __init__(self, sp: Species, rng: random.Random):
        r = sp.rarity
        scale = 0.82 + 0.05 * r + 0.1 * rng.random()
        bulk = sp.base.hp + sp.base.def_  # sturdy species are rounder
        self.rx = (5.6 + bulk / 70 + rng.random() * 1.2) * scale
        self.ry = (5.2 + bulk / 90 + rng.random() * 1.0) * scale
        self.cy = 22.0 - rng.random() * 1.5
        self.hr = (4.4 + rng.random() * 1.4) * scale
        self.hy = self.cy - self.ry - self.hr * 0.35
        self.top = self.hy - self.hr


def shape(sp: Species, rng: random.Random):
    b = Body(sp, rng)
    parts = []
    t = sp.type
    feet = True
    if t == 4:  # Quartz: angular
        parts += [diamond(0, b.cy, b.rx * 1.1, b.ry * 1.05), diamond(0, b.hy, b.hr * 1.15, b.hr * 1.1)]
    elif t == 3:  # Brine: a single rounded blob with fins, no feet
        b.hy = b.cy - b.ry * 0.45
        b.hr = b.rx * 0.8
        b.top = b.cy - b.ry * 1.25
        parts += [ellipse(0, b.cy, b.rx * 1.15, b.ry * 1.25)]
        feet = False
    else:
        parts += [ellipse(0, b.cy, b.rx, b.ry), ellipse(0, b.hy, b.hr, b.hr * 0.95)]

    if t == 0:  # Ember: a flame crest and pointed ears
        h = 4 + rng.random() * 3
        parts.append(triangle(0, b.top + 1.5, 1.8, b.top - h))
        parts.append(triangle(b.hr * 0.75, b.top + 2.5, 1.6, b.top - h * 0.6, tip_dx=0.8))
    elif t == 1:  # Moss: two leaves and a bumpy outline
        parts.append(ellipse(b.hr * 0.55, b.top - 1.2, 1.7, 3.2))
        for k in range(5):
            a = math.pi * (0.15 + 0.17 * k)
            parts.append(ellipse(math.cos(a) * b.rx * 0.95, b.cy + math.sin(a) * b.ry * 0.85 - b.ry * 0.25, 1.9, 1.9))
    elif t == 2:  # Gale: swept wings and ear tufts
        span = 5 + rng.random() * 3
        parts.append(triangle(b.rx * 0.7, b.cy + 1.5, 3.2, b.cy - b.ry - span * 0.6, tip_dx=b.rx * 0.4 + span))
        parts.append(triangle(b.hr * 0.6, b.top + 2, 1.4, b.top - 3, tip_dx=1.4))
    elif t == 3:  # Brine: dorsal fin, side fins, tail fin
        parts.append(triangle(0, b.top + 2, 2.6, b.top - 3.5 - rng.random() * 2))
        parts.append(ellipse(b.rx * 1.15, b.cy + 2, 2.4, 1.6))
        parts.append(triangle(1.8, b.cy + b.ry * 1.1, 2.0, b.cy + b.ry * 1.1 + 3.5, tip_dx=2.2))
    elif t == 4:  # Quartz: crystal spikes from the shoulders
        h = 5 + rng.random() * 3
        parts.append(diamond(b.rx * 0.65, b.cy - b.ry * 0.8 - h * 0.35, 1.6, h * 0.6))
        parts.append(diamond(0, b.top - 1.5, 1.3, 2.5))
    elif t == 5:  # Spark: zigzag antennae and bolt ears
        x = b.hr * 0.35
        y = b.top + 1
        for step in range(3):
            nx = x + (1.4 if step % 2 == 0 else -0.6)
            parts.append(rect((x + nx) / 2, abs(nx - x) / 2 + 0.5, y - 2.2, y))
            x, y = nx, y - 2
        parts.append(triangle(b.hr * 0.9, b.hy, 1.3, b.hy - 4, tip_dx=2))

    if feet:
        foot_y = b.cy + b.ry * (1.0 if t != 4 else 1.05)
        parts.append(rect(b.rx * 0.5, 1.4, foot_y - 2, foot_y + 1.6))

    mask = [[False] * SPRITE for _ in range(SPRITE)]
    for y in range(SPRITE):
        for x in range(SPRITE // 2):
            dx = 15.5 - x
            yy = y + 0.5
            if any(p(dx, yy) for p in parts):
                mask[y][x] = mask[y][SPRITE - 1 - x] = True
    # Keep one pixel free on every edge for the outline.
    for y in range(SPRITE):
        for x in range(SPRITE):
            if x in (0, SPRITE - 1) or y in (0, SPRITE - 1):
                mask[y][x] = False
    return b, mask


def palette(sp: Species, rng: random.Random, shiny: bool) -> dict:
    t = sp.type
    hue = TYPE_HUE[t] + (rng.random() - 0.5) * 0.06
    sat, light = TYPE_SAT[t], TYPE_LIGHT[t]
    if shiny:
        hue, sat, light = hue + 0.42, min(1.0, sat + 0.1), light + 0.05
    mark_hue = hue + (0.5 if rng.random() < 0.5 else 0.1)
    return {
        "base": rgb(hue, light, sat),
        "light": rgb(hue - 0.01, light + 0.16, sat),
        "dark": rgb(hue + 0.02, light - 0.17, sat),
        "outline": rgb(hue + 0.03, 0.13, 0.5),
        "belly": rgb(hue + 0.02, min(0.92, light + 0.28), sat * 0.55),
        "mark": rgb(mark_hue, light - 0.08, min(1.0, sat + 0.1)),
        "eye": (20, 18, 28, 255),
        "white": (250, 250, 245, 255),
        "gold": (255, 210, 70, 255),
    }


def sprite(sp: Species, shiny: bool) -> list[list[Pixel]]:
    rng = random.Random(f"creature_dive/sprite/{sp.id}")
    b, mask = shape(sp, rng)
    pal = palette(sp, rng, shiny)
    pattern = ["belly", "stripes", "spots", "mask"][int(rng.random() * 4)]
    fangs = sp.base.atk > sp.base.def_
    img = blank(SPRITE, SPRITE)

    def filled(x, y):
        return 0 <= x < SPRITE and 0 <= y < SPRITE and mask[y][x]

    for y in range(SPRITE):
        for x in range(SPRITE):
            if not mask[y][x]:
                continue
            dx, yy = abs(15.5 - x), y + 0.5
            c = pal["base"]
            in_body = ((dx / b.rx) ** 2 + ((yy - b.cy) / b.ry) ** 2) <= 1
            if pattern == "belly" and in_body and ((dx / (b.rx * 0.55)) ** 2 + ((yy - b.cy - 1) / (b.ry * 0.6)) ** 2) <= 1:
                c = pal["belly"]
            elif pattern == "stripes" and in_body and int(yy - b.cy + 20) % 4 == 0 and dx > b.rx * 0.25:
                c = pal["mark"]
            elif pattern == "spots" and in_body and (int(dx) * 7 + y * 3) % 11 == 0:
                c = pal["mark"]
            elif pattern == "mask" and abs(yy - b.hy) < 1.6 and dx < b.hr * 0.95:
                c = pal["mark"]
            if not filled(x, y - 1):
                c = pal["light"]
            elif not filled(x, y + 1) or not filled(x, y + 2):
                c = pal["dark"]
            img[y][x] = c

    # Eyes: 2x2, a highlight on the outer top pixel; rarer species get taller eyes.
    ey = int(b.hy - b.hr * 0.1)
    ex = max(1, int(b.hr * 0.45))
    tall = sp.rarity >= 2
    top_row = ey - (1 if tall else 0)
    for inner, outer in ((15 - ex, 14 - ex), (16 + ex, 17 + ex)):
        for yy in range(top_row, ey + 2):
            img[yy][inner] = img[yy][outer] = pal["eye"]
        img[top_row][outer] = pal["white"]
    # Mouth, with fangs for species that hit harder than they guard.
    my = ey + 3
    if my < SPRITE - 1 and mask[my][15]:
        img[my][15] = img[my][16] = pal["outline"]
        if fangs and my + 1 < SPRITE and mask[my + 1][14]:
            img[my + 1][14] = img[my + 1][17] = pal["white"]

    # A gold crown for epic and legendary species.
    if sp.rarity >= 3:
        top = next(y for y in range(SPRITE) if mask[y][15] or mask[y][16])
        for x, h in ((13, 2), (15, 3), (16, 3), (18, 2)):
            for k in range(h):
                y = top - 1 - k + (0 if sp.rarity == 4 else 1)
                if 0 < y < SPRITE:
                    img[y][x] = pal["gold"]
                    mask[y][x] = True

    # Outline every empty pixel that touches the creature.
    out = [row[:] for row in img]
    for y in range(SPRITE):
        for x in range(SPRITE):
            if mask[y][x]:
                continue
            if any(filled(x + ox, y + oy) for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out[y][x] = pal["outline"]

    if shiny:  # sparkles in two corners
        for cx, cy in ((3, 4), (27, 26)):
            for ox, oy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                if out[cy + oy][cx + ox][3] == 0:
                    out[cy + oy][cx + ox] = pal["white"] if (ox, oy) != (0, 0) else pal["gold"]
    return out


# ---------------------------------------------------------------------------
# Type icons: 8x8 bitmaps, in the type's colour with a dark outline.

TYPE_ICONS = [
    # Ember: flame
    ["...#....", "...##...", "..###...", "..####..", ".##.###.", ".#..###.", ".##.##..", "..###..."],
    # Moss: leaf
    [".....##.", "...####.", "..#####.", ".######.", ".#####..", ".####...", "..#.....", ".#......"],
    # Gale: swirl
    ["..####..", ".#....#.", "#..##..#", "#.#..#.#", "#.#.##.#", "#..#...#", ".#....#.", "..####.."],
    # Brine: drop
    ["...##...", "...##...", "..####..", "..####..", ".######.", ".######.", ".######.", "..####.."],
    # Quartz: gem
    ["..####..", ".#.##.#.", "########", ".######.", "..####..", "...##...", "........", "........"],
    # Spark: bolt
    ["....###.", "...###..", "..###...", ".######.", "...###..", "..###...", ".##.....", "#......."],
]


def type_icon(t: int) -> list[list[Pixel]]:
    fill = rgb(TYPE_HUE[t], TYPE_LIGHT[t], TYPE_SAT[t])
    edge = rgb(TYPE_HUE[t], 0.16, 0.5)
    img = blank(10, 10)
    bits = TYPE_ICONS[t]
    on = lambda x, y: 0 <= y < 8 and 0 <= x < 8 and bits[y][x] == "#"
    for y in range(10):
        for x in range(10):
            if on(x - 1, y - 1):
                img[y][x] = fill
            elif any(on(x - 1 + ox, y - 1 + oy) for ox in (-1, 0, 1) for oy in (-1, 0, 1)):
                img[y][x] = edge
    return img


# ---------------------------------------------------------------------------
# Backgrounds, 240x160, with 4x4 ordered dithering between colour bands.

BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


@functools.cache
def _lattice(ix: int, iy: int, salt: int) -> float:
    return random.Random(f"creature_dive/noise/{salt}/{ix}/{iy}").random()


def value_noise(x: int, y: int, cell: int, salt: int) -> float:
    """Smooth noise in [0, 1): bilinear interpolation over a random lattice."""
    gx, gy = x / cell, y / cell
    ix, iy = int(gx), int(gy)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    top = _lattice(ix, iy, salt) * (1 - fx) + _lattice(ix + 1, iy, salt) * fx
    bottom = _lattice(ix, iy + 1, salt) * (1 - fx) + _lattice(ix + 1, iy + 1, salt) * fx
    return top * (1 - fy) + bottom * fy


def mix(a: Pixel, b: Pixel, t: float) -> Pixel:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def dithered(a: Pixel, b: Pixel, t: float, x: int, y: int) -> Pixel:
    return b if t * 16 > BAYER[y % 4][x % 4] + 0.5 else a


def gradient(img, y0: int, y1: int, top: Pixel, bottom: Pixel, steps: int = 4) -> None:
    colours = [mix(top, bottom, k / steps) for k in range(steps + 1)]
    for y in range(y0, y1):
        f = (y - y0) / max(1, y1 - y0 - 1) * steps
        k = min(steps - 1, int(f))
        for x in range(len(img[0])):
            img[y][x] = dithered(colours[k], colours[k + 1], f - k, x, y)


def town() -> list[list[Pixel]]:
    rng = random.Random("creature_dive/bg/town")
    img = blank(SCREEN_W, SCREEN_H)
    gradient(img, 0, 96, (120, 170, 235, 255), (220, 235, 245, 255))
    # Clouds.
    for _ in range(5):
        cx, cy, w = int(rng.random() * 240), 10 + int(rng.random() * 40), 14 + int(rng.random() * 18)
        for y in range(cy - 5, cy + 5):
            for x in range(cx - w, cx + w):
                if 0 <= x < 240 and 0 <= y < 160 and ((x - cx) / w) ** 2 + ((y - cy) / 4.5) ** 2 <= 1:
                    img[y][x] = (250, 252, 255, 255) if y < cy + 2 else (225, 232, 245, 255)
    # Hills.
    for x in range(240):
        h1 = int(78 + 8 * math.sin(x / 23) + 4 * math.sin(x / 9 + 1))
        h2 = int(90 + 5 * math.sin(x / 31 + 2))
        for y in range(h1, 160):
            img[y][x] = (110, 160, 120, 255)
        for y in range(h2, 160):
            img[y][x] = (95, 170, 80, 255) if (x + y) % 7 else (80, 150, 70, 255)
    # A rock face with the cave mouth on the right.
    for y in range(40, 112):
        for x in range(168, 240):
            edge = 168 + int(14 * math.sin((y - 40) / 72 * math.pi)) + (y % 3)
            if x >= edge:
                img[y][x] = dithered((120, 108, 98, 255), (98, 86, 78, 255), ((x * 7 + y * 13) % 17) / 17, x, y)
    for y in range(66, 112):
        for x in range(186, 226):
            if ((x - 206) / 17) ** 2 + ((y - 112) / 44) ** 2 <= 1:
                img[y][x] = (24, 18, 26, 255) if ((x - 206) / 13) ** 2 + ((y - 112) / 38) ** 2 <= 1 else (60, 50, 50, 255)
    # A path to the cave.
    for y in range(112, 160):
        w = 10 + (y - 112) // 2
        cx = 206 - (y - 112) * 2
        for x in range(cx - w, cx + w):
            if 0 <= x < 240:
                img[y][x] = (200, 175, 120, 255) if (x + y) % 9 else (180, 155, 105, 255)
    # Houses.
    for hx, hy, roof in ((24, 98, (190, 70, 60, 255)), (78, 104, (70, 100, 170, 255)), (128, 96, (90, 140, 80, 255))):
        for y in range(hy, hy + 22):
            for x in range(hx, hx + 30):
                img[y][x] = (235, 225, 200, 255) if x not in (hx, hx + 29) and y != hy + 21 else (120, 100, 80, 255)
        for y in range(hy - 13, hy):
            k = y - (hy - 13)
            for x in range(hx - 3 + 15 - k - 2, hx + 15 + k + 3 - 1):
                if hx - 4 <= x < hx + 34:
                    img[y][x] = roof if y != hy - 1 else mix(roof, (0, 0, 0, 255), 0.35)
        for y in range(hy + 10, hy + 21):
            for x in range(hx + 12, hx + 18):
                img[y][x] = (110, 75, 50, 255)
        for y in range(hy + 5, hy + 10):
            for x in list(range(hx + 4, hx + 9)) + list(range(hx + 21, hx + 26)):
                img[y][x] = (150, 200, 230, 255)
    return img


# Depth bands: 0, 1-3, 4-7, 8-15, 16-31, 32+ (the front end picks the band).
BANDS = [
    ((92, 74, 60, 255), (150, 210, 120, 255)),  # mossy entrance
    ((78, 70, 72, 255), (120, 200, 230, 255)),  # grey stone, blue crystals
    ((52, 60, 86, 255), (110, 240, 210, 255)),  # blue rock, teal glow
    ((60, 42, 78, 255), (230, 120, 240, 255)),  # violet depths
    ((70, 30, 34, 255), (255, 150, 70, 255)),  # ember-lit deep
    ((18, 22, 30, 255), (240, 230, 140, 255)),  # the abyss
]


def hue_shift(p: Pixel, amount: float) -> Pixel:
    h, l, s = colorsys.rgb_to_hls(p[0] / 255, p[1] / 255, p[2] / 255)
    r, g, b = colorsys.hls_to_rgb((h + amount) % 1.0, l, s)
    return (round(r * 255), round(g * 255), round(b * 255), p[3])


# Each location after the first gets its own hue: rock tinted toward it and
# crystals in a neighbouring colour. Ids without an entry get a hue spread by
# the golden ratio, so any number of modded locations still look distinct.
LOCATION_HUES = {1: 0.01, 2: 0.50}


def location_bands(location: int) -> list[tuple[Pixel, Pixel]]:
    """The rock and crystal colours of each depth band. Location 0 is the original cave."""
    if location == 0:
        return BANDS
    hue = LOCATION_HUES.get(location, (0.13 + location * 0.618034) % 1.0)
    out = []
    for wall, glow in BANDS:
        _, l, _ = colorsys.rgb_to_hls(wall[0] / 255, wall[1] / 255, wall[2] / 255)
        r, g, b = colorsys.hls_to_rgb(hue, l, 0.42)
        tinted = (round(r * 255), round(g * 255), round(b * 255), 255)
        out.append((tinted, hue_shift(glow, hue - colorsys.rgb_to_hls(*(c / 255 for c in glow[:3]))[0] + 0.08)))
    return out


def cave(band: int, battle: bool, location: int = 0) -> list[list[Pixel]]:
    rng = random.Random(f"creature_dive/bg/cave/{band}" if location == 0 else f"creature_dive/bg/cave/{location}/{band}")
    wall, glow = location_bands(location)[band]
    dark = mix(wall, (0, 0, 0, 255), 0.55)
    light = mix(wall, (255, 255, 255, 255), 0.12)
    img = blank(SCREEN_W, SCREEN_H)
    mid = mix(wall, dark, 0.5)
    tones = [light, wall, mid, dark]
    for y in range(SCREEN_H):
        for x in range(SCREEN_W):
            rock = value_noise(x, y, 18, band) * 0.6 + value_noise(x, y, 7, band + 50) * 0.4
            shade = 0.35 * abs(x - 120) / 120 + (0.3 if y < 26 else 0) + (rock - 0.5) * 1.4 + 0.3
            shade = max(0.0, min(0.999, shade)) * 3
            k = int(shade)
            img[y][x] = dithered(tones[k], tones[min(3, k + 1)], (shade - k) * 0.6 if shade - k > 0.7 else 0, x, y)
    floor_y = 82 if battle else 104
    for y in range(floor_y, SCREEN_H):
        for x in range(SCREEN_W):
            t = (y - floor_y) / 56
            base = mix(wall, light, 0.3) if y == floor_y else mix(wall, dark, 0.15 + 0.5 * t)
            img[y][x] = base if value_noise(x, y, 5, band + 99) < 0.78 else mid
    # Stalactites.
    x = 0
    while x < SCREEN_W:
        w, h = 4 + int(rng.random() * 8), 8 + int(rng.random() * 26)
        for k in range(h):
            half = w * (1 - k / h) / 2
            for xx in range(int(x + w / 2 - half), int(x + w / 2 + half) + 1):
                if 0 <= xx < SCREEN_W:
                    img[k][xx] = dark if xx < x + w / 2 else mix(dark, wall, 0.5)
        x += w + int(rng.random() * 10)
    # Glowing crystals in the walls.
    for _ in range(9 + band * 2):
        cx, cy = int(rng.random() * 236) + 2, 30 + int(rng.random() * 100)
        h = 3 + int(rng.random() * 5)
        for k in range(h):
            for xx in (cx, cx + 1) if k < h - 1 else (cx,):
                if cy - k >= 0:
                    img[cy - k][xx] = glow if xx == cx else mix(glow, (255, 255, 255, 255), 0.4)
        for ox, oy in ((-1, 0), (2, 0), (0, 1), (1, 1)):
            if 0 <= cx + ox < SCREEN_W and cy + oy < SCREEN_H:
                img[cy + oy][cx + ox] = mix(img[cy + oy][cx + ox], glow, 0.45)
    if battle:  # two platforms: the wild one up right, yours down left
        for pcx, pcy, rx, ry in ((176, 64, 40, 9), (64, 104, 50, 10)):
            for y in range(pcy - ry, pcy + ry + 1):
                for x in range(pcx - rx, pcx + rx + 1):
                    d = ((x - pcx) / rx) ** 2 + ((y - pcy) / ry) ** 2
                    if d <= 1:
                        img[y][x] = mix(glow, wall, 0.55) if d > 0.72 else mix(glow, wall, 0.72)
    return img


# ---------------------------------------------------------------------------


def build(config: Config) -> dict[str, list[list[Pixel]]]:
    images = {}
    for sp in config.species:
        images[f"species/{sp.id}.png"] = sprite(sp, shiny=False)
        images[f"species/{sp.id}_shiny.png"] = sprite(sp, shiny=True)
    for t in range(len(config.battle.type_chart_ppm)):
        images[f"types/{t}.png"] = type_icon(t % len(TYPE_ICONS))
    images["bg/town.png"] = town()
    for loc in config.locations:
        for band in range(len(BANDS)):
            images[f"bg/{loc.id}/cave_{band}.png"] = cave(band, battle=False, location=loc.id)
            images[f"bg/{loc.id}/battle_{band}.png"] = cave(band, battle=True, location=loc.id)
    return images


def manifest(config: Config) -> dict:
    return {
        "note": "Generated by python -m skin.make_assets. Presentation only.",
        "ruleset_hash": config.ruleset_hash,
        "sprite_size": SPRITE,
        "screen": [SCREEN_W, SCREEN_H],
        "depth_bands": [0, 1, 4, 8, 16, 32],
        "species": {str(sp.id): {"front": f"species/{sp.id}.png", "shiny": f"species/{sp.id}_shiny.png"} for sp in config.species},
        "types": {str(t): f"types/{t}.png" for t in range(len(config.battle.type_chart_ppm))},
        "locations": {
            str(loc.id): {"cave": [f"bg/{loc.id}/cave_{b}.png" for b in range(len(BANDS))],
                          "battle": [f"bg/{loc.id}/battle_{b}.png" for b in range(len(BANDS))]}
            for loc in config.locations
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m skin.make_assets", description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--check", action="store_true", help="compare with the files on disk instead of writing")
    args = ap.parse_args(argv)
    config = parse_config(args.config.read_text())
    images = build(config)
    man = json.dumps(manifest(config), indent=2, sort_keys=True) + "\n"
    if args.check:
        stale = [name for name, px in images.items() if not (args.out / name).exists() or png.decode((args.out / name).read_bytes()) != px]
        if not (args.out / "manifest.json").exists() or (args.out / "manifest.json").read_text() != man:
            stale.append("manifest.json")
        for name in stale:
            print(f"out of date: {name}")
        print("assets up to date" if not stale else "run python -m skin.make_assets to regenerate")
        return 1 if stale else 0
    for name, px in images.items():
        path = args.out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png.encode(px))
    (args.out / "manifest.json").write_text(man)
    print(f"wrote {len(images)} images to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

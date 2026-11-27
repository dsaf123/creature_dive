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
import json
import math
import random
import sys
from pathlib import Path

from engine.config import Config, Species, parse_config

from . import bodies, landscapes, png
from .paint import Pixel, blank, dithered, gradient, mix

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "assets"

SPRITE = 32
SCREEN_W, SCREEN_H = 240, 160

# Hue per type (0..1): Ember, Moss, Gale, Brine, Quartz, Spark.
TYPE_HUE = [0.035, 0.29, 0.48, 0.6, 0.78, 0.135]
TYPE_SAT = [0.85, 0.6, 0.45, 0.7, 0.45, 0.9]
TYPE_LIGHT = [0.55, 0.45, 0.62, 0.5, 0.6, 0.58]



def rgb(h: float, l: float, s: float, a: int = 255) -> Pixel:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return (round(r * 255), round(g * 255), round(b * 255), a)


# ---------------------------------------------------------------------------
# Creature sprites: a side view from the species' body plan (skin/bodies.py),
# coloured from its type.

BODIES = bodies.load()
SHADED = ("body", "head", "neck", "tail", "leg", "ear", "wing", "shell", "skin")


def hls(hex_colour: str) -> tuple[float, float, float]:
    """'#rrggbb' as (hue, lightness, saturation), each 0..1."""
    h = hex_colour.lstrip("#")
    return colorsys.rgb_to_hls(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))


# Roles a species' "colors" in bodies.json may set, beyond its coat.
COLOUR_ROLES = ("mark", "light", "belly", "accent", "skin", "shell", "shellmark")


def palette(sp: Species, rng: random.Random, shiny: bool) -> dict:
    """Colours by role. A species with "colors" in bodies.json wears its real
    animal's coat (a brown chipmunk, a grey squirrel) and keeps its type
    colour as the accent; one without falls back to its type's colour."""
    t = sp.type
    look = body_of(sp).get("colors", {})
    jitter = (rng.random() - 0.5) * 0.06
    # Each species' shiny turns its hue by its own fixed amount, so shinies
    # don't all land on the same colour (most coats are browns).
    turn = 0.2 + rng.random() * 0.6 if "coat" in look else 0.42
    if "coat" in look:
        hue, light, sat = hls(look["coat"])
        accent_hue = TYPE_HUE[t]
    else:
        hue, sat, light = TYPE_HUE[t] + jitter, TYPE_SAT[t], TYPE_LIGHT[t]
        accent_hue = hue + 0.5
    if shiny:  # a new hue, and dark or dull coats brighten so the change shows
        hue, sat, light = hue + turn, max(0.55, min(1.0, sat + 0.1)), max(0.4, min(0.75, light + 0.05))
    base = rgb(hue, light, sat)
    pal = {
        "base": base,
        "hi": rgb(hue - 0.01, light + 0.16, sat),
        "lo": rgb(hue + 0.02, light - 0.15, sat),
        "far": rgb(hue + 0.02, light - 0.24, sat * 0.9),
        "outline": rgb(hue + 0.03, min(0.13, light * 0.45), 0.5),
        "belly": rgb(hue + 0.02, min(0.9, light + 0.26), sat * 0.55),
        "light": rgb(hue, 0.88, sat * 0.3),
        # Marks are dark on a light coat and light on a dark one.
        "mark": rgb(hue + 0.03, 0.2 if light >= 0.35 else light + 0.3, sat * 0.55),
        "accent": rgb(accent_hue, 0.6, min(1.0, TYPE_SAT[t] + 0.1)),
        "skin": rgb(hue + 0.04, light - 0.08, sat * 0.4),
        "shell": base,
        "shellmark": rgb(hue + 0.03, light - 0.25, sat),
        "horn": (226, 208, 168, 255),
        "beak": (236, 176, 58, 255),
        "red": (214, 62, 62, 255),
        "glow": (226, 255, 110, 255),
        "hay": (196, 186, 90, 255),
        "rock": (112, 108, 120, 255),
        "eye": (20, 18, 28, 255),
        "white": (250, 250, 245, 255),
        "gold": (255, 210, 70, 255),
    }
    for role in COLOUR_ROLES:
        if role in look:
            h, l, s = hls(look[role])
            if shiny and s > 0.08:  # greys, blacks and whites stay as they are
                h, s = h + turn, max(0.35, s)
            pal[role] = rgb(h, l, s)
    return pal


def body_of(sp: Species) -> dict:
    return BODIES.get(sp.id) or {"plan": bodies.FALLBACK[sp.type % len(bodies.FALLBACK)]}


def sprite(sp: Species, shiny: bool) -> list[list[Pixel]]:
    rng = random.Random(f"creature_dive/sprite/{sp.id}")
    canvas = bodies.draw(body_of(sp)["plan"], body_of(sp))
    part = canvas.part
    pal = palette(sp, rng, shiny)
    img = blank(SPRITE, SPRITE)

    def filled(x, y):
        return 0 <= x < SPRITE and 0 <= y < SPRITE and part[y][x] is not None

    for y in range(SPRITE):
        for x in range(SPRITE):
            p = part[y][x]
            if p is None:
                continue
            c = pal["base"] if p in SHADED else pal[p]
            if p in ("skin", "shell"):
                c = pal[p]
            if p in SHADED:  # light from above
                if not filled(x, y - 1):
                    c = pal["hi"] if p not in ("skin",) else c
                elif not filled(x, y + 1):
                    c = pal["lo"]
            img[y][x] = c

    if canvas.eye is not None:
        ex, ey, size = canvas.eye
        for yy in range(ey, ey + 2):
            for xx in range(ex, ex + size):
                if 0 < xx < SPRITE - 1 and 0 < yy < SPRITE - 1:
                    img[yy][xx] = pal["eye"]
        img[ey][ex] = pal["white"] if size > 1 else img[ey][ex]

    # Epic and legendary species carry a gold star in the corner.
    if sp.rarity >= 3:
        cx, cy = 27, 4
        arms = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)) + (((2, 0), (-2, 0), (0, 2), (0, -2)) if sp.rarity == 4 else ())
        for ox, oy in arms:
            if part[cy + oy][cx + ox] is None:
                img[cy + oy][cx + ox] = pal["gold"]

    # Outline every empty pixel that touches the creature.
    out = [row[:] for row in img]
    for y in range(SPRITE):
        for x in range(SPRITE):
            if filled(x, y):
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
# Trainers: one figure per location (trainers have no id of their own), drawn
# at 16x16 and doubled. The coat takes the location's home colour.

TRAINER = [
    "................",
    ".....HHHHHH.....",
    "...hhhhhhhhhh...",
    "......SSSS......",
    "......SESS......",
    "......SSSS......",
    ".......SS.......",
    ".....CCCCCC.....",
    "....CCCCCCCC....",
    "....CCKCCKCC....",
    "....SCCCCCCS....",
    ".....BBBBBB.....",
    ".....PP..PP.....",
    ".....PP..PP.....",
    ".....PP..PP.....",
    "....KKK..KKK....",
]
# Per location: coat hue (its home type's), and how wide the hat brim is.
TRAINER_STYLE = [(0.29, 10), (0.135, 14), (0.6, 12), (0.78, 8), (0.035, 14), (0.48, 10)]


def trainer_sprite(location: int) -> list[list[Pixel]]:
    hue, brim = TRAINER_STYLE[location % len(TRAINER_STYLE)]
    colours = {
        "H": rgb(hue, 0.28, 0.35), "h": rgb(hue, 0.22, 0.35), "S": (236, 196, 160, 255), "E": (30, 24, 30, 255),
        "C": rgb(hue, 0.42, 0.55), "K": rgb(hue, 0.2, 0.3), "B": (90, 64, 40, 255), "P": (70, 70, 96, 255),
    }
    rows = [list(r) for r in TRAINER]
    lo = 8 - brim // 2
    rows[2] = ["h" if lo <= x < lo + brim else "." for x in range(16)]
    small = [[colours.get(ch, (0, 0, 0, 0)) for ch in row] for row in rows]
    figure = [[px[3] for px in row] for row in small]  # read before the outline is added
    on = lambda x, y: 0 <= x < 16 and 0 <= y < 16 and figure[y][x]
    outline = (24, 20, 28, 255)
    for y in range(16):
        for x in range(16):
            if not on(x, y) and any(on(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                small[y][x] = outline
    return [[small[y // 2][x // 2] for x in range(32)] for y in range(32)]


# Items: an icon per effect, tinted by how strong the item is.
ITEM_ICONS = {
    "heal": ["...##...", "..####..", ".######.", ".######.", "..####..", "...##...", "...#....", "..#....."],
    "revive": ["..####..", "...##...", "..####..", ".######.", ".##..##.", ".######.", ".######.", "..####.."],
    "charges": ["...#....", "...##...", "..####..", "..####..", ".######.", ".######.", "..####..", "...##..."],
    "cure": ["......##", ".....##.", "....##..", "...##...", "..##.#..", ".##.....", "##......", "#......."],
}
ITEM_HUE = {"heal": 0.33, "revive": 0.12, "charges": 0.57, "cure": 0.08}


def item_icon(kind) -> list[list[Pixel]]:
    light = 0.62 - 0.3 * kind.amount_ppm / 1_000_000 if kind.effect in ("heal", "charges") else 0.5
    fill = rgb(ITEM_HUE[kind.effect], light, 0.7)
    edge = rgb(ITEM_HUE[kind.effect], 0.14, 0.5)
    img = blank(10, 10)
    bits = ITEM_ICONS[kind.effect]
    on = lambda x, y: 0 <= y < 8 and 0 <= x < 8 and bits[y][x] == "#"
    for y in range(10):
        for x in range(10):
            if on(x - 1, y - 1):
                img[y][x] = fill
            elif any(on(x - 1 + ox, y - 1 + oy) for ox in (-1, 0, 1) for oy in (-1, 0, 1)):
                img[y][x] = edge
    return img


# ---------------------------------------------------------------------------
# Backgrounds, 240x160: the town here, the locations in skin/landscapes.py.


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
        if loc.trainers is not None:
            images[f"trainers/{loc.id}.png"] = trainer_sprite(loc.id)
    for kind in config.items.kinds if config.items is not None else ():
        images[f"items/{kind.id}.png"] = item_icon(kind)
    for loc in config.locations:
        for band in range(landscapes.BANDS):
            images[f"bg/{loc.id}/explore_{band}.png"] = landscapes.paint(loc.id, band, battle=False)
            images[f"bg/{loc.id}/battle_{band}.png"] = landscapes.paint(loc.id, band, battle=True)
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
        "trainers": {str(loc.id): f"trainers/{loc.id}.png" for loc in config.locations if loc.trainers is not None},
        "items": {str(k.id): f"items/{k.id}.png" for k in (config.items.kinds if config.items is not None else ())},
        "locations": {
            str(loc.id): {"explore": [f"bg/{loc.id}/explore_{b}.png" for b in range(landscapes.BANDS)],
                          "battle": [f"bg/{loc.id}/battle_{b}.png" for b in range(landscapes.BANDS)]}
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

"""Body plans: the silhouette each species is drawn with.

Presentation only. `skin/bodies.json` gives each species id a body plan
(small quadruped, hoofed, serpent, wading bird ...) and a few features
(ears, tail, head gear, markings) taken from its real animal; see
docs/proposals/biome-roster.md. A species missing from the file gets a plan
from its type, so modded content still draws.

Sprites are side views facing left, standing on the ground line. The battle
screen mirrors your creature, so the two face each other. Every plan paints
named parts onto a Canvas; `make_assets` colours the parts from the
species' "colors" in bodies.json, or from its type when it has none.
"""

import json
import math
from pathlib import Path

SIZE = 32
LO, HI = 1, SIZE - 2  # one free pixel on every edge for the outline
GROUND = 29
DATA = Path(__file__).resolve().parent / "bodies.json"

PLANS = (
    "small_quadruped", "long_low", "large_quadruped", "hoofed", "shelled", "serpent", "lizard",
    "amphibian", "fish", "ground_bird", "flying_bird", "wading_bird", "insect", "arachnid",
)
# A species with no entry in bodies.json: a plan from its type.
FALLBACK = {0: "large_quadruped", 1: "small_quadruped", 2: "ground_bird", 3: "fish", 4: "shelled", 5: "small_quadruped"}


def load() -> dict:
    return {int(k): v for k, v in json.loads(DATA.read_text())["species"].items()}


def _seg_dist(px, py, a, b) -> float:
    (ax, ay), (bx, by) = a, b
    vx, vy = bx - ax, by - ay
    t = 0.0 if vx == vy == 0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy)))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _in_poly(pts, x, y) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


class Canvas:
    """A grid of part names. Later paint covers earlier paint, so far parts go first."""

    def __init__(self):
        self.part = [[None] * SIZE for _ in range(SIZE)]
        self.eye = (9, 16, 1)  # x, y, size
        self.head = (9.0, 16.0, 4.0)  # centre and radius, for features

    def fill(self, inside, part, only=None):
        for y in range(LO, HI + 1):
            for x in range(LO, HI + 1):
                if (only is None or self.part[y][x] in only) and inside(x + 0.5, y + 0.5):
                    self.part[y][x] = part

    def ell(self, cx, cy, rx, ry, part, only=None):
        self.fill(lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0, part, only)

    def poly(self, pts, part, only=None):
        self.fill(lambda x, y: _in_poly(pts, x, y), part, only)

    def line(self, pts, w, part, only=None):
        segs = list(zip(pts, pts[1:]))
        self.fill(lambda x, y: any(_seg_dist(x, y, a, b) <= w / 2 for a, b in segs), part, only)

    def taper(self, pts, w0, w1, part):
        n = len(pts) - 1
        for i, seg in enumerate(zip(pts, pts[1:])):
            self.line(list(seg), w0 + (w1 - w0) * i / max(1, n - 1), part)

    def rect(self, x0, y0, x1, y1, part):
        """Inclusive pixel coordinates."""
        for y in range(int(y0), int(y1) + 1):
            for x in range(int(x0), int(x1) + 1):
                self.px(x, y, part)

    def px(self, x, y, part):
        if LO <= x <= HI and LO <= y <= HI:
            self.part[y][x] = part

    def recolor(self, inside, part, body=("body", "head", "neck", "tail", "leg", "ear")):
        self.fill(inside, part, only=body)

    def set_head(self, cx, cy, r, eye=None, eye_size=1):
        self.head = (cx, cy, r)
        self.eye = eye or (int(cx - r * 0.35), int(cy - r * 0.25), eye_size)


def has(f: dict, key: str, value: str) -> bool:
    v = f.get(key)
    return value in v if isinstance(v, list) else v == value


# ---------------------------------------------------------------------------
# Shared features


def _ears(c: Canvas, kind: str, x: float, y: float):
    if kind == "round":
        c.ell(x, y, 1.8, 1.7, "ear")
    elif kind == "small":
        c.ell(x, y + 0.5, 1.3, 1.2, "ear")
    elif kind == "tall":
        c.line([(x, y + 1), (x + 0.8, y - 3)], 2.2, "ear")
    elif kind == "huge":
        c.line([(x, y + 1), (x + 2.2, y - 9)], 2.8, "ear")
        c.line([(x + 5, y + 1), (x + 4.5, y - 8)], 2.4, "far")
    elif kind == "tufted":
        c.poly([(x - 1.6, y + 1.5), (x + 1.8, y + 1.5), (x + 0.6, y - 3.5)], "ear")
        c.line([(x + 0.6, y - 3.5), (x + 0.9, y - 6)], 1.1, "mark")


def _quad_tail(c: Canvas, kind: str, tx: float, ty: float, f: dict):
    if kind == "bushy":  # a big question-mark curl over the back
        c.line([(tx, ty + 1), (tx + 4, ty - 1), (tx + 5.5, ty - 6), (tx + 4.5, ty - 11), (tx + 1.5, ty - 13), (tx - 1, ty - 11.5)], 4.6, "tail")
    elif kind == "up":
        c.line([(tx, ty), (tx + 3, ty - 4), (tx + 3.5, ty - 8)], 2.4, "tail")
    elif kind == "short":
        c.ell(tx + 1.2, ty - 0.5, 1.8, 1.4, "tail")
    elif kind == "tuft":  # thin and long, with a tuft
        c.line([(tx, ty), (tx + 4, ty - 1), (tx + 7, ty - 5)], 1.2, "tail")
        c.ell(tx + 7.3, ty - 6, 1.6, 1.6, "mark")
    elif kind == "long":
        c.line([(tx, ty), (tx + 2.5, ty - 2), (tx + 3, ty - 8), (tx + 1.5, ty - 12)], 2.0, "tail")
    elif kind == "tapered":
        c.taper([(tx - 1, ty), (tx + 3, ty + 1.5), (tx + 6, ty + 3)], 2.8, 1.4, "tail")
    elif kind == "thick":
        c.taper([(tx - 1, ty), (tx + 3, ty + 1.5), (tx + 6.5, ty + 3.5)], 3.6, 1.6, "tail")
    if has(f, "marks", "tailtip"):
        tips = {"short": (tx + 2, ty - 0.5, 1.3, 1.2), "long": (tx + 1.5, ty - 11.5, 1.6, 2.0),
                "tapered": (tx + 5.5, ty + 2.8, 1.8, 1.4)}
        if kind in tips:
            c.ell(*tips[kind], "mark")


# ---------------------------------------------------------------------------
# The plans


def small_quadruped(c: Canvas, f: dict):
    pose, build = f.get("pose"), f.get("build")
    s = 0.75 if build == "tiny" else 1.0
    if pose == "upright":  # standing up like a sentinel
        c.ell(18, 21, 4.3, 7.5, "body")
        c.rect(15, 27, 17, GROUND, "leg")
        c.rect(19, 27, 22, GROUND, "leg")
        c.line([(15, 17), (13, 20)], 1.6, "leg")
        c.ell(16.5, 11, 3.8, 3.4, "head")
        c.set_head(16.5, 11, 3.6)
        tail = (21.5, 26.5)
        ear = (17.5, 7.8)
    elif pose == "sprawl":  # flat on a rock
        if has(f, "extras", "rock"):
            c.poly([(4, GROUND), (8, 24), (20, 23), (29, 25), (30, GROUND)], "rock")
        c.ell(17, 21, 8.5, 4.2, "body")
        c.line([(10, 23), (7, 25)], 2, "leg")
        c.line([(23, 23), (26, 25)], 2, "leg")
        c.ell(8.5, 19, 3.8, 3.4, "head")
        c.set_head(8.5, 19, 3.6)
        tail = (25, 20)
        ear = (10, 15.8)
    elif pose == "hop":  # big hind legs
        c.ell(18, 21, 6.5, 5, "body")
        c.ell(22, 25, 4.2, 3.6, "leg")
        c.rect(18, 28, 27, GROUND, "leg")
        c.line([(13, 24), (12, GROUND)], 1.6, "leg")
        c.ell(10.5, 16.5, 4, 3.6, "head")
        c.set_head(10.5, 16.5, 3.8, eye_size=2 if has(f, "extras", "bigeye") else 1)
        tail = (24, 20)
        ear = (12, 13)
    else:
        rx, ry = (6.8 * s, 5.6 * s) if build == "round" else (6.8 * s, 4.8 * s)
        cy = GROUND - 2 - ry
        c.rect(int(18 - rx * 0.4), int(cy + ry - 1), int(18 - rx * 0.4) + 1, GROUND, "far")
        c.rect(int(18 + rx * 0.55), int(cy + ry - 1), int(18 + rx * 0.55) + 1, GROUND, "far")
        c.ell(18, cy, rx, ry, "body")
        c.rect(int(18 - rx * 0.6), int(cy + ry - 1), int(18 - rx * 0.6) + 1, GROUND, "leg")
        c.rect(int(18 + rx * 0.35), int(cy + ry - 1), int(18 + rx * 0.35) + 1, GROUND, "leg")
        hx, hy, hr = 18 - rx - 1.5 * s, cy - ry * 0.5, 4.0 * s
        if build == "round":
            hx += 2  # the pika's head sits into its round body
        c.ell(hx, hy, hr, hr * 0.92, "head")
        c.set_head(hx, hy, hr)
        tail = (18 + rx - 1, cy - 1)
        ear = (hx + 1, hy - hr + 0.5)
    if has(f, "extras", "cheeks"):
        hx, hy, hr = c.head
        c.ell(hx + 0.5, hy + 1.6, 2.2, 1.7, "head")
    _quad_tail(c, f.get("tail", "short"), *tail, f)
    _ears(c, f.get("ears", "round"), *ear)
    if has(f, "marks", "stripes"):  # dark, light, dark along the back
        hx = c.head[0]
        for x in range(int(hx + 3), HI):
            top = next((y for y in range(LO, HI + 1) if c.part[y][x] == "body"), None)
            if top is None or (top > LO and c.part[top - 1][x] == "tail"):
                continue
            for dy, part in ((1, "mark"), (2, "light"), (3, "mark")):
                if top + dy <= HI and c.part[top + dy][x] == "body":
                    c.part[top + dy][x] = part
    if has(f, "marks", "eartips"):
        c.recolor(lambda x, y: y < c.head[1] - c.head[2] - 5.5, "mark", body=("ear", "far"))
    if has(f, "extras", "hay"):  # a mouthful of hay
        hx, hy, hr = c.head
        for k in range(4):
            c.line([(hx - hr + 0.5, hy + 1.5), (hx - hr - 3 + k * 0.4, hy - 0.5 + k * 1.3)], 1, "hay")


def long_low(c: Canvas, f: dict):
    heavy = f.get("build") == "heavy"
    ry = 4.6 if heavy else 3.6
    cy = GROUND - 3 - ry
    for x in (9, 20):
        c.rect(x + 1, int(cy + 1), x + 2, GROUND, "far")
    c.ell(15, cy, 9.5, ry, "body")
    w = 3 if heavy else 2
    for x in (7, 18):
        c.rect(x, int(cy + 1), x + w - 1, GROUND, "leg")
    c.ell(5.5, cy - 2, 3.6, 3.1, "head")
    c.ell(2.8, cy - 1.3, 1.8, 1.5, "head")
    c.set_head(5.5, cy - 2, 3.4)
    if f.get("tail") == "bushy":  # short and thick, held low
        c.taper([(23, cy - 1), (26.5, cy), (29, cy + 2)], 4.0, 3.0, "tail")
    else:
        _quad_tail(c, f.get("tail", "tapered"), 24, cy - 0.5, f)
    _ears(c, f.get("ears", "small"), 7, cy - 4.8)
    if has(f, "marks", "mask"):
        c.recolor(lambda x, y: abs(y - (cy - 2.5)) < 1.2 and x < 8.5, "mark", body=("head",))
    if has(f, "marks", "feet"):
        c.recolor(lambda x, y: y > GROUND - 3, "mark", body=("leg", "far"))
    if has(f, "marks", "sideband"):
        c.recolor(lambda x, y: abs(y - (cy - 0.5)) < 1.0 and 9 < x < 24, "light", body=("body",))
    if has(f, "extras", "whiskers"):
        for dy in (-0.5, 1):
            c.line([(2, cy - 1 + dy), (0.5, cy - 1.5 + dy * 1.6)], 0.7, "light")


def large_quadruped(c: Canvas, f: dict):
    lean = f.get("build") == "lean"
    rx, ry = (10, 5.6) if lean else (10.5, 7.2)
    cx, cy = 17.5, GROUND - 4 - ry
    legw = 2 if lean else 3
    c.rect(9, int(cy + 2), 9 + legw - 1, GROUND, "far")
    c.rect(22, int(cy + 2), 22 + legw - 1, GROUND, "far")
    if has(f, "extras", "hump"):
        c.ell(cx - 4.5, cy - ry + 1.5, 5.5, 3.6, "body")
    c.ell(cx, cy, rx, ry, "body")
    if has(f, "extras", "skirt"):  # a shaggy skirt of fur to the ankles
        c.poly([(cx - rx + 1, cy), (cx + rx - 1, cy), (cx + rx - 2, GROUND - 2), (cx - rx + 2, GROUND - 2)], "mark")
        for x in range(int(cx - rx + 2), int(cx + rx - 1), 2):
            c.px(x, GROUND - 1, "mark")
    c.rect(11, int(cy + 2), 11 + legw - 1, GROUND, "leg")
    c.rect(25, int(cy + 2), 25 + legw - 1, GROUND, "leg")
    if has(f, "extras", "paws"):
        for x in (11, 25):
            c.ell(x + 1, GROUND - 0.5, 2.2, 1.4, "leg")
    hx, hy, hr = (6.5, cy - 2.5, 4.3) if lean else (6.5, cy - 2, 4.8)
    if has(f, "extras", "mane"):  # dark shaggy front half
        c.ell(9, cy - 1, 6.5, ry + 1, "mark")
    c.ell(hx, hy, hr, hr * 0.92, "head")
    c.ell(hx - hr + 1, hy + 1.2, 2.4, 1.9, "head")
    c.set_head(hx, hy, hr, eye_size=1)
    if has(f, "extras", "mane"):
        c.recolor(lambda x, y: x > hx - 1, "mark", body=("head",))
    if has(f, "marks", "muzzle"):
        c.ell(hx - hr + 0.8, hy + 1.4, 2.0, 1.5, "light", only=("head",))
    if has(f, "extras", "ruff"):
        c.line([(hx + 0.5, hy + 1), (hx + 2.5, hy + 4)], 1.8, "light")
    if has(f, "extras", "claws"):
        for x in (10, 11, 12):
            c.px(x, GROUND, "white")
    if has(f, "marks", "tips"):
        c.recolor(lambda x, y: (int(x) + int(y)) % 3 == 0 and y < cy - ry * 0.3, "light", body=("body",))
    head = f.get("head")
    if head == "hooked":
        c.line([(hx + 0.5, hy - hr + 1), (hx - 1, hy - hr - 1.5), (hx + 0.8, hy - hr - 2.8)], 1.6, "horn")
    elif head == "helmet":  # horns that meet across the brow and hook down
        c.line([(hx - 2.5, hy - hr + 0.5), (hx + 2.5, hy - hr), (hx + 3.6, hy - 1), (hx + 2.4, hy + 2)], 2.0, "horn")
    else:
        _ears(c, f.get("ears", "round"), hx + 1.5, hy - hr + 0.6)
    tail = f.get("tail", "none")
    if tail == "long":  # a cat's tail: hangs low, the tip curls up
        tx, ty = cx + rx - 1.5, cy - 1
        c.line([(tx, ty), (tx + 2.6, ty + 3), (tx + 3, ty + 8), (tx + 1.6, ty + 11), (tx + 2.8, ty + 12.5)], 1.9, "tail")
        if has(f, "marks", "tailtip"):
            c.ell(tx + 2.4, ty + 12, 1.5, 1.3, "mark")
    elif tail == "short":
        c.ell(cx + rx + 0.5, cy - ry * 0.5, 1.4, 2.0, "tail")


def hoofed(c: Canvas, f: dict):
    if f.get("build") == "boxy":  # the peccary: low, bristly, a wedge of a head
        cy = GROUND - 8
        for x in (10, 22):
            c.rect(x, cy + 3, x + 1, GROUND, "far")
        c.ell(17.5, cy, 9.5, 5.5, "body")
        for x in (12, 24):
            c.rect(x, cy + 3, x + 1, GROUND, "leg")
        c.poly([(2, cy + 3), (9, cy - 4), (12, cy + 4)], "head")
        c.set_head(7.5, cy - 0.5, 3.5)
        c.px(3, cy + 4, "white")
        c.px(4, cy + 4, "white")
        _ears(c, "small", 9.5, cy - 4.5)
        if has(f, "marks", "collar"):
            c.recolor(lambda x, y: 10.5 < x < 12.5, "light", body=("body",))
        if has(f, "marks", "bristles"):
            for x in range(10, 26, 2):
                c.px(x, int(cy - 5.5 + abs(x - 17) * 0.06), "mark")
        return
    bcy = 17
    for x in (12, 24):
        c.line([(x, bcy + 3), (x, GROUND)], 1.6, "far")
    c.ell(18, bcy, 8.5, 4.8, "body")
    for x in (14, 26):
        c.line([(x, bcy + 3), (x - 0.4, GROUND)], 1.8, "leg")
        c.px(int(x - 0.4), GROUND, "mark")
    c.line([(11.5, bcy - 1), (7.5, 10)], 3.6, "neck")
    hx, hy = 6, 9.5
    c.ell(hx, hy, 2.9, 2.3, "head")
    c.ell(3.4, hy + 1, 1.9, 1.5, "head")
    c.set_head(hx, hy, 2.6)
    c.eye = (5, 9, 1)
    head = f.get("head")
    if head == "antlers":
        c.line([(7, 7.5), (9, 4.5), (8.5, 1.8)], 1.1, "horn")
        c.line([(8.7, 5), (11, 3.5)], 1.0, "horn")
        c.line([(6.5, 7.5), (5.5, 5), (6, 3)], 1.0, "horn")
    elif head == "branched":  # big racks
        c.line([(7, 7.5), (10, 4.5), (13, 2.5), (15, 1.5)], 1.2, "horn")
        c.line([(9, 5.5), (8.5, 1.5)], 1.0, "horn")
        c.line([(11.5, 3.5), (11.5, 1.2)], 1.0, "horn")
        c.line([(6.5, 7.5), (4.5, 4.5), (3.5, 1.6)], 1.0, "horn")
        c.line([(4.8, 5), (2, 4.2)], 0.9, "horn")
    elif head == "forked":
        c.line([(6.8, 7.5), (7, 3.5)], 1.2, "horn")
        c.line([(7, 5), (5.5, 4.4)], 1.0, "horn")
    elif head == "curled":
        c.ell(8.2, 8.6, 3.2, 3.0, "horn")
        c.ell(8.6, 9.2, 1.2, 1.1, "head")
    if head not in ("curled",):
        _ears(c, "small", 7.8, 7.2)
    tail = f.get("tail", "short")
    if tail == "flag":
        c.ell(27.6, bcy - 5, 1.6, 2.8, "light")
    elif tail == "short":
        c.ell(27, bcy - 2.5, 1.2, 1.8, "tail")
    if has(f, "marks", "rump"):
        c.ell(26, bcy - 0.5, 2.2, 3.2, "light", only=("body", "tail"))
    if has(f, "marks", "throat"):
        c.recolor(lambda x, y: abs((y - 13.5) + (x - 9) * 0.9) < 0.9, "light", body=("neck",))
    if has(f, "marks", "mane"):
        c.recolor(lambda x, y: y > 9, "mark", body=("neck",))
    if has(f, "marks", "belly"):
        c.recolor(lambda x, y: y > bcy + 2.2, "light", body=("body",))


def shelled(c: Canvas, f: dict):
    high = f.get("build") == "high"
    ry = 8.5 if high else 7
    cy = GROUND - 4
    legs = 3 if high else 2
    for x in (10, 21):
        c.rect(x, cy - 1, x + legs - 1, GROUND, "skin")
    c.line([(9, cy - 1), (5.5, cy - 3.5)], 3.0, "skin")
    c.ell(4.8, cy - 4, 2.8, 2.2, "skin")
    c.set_head(4.8, cy - 4, 2.4)
    c.eye = (4, cy - 5, 1)
    c.line([(26, cy), (28, cy + 1)], 1.4, "skin")
    c.fill(lambda x, y: ((x - 17) / 10) ** 2 + ((y - cy) / ry) ** 2 <= 1 and y <= cy + 0.5, "shell")
    c.fill(lambda x, y: 7.5 <= x <= 26.5 and cy - 0.5 <= y <= cy + 1.5, "mark")
    if has(f, "marks", "blotches"):
        for bx, by in ((12, cy - 3), (17, cy - 5.5), (22, cy - 3), (15, cy - 1.5), (20, cy - 1)):
            c.ell(bx, by, 1.3, 1.0, "accent", only=("shell",))
    if has(f, "marks", "plates"):
        c.fill(lambda x, y: (abs(x - 17) < 0.6 or abs(x - 12) < 0.6 or abs(x - 22) < 0.6 or abs(y - (cy - 4.5)) < 0.5)
               and y < cy - 0.5, "shellmark", only=("shell",))


def serpent(c: Canvas, f: dict):
    path = [(27, 26.5), (18, 27.5), (10, 26.5), (7.5, 23.5), (11, 21), (20, 21), (24.5, 18), (22, 14.5), (15, 13.5), (11, 11), (9.5, 8)]
    if f.get("tail") == "rattle":
        c.line([(27.5, 26), (29.2, 23.5)], 2.4, "horn")
        c.line([(28.6, 24.6), (28.9, 24.1)], 0.6, "mark")
    c.taper(path, 3.0, 4.4, "body")
    c.ell(8, 6.8, 3.4, 2.4, "head")
    c.ell(5.2, 7.4, 1.8, 1.4, "head")
    c.set_head(8, 6.8, 2.6)
    c.eye = (6, 6, 1)
    c.line([(4, 8.4), (2.6, 9.6)], 0.6, "red")
    if has(f, "marks", "chevrons"):
        c.recolor(lambda x, y: (int(x) + int(y)) % 5 == 0, "mark", body=("body",))


def lizard(c: Canvas, f: dict):
    cy = GROUND - 4.5
    fat = f.get("tail") == "fat"
    for a, b in (((12, cy + 1), (13, GROUND)), ((19, cy + 1), (18, GROUND))):
        c.line([a, b], 1.6, "far")
    c.taper([(20, cy), (25, cy + 1), (30, cy + 2.5)], 4.2 if fat else 3.2, 2.2 if fat else 1.1, "tail")
    c.ell(14, cy, 8, 3.4, "body")
    for a, b in (((9, cy + 1.5), (7, GROUND)), ((17, cy + 1.5), (20, GROUND))):
        c.line([a, b], 1.8, "leg")
    if f.get("head") == "broad":
        c.ell(5.5, cy - 0.8, 3.4, 2.4, "head")
        c.poly([(1.2, cy), (6, cy - 2.2), (6, cy + 1.4), (1.5, cy + 1.2)], "head")
    else:
        c.ell(4.6, cy - 0.5, 3.4, 2.6, "head")
    c.set_head(5, cy - 0.8, 2.6)
    c.eye = (5, int(cy - 2), 1)
    if has(f, "marks", "ridges"):
        for x in range(8, 29, 2):
            top = next((y for y in range(LO, HI + 1) if c.part[y][x] in ("body", "tail")), None)
            if top is not None and top > LO:
                c.px(x, top - 1, "mark")
    if has(f, "marks", "beads"):
        c.recolor(lambda x, y: (int(x / 2) + int(y / 2)) % 2 == 0, "accent", body=("body", "tail", "head"))


def amphibian(c: Canvas, f: dict):
    cy = GROUND - 5.5
    c.ell(21, GROUND - 3, 4.8, 2.6, "far")
    c.ell(17, cy, 7.5, 5, "body")
    c.ell(10.5, cy - 1.5, 5, 4, "body")
    c.ell(9, cy - 5.2, 2.3, 2.1, "head")
    c.set_head(9, cy - 5.2, 2.2)
    c.eye = (8, int(cy - 6), 2)
    c.ell(22, GROUND - 2.5, 4.4, 2.4, "leg")
    c.line([(18, GROUND), (27, GROUND)], 1.4, "leg")
    c.line([(10, cy + 3), (9, GROUND)], 1.6, "leg")
    if has(f, "marks", "sidestripe"):
        c.line([(6.5, cy), (23, cy + 1.5)], 1.0, "light", only=("body",))
    if has(f, "extras", "toepads"):
        for x in (8, 10, 27):
            c.px(x, GROUND, "light")


def fish(c: Canvas, f: dict):
    cy = 17
    c.poly([(24, cy), (30, cy - 6), (28.5, cy), (30, cy + 6)], "tail")
    c.poly([(17, cy - 3), (21, cy - 7.5), (22, cy - 2.5)], "far")
    c.ell(15, cy, 10, 4, "body")
    c.poly([(15, cy + 3), (19, cy + 7), (20, cy + 2.5)], "far")
    if f.get("head") == "needle":
        c.line([(6, cy - 0.3), (1.2, cy)], 1.6, "head")
        c.line([(6, cy + 0.6), (1.6, cy + 0.6)], 0.9, "mark")
    c.set_head(8, cy - 0.5, 3)
    c.eye = (7, int(cy - 1), 1)
    if has(f, "marks", "scales"):
        c.recolor(lambda x, y: (int(x) + int(y)) % 3 == 0 and (int(x) - int(y)) % 3 == 0, "mark", body=("body",))


def ground_bird(c: Canvas, f: dict):
    plump = f.get("build") == "plump"
    for x0, x1 in ((17, 16), (20, 21)):
        c.line([(x0, 23), (x1, GROUND)], 2.2 if has(f, "extras", "feathered") else 1.1,
               "light" if has(f, "extras", "feathered") else "beak")
    if f.get("tail") == "long":
        c.taper([(21, 18), (26, 14), (30, 10)], 2.8, 2.0, "tail")
    else:
        c.ell(24, 18, 2.6, 1.8, "tail")
    if plump:
        c.ell(17.5, 19, 8, 6, "body")
        c.ell(10.5, 12, 3.6, 3.4, "head")
        c.set_head(10.5, 12, 3.4)
    else:
        c.ell(17, 18.5, 6.5, 4.5, "body")
        c.line([(13, 16), (10, 12)], 3.2, "neck")
        c.ell(9.5, 11, 3.2, 3, "head")
        c.set_head(9.5, 11, 3)
    hx, hy, hr = c.head
    c.line([(hx - hr + 0.6, hy + 0.3), (hx - hr - 3.6, hy + 1)], 1.4, "beak")
    if f.get("head") == "crest":
        c.line([(hx + 0.5, hy - hr + 0.5), (hx + 2.5, hy - hr - 3.5)], 1.6, "mark")
    if has(f, "extras", "comb"):
        c.line([(hx - 1.5, hy - 1.6), (hx + 0.5, hy - 1.9)], 0.9, "red")
    if has(f, "marks", "streaks"):
        c.recolor(lambda x, y: (int(x) * 2 + int(y)) % 5 == 0, "mark", body=("body", "neck"))


def flying_bird(c: Canvas, f: dict):
    cy = 19
    c.poly([(13, cy - 0.5), (20, cy - 0.5), (21.5, 5), (17, 7)], "far")
    c.line([(21, cy + 0.5), (30, cy + 6)], 1.0, "tail")
    c.line([(21, cy + 1), (28, cy + 8.5)], 1.0, "tail")
    c.ell(15.5, cy + 0.5, 7, 2.6, "body")
    c.ell(8, cy - 1, 2.8, 2.4, "head")
    c.set_head(8, cy - 1, 2.6)
    c.eye = (7, int(cy - 2), 1)
    c.line([(5.5, cy - 0.6), (1.5, cy + 0.4)], 1.3, "red")
    c.poly([(12, cy + 0.5), (19, cy), (27, 4), (22, 4.5)], "wing")
    if has(f, "marks", "cap"):
        c.recolor(lambda x, y: y < cy - 1, "mark", body=("head",))


def wading_bird(c: Canvas, f: dict):
    for x0, x1 in ((17, 16), (20, 21)):
        c.line([(x0, 19), (x1, GROUND)], 1.1, "red")
    c.ell(25, 14.5, 2.6, 1.8, "tail")
    c.ell(18.5, 15.5, 6.5, 4.2, "body")
    c.line([(13.5, 13.5), (10.5, 10), (11.5, 6.5)], 2.3, "neck")
    c.ell(10, 5.2, 2.6, 2.3, "head")
    c.set_head(10, 5.2, 2.4)
    c.eye = (10, 4, 1)
    c.line([(7.8, 5.8), (3.6, 8.6)], 1.2, "beak")
    if f.get("head") == "spoon":
        c.ell(2.8, 9.4, 1.8, 1.5, "beak")
    c.recolor(lambda x, y: y > 16 and x > 19, "mark", body=("body",))


def insect(c: Canvas, f: dict):
    if f.get("wings") == "butterfly":  # seen from above: the wings are the creature
        for side in (-1, 1):
            fore = [(16, 15), (16 + side * 13, 4), (16 + side * 14, 9), (16 + side * 9, 17)]
            hind = [(16, 16), (16 + side * 10, 18), (16 + side * 11, 25), (16 + side * 4, 26)]
            c.poly([(x, y) for x, y in fore], "wing")
            c.poly([(x, y) for x, y in hind], "wing")
            if has(f, "marks", "veins"):
                c.line([(16, 15.5), (16 + side * 11, 7)], 0.8, "mark", only=("wing",))
                c.line([(16, 16), (16 + side * 9, 22)], 0.8, "mark", only=("wing",))
                c.line([(16 + side * 13, 4.5), (16 + side * 14, 9), (16 + side * 9.5, 17)], 1.6, "mark", only=("wing",))
            if has(f, "marks", "dots"):
                for dx, dy in ((12, 6), (13, 9), (10, 22)):
                    c.px(int(16 + side * dx), dy, "white")
        c.line([(16, 10), (16, 26)], 2.0, "mark")
        c.ell(16, 9, 1.5, 1.5, "mark")
        c.line([(15.5, 8), (13, 3)], 0.7, "mark")
        c.line([(16.5, 8), (19, 3)], 0.7, "mark")
        c.head = (16, 9, 1.5)
        c.eye = None
        return
    cy = 20  # a beetle with a glowing lantern
    c.ell(16, 13, 6, 3, "light")
    for x0 in (11, 15, 19):
        c.line([(x0, cy + 2), (x0 - 1.5, GROUND)], 0.9, "far")
    if has(f, "extras", "lantern"):
        c.ell(23, cy + 0.5, 4.6, 3.6, "glow")
    c.ell(15, cy, 7, 3.6, "body")
    c.ell(14.5, cy - 1.8, 6.5, 2.4, "mark")
    c.ell(7, cy, 3, 2.7, "head")
    c.set_head(7, cy, 2.6)
    c.eye = (6, cy - 1, 1)
    c.line([(6, cy - 2.5), (3.5, cy - 8)], 0.8, "mark")


def arachnid(c: Canvas, f: dict):
    cy = GROUND - 4
    for x0 in (11, 14, 17, 20):
        c.line([(x0, cy + 1), (x0 - 2, GROUND)], 1.0, "far")
    c.taper([(19, cy - 1), (24, cy - 5), (26.5, cy - 11), (25, cy - 16), (21, cy - 18)], 3.4, 2.4, "tail")
    c.poly([(21, cy - 18), (18, cy - 16), (20.5, cy - 15.5)], "glow")
    c.ell(14.5, cy, 7, 3, "body")
    c.line([(9, cy), (5, cy - 2.5)], 1.6, "leg")
    c.ell(3.4, cy - 3.6, 2.4, 1.9, "leg")
    c.line([(1.5, cy - 3.8), (3, cy - 3.5)], 0.6, None)
    for x0 in (12, 15, 18):
        c.line([(x0, cy + 1.5), (x0 + 1.5, GROUND)], 1.0, "leg")
    c.set_head(9.5, cy - 0.5, 2)
    c.eye = (9, int(cy - 2), 1)
    c.recolor(lambda x, y: int(x) % 3 == 0, "mark", body=("tail",))


PLAN_FUNCS = {name: globals()[name] for name in PLANS}


def draw(plan: str, features: dict) -> Canvas:
    if plan not in PLAN_FUNCS:
        raise ValueError(f"unknown body plan {plan!r}")
    c = Canvas()
    PLAN_FUNCS[plan](c, features)
    if features.get("marks") and "belly" in features["marks"] and plan == "small_quadruped":
        hx, hy, hr = c.head
        c.recolor(lambda x, y: y > hy + hr * 0.6 and x < hx + 9, "belly", body=("body", "head"))
    return c

"""Location backgrounds painted as real US landscapes, 240x160.

Presentation only: the engine never reads these. Each location is its biome
from docs/proposals/biome-roster.md (section 8.3): hardwood canopy, grass
horizon, cypress waterline, peaks and scree, red rock, and snowfield.

The six depth bands are drawn as the time of day. Band 0 is morning at the
trailhead and band 5 is night in the backcountry, so going deeper always
reads as going further out, in every location. Deeper bands also draw the
land a little wilder: more trees, more snow, a storm on the horizon.

Explore scenes keep the ground clear where the party stands (y 100 to 112).
Battle scenes put the horizon high and draw two patches of ground: the wild
creature's far up right, yours near down left.
"""

import math
import random

from .paint import Pixel, blank, dithered, gradient, mix, value_noise

W, H = 240, 160
BANDS = 6

# Time of day per band: sky top, sky at the horizon, light on the land
# (a multiplier per channel), haze colour and how strongly distance fades.
TIMES = [
    {"top": (98, 160, 226), "low": (204, 226, 240), "light": (1.0, 1.0, 1.0), "haze": (196, 220, 236), "fade": 0.75},  # morning
    {"top": (64, 134, 220), "low": (168, 206, 238), "light": (1.06, 1.06, 1.02), "haze": (170, 204, 232), "fade": 0.7},  # noon
    {"top": (84, 134, 204), "low": (224, 214, 188), "light": (1.02, 0.96, 0.86), "haze": (214, 206, 186), "fade": 0.7},  # afternoon
    {"top": (82, 98, 172), "low": (250, 172, 104), "light": (1.04, 0.8, 0.6), "haze": (232, 160, 112), "fade": 0.65},  # golden hour
    {"top": (36, 40, 94), "low": (206, 106, 116), "light": (0.6, 0.5, 0.62), "haze": (128, 82, 112), "fade": 0.6},  # dusk
    {"top": (8, 12, 34), "low": (34, 48, 92), "light": (0.3, 0.37, 0.58), "haze": (30, 40, 76), "fade": 0.55},  # night
]
CLOUD = [  # lit top, shaded base
    ((252, 250, 246), (210, 220, 234)),
    ((255, 255, 255), (206, 218, 236)),
    ((252, 246, 232), (206, 200, 196)),
    ((255, 214, 170), (206, 128, 116)),
    ((232, 136, 150), (106, 72, 116)),
    ((64, 74, 112), (34, 40, 72)),
]

Img = list[list[Pixel]]


def lit(c: Pixel, band: int, far: float = 0.0) -> Pixel:
    """A daylight colour under this band's light, faded toward the haze with distance (0 near, 1 far)."""
    t = TIMES[band]
    out = tuple(min(255, round(c[i] * t["light"][i])) for i in range(3)) + (255,)
    return mix(out, t["haze"] + (255,), far * t["fade"]) if far else out


def put(img: Img, x: int, y: int, c: Pixel) -> None:
    if 0 <= x < W and 0 <= y < H:
        img[y][x] = c


def fbm(x: float, salt: int, cells=(64, 23, 9), weights=(0.6, 0.3, 0.1)) -> float:
    return sum(w * value_noise(x, 0, c, salt + k) for k, (c, w) in enumerate(zip(cells, weights)))


def ridged(x: float, salt: int) -> float:
    """Peaky noise in [0, 1]: sharp crests, wide valleys."""
    a = 1 - abs(2 * value_noise(x, 0, 52, salt) - 1)
    b = 1 - abs(2 * value_noise(x, 0, 19, salt + 1) - 1)
    return a * a * 0.72 + b * b * 0.28


# ---------------------------------------------------------------------------
# Sky


def sky(img: Img, band: int, horizon: int, rng: random.Random, clouds: float = 0.25, cloud_band=(8, 46)) -> None:
    t = TIMES[band]
    gradient(img, 0, horizon + 2, t["top"] + (255,), t["low"] + (255,), steps=6)
    if band >= 4:
        for _ in range(28 if band == 4 else 110):
            x, y = rng.randrange(W), rng.randrange(max(1, horizon - (20 if band == 4 else 6)))
            if band == 4 and y > horizon * 0.5:
                continue
            put(img, x, y, mix(img[y][x], (255, 250, 230, 255), 0.5 + rng.random() * 0.5))
    sun(img, band, horizon)
    if clouds:
        cloud_layer(img, band, horizon, clouds, cloud_band, rng.randrange(1000))


def glow(img: Img, cx: int, cy: int, r: float, colour: Pixel, strength: float) -> None:
    for y in range(max(0, int(cy - r)), min(H, int(cy + r) + 1)):
        for x in range(max(0, int(cx - r)), min(W, int(cx + r) + 1)):
            d = math.hypot(x - cx, y - cy) / r
            if d < 1:
                img[y][x] = mix(img[y][x], colour, (1 - d) ** 2 * strength)


def disc(img: Img, cx: int, cy: int, r: float, colour: Pixel, shade: Pixel | None = None) -> None:
    for y in range(int(cy - r), int(cy + r) + 1):
        for x in range(int(cx - r), int(cx + r) + 1):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                put(img, x, y, shade if shade and (x - cx) + (y - cy) > r * 0.6 else colour)


def sun(img: Img, band: int, horizon: int) -> None:
    if band == 0:
        glow(img, 36, 24, 26, (255, 250, 220, 255), 0.5)
        disc(img, 36, 24, 6, (255, 252, 230, 255))
    elif band == 1:
        glow(img, 124, 12, 24, (255, 255, 235, 255), 0.45)
        disc(img, 124, 12, 6, (255, 255, 240, 255))
    elif band == 2:
        glow(img, 196, 28, 26, (255, 240, 200, 255), 0.5)
        disc(img, 196, 28, 6, (255, 244, 210, 255))
    elif band == 3:
        glow(img, 200, horizon - 12, 46, (255, 200, 120, 255), 0.7)
        disc(img, 200, horizon - 12, 9, (255, 226, 150, 255), (255, 196, 120, 255))
    elif band == 4:
        glow(img, 196, horizon, 70, (255, 150, 110, 255), 0.6)
        disc(img, 46, 22, 3, (240, 236, 214, 255))
        disc(img, 47, 21, 3, TIMES[4]["top"] + (255,))  # a thin crescent
    else:
        glow(img, 196, 22, 22, (150, 170, 220, 255), 0.4)
        disc(img, 196, 22, 6, (232, 234, 222, 255), (200, 204, 196, 255))
        for ox, oy in ((-2, -1), (1, 2), (2, -2)):
            put(img, 196 + ox, 22 + oy, (196, 198, 190, 255))


def cloud_layer(img: Img, band: int, horizon: int, cover: float, y_range, salt: int, flat_base: bool = True) -> None:
    top, base = CLOUD[band]
    y0, y1 = y_range
    y1 = min(y1, horizon - 4)

    def cloudy(x, y):
        if not y0 <= y <= y1:
            return False
        n = value_noise(x, y * 2.6, 30, salt) * 0.65 + value_noise(x, y * 2.6, 11, salt + 1) * 0.35
        edge = 1 - abs((y - (y0 + y1) / 2) / ((y1 - y0) / 2 + 1)) ** 2
        return n * (0.55 + 0.45 * edge) > 1 - cover * 0.62

    for y in range(y0, y1 + 1):
        for x in range(W):
            if cloudy(x, y):
                if not cloudy(x, y - 2):
                    c = top
                elif not cloudy(x, y + 2):
                    c = base
                else:
                    c = dithered(top + (255,), base + (255,), 0.45, x, y)[:3]
                img[y][x] = c + (255,)


# ---------------------------------------------------------------------------
# Land


def sunlit_faces(hs, salt: int):
    """For a range of peaks lit from the left: is (x, y) on a sunlit face?

    Each peak sends a spur down and to the right; the face left of the spur
    faces the sun. This gives diagonal ridgelines instead of vertical stripes.
    """
    peaks = [x for x in range(1, W - 1) if hs[x] <= hs[x - 1] and hs[x] <= hs[x + 1]] or [0]

    def lit_at(x: int, y: int) -> bool:
        above = [p for p in peaks if hs[p] <= y]
        p = min(above, key=lambda p: abs(p - x)) if above else peaks[0]
        spur = p + (y - hs[p]) * (0.5 + 0.5 * value_noise(p, y, 5, salt)) + (value_noise(x, y, 3, salt + 1) - 0.5) * 3
        return x <= spur
    return lit_at


def fill_below(img: Img, hs, colour_at, bottom: int = H) -> None:
    """Fill each column from its height down to `bottom`."""
    for x in range(W):
        for y in range(max(0, int(hs[x])), bottom):
            img[y][x] = colour_at(x, y, hs)


def ground(img: Img, horizon: int, band: int, far: Pixel, near: Pixel, salt: int, speck: Pixel | None = None,
           speckle: float = 0.0, tex: float = 0.12, depth: float = 0.6) -> None:
    """Ground from the horizon down: far colour fading in from the haze, then near colour, with a mottled texture."""
    for y in range(horizon, H):
        t = (y - horizon) / max(1, H - horizon - 1)
        distance = (1 - t) ** 2 * depth
        a, b = lit(far, band, distance), lit(near, band, distance * 0.5)
        for x in range(W):
            c = dithered(a, b, min(1.0, t * 1.6), x, y)
            n = value_noise(x, y * 3, 9, salt)
            if n > 0.72:
                c = mix(c, (0, 0, 0, 255), tex)
            elif n < 0.2:
                c = mix(c, (255, 255, 255, 255), tex / 2)
            if speck and value_noise(x * 2.0, y * 4.0, 2, salt + 7) > 1 - speckle * (0.3 + t):
                c = lit(speck, band, distance)
            img[y][x] = c


def blob(img: Img, cx: float, cy: float, r: float, hi: Pixel, base: Pixel, lo: Pixel, salt: int, rough: float = 0.35) -> None:
    """A lumpy round mass lit from the upper left: a crown of leaves, a bush, a boulder."""
    for y in range(int(cy - r - 2), int(cy + r + 3)):
        for x in range(int(cx - r - 2), int(cx + r + 3)):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy) / r + (value_noise(x, y, 3, salt) - 0.5) * rough
            if d <= 1:
                s = -(dx + dy * 1.2) / (r * 1.6)
                c = hi if s > 0.3 else lo if s < -0.25 or d > 0.86 else base
                if 0.2 < s <= 0.3:
                    c = dithered(base, hi, 0.5, x, y)
                put(img, x, y, c)


def trunk(img: Img, x0: int, top: int, bottom: int, w: int, light: Pixel, dark: Pixel, flare: int = 0) -> None:
    for y in range(max(0, top), min(H, bottom)):
        extra = round(flare * max(0, (y - (bottom - 10)) / 10) ** 2)
        for x in range(x0 - extra, x0 + w + extra):
            k = (x - x0) / max(1, w - 1)
            c = light if k < 0.4 else dark
            if (x * 3 + y // 3) % 5 == 0:
                c = mix(c, (0, 0, 0, 255), 0.2)
            put(img, x, y, c)


def spruce(img: Img, cx: int, base_y: int, h: int, w: float, light: Pixel, dark: Pixel, snow: Pixel | None = None) -> None:
    top = base_y - h
    for k in range(h):
        y = top + k
        frac = (k + 1) / h
        tier = (k % 5) / 4
        half = w / 2 * frac * (0.62 + 0.38 * tier)
        for x in range(int(cx - half), int(cx + half) + 1):
            c = light if x < cx else dark
            if snow and tier < 0.3 and x <= cx:
                c = snow
            put(img, x, y, c)
    for y in range(base_y, base_y + 2):
        put(img, cx, y, mix(dark, (40, 28, 20, 255), 0.5))


def blades(img: Img, x: int, base_y: int, h: int, lean: float, colour: Pixel, tip: Pixel | None = None) -> None:
    for k in range(h):
        put(img, round(x + lean * k * k / max(1, h)), base_y - k, tip if tip and k >= h - 2 else colour)


def platform(img: Img, cx: int, cy: int, rx: int, ry: int, top: Pixel, rim: Pixel, salt: int) -> None:
    for y in range(cy - ry - 1, cy + ry + 4):
        for x in range(cx - rx - 2, cx + rx + 3):
            d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
            if d <= 1:
                c = rim if d > 0.7 and y > cy else top
                if d <= 0.7 and value_noise(x, y * 2, 4, salt) > 0.68:
                    c = mix(c, rim, 0.45)
                if y < cy - ry * 0.5 and d > 0.75:
                    c = mix(top, (255, 255, 255, 255), 0.15)
                put(img, x, y, c)
            elif ((x - cx) / (rx + 2)) ** 2 + ((y - cy - 2) / (ry + 1)) ** 2 <= 1 and y > cy:
                put(img, x, y, mix(img[y][x], (0, 0, 0, 255), 0.3))


def fireflies(img: Img, rng: random.Random, n: int, y0: int, y1: int, colour=(226, 255, 120, 255)) -> None:
    for _ in range(n):
        x, y = rng.randrange(4, W - 4), rng.randrange(y0, y1)
        glow(img, x, y, 4, colour, 0.4)
        put(img, x, y, colour)


def reflect(img: Img, waterline: int, bottom: int, tint: Pixel, strength: float, salt: int) -> None:
    for y in range(waterline, bottom):
        src = 2 * waterline - y - 1
        for x in range(W):
            wobble = round((value_noise(x, y * 4, 6, salt) - 0.5) * 3)
            sx = min(W - 1, max(0, x + wobble))
            c = img[max(0, src)][sx]
            c = mix(c, tint, strength + (y - waterline) / max(1, bottom - waterline) * 0.2)
            if value_noise(x * 0.5, y * 6, 7, salt + 1) > 0.8:
                c = mix(c, (255, 255, 255, 255), 0.18)
            img[y][x] = c


# ---------------------------------------------------------------------------
# The six locations. Each painter draws far to near.


def forest(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 54 if battle else 80
    sky(img, band, hz, rng, clouds=0.3)
    ridge = [hz - 34 + 16 * fbm(x, 11) for x in range(W)]
    fill_below(img, ridge, lambda x, y, hs: lit((112, 140, 168, 255), band, 0.85), hz)
    # The far edge of the woods: rounded crowns of oak, maple and hickory in two
    # layers, a few turning, over a dark understory of trunks.
    green = [(92, 140, 66, 255), (68, 112, 52, 255), (46, 84, 44, 255)]
    autumn = [(196, 132, 58, 255), (166, 96, 46, 255), (122, 66, 40, 255)]
    for layer, (far, rise, r0) in enumerate(((0.55, 30, 9), (0.3, 20, 8))):
        under = lit((40, 58, 38, 255), band, far)
        for y in range(hz - 10, hz + 1):
            for x in range(W):
                img[y][x] = under
        for x in range(0, W, 3 + layer * 2):
            if value_noise(x, layer, 4, 13) > 0.55:
                for y in range(hz - 12, hz + 1):
                    put(img, x, y, lit((88, 76, 64, 255), band, far))
        x = -6
        while x < W + 8:
            r = r0 + rng.random() * 6
            pal = autumn if rng.random() < 0.12 + band * 0.03 else green
            blob(img, x, hz - rise + 8 * fbm(x, 14 + layer) + rng.random() * 4, r, *(lit(p, band, far) for p in pal), salt=int(x) + 3 + layer)
            x += r * 1.1
    ground(img, hz, band, (96, 112, 62, 255), (98, 82, 54, 255), 17, speck=(150, 102, 56, 255), speckle=0.12)
    for _ in range(12 + band * 3):  # ferns
        fx, fy = rng.randrange(W), rng.randrange(hz + 22, H)
        if battle and abs(fx - 64) < 52 and fy < 112:
            continue
        for k in range(-3, 4):
            blades(img, fx, fy, 3 + (3 - abs(k)), k * 0.8, lit((70, 126, 56, 255), band), lit((120, 170, 80, 255), band))
    # Big trunks framing the view, more of them further in, and the canopy overhead.
    sides = [(3, 11), (W - 15, 12), (30, 6), (W - 44, 7)]
    for sx, w in sides[: 4 if band >= 3 and not battle else 2]:
        trunk(img, sx, 0, hz + 32 - (w < 10) * 8, w, lit((104, 90, 74, 255), band), lit((60, 50, 44, 255), band), flare=3)
    canopy = [lit(p, band) for p in ((76, 128, 58, 255), (50, 94, 44, 255), (30, 62, 32, 255))]
    for k in range(14 + band * 3):
        cx = rng.choice((rng.randrange(-10, 70), rng.randrange(170, W + 10), rng.randrange(-10, W + 10)))
        if battle and 140 < cx < 210:
            continue
        blob(img, cx, rng.randrange(-10, 2 + band * 2), 9 + rng.random() * 9, *canopy, salt=k + 90)
    if band >= 4:
        fireflies(img, rng, 14 if band == 4 else 30, hz - 20, hz + 30)


def plains(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 56 if battle else 86
    sky(img, band, hz, rng, clouds=0.5, cloud_band=(10, 50))
    if band >= 3:  # a thunderstorm on the horizon, as the day goes on
        storm(img, band, hz, 172 if not battle else 112, rng)
    swell = [hz - 2 - 4 * fbm(x, 21) for x in range(W)]
    fill_below(img, swell, lambda x, y, hs: lit((138, 150, 110, 255), band, 0.7), hz + 1)
    # A lone cottonwood on the horizon.
    cx = 54 if not battle else 26
    trunk(img, cx, hz - 8, hz, 2, lit((90, 80, 64, 255), band, 0.5), lit((70, 60, 50, 255), band, 0.5))
    c = [lit(p, band, 0.5) for p in ((110, 140, 70, 255), (84, 112, 56, 255), (62, 86, 46, 255))]
    blob(img, cx + 1, hz - 11, 5, *c, salt=5)
    blob(img, cx + 5, hz - 9, 4, *c, salt=6)
    ground(img, hz, band, (196, 186, 118, 255), (156, 152, 74, 255), 23, speck=(206, 178, 96, 255), speckle=0.3)
    # Wind running through the grass.
    for y in range(hz + 2, H):
        for x in range(W):
            n = value_noise(x * 0.35 + y * 1.5, y * 1.0, 6, 29)
            if n > 0.74:
                img[y][x] = mix(img[y][x], lit((236, 222, 150, 255), band), 0.45)
    # Tall grass in front.
    for _ in range(170 + band * 20):
        x, y = rng.randrange(W), rng.randrange(hz + 26, H + 4)
        if battle and abs(x - 64) < 52 and y < 112:
            continue
        h = 4 + int((y - hz) / 6) + rng.randrange(4)
        tone = rng.choice(((170, 160, 80, 255), (196, 176, 96, 255), (140, 140, 64, 255)))
        blades(img, x, min(H - 1, y), h, 0.9 + rng.random(), lit(tone, band), lit((226, 206, 130, 255), band))


def storm(img: Img, band: int, hz: int, cx: int, rng: random.Random) -> None:
    """A thunderhead: a billowing tower under a flat anvil, rain below and, at night, lightning."""
    top, mid, low = (lit(p, band, 0.3) for p in ((240, 236, 238, 255), (180, 180, 198, 255), (110, 114, 142, 255)))

    def half_width(y):
        if y < 12:
            return 0
        if y < 22:  # the anvil spreads downwind
            return 52 - (y - 12) * 3.4
        return 17 + (y - 22) * 0.18 + 5 * math.sin(y / 6)

    def inside(x, y):
        w = half_width(y)
        shift = (22 - y) * 1.6 if y < 22 else 0
        return w > 0 and abs(x - cx - shift) < w - 4 * value_noise(x, y, 6, 45)

    for y in range(12, hz):
        for x in range(cx - 60, cx + 90):
            if 0 <= x < W and inside(x, y):
                shade = 0.0 if not inside(x - 3, y - 2) else 1.0 if not inside(x + 3, y + 2) else 0.5
                shade += (y - 22) / (hz - 22) * 0.6 if y > 22 else 0
                shade += (value_noise(x, y, 9, 46) - 0.5) * 0.4
                c = top if shade < 0.35 else mid if shade < 0.9 else low
                img[y][x] = c
    for y in range(hz - 10, hz):  # rain shafts under the base
        for x in range(cx - 22, cx + 18):
            if (x + y // 2) % 3 == 0:
                put(img, x, y, mix(img[y][x], low, 0.7))
    if band == 5:
        x, y = cx - 4, hz - 14
        glow(img, cx - 2, hz - 10, 26, (210, 220, 255, 255), 0.55)
        while y < hz:
            put(img, x, y, (255, 250, 210, 255))
            put(img, x + 1, y, (220, 230, 255, 255))
            y += 1
            x += rng.choice((-1, 0, 1, 1))


def swamp(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 50 if battle else 74
    bank = H if battle else 100
    sky(img, band, hz, rng, clouds=0.25, cloud_band=(6, 36))
    # A distant line of bald cypress and tupelo, hung with moss.
    far = [lit(p, band, 0.6) for p in ((96, 120, 90, 255), (74, 98, 78, 255), (58, 80, 66, 255))]
    for y in range(hz - 6, hz):
        for x in range(W):
            img[y][x] = far[2]
    x = -4
    while x < W + 6:
        top = hz - 10 - rng.random() * 14
        for y in range(int(top), hz):
            put(img, int(x), y, far[2])
        for k in range(2):
            rx, ry = 6 + rng.random() * 5, 2.5 + rng.random()
            oy = top + k * 5
            for yy in range(int(oy - ry), int(oy + ry) + 1):
                for xx in range(int(x - rx), int(x + rx) + 1):
                    if ((xx - x) / rx) ** 2 + ((yy - oy) / ry) ** 2 <= 1 + (value_noise(xx, yy, 2, 31) - 0.5) * 0.6:
                        put(img, xx, yy, far[0] if yy < oy else far[1])
            for xx in range(int(x - rx) + 1, int(x + rx), 2):
                for yy in range(int(oy + ry), int(oy + ry) + int(value_noise(xx, k, 2, 32) * 5)):
                    put(img, xx, yy, mix(far[1], (200, 200, 190, 255), 0.25))
        x += 7 + rng.random() * 9
    reflect(img, hz, bank, lit((40, 70, 72, 255), band), 0.55, 33)
    # Lily pads and cypress knees on the water.
    for _ in range(18):
        lx, ly = rng.randrange(W), rng.randrange(hz + 6, bank - 2)
        if battle and (abs(lx - 176) < 44 and abs(ly - 64) < 12 or abs(lx - 64) < 54 and abs(ly - 104) < 14):
            continue
        rx = 2 + (ly - hz) // 9
        for yy in range(ly - 1, ly + 2):
            for xx in range(lx - rx, lx + rx + 1):
                if ((xx - lx) / rx) ** 2 + (yy - ly) ** 2 <= 1.2 and (xx, yy) != (lx + 1, ly):
                    put(img, xx, yy, lit((76, 128, 64, 255) if yy == ly - 1 else (56, 100, 52, 255), band))
    for _ in range(6):
        kx, ky = rng.randrange(W), rng.randrange(hz + 8, bank - 4)
        for k in range(4):
            for xx in range(kx - (3 - k) // 2, kx + (3 - k) // 2 + 1):
                put(img, xx, ky - k, lit((110, 92, 72, 255) if xx <= kx else (80, 66, 54, 255), band, 0.1))
    if band == 5:  # the moon's path on the water
        for y in range(hz + 2, min(bank, hz + 44)):
            for x in range(190, 203):
                if (x + y * 3) % 5 < 2 and abs(x - 196) < 3 + (y - hz) // 8:
                    put(img, x, y, (200, 210, 220, 255))
    # Big cypress trees with Spanish moss, at the sides: tiers of flat foliage on
    # branches up the trunk.
    trees = ((14, -4), (W - 26, 0)) + (((100, 10),) if band >= 3 and not battle else ())
    for tx, top in trees:
        foot = (bank if not battle else hz + 24) + 2
        trunk(img, tx, top + 10, foot, 6, lit((122, 104, 86, 255), band, 0.1), lit((80, 66, 56, 255), band, 0.1), flare=6)
        crown = [lit(p, band, 0.1) for p in ((100, 134, 72, 255), (70, 104, 58, 255), (46, 76, 46, 255))]
        moss = lit((156, 166, 138, 255), band, 0.1)
        for k in range(5):
            oy = top + 4 + k * 9 + rng.randrange(4)
            side = 1 if k % 2 else -1
            ox = tx + 3 + side * (6 + rng.randrange(6))
            rx, ry = 9 + rng.randrange(6), 3
            for x in range(min(ox, tx + 3), max(ox, tx + 3)):  # the branch
                put(img, x, oy + 2, lit((80, 66, 56, 255), band, 0.1))
            for y in range(oy - ry, oy + ry + 1):
                for x in range(ox - rx, ox + rx + 1):
                    if ((x - ox) / rx) ** 2 + ((y - oy) / ry) ** 2 <= 1 + (value_noise(x, y, 2, k + tx) - 0.5) * 0.7:
                        put(img, x, y, crown[0] if y < oy - 1 else crown[1] if y < oy + 2 else crown[2])
            for x in range(ox - rx + 1, ox + rx, 2):
                for y in range(oy + 2, oy + 3 + int(value_noise(x, k, 2, 60 + k) * 10)):
                    put(img, x, y, moss)
    if not battle:  # the mud bank and sawgrass where the party stands
        ground(img, bank, band, (92, 84, 56, 255), (70, 60, 44, 255), 37, speck=(110, 104, 66, 255), speckle=0.15, depth=0)
        for y in range(bank, bank + 2):
            for x in range(W):
                img[y][x] = lit((128, 116, 78, 255), band)
        for _ in range(220):
            x, y = rng.randrange(W), rng.randrange(bank + 10, H + 2)
            blades(img, x, min(H - 1, y), 6 + rng.randrange(8), rng.random() - 0.3, lit((120, 128, 62, 255), band), lit((168, 160, 86, 255), band))
    if band >= 4:
        fireflies(img, rng, 10 if band == 4 else 20, hz - 10, (bank if not battle else 120) - 6, (200, 255, 160, 255))


def rockies(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 54 if battle else 82
    sky(img, band, hz, rng, clouds=0.18, cloud_band=(4, 26))
    snow, snow_shade = (244, 246, 252, 255), (196, 206, 232, 255)
    rock, rock_shade = (146, 134, 154, 255), (102, 94, 116, 255)

    def peaks(hs, far, snowline):
        sunlit = sunlit_faces(hs, 57)

        def at(x, y, hs):
            facing_sun = sunlit(x, y)
            line = snowline + 10 * value_noise(x, y, 6, 51)
            c = (snow if facing_sun else snow_shade) if y < line else (rock if facing_sun else rock_shade)
            if y >= line and value_noise(x, y * 2, 3, 52) > 0.78:
                c = snow_shade  # snow caught in gullies
            return lit(c, band, far)
        return at

    far_hs = [hz - 26 - 46 * ridged(x, 61) for x in range(W)]
    fill_below(img, far_hs, peaks(far_hs, 0.6, hz - 48 + band * 3), hz)
    near_hs = [hz - 8 - 30 * ridged(x + 333, 71) for x in range(W)]
    fill_below(img, near_hs, peaks(near_hs, 0.3, hz - 26), hz)
    # A band of spruce below the treeline, thinning as you climb.
    for _ in range(max(10, 60 - band * 8)):
        sx = rng.randrange(W)
        spruce(img, sx, hz + rng.randrange(-2, 3), 7 + rng.randrange(7), 5 + rng.random() * 3,
               lit((52, 88, 66, 255), band, 0.2), lit((32, 60, 48, 255), band, 0.2), lit(snow, band, 0.2) if band >= 3 else None)
    # Alpine meadow giving way to scree, more snow the higher you go.
    ground(img, hz, band, (118, 136, 92, 255), (132, 126, 124, 255), 53, speck=(176, 170, 172, 255), speckle=0.35)
    for y in range(hz, H):
        for x in range(W):
            if value_noise(x, y * 2.5, 14, 55) > 0.9 - band * 0.04:
                img[y][x] = lit(snow if value_noise(x, y, 3, 56) > 0.3 else snow_shade, band, (1 - (y - hz) / (H - hz)) * 0.3)
    for _ in range(16 + band * 2):
        bx, by = rng.randrange(W), rng.randrange(hz + 8, H)
        if battle and (abs(bx - 64) < 56 and abs(by - 104) < 16 or abs(bx - 176) < 46 and abs(by - 64) < 14):
            continue
        r = 2 + (by - hz) / 10 * rng.random() + 1
        blob(img, bx, by, r, lit((186, 180, 186, 255), band), lit((140, 134, 142, 255), band), lit((96, 90, 100, 255), band), salt=bx, rough=0.2)
    if not battle:
        spruce(img, 12, 120, 54, 22, lit((48, 84, 60, 255), band), lit((28, 54, 42, 255), band), lit(snow, band) if band >= 3 else None)
        spruce(img, W - 10, 124, 66, 26, lit((48, 84, 60, 255), band), lit((28, 54, 42, 255), band), lit(snow, band) if band >= 3 else None)


def desert(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 56 if battle else 84
    sky(img, band, hz, rng, clouds=0.12, cloud_band=(6, 22))
    if band == 5:  # the Milky Way
        for _ in range(500):
            u = rng.random() * W
            v = 40 - u * 0.16 + rng.gauss(0, 5)
            x, y = int(u), int(v)
            if 0 <= y < hz - 10:
                put(img, x, y, mix(img[y][x], (210, 214, 236, 255), 0.25 + rng.random() * 0.5))
    # Mesas and buttes: flat tops, cliffs, a slope of fallen rock at the foot.
    strata = [(204, 106, 66, 255), (184, 90, 58, 255), (214, 128, 82, 255), (170, 80, 54, 255)]
    hs = [hz] * W
    cliff = [False] * W
    forms = [(0, 70, 30), (84, 118, 42), (150, 156, 20), (176, 240, 34)] if not battle else [(0, 60, 22), (96, 112, 30), (190, 240, 26)]
    for a, b, height in forms:
        top = hz - height
        for x in range(W):
            if a <= x <= b:
                h = top
            else:
                gap = a - x if x < a else x - b
                h = top + gap * 2.6 if gap < 4 else top + 10 + (gap - 4) * 0.9
            if h < hs[x]:
                hs[x], cliff[x] = h, not (a <= x <= b)

    def rock_at(x, y, hs):
        c = strata[int((y + value_noise(x, 0, 12, 81) * 3) // 3) % len(strata)]
        if cliff[x] and x > W // 2 or value_noise(x, y, 5, 82) > 0.8:
            c = mix(c, (90, 40, 40, 255), 0.35)
        if y == int(hs[x]):
            c = mix(c, (255, 220, 170, 255), 0.25)
        return lit(c, band, 0.42)
    fill_below(img, hs, rock_at, hz)
    ground(img, hz, band, (220, 172, 122, 255), (200, 142, 96, 255), 83, speck=(168, 112, 80, 255), speckle=0.25)
    # Creosote and saguaro.
    for _ in range(26 + band * 2):
        bx, by = rng.randrange(W), rng.randrange(hz + 3, H)
        if battle and (abs(bx - 64) < 54 and abs(by - 104) < 14 or abs(bx - 176) < 44 and abs(by - 64) < 12):
            continue
        r = 1 + (by - hz) / 14
        c = [lit(p, band, 0.2) for p in ((128, 132, 70, 255), (96, 104, 56, 255), (70, 76, 44, 255))]
        blob(img, bx, by - r * 0.6, r, *c, salt=bx + by, rough=0.6)
    spots = [(30, 122, 44), (200, 112, 34)] if not battle else [(14, 92, 40), (222, 74, 26)]
    spots += [(128, hz + 10, 14)] if band >= 2 and not battle else []
    for sx, base, h in spots:
        saguaro(img, sx, base, h, band, rng)


def saguaro(img: Img, cx: int, base: int, h: int, band: int, rng: random.Random) -> None:
    light, mid, dark = lit((120, 160, 86, 255), band), lit((84, 128, 66, 255), band), lit((56, 90, 52, 255), band)
    w = max(3, h // 7)

    def column(x0, y0, y1, w):
        for y in range(y0, y1):
            for x in range(x0, x0 + w):
                k = x - x0
                c = light if k == 0 else dark if k == w - 1 else mid
                if k and k < w - 1 and k % 2 == 0:
                    c = mix(c, dark, 0.4)  # ribs
                if y == y0 and k in (0, w - 1):
                    continue  # a rounded top
                put(img, x, y, c)

    column(cx, base - h, base, w)
    aw = w - 1
    for side, at, up in ((-1, h * 0.5, h * 0.3), (1, h * 0.62, h * 0.22)):
        ay = int(base - at)
        x0 = cx - 3 - aw if side < 0 else cx + w + 2
        for y in range(ay, ay + aw):  # the elbow
            for x in (range(x0, cx) if side < 0 else range(cx + w, x0 + aw)):
                put(img, x, y, mid)
        column(x0, int(ay - up), ay + aw, aw)


def arctic(img: Img, band: int, battle: bool, rng: random.Random) -> None:
    hz = 54 if battle else 82
    sky(img, band, hz, rng, clouds=0.15, cloud_band=(4, 24))
    if band >= 4:
        aurora(img, band, hz)
    snow, snow_shade = (240, 244, 250, 255), (198, 214, 236, 255)
    # A low, smooth range: wind-scoured snow with rock on the steep shaded faces.
    hs = [hz - 4 - 30 * ridged(x * 0.7, 91) ** 1.3 for x in range(W)]

    sunlit = sunlit_faces(hs, 92)

    def range_at(x, y, hs):
        c = snow if sunlit(x, y) else snow_shade
        if not sunlit(x, y) and value_noise(x, y * 1.5, 4, 92) > 0.7:
            c = (140, 154, 178, 255)  # rock on the steep shaded faces
        return lit(c, band, 0.5)
    fill_below(img, hs, range_at, hz)
    ground(img, hz, band, (228, 236, 246, 255), (220, 230, 244, 255), 93, tex=0.0)
    for y in range(hz, H):
        for x in range(W):
            t = (y - hz) / (H - hz)
            n = value_noise(x, y * 4, 20, 94)
            if n > 0.66:  # soft blue drifts
                img[y][x] = dithered(img[y][x], lit(snow_shade, band, (1 - t) * 0.4), min(1.0, (n - 0.66) * 8), x, y)
            n = value_noise(x, y * 5, 12, 95) * 0.7 + value_noise(x, y * 5, 4, 96) * 0.3
            if n > 0.8 + band * 0.03:  # tundra showing through, less of it further out
                img[y][x] = lit((128, 112, 84, 255) if n > 0.83 + band * 0.03 else (166, 156, 128, 255), band, (1 - t) * 0.4)
    for _ in range(30):  # wind ridges in the snow (sastrugi)
        sx, sy = rng.randrange(W), rng.randrange(hz + 3, H)
        n = 2 + (sy - hz) // 8
        for k in range(n):
            put(img, sx + k, sy, lit(snow_shade, band))
            put(img, sx + k + 1, sy - 1, lit((255, 255, 255, 255), band))
    for _ in range(14 if band < 4 else 6):  # glints of ice
        put(img, rng.randrange(W), rng.randrange(hz + 4, H), lit((255, 255, 255, 255), band) if band < 4 else (180, 255, 220, 255))
    if not battle:  # a drift on each side of the view
        for cx, cy, rx in ((0, 124, 60), (W, 120, 54)):
            for y in range(cy - 16, H):
                for x in range(cx - rx, cx + rx):
                    d = ((x - cx) / rx) ** 2 + ((y - cy) / 16) ** 2
                    if d <= 1:
                        put(img, x, y, dithered(lit(snow, band), lit(snow_shade, band), min(1.0, (y - cy + 14) / 18), x, y))


def aurora(img: Img, band: int, hz: int) -> None:
    """Curtains of light: a wavy lower hem, rays fading upward, green below and violet at the top."""
    strength = 0.4 if band == 4 else 0.8
    for x in range(W):
        hem = 34 + 9 * math.sin(x / 31) + 5 * math.sin(x / 11 + 1)
        height = 16 + 18 * value_noise(x, 0, 9, 98)
        ray = 0.45 + 0.55 * value_noise(x, 0, 2.5, 99)
        for y in range(max(0, int(hem - height)), min(hz - 4, int(hem) + 2)):
            k = min(1.0, max(0.0, (hem - y) / height))  # 0 at the hem, 1 at the top
            f = (1 - k) ** 1.4 * ray * strength if y <= hem else 0.5 * ray * strength
            colour = mix((110, 255, 170, 255), (190, 120, 255, 255), max(0.0, k - 0.45) * 1.8 if band == 5 else 0)
            img[y][x] = mix(img[y][x], colour, f)


PAINTERS = [forest, plains, swamp, rockies, desert, arctic]

# Ground patches for battle: where the wild creature stands, and where yours stands.
GROUND_PATCH = [
    ((104, 132, 68, 255), (66, 90, 44, 255)),  # leaf litter and moss
    ((196, 184, 108, 255), (140, 128, 64, 255)),  # flattened grass
    ((122, 108, 74, 255), (78, 66, 48, 255)),  # a mud island
    ((168, 162, 170, 255), (108, 102, 114, 255)),  # a granite slab
    ((218, 160, 108, 255), (164, 104, 72, 255)),  # sandstone
    ((244, 248, 252, 255), (178, 198, 224, 255)),  # packed snow
]


def paint(location: int, band: int, battle: bool) -> Img:
    """One background. Locations past the six painted here reuse a painter by id."""
    kind = location % len(PAINTERS)
    rng = random.Random(f"creature_dive/bg/{location}/{band}/{'battle' if battle else 'explore'}")
    img = blank(W, H)
    PAINTERS[kind](img, band, battle, rng)
    if battle:
        top, rim = GROUND_PATCH[kind]
        for i, (cx, cy, rx, ry) in enumerate(((176, 64, 40, 9), (64, 104, 50, 10))):
            platform(img, cx, cy, rx, ry, lit(top, band), lit(rim, band), salt=200 + i)
    return img

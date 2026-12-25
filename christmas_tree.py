"""A Christmas tree made of code. Every cell is a letter, every letter lives in 3D."""

import numpy as np

TAU = 2 * np.pi
BAR = 120 / 106.8  # one bar of the carol, in seconds
NOTES = np.array([0, 1 / 3, 1 / 2, 2 / 3])  # ding, dong-dong, ding

# the score, in bars
COMET, GROW, GARLAND, BALLS, GIFTS = 0, 1, 5, 7, 9
HUSH, STAR, WISH, END = 11, 12, 13, 18

Y0, Y1 = 0.34, 2.36  # first and last whorl of branches
TIP = np.array([0, 2.69, 0])  # where the star lives

NEEDLE, SNOW, TRUNK, TINSEL, BALL, LIGHT, WRAP, RIBBON, GOLD = range(9)
SPROUT, POP, DROP, SPIN = range(4)  # the ways a letter comes to life

WHITE, RED, ROYAL = (0.92, 0.95, 1.0), (0.86, 0.03, 0.05), (0.05, 0.16, 0.86)
AMBER, EMERALD, SILVER = (1.0, 0.56, 0.08), (0.02, 0.42, 0.17), (0.72, 0.80, 0.92)


def note(bar, k):
    """The second when the k-th note after `bar` rings."""
    return BAR * (bar + np.asarray(k) // 4 + NOTES[np.asarray(k) % 4])


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def polar(angle, r=1.0, y=0.0):
    angle, r, y = np.broadcast_arrays(angle, r, y)
    return np.stack([np.cos(angle) * r, y, np.sin(angle) * r], -1).astype(float)


def sphere(n):
    """n points spread evenly on a ball, like seeds on a sunflower."""
    y = 1 - 2 * (np.arange(n) + 0.5) / n
    return polar(np.arange(n) * 2.39996, np.sqrt(1 - y * y), y)


def envelope(y):
    """How far the branches reach at height y."""
    return 0.98 * np.clip((Y1 + 0.10 - y) / (Y1 + 0.10 - Y0), 0, 1) ** 0.88


def spread(points, n):
    """Pick n points as far from each other as possible."""
    chosen, d = [0], np.full(len(points), np.inf)
    for _ in range(n - 1):
        d = np.minimum(d, ((points - points[chosen[-1]]) ** 2).sum(1))
        chosen.append(int(d.argmax()))
    return np.array(chosen)


class Letters:
    """Where each letter lives, what it is made of and when it is born."""

    def __init__(self):
        self.rows = []

    def add(self, pos, normal, colour, stuff, born, home, motion, shade=1.0, seed=0):
        n = len(pos)
        cols = (pos, normal, colour, home, stuff, born, seed, shade, motion)
        wide = (3, 3, 3, 3, 1, 1, 1, 1, 1)
        fit = [
            np.broadcast_to(np.asarray(c, float).reshape(-1, w), (n, w))
            for c, w in zip(cols, wide, strict=True)
        ]
        self.rows.append(np.concatenate(fit, 1).astype("f4"))


# ----------------------------------------------------------------- a star falls
def comet(t, rng):
    """It crosses the sky, touches the snow, and the tree grows from there."""
    land = GROW * BAR
    start = np.array([-3.6, 5.4, -3.4])
    late = rng.random(2600) ** 1.6 * 0.75  # the tail is the same star, a bit later
    k = (t - late + 0.80) / (land + 0.80)
    fly = start * (1 - np.clip(k, 0, 1)[:, None] ** 1.35)
    fly += rng.normal(0, 1, (2600, 3)) * (0.006 + 0.075 * late[:, None])
    alive = (k > -0.25) & (k < 1)
    glow = np.exp(-late * 4.6) * alive
    return fly, glow


# ------------------------------------------------- the tree grows, note by note
def grow(q, rng):
    tips, hooks = [], []
    for i in range(16):
        y = Y0 + (Y1 - Y0) * (i / 15) ** 0.94
        u = i / 15
        born = note(GROW, i)  # one whorl of branches for every note
        for b in range(round(13 - 8 * u)):
            a = TAU * (b + 0.35 * rng.random()) / round(13 - 8 * u) + i * 0.83
            L = envelope(y) * (1.0 if i % 2 == 0 else 0.84) * rng.uniform(0.93, 1.06)
            branch(q, rng, y, u, a, L, born)
            for s, w in ((0.98, 0), (0.66, 1), (0.66, -1), (0.36, 1)):
                tips.append(bend(s, w * 0.8, y, u, a, L)[0])
            hooks.append(bend(0.93, 0, y, u, a, L)[0])

    # a dark heart, so nothing shows through the branches
    y = rng.uniform(Y0 - 0.02, Y1, 26000)
    a = rng.random(26000) * TAU
    q.add(polar(a, 0.42 * envelope(y), y), polar(a, 1, 0.2), (0.012, 0.075, 0.04),
          NEEDLE, GROW * BAR + (y - Y0) * 1.9 + 0.2, polar(a, 0, y), SPROUT, 0.5)  # fmt: skip

    # the trunk
    y, a = rng.uniform(0, 0.5, 16000), rng.random(16000) * TAU
    bark = 0.7 + 0.3 * np.sign(np.sin(a * 11 + y * 9))
    q.add(polar(a, 0.085, y), polar(a), np.outer(bark, (0.30, 0.14, 0.06)),
          TRUNK, GROW * BAR + y * 0.3, polar(a, 0.02, 0), SPROUT)  # fmt: skip
    return np.array(tips), np.array(hooks)


def bend(s, w, y, u, a, L):
    """A point of a branch: s from trunk to tip, w across the fan of its twigs."""
    s, w = np.broadcast_arrays(np.atleast_1d(s).astype(float), np.atleast_1d(w))
    fan = 0.40 * L**0.8 * (s + 0.05) ** 0.45 * np.clip(1.04 - s, 0, 1) ** 0.72
    r = L * s
    lift = (0.42 * u - 0.02) * r - 0.21 * r**2 + 0.055 * s**5
    side = w * fan
    return polar(a, r, y + lift - 0.10 * side**2) + polar(a + TAU / 4) * side[:, None]


def branch(q, rng, y, u, a, L, born):
    n = int(900 + 8200 * L**1.6)
    twig = (rng.integers(0, 15, n) + 0.5) / 15
    v = rng.random(n) ** 0.8 * rng.choice([-1, 1], n)
    s = np.clip(twig + 0.16 * np.abs(v) + rng.normal(0, 0.010, n), 0, 1)
    thick = rng.normal(0, 1, n)
    p = bend(s, v, y, u, a, L) + rng.normal(0, 0.007, (n, 3))
    p[:, 1] += 0.014 * thick
    normal = polar(a) * 0.45 + [0, 0.8, 0] + rng.normal(0, 0.30, (n, 3))
    normal[:, 1] += 0.5 * thick
    fresh = 0.35 * s**2 + 0.65 * np.abs(v) * s  # new needles are lighter
    fresh = fresh[:, None] * rng.uniform(0.6, 1.3, (n, 1))
    green = np.array([0.006, 0.26, 0.060]) + fresh * [0.10, 0.62, 0.10]
    shade = (0.10 + 0.90 * s**1.25) * np.where(thick > -0.4, 1.0, 0.45)
    snow = (thick > 0.35) & (rng.random(n) < 0.24 * s**1.4)
    q.add(p, unit(normal), np.where(snow[:, None], WHITE, green),
          np.where(snow, SNOW, NEEDLE), born + 0.16 * s, polar(a, 0.03, y - 0.05),
          SPROUT, np.where(snow, 1.0, shade), rng.random(n))  # fmt: skip


# ---------------------------------------------------- gold tinsel climbs around
def garland(q, rng):
    n = 60000
    k = np.sort(rng.random(n))
    y = Y0 + 0.08 + (Y1 - Y0 - 0.20) * k**0.92
    a = TAU * 4.6 * k + 0.6
    swag = 0.055 * np.abs(np.sin(a * 2.5)) * (1 - 0.6 * k)
    fluff = rng.normal(0, 1, (n, 3)) * (0.014 - 0.004 * k[:, None])
    line = polar(a, envelope(y) * 0.95 + 0.035, y - 0.13 * envelope(y) - swag)
    q.add(line + fluff, unit(fluff + polar(a) * 0.012), (1.0, 0.66, 0.16), TINSEL,
          BAR * (GARLAND + 2 * k), line, SPIN, 1.0, rng.random(n))  # fmt: skip


# ---------------------------------------------------- glass balls, on the notes
def baubles(q, rng, hooks):
    ball = sphere(2200)
    low = hooks[hooks[:, 1] < 2.12]
    for k, c in enumerate(low[spread(low, 44)]):
        r = 0.052 + 0.036 * (1 - c[1] / Y1) * rng.uniform(0.8, 1.2)
        c = c + polar(np.arctan2(c[2], c[0]), 0.05) - [0, r + 0.012, 0]
        colour = (RED, AMBER, RED, ROYAL, RED, AMBER, RED)[k % 7]
        q.add(c + ball * r, ball, colour, BALL, note(BALLS, k % 8), c, POP)
        cap = c + [0, r, 0] + ball[:260] * [0.016, 0.014, 0.016]
        q.add(cap, ball[:260], AMBER, TINSEL, note(BALLS, k % 8), c, POP)


# -------------------------------------------------- eight presents, eight notes
def presents(q, rng):
    boxes = [  # angle, distance, width, height, depth, turn, paper, ribbon
        (0.20, 1.02, 0.40, 0.31, 0.36, 0.3, RED, AMBER),
        (2.55, 1.04, 0.38, 0.36, 0.38, 0.9, WHITE, RED),
        (4.75, 1.02, 0.42, 0.27, 0.34, 0.1, ROYAL, SILVER),
        (1.35, 1.06, 0.34, 0.25, 0.42, 0.5, AMBER, RED),
        (3.62, 1.08, 0.33, 0.42, 0.33, 0.2, RED, WHITE),
        (5.60, 1.05, 0.36, 0.33, 0.33, 1.1, EMERALD, RED),
        (1.98, 1.30, 0.22, 0.19, 0.22, 0.7, ROYAL, WHITE),
        (5.18, 1.32, 0.23, 0.20, 0.23, 0.4, RED, AMBER),
    ]
    for k, (a, far, w, h, d, turn, paper, tie) in enumerate(boxes):
        born, home = note(GIFTS, k), polar(a, far)
        size = np.array([w, h, d]) / 2
        for axis in range(3):
            for side in (-1, 1):
                n = int(110000 * np.delete(size, axis).prod() * 4)
                p = rng.uniform(-1, 1, (n, 3))
                p[:, axis] = side
                lid = p[:, 1] > 0.52
                band = np.abs(np.delete(p * size, [axis, 1], 1)).min(1) < 0.030
                if axis == 1:
                    band = np.abs(p[:, [0, 2]] * size[[0, 2]]).min(1) < 0.030
                p = p * size * np.where(lid, 1.05, 1.0)[:, None] + [0, h / 2, 0]
                edge = abs(p[:, 1] - 0.75 * h) < 0.010  # the line under the lid
                edge = np.where(edge & ~band, 0.45, 1.0)
                q.add(turned(p, turn) + home, turned(np.eye(3)[[axis]] * side, turn),
                      np.where(band[:, None], tie, paper), np.where(band, RIBBON, WRAP),
                      born, home, DROP, edge, rng.random(n))  # fmt: skip
        for loop in (-1, 1):  # the bow
            b = sphere(1500) * [0.082, 0.042, 0.036]
            b[:, 1] += 0.35 * np.abs(b[:, 0])
            b = turned(b + [loop * 0.074, h + 0.040, 0], turn + 0.5) + home
            q.add(b, turned(sphere(1500), turn), tie, RIBBON, born, home, DROP)


def turned(p, a):
    c, s = np.cos(a), np.sin(a)
    return p @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


# ----------------------------------- hush... the star opens, the tree lights up
def star(q, rng):
    k = np.arange(11) * TAU / 10 + TAU / 4
    r = np.where(np.arange(11) % 2 == 0, 0.255, 0.108)
    rim = np.stack([np.cos(k) * r, np.sin(k) * r, 0 * k], 1)
    for i in range(10):
        for side in (-1, 1):
            tri = np.array([rim[i], rim[i + 1], [0, 0, 0.085 * side]])
            face = unit(np.cross(tri[1] - tri[0], tri[2] - tri[0])) * side
            w = rng.dirichlet([1, 1, 1], 2600)
            q.add(w @ tri + TIP, face, (1.0, 0.70, 0.20), GOLD, STAR * BAR, TIP, POP,
                  1.0, rng.random(2600))  # fmt: skip


def lights(q, rng, tips):
    """Fairy lights on the twigs: they wake up from the star down to the snow."""
    where = tips[spread(tips, 240)] + rng.normal(0, 0.012, (240, 3))
    bulb = sphere(120)
    for i, c in enumerate(where):
        wake = STAR * BAR + 0.05 + 0.85 * BAR * (TIP[1] - c[1]) / TIP[1]
        q.add(c + bulb * 0.019, bulb, WHITE, LIGHT, wake, c, POP, 1.0, i)
    return where


# --------------------------------------------------------- and a wish, in light
def wish(t, rng, words="MERRY CHRISTMAS"):
    """Letters stand in the snow. Each one searches the alphabet, then finds itself."""
    out = []
    for i, letter in enumerate(words):
        age = t - BAR * (WISH + i / 9)
        if age < 0 or letter == " ":
            continue
        found = age > 0.34
        shown = letter if found else chr(rng.integers(33, 127))
        jump = 0.10 * np.exp(-5 * age) * np.abs(np.sin(11 * age))
        glow = 1.0 + 2.2 * np.exp(-6 * max(age - 0.34, 0)) + 0.18 * np.sin(4 * t - i)
        x = (i - len(words) / 2 + 0.5) * 0.118
        out.append((shown, x, 0.060 + jump, 1.80, glow))
    return out


def build(seed=24):
    rng = np.random.default_rng(seed)
    q = Letters()
    tips, hooks = grow(q, rng)
    garland(q, rng)
    baubles(q, rng, hooks)
    presents(q, rng)
    star(q, rng)
    bulbs = lights(q, rng, tips)
    return np.concatenate(q.rows), bulbs


if __name__ == "__main__":
    points, bulbs = build()
    print(f"{len(points):,} points, {len(bulbs)} lights. Merry Christmas.")

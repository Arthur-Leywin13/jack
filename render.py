# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "pillow", "moderngl", "imageio-ffmpeg"]
# ///
"""Renders the ASCII Christmas tree: christmas_tree.py in, an MP4 out.

    uv run render.py                                  the whole reel, 20 seconds, with the music
    uv run render.py --words "HELLO ROME"             your words in the snow, up to 15 characters
    uv run render.py --handle @you                    your name in the corner
    uv run render.py --still 18                       one frame, at second 18, to try things fast

The scene lives in christmas_tree.py: 1.5 million points, each with a place, a colour, a material
and the second it is born. This file moves the camera, lights the points with shaders.py, and
turns every 12 x 18 pixel cell into the letter that looks most like what is behind it.

By Luca Radez.
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
import time
import tokenize
from functools import cache
from pathlib import Path

import christmas_tree as T
import numpy as np
import shaders as G
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
MUSIC = HERE / "carol.m4a"
FONT = HERE / "fonts"

W, H, FPS = 1080, 1920, 30
ART = 1296  # the tree above, the code below
CW, CH = 12, 18  # one letter. Smaller looks richer here, but Instagram smears it
COLS, ROWS = W // CW, ART // CH
SX, SY = COLS * 4, ROWS * 6
HEADER, LINE_H, LIVE_ROW = 48, 30, 6  # the code panel: header, line height, highlighted row
FOV = np.radians(41.5)
SECONDS = T.END * T.BAR
FRAMES = round(SECONDS * FPS)
MOON = np.array([-0.56, 0.66, 0.50]) / np.linalg.norm([-0.56, 0.66, 0.50])

# the letters each material can use: code for the needles, heavy signs for solid things
SET = {
    T.NEEDLE: "W&%#$8{}<>xvY;:^",
    T.SNOW: "#%*8&@+W",
    T.TRUNK: "|H#][!lI",
    T.TINSEL: "@*=~#+$-",
    T.BALL: "@&%80Oo:.",
    T.LIGHT: "@O0o*",
    T.WRAP: "#%&8B$=E+:-",
    T.RIBBON: "XH#%*N+",
    T.GOLD: "@#$&%8",
    10: ".,-_~=:+*%#",
    11: "^/\\|A!.:",
    12: ".++*",
    13: ".:+*'^%#",
}
RAYS = "-/|\\"
SNOWFLAKES = "*+.*+."  # what the snowflakes are made of
BLURS = (0, 5, 10, 17)  # blur of a flake, from in focus to very close to the lens


def bar(t: float) -> float:
    return t / T.BAR


def smooth(x: float | np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def between(t: float, a: float, b: float) -> float:
    """0 before bar `a`, 1 after bar `b`, smooth in between."""
    return float(smooth((bar(t) - a) / (b - a)))


# ---------------------------------------------------------------- camera and light over time
CAMERA_KEYS = np.array(
    [  # bar, camera height, camera distance, height it looks at
        (0.0, 0.50, 5.75, 1.56),
        (1.0, 0.60, 5.50, 1.42),
        (5.0, 1.40, 5.90, 1.36),
        (9.0, 1.80, 6.10, 1.24),
        (11.0, 1.45, 5.75, 1.32),
        (12.0, 1.10, 5.55, 1.40),
        (12.75, 1.90, 6.65, 1.25),
        (18.0, 2.08, 6.15, 1.23),
    ]
)


def camera(t: float) -> tuple[np.ndarray, np.ndarray]:
    b = min(bar(t), CAMERA_KEYS[-1, 0])
    i = int(np.clip(np.searchsorted(CAMERA_KEYS[:, 0], b, "right") - 1, 0, len(CAMERA_KEYS) - 2))
    a, c = CAMERA_KEYS[i], CAMERA_KEYS[i + 1]
    k = (b - a[0]) / (c[0] - a[0])
    k = 1 - (1 - k) ** 3 if i == 6 else (smooth(k) if i in (4, 5) else k * 0.35 + 0.65 * smooth(k))
    _, y, z, s = a + (c - a) * k
    for j in range(8):  # every present has weight: a tiny knock
        e = t - float(T.note(T.GIFTS, j))
        if 0 <= e < 0.35:
            y += 0.010 * np.exp(-e * 14) * np.cos(e * 60)
    e = t - T.STAR * T.BAR
    if 0 <= e < 0.5:
        y += 0.018 * np.exp(-e * 9) * np.cos(e * 48)
    return np.array([0.0, y, z]), np.array([0.0, s, 0.0])


def spin(t: float) -> float:
    """The turntable: one turn in twenty seconds, plus a push when the star opens."""
    e = max(0.0, bar(t) - T.STAR)
    return np.radians(17.8) * t + 0.55 * (1 - np.exp(-e * 1.6)) - 0.25


def matrices(t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cam, a = camera(t)
    forward = (a - cam) / np.linalg.norm(a - cam)
    right = np.cross(forward, [0, 1, 0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    v = np.eye(4)
    v[0, :3], v[1, :3], v[2, :3] = right, up, -forward
    v[:3, 3] = -v[:3, :3] @ cam
    f = 1 / np.tan(FOV / 2)
    n, z = 0.3, 60.0
    p = np.zeros((4, 4))
    p[0, 0], p[1, 1] = f * ART / W, f
    p[2, 2], p[2, 3], p[3, 2] = (z + n) / (n - z), 2 * z * n / (n - z), -1
    return p @ v, np.stack([right, up, -forward], 1), cam


def moon_matrix() -> np.ndarray:
    right = np.cross(-MOON, [0, 1, 0])
    right /= np.linalg.norm(right)
    up = np.cross(right, -MOON)
    c = np.array([0, 1.15, 0])
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = right / 1.95, up / 1.95, -MOON / 3.2
    m[:3, 3] = -m[:3, :3] @ c
    return m


WARM = np.array([1.0, 0.62, 0.24])
JEWELS = np.array(
    [[1.0, 0.10, 0.07], [1.0, 0.55, 0.10], [0.12, 1.0, 0.30], [0.14, 0.38, 1.0], [1.0, 0.16, 0.55]]
)


def lights_on(t: float, bulbs: np.ndarray) -> int:
    """How many fairy lights are awake: the number only goes up, even while they twinkle."""
    e = t - T.STAR * T.BAR - 0.05
    return int((e >= 0.85 * T.BAR * (T.TIP[1] - bulbs[:, 1]) / T.TIP[1]).sum())


def lights(t: float, bulbs: np.ndarray) -> np.ndarray:
    """Colour and strength of every fairy light: awake from the star down, then on the beat."""
    n = len(bulbs)
    r = np.random.default_rng(3)
    phase, tint, jewel = r.random(n), r.integers(0, 5, n), r.random(n) < 0.42
    wake = T.STAR * T.BAR + 0.05 + 0.85 * T.BAR * (T.TIP[1] - bulbs[:, 1]) / T.TIP[1]
    e = t - wake
    lit_up = np.clip(e / 0.07, 0, 1) * (1 + 1.9 * np.exp(-np.maximum(e, 0) * 5))
    b = bar(t)
    twinkle = 0.70 + 0.30 * np.sin(t * (2.2 + 3.0 * phase) + phase * T.TAU)
    pulse = np.exp(-((b % 1.0) * T.BAR) * 4.2) * (b > T.STAR + 1)
    # colours run down the tree in waves: a bar of gold, a bar of jewels
    ang = np.arctan2(bulbs[:, 2], bulbs[:, 0]) / T.TAU
    wave = (b - (T.STAR + 1.5)) - 0.55 * (1 - bulbs[:, 1] / T.Y1) - 0.12 * ang
    gem = smooth(wave / 0.45) * (0.62 + 0.38 * np.sin(wave * np.pi * 1.0))
    gem = np.where(jewel, gem, 0)
    pitch = np.floor(np.maximum(wave, 0) * 2).astype(int)
    colour = WARM + (JEWELS[(tint + pitch) % 5] - WARM) * np.clip(gem, 0, 1)[:, None]
    return (colour * (lit_up * twinkle * (1 + 0.55 * pulse))[:, None]).astype("f4")


def star(t: float) -> float:
    e = t - T.STAR * T.BAR
    if e < 0:  # during the hush the tip slowly charges
        return 0.16 * between(t, T.HUSH + 0.25, T.STAR) ** 2
    return 1.0 + 1.9 * np.exp(-e * 2.6) + 0.10 * np.sin(e * 5)


def flash(t: float) -> float:
    e = t - T.STAR * T.BAR
    return float(np.exp(-e * 2.3)) if e >= 0 else 0.0


def moon_power(t: float) -> float:
    """The night dims for the hush, then the moon comes back under the lights."""
    return 1.0 - 0.72 * between(t, T.HUSH, T.HUSH + 0.8) + 0.44 * between(t, T.STAR, T.STAR + 0.7)


def snow(t: float) -> float:
    return 0.22 + 0.78 * between(t, 2, T.END)


# ---------------------------------------------------------------- dust, snowflakes, stars
def turned(p: np.ndarray, a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.stack([c * p[..., 0] + s * p[..., 2], p[..., 1], -s * p[..., 0] + c * p[..., 2]], -1)


SPOTS = [
    (0.20, 1.02),
    (2.55, 1.04),
    (4.75, 1.02),
    (1.35, 1.06),
    (3.62, 1.08),
    (5.60, 1.05),
    (1.98, 1.30),
    (5.18, 1.32),
]


def night_sky() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    r = np.random.default_rng(12)
    n = 420
    x, y = r.uniform(-24, 24, n), r.uniform(1.0, 40, n)
    mag = r.random(n) ** 3.2
    tint = np.array([[0.72, 0.82, 1.0], [1.0, 0.95, 0.86], [0.60, 0.72, 1.0]])[r.integers(0, 3, n)]
    return np.stack([x, y, np.full(n, -40.0)], 1), mag, tint


def dust(t: float, stars: tuple[np.ndarray, np.ndarray, np.ndarray]) -> np.ndarray:
    """The loose particles of a frame: stars, comet, puffs of snow, sparks."""
    rows = []

    def put(p, c, r, m):
        n = len(p)
        rows.append(
            np.concatenate(
                [p, c, np.broadcast_to(np.reshape(r, (-1, 1)), (n, 1)), np.full((n, 1), m)], 1
            )
        )

    p, mag, tint = stars
    f = np.arange(len(p)) * 1.7
    twinkle = 0.72 + 0.28 * np.sin(t * (0.9 + (f % 2.3)) + f)
    put(
        p, tint * ((0.10 + 1.25 * mag) * twinkle * (0.75 + 0.25 * moon_power(t)))[:, None], 0.03, 12
    )
    r = np.random.default_rng(5)
    if t < T.GROW * T.BAR + 0.7:
        fly, glow = T.comet(t, r)
        head = glow[:, None] ** 2
        c = np.array([0.55, 0.72, 1.25]) * (1 - head) + np.array([1.9, 1.75, 1.45]) * head
        put(fly, c * glow[:, None] * 1.5, 0.013 + 0.034 * glow**2, 13)

    def burst(t0, centre, n, power, colour, g, life, seed, up=0.0):
        """Sparks in every direction from a point; with `up` at 1, only upwards."""
        e = t - t0
        if not 0 <= e < life:
            return
        q = np.random.default_rng(seed)
        v = q.normal(0, 1, (n, 3))
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        v[:, 1] = np.where(q.random(n) < up, np.abs(v[:, 1]), v[:, 1])
        v *= (power * q.random(n) ** 0.45)[:, None]
        lasts = life * (0.35 + 0.65 * q.random(n))
        for trail in range(4):  # every spark drags its own trail
            s = max(e - 0.028 * trail, 0)
            p = centre + v * (1 - np.exp(-s * 3.2))
            p[:, 1] = np.maximum(p[:, 1] - 0.5 * g * s * s, 0.012)
            k = np.clip(1 - e / lasts, 0, 1) ** 1.3 * 0.55**trail
            put(p, np.asarray(colour) * k[:, None], 0.010, 13)

    burst(T.GROW * T.BAR, np.zeros(3), 420, 1.25, (1.5, 1.6, 2.0), 1.3, 1.3, 40, 1.0)
    for j, (a, far) in enumerate(SPOTS):
        t0 = float(T.note(T.GIFTS, j))
        spot = turned(T.polar(a, far)[None], spin(t0))[0]
        burst(t0, spot, 170, 0.62, (0.8, 0.95, 1.3), 1.6, 0.75, 50 + j, 1.0)
    t0 = T.STAR * T.BAR
    burst(t0, T.TIP, 520, 2.1, (2.0, 1.25, 0.42), 0.85, 2.3, 70)
    if t > t0 + 0.4:  # a thread of gold dust falls around the tree, for ever
        q = np.random.default_rng(71)
        n = 240
        a, u, s = q.random(n) * T.TAU, q.random(n), q.uniform(0.10, 0.22, n)
        y = T.TIP[1] * (1 - (u + (t - t0) * s) % 1.0)
        rr = T.envelope(y) + 0.08 + 0.16 * q.random(n)
        k = (0.5 + 0.5 * np.sin(t * 5 * (0.6 + u) + a * 9)) ** 3 * smooth((t - t0 - 0.4) / 0.8)
        p = T.polar(a + spin(t) * 0.6 + u, rr, y)
        put(p, np.array([1.5, 1.05, 0.45]) * k[:, None], 0.009, 13)
    return np.concatenate(rows).astype("f4")


def wish(t: float, view: np.ndarray, words: str) -> np.ndarray:
    """The words, standing in the snow in front of the presents."""
    out = []
    r = np.random.default_rng(int(t * 15))
    for c, x, y, z, power in T.wish(t, r, words):
        p = view @ np.array([x, y, z, 1.0])
        sx, sy = (p[0] / p[3] * 0.5 + 0.5) * W, (0.5 - p[1] / p[3] * 0.5) * ART
        size = 0.098 * ART / (2 * np.tan(FOV / 2)) / p[3]
        k = len(BLURS) * len(SNOWFLAKES) + ord(c) - 33
        out.append([sx, sy, size, 0.0, *(np.array([1.0, 0.76, 0.36]) * 1.25 * power), 1.0, k, 0.9])
    return np.array(out, "f4").reshape(-1, 10)


class Flakes:
    """Real snow around the tree: every flake is a letter in space, with its own distance."""

    N = 1500

    def __init__(self) -> None:
        r = np.random.default_rng(9)
        n = self.N
        self.x, self.z = r.uniform(-4.6, 4.6, n), r.uniform(-9.0, 4.0, n)
        self.x *= np.clip((5.4 - self.z) / 4.6, 0.25, 2.6)
        self.y0, self.v = r.random(n), r.uniform(0.36, 0.70, n)
        self.a, self.g = r.random(n) * T.TAU, r.choice(6, n, p=[0.30, 0.18, 0.24, 0.12, 0.10, 0.06])
        self.s = r.uniform(0.75, 1.3, n)

    @staticmethod
    def slow_time(t: float) -> float:
        """In the hush the snow almost stops; with the star it starts again."""
        q = np.linspace(0, t, 160)
        v = (
            1
            - 0.80 * smooth((q / T.BAR - T.HUSH) / 0.7)
            + 0.80 * smooth((q / T.BAR - T.STAR) / 0.5)
        )
        return float(np.trapezoid(v, q)) if t > 0 else 0.0

    def frame(self, t: float, view: np.ndarray, cam: np.ndarray) -> np.ndarray:
        s = self.slow_time(t)
        tall = 6.4
        y = (self.y0 * tall - s * self.v) % tall - 0.9
        x = self.x + 0.10 * np.sin(s * 1.1 + self.a) + 0.05 * np.sin(s * 2.7 + self.a * 3)
        z = self.z + 0.08 * np.cos(s * 0.9 + self.a)
        p = np.stack([x, y, z, np.ones_like(x)], 1) @ view.T
        d = np.linalg.norm(np.stack([x, y, z], 1) - cam, axis=1)
        ok = (p[:, 3] > 0.45) & ((y > 0.0) | (z > 2.2))
        w = np.where(ok, p[:, 3], 1.0)
        sx, sy = (p[:, 0] / w * 0.5 + 0.5) * W, (0.5 - p[:, 1] / w * 0.5) * ART
        size = 0.046 * self.s * ART / (2 * np.tan(FOV / 2)) / w
        blur_amount = np.clip(np.abs(1 / w - 1 / 4.4) * 7.5 - 0.35, 0, 3.0)  # a wide open lens
        focus = np.where(w < 4.4, np.round(blur_amount), 0).astype(int)
        lod = np.log2(np.maximum(128 / (2 * size), 1))
        power = np.clip(1.10 - 0.085 * w, 0.20, 0.85) * np.array([1, 0.62, 0.42, 0.30])[focus]
        ok &= (sx > -130) & (sx < W + 130) & (sy > -130) & (sy < H + 130) & (size < 130)
        fade = np.clip((ART + 330 - sy) / 300, 0, 1)  # over the code it settles and fades
        power = np.where(sy > ART, power * fade * 0.75, power)
        near_tree = np.exp(-(x**2 + z**2) / 1.9) * np.exp(-((y - 1.4) ** 2) / 3)
        c = np.array([0.72, 0.84, 1.10]) * (0.55 + 0.45 * moon_power(t))
        c = c + np.array([1.0, 0.62, 0.26]) * (near_tree * min(star(t), 1.6) * 0.9)[:, None]
        q = np.stack([sx, sy, size, d, *c.T, power, self.g + len(SNOWFLAKES) * focus, lod], 1)[ok]
        return q[np.argsort(-q[:, 3])].astype("f4")


# ---------------------------------------------------------------- letters
def font(weight: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT / f"JetBrainsMonoNL-{weight}.ttf"), size)


def atlas() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The 128 letters, how much ink each has in six zones, and the set of every material."""
    k = 8
    f = font("Bold", 20.4 * k)
    atl = np.zeros((CH, CW * 128), "f4")
    zone = np.zeros((128, 8), "f4")
    for c in range(33, 127):
        im = Image.new("L", (CW * k, CH * k))
        ImageDraw.Draw(im).text((CW * k / 2, CH * k * 0.79), chr(c), 255, font=f, anchor="ms")
        a = np.asarray(im, "f4").reshape(CH, k, CW, k).mean((1, 3)) / 255
        atl[:, c * CW : (c + 1) * CW] = a
        r = np.array_split(np.arange(CH), 3)
        zone[c, :6] = [
            a[r[i]][:, j * CW // 2 : (j + 1) * CW // 2].mean() for i in range(3) for j in range(2)
        ]
    zone /= zone.max()
    sets = np.zeros((14, 16), "f4")
    for m, s in SET.items():
        sets[m, : len(s)] = [ord(c) for c in s]
    sets[13, 12:] = [ord(c) for c in RAYS]
    return atl, zone.reshape(128, 2, 4), sets


def glyphs() -> np.ndarray:
    """The letters off the grid: snowflakes at four focus steps, then the alphabet of the wish."""
    out = []
    for blur in BLURS:
        for c in SNOWFLAKES:
            out.append(glyph(c, 62, blur))
    out += [glyph(chr(c), 118, 0) for c in range(33, 127)]
    return np.stack(out)


def glyph(c: str, size: float, blur: float) -> np.ndarray:
    f = font("Bold", size)
    im = Image.new("L", (128, 128))
    d = ImageDraw.Draw(im)
    if c.isalnum():
        d.text((64, 106), c, 255, font=f, anchor="ms")
    else:
        x0, y0, x1, y1 = d.textbbox((0, 0), c, font=f)
        d.text((64 - (x0 + x1) / 2, 64 - (y0 + y1) / 2), c, 255, font=f)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(blur)) if blur else im)


# ---------------------------------------------------------------- the code panel
TINTS = {
    "key": (255, 123, 122),
    "num": (255, 184, 108),
    "str": (158, 220, 140),
    "def": (120, 180, 255),
    "com": (110, 126, 160),
    "txt": (214, 222, 240),
}
KEYWORDS = set(
    "def class return for in if else import from as not and or None True False lambda while".split()
)


def source_lines() -> list[str]:
    text = Path(T.__file__).read_text(encoding="utf-8")
    return text.replace("  # fmt: skip", "").splitlines()


def colour_code(rows: list[str]) -> list[list[tuple[int, str, str]]]:
    """Every line as pieces (column, text, tint), read by Python's own tokenizer."""
    out: list[list[tuple[int, str, str]]] = [[] for _ in rows]
    previous = ""
    for k in tokenize.generate_tokens(io.StringIO("\n".join(rows) + "\n").readline):
        if k.type in (
            tokenize.NEWLINE,
            tokenize.NL,
            tokenize.INDENT,
            tokenize.DEDENT,
            tokenize.ENDMARKER,
        ):
            continue
        r, c = k.start
        tint = "txt"
        if k.type == tokenize.COMMENT:
            tint = "com"
        elif k.type in (
            tokenize.STRING,
            tokenize.FSTRING_START,
            tokenize.FSTRING_MIDDLE,
            tokenize.FSTRING_END,
        ):
            tint = "str"
        elif k.type == tokenize.NUMBER:
            tint = "num"
        elif k.type == tokenize.NAME and k.string in KEYWORDS:
            tint = "key"
        elif k.type == tokenize.NAME:
            rest = rows[r - 1][k.end[1] :]
            tint = "def" if rest.startswith("(") or previous in ("def", "class") else "txt"
        for i, piece in enumerate(k.string.split("\n")):
            out[r - 1 + i].append((c if i == 0 else 0, piece, tint))
        previous = k.string
    return out


def code_strip() -> np.ndarray:
    rows = source_lines()
    im = Image.new("RGBA", (W, LINE_H * (len(rows) + 5)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font("Medium", 19)
    for i, pieces in enumerate(colour_code(rows)):
        y = LINE_H * i + 21
        d.text((46, y), str(i + 1), (74, 88, 122, 255), font=f, anchor="rs")
        for c, s, k in pieces:
            for j, x in enumerate(s):  # one letter per column, like an editor
                d.text((62 + 11.4 * (c + j), y), x, (*TINTS[k], 255), font=f, anchor="ls")
    # below the file, what it really prints when you run it
    y = LINE_H * (len(rows) + 2) + 21
    points, bulbs = load_points()
    result = f"{len(points):,} points, {len(bulbs)} lights. Merry Christmas."
    d.text((62, y), "$ python christmas_tree.py", (*TINTS["com"], 255), font=f, anchor="ls")
    d.text((62, y + LINE_H), result, (255, 206, 120, 255), font=f, anchor="ls")
    a = np.asarray(im).copy()
    a[a[..., 3] == 0, :3] = 0
    return a


# every moment of the score lights up the lines that make it happen
STAGES = [
    (T.COMET, "def comet(", "return fly, glow"),
    (T.GROW, "def grow(", "hooks.append("),
    (T.GROW + 2, "def branch(", "SPROUT, np.where(snow"),
    (T.GARLAND, "def garland(", "BAR * (GARLAND"),
    (T.BALLS, "def baubles(", "q.add(cap"),
    (T.GIFTS, "for k, (a, far", "b = turned(b"),
    (T.HUSH, "hush... the star opens", "for side in (-1, 1):@star"),
    (T.STAR, "def lights(", "return where"),
    (T.WISH, "def wish(", "out.append("),
    (T.WISH + 2.2, "def build(", "print(f"),
]


def stages() -> list[tuple[float, int, int]]:
    """Where each stage starts and ends in the file. If you replace a part of the tree, its stage
    goes to the next function of yours that adds letters, in the order you wrote them."""
    rows = source_lines()

    def find(text: str, start: int = 0) -> int | None:
        text, _, after = text.partition("@")
        if after:
            start = next((i for i, r in enumerate(rows) if f"def {after}(" in r), len(rows))
        return next((i for i, r in enumerate(rows) if i >= start and text in r), None)

    def end(i: int) -> int:
        """The last line of the function that starts at line i."""
        stop = next((j for j in range(i + 1, len(rows)) if rows[j][:1].strip()), len(rows))
        return max(j for j in range(i, stop) if rows[j].strip())

    taken = {find(first) for _, first, _ in STAGES}
    yours = [i for i, r in enumerate(rows) if re.match(r"def \w+\(q\b", r) and i not in taken]
    out = []
    for b, first, last in STAGES:
        i = find(first)
        j = find(last, i) if i is not None else None
        if i is None and yours:
            i = yours.pop(0)
        if i is not None:
            out.append((b * T.BAR, i, end(i) if j is None else j))
    return out if out and out[0][0] == 0 else [(0.0, 0, len(rows) - 1), *out]


def live_line(t: float, tt: list[tuple[float, int, int]]) -> float:
    """The line being run: it scrolls through its stage, then glides to the next one."""
    i = max(k for k, x in enumerate(tt) if x[0] <= t + 1e-6)
    t0, a, z = tt[i]
    t1 = tt[i + 1][0] if i + 1 < len(tt) else SECONDS
    r = a + (z - a) * np.clip((t - t0) / max(t1 - t0 - 0.25, 0.1), 0, 1)
    if i:
        previous = tt[i - 1][2]
        k = np.clip((t - t0) / 0.42, 0, 1)
        r = previous + (r - previous) * (1 - (1 - k) ** 4)
    return float(r)


# ---------------------------------------------------------------- the engine
def context(mgl):
    """An OpenGL 4.1 context without a window. Linux machines without a screen need EGL."""
    try:
        return mgl.create_standalone_context(require=410)
    except Exception:
        return mgl.create_standalone_context(require=410, backend="egl")


class Engine:
    def __init__(self, words: str = "MERRY CHRISTMAS", handle: str = "@luca_radez") -> None:
        import moderngl as mgl

        self.words, self.handle = words, handle

        self.mgl = mgl
        c = self.c = context(mgl)
        c.enable(mgl.PROGRAM_POINT_SIZE)
        self.points, self.bulbs = load_points()
        P = c.program
        self.p_shadow = P(vertex_shader=G.SHADOW_VS, fragment_shader=G.SHADOW_FS)
        self.p_points = P(vertex_shader=G.POINTS_VS, fragment_shader=G.POINTS_FS)
        self.p_dust = P(vertex_shader=G.DUST_VS, fragment_shader=G.POINTS_FS)
        self.p_ground = P(vertex_shader=G.FULL_VS, fragment_shader=G.GROUND_FS)
        self.p_cells = P(vertex_shader=G.FULL_VS, fragment_shader=G.CELLS_FS)
        self.p_letters = P(vertex_shader=G.FULL_VS, fragment_shader=G.LETTERS_FS)
        self.p_flakes = P(vertex_shader=G.FLAKES_VS, fragment_shader=G.FLAKES_FS)
        self.p_blur = P(vertex_shader=G.FULL_VS, fragment_shader=G.BLUR_FS)
        self.p_final = P(vertex_shader=G.FULL_VS, fragment_shader=G.FINAL_FS)

        vb = c.buffer(self.points.tobytes())
        names = [
            "a_pos",
            "a_nrm",
            "a_col",
            "a_home",
            "a_mat",
            "a_born",
            "a_seed",
            "a_shade",
            "a_motion",
            "a_li",
            "a_lw",
        ]
        sizes = [3, 3, 3, 3, 1, 1, 1, 1, 1, 4, 4]

        def array(p):
            f = " ".join(
                f"{d}f" if n in p else f"{d * 4}x" for n, d in zip(names, sizes, strict=True)
            )
            return c.vertex_array(p, [(vb, f, *[n for n in names if n in p])])

        self.v_shadow, self.v_points = array(self.p_shadow), array(self.p_points)
        quad = c.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], "f4").tobytes())
        fulls = (self.p_ground, self.p_cells, self.p_letters, self.p_blur, self.p_final)
        self.full = {id(p): c.vertex_array(p, [(quad, "2f", "in_v")]) for p in fulls}
        self.b_dust = c.buffer(reserve=8 * 4 * 12000, dynamic=True)
        self.v_dust = c.vertex_array(
            self.p_dust, [(self.b_dust, "3f 3f 1f 1f", "p_pos", "p_col", "p_r", "p_mat")]
        )
        self.b_flakes = c.buffer(reserve=10 * 4 * (Flakes.N + 20), dynamic=True)
        self.v_flakes = c.vertex_array(
            self.p_flakes,
            [(quad, "2f", "in_v"), (self.b_flakes, "4f 4f 2f/i", "f_pos", "f_col", "f_info")],
        )

        self.t_shadow = c.depth_texture((1024, 1024))
        self.t_shadow.compare_func = ""
        self.t_shadow.repeat_x = self.t_shadow.repeat_y = False
        self.f_shadow = c.framebuffer(depth_attachment=self.t_shadow)
        self.t_scene = c.texture((SX, SY), 4, dtype="f4")
        self.t_dist = c.texture((SX, SY), 1, dtype="f4")
        self.f_scene = c.framebuffer([self.t_scene, self.t_dist], c.depth_renderbuffer((SX, SY)))
        self.t_a = c.texture((COLS, ROWS), 4, dtype="f4")
        self.t_b = c.texture((COLS, ROWS), 4, dtype="f4")
        self.f_cells = c.framebuffer([self.t_a, self.t_b])
        self.t_canvas = c.texture((W, H), 4, dtype="f2")
        self.f_canvas = c.framebuffer([self.t_canvas])
        self.halos = []
        for k in (2, 4, 8, 16):
            pair = [c.texture((W // k, H // k), 4, dtype="f2") for _ in range(2)]
            for q in pair:
                q.repeat_x = q.repeat_y = False
            self.halos.append([(q, c.framebuffer([q])) for q in pair])
        self.t_canvas.repeat_x = self.t_canvas.repeat_y = False
        self.f_final = c.framebuffer([c.texture((W, H), 3)])

        atl, zone, sets = atlas()
        near = (mgl.NEAREST, mgl.NEAREST)
        self.t_atl = c.texture((atl.shape[1], CH), 1, atl.tobytes(), dtype="f4")
        self.t_zone = c.texture((2, 128), 4, zone.tobytes(), dtype="f4")
        self.t_sets = c.texture((16, 14), 1, sets.tobytes(), dtype="f4")
        for q in (
            self.t_atl,
            self.t_zone,
            self.t_sets,
            self.t_a,
            self.t_b,
            self.t_scene,
            self.t_dist,
            self.t_shadow,
        ):
            q.filter = near
        self.t_b.filter = (mgl.LINEAR, mgl.LINEAR)
        self.t_b.repeat_x = self.t_b.repeat_y = False
        fa = glyphs()
        self.t_glyphs = c.texture_array((128, 128, len(fa)), 1, fa.tobytes())
        self.t_glyphs.build_mipmaps()
        self.t_glyphs.filter = (mgl.LINEAR_MIPMAP_LINEAR, mgl.LINEAR)
        self.t_lights = c.texture((len(self.bulbs), 2), 3, dtype="f4")
        self.t_lights.filter = near
        s = code_strip()
        self.code_size = (s.shape[1], s.shape[0])
        self.t_code = c.texture(self.code_size, 4, s.tobytes())
        self.t_labels = c.texture((W, ART + HEADER), 4)
        self.stars, self.flakes, self.tt = night_sky(), Flakes(), stages()
        self.moon = moon_matrix()

    def give(self, p, **u) -> None:
        for k, v in u.items():
            if k not in p:
                continue
            if isinstance(v, np.ndarray):
                p[k].write(
                    (v.T if v.ndim == 2 and v.shape[0] == v.shape[1] else v).astype("f4").tobytes()
                )
            else:
                p[k].value = v

    def bind(self, p, **q) -> None:
        for i, (k, v) in enumerate(q.items()):
            v.use(i)
            if k in p:
                p[k].value = i

    def labels(self, t: float, letters: int, lit: int) -> bytes:
        im = Image.new("RGBA", (W, ART + HEADER), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        f, g = font("Medium", 20), font("Regular", 18)
        gold, bright, grey = (255, 196, 96, 255), (226, 232, 248, 255), (142, 156, 190, 255)
        y = ART - 46
        d.text((24, y), self.handle, bright, font=f, anchor="ls")
        angle = np.degrees(spin(t)) % 360
        s = f"rotation {angle:06.2f}°   lights {lit:3d}   letters {letters:,}"
        d.text((W - 24, y), s, grey, font=g, anchor="rs")
        d.text((24, ART + 31), "christmas_tree.py", bright, font=f, anchor="ls")
        s = "running · 30 fps"
        d.text((W - 24, ART + 31), s, gold, font=f, anchor="rs")
        x = W - 24 - d.textlength(s, font=f) - 18
        power = int(150 + 105 * np.cos(t * T.TAU / T.BAR))
        d.ellipse((x - 5, ART + 19, x + 5, ART + 29), fill=(255, 196, 96, power))
        return im.tobytes()

    def frame(self, t: float) -> np.ndarray:
        c, mgl = self.c, self.mgl
        view, axes, cam = matrices(t)
        L = lights(t, self.bulbs)
        g, st, lu = spin(t), star(t), moon_power(t)
        self.t_lights.write(np.concatenate([self.bulbs.astype("f4"), L]).tobytes())
        common = dict(
            t=t,
            spin=g,
            breath=1.0,
            view=view,
            moon=self.moon,
            cam=cam,
            L=MOON,
            star=st,
            moon_k=lu,
            snow=snow(t),
            tip=tuple(T.TIP.astype(float)),
            scale=SY / (2 * np.tan(FOV / 2)),
        )
        # the shadow of the moon
        c.enable(mgl.DEPTH_TEST)
        c.disable(mgl.BLEND)
        self.f_shadow.use()
        self.f_shadow.clear(depth=1.0)
        self.give(self.p_shadow, **common)
        self.v_shadow.render(mgl.POINTS)
        # the scene, drawn small
        self.f_scene.use()
        self.f_scene.clear()
        waves = [(0.0, 0.0, T.GROW * T.BAR, 1.0)]
        gifts = []
        for j, (a, far) in enumerate(SPOTS):
            t0 = float(T.note(T.GIFTS, j))
            q0, q1 = (
                turned(T.polar(a, far)[None], spin(t0))[0],
                turned(T.polar(a, far)[None], g)[0],
            )
            waves.append((q0[0], q0[2], t0, 0.30))
            gifts.append((q1[0], q1[2], float(np.clip((t - t0 + 0.3) / 0.3, 0, 1)), 0.0))
        waves += [(0.0, 0.0, T.STAR * T.BAR, 1.35), (0, 0, 0, 0), (0, 0, 0, 0)]
        f = np.tan(FOV / 2)
        self.give(
            self.p_ground,
            **common,
            axes=axes,
            field=(f * W / ART, f),
            waves=waves,
            gifts=gifts,
            n_lights=len(L) if t > T.STAR * T.BAR else 0,
        )
        self.bind(self.p_ground, shadow=self.t_shadow, lights=self.t_lights)
        self.full[id(self.p_ground)].render(mgl.TRIANGLE_STRIP)
        self.give(self.p_points, **common)
        self.bind(self.p_points, shadow=self.t_shadow, lights=self.t_lights)
        self.v_points.render(mgl.POINTS)
        dust_data = dust(t, self.stars)
        self.b_dust.write(dust_data.tobytes())
        self.give(self.p_dust, **common)
        self.v_dust.render(mgl.POINTS, vertices=len(dust_data))
        # the cells: here the scene becomes letters
        c.disable(mgl.DEPTH_TEST)
        self.f_cells.use()
        s4 = view @ np.append(T.TIP, 1)
        px = ((s4[0] / s4[3] * 0.5 + 0.5) * W, (s4[1] / s4[3] * 0.5 + 0.5) * ART)
        o4 = view @ np.array([0, cam[1], -60.0, 1])
        lit = lights_on(t, self.bulbs)
        tilt = np.arctan((cam[1] - camera(t)[1][1]) / cam[2])
        self.give(
            self.p_cells,
            t=t,
            grid=(COLS, ROWS),
            cell=(float(CW), float(CH)),
            star_px=(*px, st),
            flash=flash(t),
            horizon=0.5 - o4[1] / o4[3] * 0.5,
            moon_k=lu,
            drift=0.15 + 0.85 * bar(t) / T.END,
            band=1.0,
            sky_off=(0.0, -np.degrees(tilt) * 1.9),
        )
        self.bind(self.p_cells, S=self.t_scene, GL=self.t_zone, SETS=self.t_sets)
        self.full[id(self.p_cells)].render(mgl.TRIANGLE_STRIP)
        letters = int((np.frombuffer(self.t_a.read(), "f4")[3::4] > 32).sum())
        # the ink, at full resolution
        self.f_canvas.use()
        self.give(self.p_letters, cell=(float(CW), float(CH)), grid=(COLS, ROWS), tall=float(H))
        self.bind(self.p_letters, A=self.t_a, B=self.t_b, ATL=self.t_atl)
        self.full[id(self.p_letters)].render(mgl.TRIANGLE_STRIP)
        flake_data = np.concatenate([self.flakes.frame(t, view, cam), wish(t, view, self.words)])
        self.b_flakes.write(flake_data.tobytes())
        c.enable(mgl.BLEND)
        c.blend_func = mgl.ONE, mgl.ONE_MINUS_SRC_ALPHA
        self.give(self.p_flakes, canvas=(float(W), float(H)), art=float(ART))
        self.bind(self.p_flakes, GLYPHS=self.t_glyphs, DIST=self.t_dist)
        self.v_flakes.render(mgl.TRIANGLE_STRIP, vertices=4, instances=len(flake_data))
        c.disable(mgl.BLEND)
        # the glow
        start = self.t_canvas
        for pair in self.halos:
            for k in range(2):
                q, fb = pair[k]
                fb.use()
                pitch = (1 / q.width, 0.0) if k == 0 else (0.0, 1 / q.height)
                self.give(self.p_blur, pitch=pitch, threshold=float(start is self.t_canvas))
                self.bind(self.p_blur, T=start)
                self.full[id(self.p_blur)].render(mgl.TRIANGLE_STRIP)
                start = q
        # the finished frame, with the code below
        r = live_line(t, self.tt)
        line = round(r)
        scroll = round((r - LIVE_ROW) * LINE_H)
        self.t_labels.write(self.labels(t, letters, lit))
        self.f_final.use()
        e = t - T.STAR * T.BAR
        self.give(
            self.p_final,
            t=t,
            canvas=(float(W), float(H)),
            art=float(ART),
            header=float(HEADER),
            scroll=float(scroll),
            live_y=float(line * LINE_H - scroll),
            pitch=float(LINE_H),
            wave=float(e * 900 - 160) if 0 <= e < 1.2 else -9e3,
            flash=flash(t),
            code_size=tuple(map(float, self.code_size)),
        )
        self.bind(
            self.p_final,
            C=self.t_canvas,
            B0=self.halos[0][1][0],
            B1=self.halos[1][1][0],
            B2=self.halos[2][1][0],
            B3=self.halos[3][1][0],
            CODE=self.t_code,
            LABELS=self.t_labels,
        )
        self.full[id(self.p_final)].render(mgl.TRIANGLE_STRIP)
        a = np.frombuffer(self.f_final.read(components=3, alignment=1), "u1").reshape(H, W, 3)
        return a[::-1]


def at_least_five(bulbs: np.ndarray) -> np.ndarray:
    """A scene without fairy lights still renders: the missing ones sit far below, always off."""
    bulbs = np.reshape(bulbs, (-1, 3))
    missing = max(5 - len(bulbs), 0)
    return np.concatenate([bulbs, np.tile([0.0, -100.0, 0.0], (missing, 1))])


def light_weights(p: np.ndarray, n: np.ndarray, bulbs: np.ndarray) -> np.ndarray:
    """The four fairy lights that light each point the most: which ones, and how much."""
    out = np.zeros((len(p), 8), "f4")
    b2 = (bulbs**2).sum(1).astype("f4")
    B = bulbs.astype("f4")
    for i in range(0, len(p), 60000):
        q, m = p[i : i + 60000], n[i : i + 60000]
        d2 = np.maximum((q**2).sum(1)[:, None] + b2 - 2 * q @ B.T, 1e-5)
        facing = (m @ B.T - (m * q).sum(1)[:, None]) / np.sqrt(d2)
        w = (0.40 + 0.60 * np.maximum(facing, 0)) / (1 + d2 / 0.0052) ** 1.25
        k = np.argpartition(-w, 4, axis=1)[:, :4]
        out[i : i + 60000] = np.concatenate([k, np.take_along_axis(w, k, 1)], 1)
    return out


@cache
def load_points() -> tuple[np.ndarray, np.ndarray]:
    """The points of the scene and the fairy lights that reach them."""
    p, bulbs = T.build()
    bulbs = at_least_five(bulbs)
    p = np.concatenate([p, light_weights(p[:, :3], p[:, 3:6], bulbs)], 1).astype("f4")
    return p, bulbs


# ---------------------------------------------------------------- output
def still(engine: Engine, t: float, out: Path) -> Path:
    Image.fromarray(engine.frame(t)).save(out)
    return out


def video(engine: Engine, out: Path) -> Path:
    """Every frame straight into ffmpeg: H.264, with room to spare because letters are all edges."""
    from imageio_ffmpeg import get_ffmpeg_exe

    inside = "aq-mode=3:deblock=-1,-1:colorprim=bt709:transfer=bt709:colormatrix=bt709"
    cmd = [
        get_ffmpeg_exe(),
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(MUSIC),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-crf",
        "15",
        "-maxrate",
        "40M",
        "-bufsize",
        "60M",
        "-g",
        "60",
        "-x264-params",
        inside,
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(out),
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    start = time.time()
    for i in range(FRAMES):
        p.stdin.write(engine.frame(i / FPS).tobytes())
        print(f"\r{i + 1} of {FRAMES} frames, {time.time() - start:.0f} s", end="", flush=True)
    print()
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg stopped: see the message above")
    return out


def words(text: str) -> str:
    text = text.upper()
    if not 1 <= len(text) <= 15 or not all(32 <= ord(c) < 127 for c in text):
        raise argparse.ArgumentTypeError("1 to 15 plain characters, no accents and no emoji")
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description="Renders the ASCII Christmas tree.")
    ap.add_argument(
        "--words", type=words, default="MERRY CHRISTMAS", help="what stands in the snow"
    )
    ap.add_argument("--handle", default="@luca_radez", help="the name in the corner")
    ap.add_argument("--still", type=float, metavar="SECOND", help="one frame as a PNG")
    ap.add_argument("--out", type=Path, help="where to save it")
    a = ap.parse_args()
    print("Placing 1.5 million points...", flush=True)
    engine = Engine(a.words, a.handle)
    if a.still is not None:
        t = min(max(a.still, 0.0), (FRAMES - 1) / FPS)
        print(still(engine, t, a.out or Path(f"christmas-tree-{t:05.2f}.png")))
    else:
        print(video(engine, a.out or Path("christmas-tree.mp4")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

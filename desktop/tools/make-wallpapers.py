#!/usr/bin/env python3
"""make-wallpapers.py - draws the ready-made wallpapers of Personal OS (desktop/data/wallpapers/).

    python3 desktop/tools/make-wallpapers.py [--out DIR] [--size WxH] [--only NAME]

Every picture is drawn here, from numbers: a sky of colour stops, a soft glow, a sun or a moon with thin rings
around it, layers of hills or waves, and a little grain so that the gradients do not show bands. Nothing is
taken from another picture, so they belong to Personal OS and can be given away with it. They are drawn in the
same plain manner as the picture that comes with the system (wallpaper.jpg: a blue sky and a pale gold sun).

Writes NAME.jpg for each picture and an index (index.txt: "NAME.jpg|Title|one line", for the Wallpaper page of
Settings). The same numbers always give the same pictures (the grain and the stars come from a fixed seed).
Needs python3 with numpy and PIL (build time only: nothing here runs on the computers that get the system).
"""
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "..", "data", "wallpapers")
DEFAULT_SIZE = (2560, 1440)


def hexcolour(text):
    text = text.lstrip("#")
    return np.array([int(text[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def smooth(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class Canvas:
    def __init__(self, width, height, seed):
        self.w, self.h = width, height
        self.rng = np.random.RandomState(seed)
        self.y, self.x = np.mgrid[0:height, 0:width].astype(np.float32)
        self.img = np.zeros((height, width, 3), dtype=np.float32)

    # -- sky ---------------------------------------------------------------------
    def sky(self, stops, angle=0.0):
        """a gradient through colour stops [(0..1, '#rrggbb')]; angle 0 is from the top down, in degrees"""
        a = np.deg2rad(angle)
        t = (self.y * np.cos(a) + self.x * np.sin(a)) / (self.h * np.cos(a) + self.w * np.sin(a))
        t = np.clip(t, 0.0, 1.0)
        pos = [p for p, _c in stops]
        for ch in range(3):
            values = [hexcolour(c)[ch] for _p, c in stops]
            self.img[..., ch] = np.interp(t, pos, values)

    def at_horizon(self, y_fraction):
        """the colour of the sky at a height, for the haze of the layers in front of it"""
        row = int(np.clip(y_fraction, 0, 1) * (self.h - 1))
        return self.img[row, self.w // 2].copy()

    # -- light -------------------------------------------------------------------
    def glow(self, cx, cy, radius, colour, strength):
        d = np.hypot(self.x - cx * self.w, self.y - cy * self.h) / (radius * self.h)
        g = (np.exp(-d * d * 2.2) * strength)[..., None]
        light = hexcolour(colour)[None, None, :]
        self.img = 1.0 - (1.0 - self.img) * (1.0 - g * light)         # "screen": light adds, never clips hard

    def disc(self, cx, cy, radius, inner, outer, alpha=1.0, angle=35.0):
        d = np.hypot(self.x - cx * self.w, self.y - cy * self.h)
        r = radius * self.h
        mask = np.clip(r - d + 0.5, 0.0, 1.0)[..., None] * alpha
        a = np.deg2rad(angle)
        along = ((self.x - cx * self.w) * np.sin(a) + (self.y - cy * self.h) * np.cos(a)) / (2 * r)
        t = np.clip(along + 0.5, 0.0, 1.0)[..., None]
        fill = hexcolour(inner)[None, None, :] * (1 - t) + hexcolour(outer)[None, None, :] * t
        self.img = self.img * (1 - mask) + fill * mask

    def rings(self, cx, cy, radii, colour="#ffffff", alpha=0.2, width=2.0):
        d = np.hypot(self.x - cx * self.w, self.y - cy * self.h)
        light = hexcolour(colour)[None, None, :]
        for radius in radii:
            line = np.clip(1.0 - np.abs(d - radius * self.h) / (width * 0.5 + 0.5), 0.0, 1.0)[..., None] * alpha
            self.img = self.img * (1 - line) + light * line

    def dots(self, points, colour):
        for px, py, pr in points:
            d = np.hypot(self.x - px * self.w, self.y - py * self.h)
            mask = np.clip(pr * self.h - d + 0.5, 0.0, 1.0)[..., None]
            self.img = self.img * (1 - mask) + hexcolour(colour)[None, None, :] * mask

    def stars(self, count, top=0.0, bottom=0.7, bright=0.9):
        for _ in range(count):
            px = self.rng.uniform(0.02, 0.98) * self.w
            py = self.rng.uniform(top, bottom) * self.h
            r = self.rng.uniform(0.6, 1.7)
            level = self.rng.uniform(0.25, bright)
            x0, x1, y0, y1 = int(px - 4), int(px + 5), int(py - 4), int(py + 5)
            if x0 < 0 or y0 < 0 or x1 > self.w or y1 > self.h:
                continue
            d = np.hypot(self.x[y0:y1, x0:x1] - px, self.y[y0:y1, x0:x1] - py)
            mask = (np.clip(r - d + 0.5, 0.0, 1.0) * level)[..., None]
            self.img[y0:y1, x0:x1] = self.img[y0:y1, x0:x1] * (1 - mask) + mask

    def ribbon(self, base, amplitude, waves, width, colour_from, colour_to, strength):
        """a soft band of light along a wavy line (for the northern lights)"""
        line = base * self.h
        for fraction, phase in waves:
            line = line + amplitude * self.h * np.sin(2 * np.pi * fraction * self.x / self.w + phase)
        across = np.exp(-(((self.y - line) / (width * self.h)) ** 2))
        shift = np.clip(self.x / self.w, 0.0, 1.0)[..., None]
        light = hexcolour(colour_from)[None, None, :] * (1 - shift) + hexcolour(colour_to)[None, None, :] * shift
        g = (across * strength)[..., None]
        self.img = 1.0 - (1.0 - self.img) * (1.0 - g * light)

    # -- ground ------------------------------------------------------------------
    def hills(self, base, waves, colour_top, colour_bottom, haze=0.0, haze_at=0.62):
        """a layer of hills (or dunes, or waves): the line is a sum of sines; the layer is a gradient;
        haze mixes it with the colour of the sky at the horizon (far layers are paler)"""
        line = base * self.h
        for amplitude, fraction, phase in waves:
            line = line + amplitude * self.h * np.sin(2 * np.pi * fraction * self.x / self.w + phase)
        mask = np.clip(self.y - line + 0.5, 0.0, 1.0)[..., None]
        depth = np.clip((self.y - line) / (self.h * 0.35), 0.0, 1.0)[..., None]
        fill = hexcolour(colour_top)[None, None, :] * (1 - depth) + hexcolour(colour_bottom)[None, None, :] * depth
        if haze:
            fill = fill * (1 - haze) + self.at_horizon(haze_at)[None, None, :] * haze
        self.img = self.img * (1 - mask) + fill * mask

    def ridge(self, base, peaks, colour_top, colour_bottom, haze=0.0, haze_at=0.6):
        """a layer of mountains: straight slopes, sharp tops and sharp valleys (the line is a sum of
        triangle waves, each with its own height, number of tops across the picture and place)"""
        line = base * self.h
        for amplitude, fraction, phase in peaks:
            t = fraction * self.x / self.w + phase
            line = line - amplitude * self.h * (1.0 - np.abs(2.0 * (t - np.floor(t)) - 1.0))
        mask = np.clip(self.y - line + 0.5, 0.0, 1.0)[..., None]
        depth = np.clip((self.y - line) / (self.h * 0.30), 0.0, 1.0)[..., None]
        fill = hexcolour(colour_top)[None, None, :] * (1 - depth) + hexcolour(colour_bottom)[None, None, :] * depth
        if haze:
            fill = fill * (1 - haze) + self.at_horizon(haze_at)[None, None, :] * haze
        self.img = self.img * (1 - mask) + fill * mask

    # -- finish ------------------------------------------------------------------
    def vignette(self, strength):
        d = np.hypot((self.x - self.w / 2) / (self.w / 2), (self.y - self.h / 2) / (self.h / 2))
        self.img = self.img * (1.0 - strength * smooth(0.55, 1.45, d))[..., None]

    def save(self, path):
        grain = self.rng.normal(0.0, 1.1 / 255.0, size=self.img.shape).astype(np.float32)
        out = np.clip(self.img + grain, 0.0, 1.0)
        Image.fromarray((out * 255.0 + 0.5).astype(np.uint8), "RGB").save(path, quality=87, optimize=True, progressive=True)


# ---- the pictures ---------------------------------------------------------------------

def dusk(c):
    c.sky([(0.0, "#241646"), (0.45, "#6b3a8c"), (0.78, "#e0708f"), (1.0, "#ffb48c")], angle=12)
    c.glow(0.30, 1.0, 0.75, "#ffb48c", 0.75)
    c.disc(0.30, 1.04, 0.30, "#ffe8c8", "#ffb08a")
    c.rings(0.30, 1.04, (0.41, 0.53, 0.66), "#ffffff", 0.17)
    c.dots([(0.58, 0.40, 0.006), (0.46, 0.60, 0.003)], "#ffe0b8")


def midnight(c):
    c.sky([(0.0, "#04091a"), (0.6, "#0b1b3d"), (1.0, "#16356b")], angle=8)
    c.stars(260, 0.0, 0.75)
    c.glow(0.78, 0.30, 0.55, "#4a78c8", 0.55)
    c.disc(0.78, 0.30, 0.105, "#f7f9ff", "#c3d0ea")
    c.rings(0.78, 0.30, (0.17, 0.25, 0.34), "#9db7ee", 0.20)
    c.hills(0.88, [(0.012, 1.2, 0.5), (0.008, 2.7, 1.9)], "#08142b", "#050c1c")


def forest(c):
    c.sky([(0.0, "#0d3a38"), (0.5, "#2f7d60"), (1.0, "#e0ecb0")], angle=0)
    c.glow(0.5, 0.66, 0.6, "#f6f0a8", 0.65)
    c.disc(0.5, 0.64, 0.145, "#fff8d0", "#f1d867")
    c.rings(0.5, 0.64, (0.22, 0.30, 0.39), "#ffffff", 0.15)
    c.hills(0.70, [(0.040, 0.9, 0.3), (0.020, 2.1, 2.2)], "#4f9a6f", "#3d8460", haze=0.55)
    c.hills(0.78, [(0.050, 0.8, 1.7), (0.022, 1.9, 0.4)], "#2e7352", "#215f45", haze=0.30)
    c.hills(0.88, [(0.045, 0.7, 3.4), (0.020, 2.3, 1.1)], "#17503a", "#0f3c2c")


def ocean(c):
    c.sky([(0.0, "#052845"), (0.55, "#0c669a"), (1.0, "#86d6e6")], angle=0)
    c.glow(0.70, 0.60, 0.55, "#fff0c0", 0.55)
    c.disc(0.70, 0.60, 0.115, "#fff6d8", "#ffe29a")
    c.rings(0.70, 0.60, (0.17, 0.24, 0.32), "#ffffff", 0.14)
    c.hills(0.66, [(0.010, 3.0, 0.0), (0.006, 7.0, 1.0)], "#3f9bc4", "#2b7fae", haze=0.25)
    c.hills(0.74, [(0.012, 2.5, 2.0), (0.007, 6.0, 0.3)], "#1f6f9f", "#175b88")
    c.hills(0.84, [(0.014, 2.0, 4.1), (0.008, 5.0, 2.2)], "#0e4d78", "#0a3a5e")


def daylight(c):
    c.sky([(0.0, "#bcdcff"), (0.6, "#e6f1ff"), (1.0, "#fff4da")], angle=10)
    c.glow(0.78, 0.92, 0.7, "#ffe6a0", 0.70)
    c.disc(0.78, 1.0, 0.30, "#fff3c4", "#ffd375")
    c.rings(0.78, 1.0, (0.42, 0.55, 0.69), "#78a8e0", 0.45, width=2.4)
    c.dots([(0.54, 0.44, 0.006), (0.46, 0.70, 0.003)], "#ffd375")


def dunes(c):
    c.sky([(0.0, "#f3b793"), (0.55, "#f9d6b4"), (1.0, "#fdeccf")], angle=0)
    c.glow(0.66, 0.40, 0.5, "#fff0cc", 0.6)
    c.disc(0.66, 0.38, 0.095, "#f08a58", "#d95a3a")
    c.rings(0.66, 0.38, (0.15, 0.22, 0.30), "#ffffff", 0.22)
    c.hills(0.62, [(0.030, 0.8, 0.6), (0.014, 2.2, 1.4)], "#e9a77f", "#d98d66", haze=0.55, haze_at=0.55)
    c.hills(0.74, [(0.045, 0.7, 2.6), (0.018, 1.8, 0.2)], "#cf7f58", "#b96845", haze=0.25, haze_at=0.55)
    c.hills(0.86, [(0.050, 0.6, 4.4), (0.020, 2.0, 2.4)], "#a85a3c", "#87452e")


def graphite(c):
    c.sky([(0.0, "#161920"), (1.0, "#3a404c")], angle=35)
    c.glow(0.82, 0.92, 0.7, "#8e9ab0", 0.35)
    c.disc(0.82, 0.98, 0.33, "#dde3ee", "#8d97a9", alpha=0.95)
    c.rings(0.82, 0.98, (0.44, 0.56, 0.69), "#ffffff", 0.10)
    c.vignette(0.35)


def aurora(c):
    c.sky([(0.0, "#050c1a"), (0.7, "#0a1c33"), (1.0, "#0e2a45")], angle=0)
    c.stars(220, 0.0, 0.6, bright=0.8)
    c.ribbon(0.38, 0.060, [(1.1, 0.4), (2.3, 1.7)], 0.060, "#22e6c4", "#8a5cff", 0.55)
    c.ribbon(0.46, 0.050, [(0.9, 2.0), (2.6, 0.2)], 0.040, "#2fd6ff", "#c16bff", 0.40)
    c.ribbon(0.30, 0.040, [(1.4, 3.1), (3.0, 1.0)], 0.030, "#7dffb0", "#4b8bff", 0.30)
    c.hills(0.90, [(0.030, 1.0, 0.8), (0.014, 2.8, 2.6)], "#050b14", "#03070d")


def peaks(c):
    c.sky([(0.0, "#16244a"), (0.50, "#5b6fb0"), (0.82, "#e9b6a6"), (1.0, "#fbdcc0")], angle=0)
    c.stars(90, 0.0, 0.38, bright=0.6)
    c.glow(0.22, 0.30, 0.45, "#cfd9ff", 0.50)
    c.disc(0.22, 0.30, 0.075, "#fbfcff", "#d6defa")
    c.rings(0.22, 0.30, (0.12, 0.18, 0.25), "#ffffff", 0.18)
    c.ridge(0.80, [(0.17, 2.3, 0.15), (0.06, 5.7, 0.62), (0.02, 13.0, 0.3)], "#8c9bd0", "#7585be", haze=0.55, haze_at=0.78)
    c.ridge(0.88, [(0.16, 1.7, 0.55), (0.05, 4.9, 0.1), (0.018, 11.0, 0.8)], "#5a6aa6", "#47568f", haze=0.25, haze_at=0.78)
    c.ridge(0.96, [(0.13, 1.3, 0.2), (0.045, 3.9, 0.45), (0.015, 9.0, 0.05)], "#2b3766", "#1c2548")


def rose(c):
    c.sky([(0.0, "#43203f"), (0.42, "#a94a75"), (0.78, "#f6a39f"), (1.0, "#ffe4d0")], angle=-10)
    c.glow(0.62, 0.74, 0.62, "#fff0dc", 0.65)
    c.disc(0.62, 0.74, 0.13, "#fff6ea", "#ffd9c0")
    c.rings(0.62, 0.74, (0.20, 0.28, 0.37), "#ffffff", 0.20)
    c.dots([(0.30, 0.40, 0.005), (0.78, 0.30, 0.003)], "#ffe9d6")
    c.hills(0.84, [(0.030, 1.1, 0.9), (0.014, 2.6, 2.0)], "#c4627f", "#a64b6c", haze=0.35, haze_at=0.8)
    c.hills(0.92, [(0.030, 0.9, 3.3), (0.012, 2.2, 1.2)], "#7e3358", "#5f2542")


def ember(c):
    c.sky([(0.0, "#0e070d"), (0.45, "#34111d"), (0.78, "#a0301c"), (1.0, "#f08a35")], angle=0)
    c.glow(0.50, 0.80, 0.62, "#ffb15a", 0.75)
    c.disc(0.50, 0.80, 0.14, "#fff0c8", "#ffb060")
    c.rings(0.50, 0.80, (0.22, 0.31, 0.41), "#ffd9a8", 0.18)
    c.stars(60, 0.0, 0.35, bright=0.5)
    c.hills(0.86, [(0.030, 1.0, 1.4), (0.014, 2.5, 0.2)], "#2a0c12", "#1a070b")
    c.hills(0.93, [(0.030, 0.8, 3.0), (0.012, 2.4, 1.9)], "#14070a", "#0c0406")


# name, title, one line, the drawing, the seed of its grain and its stars
PICTURES = (
    ("dusk", "Dusk", "Purple sky, a peach sun low at the left", dusk, 11),
    ("midnight", "Midnight", "Deep blue night, a pale moon and a few stars", midnight, 12),
    ("forest", "Forest", "Green hills in the haze of the morning", forest, 13),
    ("ocean", "Ocean", "Layers of waves under a bright sky", ocean, 14),
    ("daylight", "Daylight", "A light sky, for the light look", daylight, 15),
    ("dunes", "Dunes", "Warm sand dunes and a low red sun", dunes, 16),
    ("graphite", "Graphite", "Quiet dark grey with a soft silver circle", graphite, 17),
    ("aurora", "Aurora", "Northern lights over dark hills", aurora, 18),
    ("peaks", "Peaks", "Misty mountains under a pale moon", peaks, 19),
    ("rose", "Rose", "A soft pink dawn", rose, 20),
    ("ember", "Ember", "A deep red sky and a glowing sun", ember, 21),
)


def main(argv):
    out, size, only = DEFAULT_OUT, DEFAULT_SIZE, None
    words = list(argv)
    while words:
        word = words.pop(0)
        if word == "--out" and words:
            out = words.pop(0)
        elif word == "--size" and words and "x" in words[0]:
            size = tuple(int(part) for part in words.pop(0).split("x"))
        elif word == "--only" and words:
            only = words.pop(0)
        else:
            sys.exit(__doc__)
    os.makedirs(out, exist_ok=True)
    lines = []
    for name, title, about, draw, seed in PICTURES:
        lines.append("%s.jpg|%s|%s" % (name, title, about))
        if only and only != name:
            continue
        canvas = Canvas(size[0], size[1], seed)
        draw(canvas)
        path = os.path.join(out, name + ".jpg")
        canvas.save(path)
        print("%-9s %s  %d KB" % (name, "x".join(str(n) for n in size), os.path.getsize(path) // 1024))
    with open(os.path.join(out, "index.txt"), "w", encoding="utf-8") as handle:
        handle.write("# Made by desktop/tools/make-wallpapers.py: file|title|one line. The Wallpaper page of Settings reads it.\n")
        handle.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""Makes the Winter Brushes package's brushes, icon and preview (standard
library only; the same bytes each time):

    python3 tools/make_winter_brushes.py

Snow, ice, frost and conifers: a snowflake, a fir, a snow drift, frost
crystals, cracked ice and a wind-carved cornice.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_examples import colour_image, drift, fir, grey, mix, seg_dist, snowflake, value_noise  # noqa: E402

PKG = Path(__file__).resolve().parent.parent / "packages" / "massif" / "winter-brushes"

FROST_NOISE = value_noise(7)


def frost(x, y):
    """Feathery frost: fine branching crystals, denser toward the middle."""
    r = math.hypot(x, y)
    if r > 0.98:
        return 0.0
    v = 0.0
    rnd = random.Random(11)
    for _ in range(14):
        a = rnd.uniform(0, 2 * math.pi)
        ln = rnd.uniform(0.35, 0.8)
        ax, ay = rnd.uniform(-0.4, 0.4), rnd.uniform(-0.4, 0.4)
        bx, by = ax + ln * math.cos(a), ay + ln * math.sin(a)
        d = seg_dist(x, y, ax, ay, bx, by)
        v = max(v, 1 - d / 0.018)
        for k in range(1, 6):
            t = k / 6
            cx, cy = ax + (bx - ax) * t, ay + (by - ay) * t
            for side in (-1, 1):
                b = a + side * 0.9
                l2 = ln * 0.22 * (1 - t)
                d = seg_dist(x, y, cx, cy, cx + l2 * math.cos(b), cy + l2 * math.sin(b))
                v = max(v, 1 - d / 0.012)
    return max(0.0, min(1.0, v)) * (1 - r ** 4) * (0.75 + 0.25 * FROST_NOISE(x, y))


CELLS = [(random.Random(3 + k).uniform(-1, 1), random.Random(103 + k).uniform(-1, 1)) for k in range(26)]


def ice(x, y):
    """Cracked ice: a plate of ice, its cracks dark, its edge soft."""
    d = sorted(math.hypot(x - cx, y - cy) for cx, cy in CELLS)
    crack = min(1.0, (d[1] - d[0]) / 0.03)
    r = math.hypot(x, y)
    plate = max(0.0, min(1.0, (0.96 - r) / 0.08))
    return plate * (0.25 + 0.75 * crack)


def cornice(x, y):
    """A wind-carved cornice: a ridge of snow, steep on its lee side."""
    ridge = 0.15 * math.sin(x * 2.2) - 0.05
    t = y - ridge
    side = math.exp(-((t / 0.55) ** 2)) if t > 0 else math.exp(-((t / 0.12) ** 2))
    return max(0.0, side * (1 - x * x) ** 0.8 * max(0.0, 1 - y * y) ** 1.5)


def main() -> None:
    shapes = {"snowflake": snowflake, "fir": fir, "snow-drift": drift, "frost": frost, "cracked-ice": ice, "cornice": cornice}
    brushes = {name: grey(PKG / "brushes" / f"{name}.png", 256, f) for name, f in shapes.items()}
    night, white = (22, 34, 58), (250, 250, 252)
    flake = brushes["snowflake"]
    colour_image(PKG / "icon.png", 256, 256, lambda i, j: mix((34, 62, 96), white, flake[j][i]))
    names = list(shapes)

    def preview(i, j):
        k, x = divmod(i, 256)
        row, y = divmod(j, 256)
        n = row * 3 + k
        return mix(night, white, brushes[names[n]][y][x]) if k < 3 else night

    colour_image(PKG / "previews" / "1.png", 768, 512, preview)
    print("made the Winter Brushes")


if __name__ == "__main__":
    main()

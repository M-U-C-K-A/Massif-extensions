#!/usr/bin/env python3
"""Makes the pictures and structures of the example packages (standard
library only): the Christmas brushes, the packages' icons and previews, and
the Christmas Market village pack's structure files. Run it again after a
change here; the files are the same bytes each time.

    python3 tools/make_examples.py
"""

from __future__ import annotations

import gzip
import io
import math
import random
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packages" / "massif"

# ------------------------------------------------------------------- PNG


def png(path: Path, w: int, h: int, rows: list[bytes], colour: bool = False) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2 if colour else 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def grey(path: Path, size: int, f) -> list[list[float]]:
    """A greyscale brush: f(x, y) in [-1, 1]² gives 0 to 1, supersampled 2×2."""
    img = []
    for j in range(size):
        row = []
        for i in range(size):
            v = 0.0
            for sy in (0.25, 0.75):
                for sx in (0.25, 0.75):
                    v += f((i + sx) / size * 2 - 1, (j + sy) / size * 2 - 1)
            row.append(min(1.0, max(0.0, v / 4)))
        img.append(row)
    png(path, size, size, [bytes(int(v * 255 + 0.5) for v in row) for row in img])
    return img


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def snowflake(x, y):
    r, a = math.hypot(x, y), math.atan2(y, x)
    if r > 0.97:
        return 0.0
    # Fold into one twelfth: an arm along the x axis and its branches.
    a = abs((a + math.pi / 6) % (math.pi / 3) - math.pi / 6)
    px, py = r * math.cos(a), r * math.sin(a)
    segs = [(0, 0, 0.92, 0, 0.045)]
    for at, ln in ((0.38, 0.26), (0.62, 0.2), (0.8, 0.12)):
        segs.append((at, 0, at + ln * math.cos(math.pi / 3), ln * math.sin(math.pi / 3), 0.035))
    d = min(seg_dist(px, py, ax, ay, bx, by) - w for ax, ay, bx, by, w in segs)
    hexagon = r * math.cos(a) - 0.16
    d = min(d, hexagon)
    return max(0.0, min(1.0, 0.5 - d * 60))


def star_poly(n=5, outer=0.95, inner=0.4, turn=-math.pi / 2):
    return [((outer if k % 2 == 0 else inner) * math.cos(turn + k * math.pi / n), (outer if k % 2 == 0 else inner) * math.sin(turn + k * math.pi / n)) for k in range(2 * n)]


STAR = star_poly()


def inside(poly, x, y):
    c = False
    for k in range(len(poly)):
        (x1, y1), (x2, y2) = poly[k], poly[k - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def poly_shape(poly, x, y, soft=0.02):
    d = min(seg_dist(x, y, *poly[k], *poly[k - 1]) for k in range(len(poly)))
    edge = min(1.0, d / soft)
    return 0.5 + 0.5 * edge if inside(poly, x, y) else 0.5 - 0.5 * edge


def star(x, y):
    v = poly_shape(STAR, x, y)
    # A soft glow round it.
    return max(v, 0.25 * max(0.0, 1 - math.hypot(x, y)) ** 2)


FIR = [(0.0, -0.95), (0.32, -0.45), (0.14, -0.45), (0.5, 0.05), (0.26, 0.05), (0.72, 0.6), (0.1, 0.6), (0.1, 0.92), (-0.1, 0.92), (-0.1, 0.6), (-0.72, 0.6), (-0.26, 0.05), (-0.5, 0.05), (-0.14, -0.45), (-0.32, -0.45)]


def fir(x, y):
    return poly_shape(FIR, x, y)


def value_noise(seed):
    rnd = random.Random(seed)
    grid = [[rnd.random() for _ in range(17)] for _ in range(17)]

    def at(x, y):
        x, y = (x + 1) * 8, (y + 1) * 8
        i, j = min(15, int(x)), min(15, int(y))
        fx, fy = x - i, y - j
        fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
        top = grid[j][i] * (1 - fx) + grid[j][i + 1] * fx
        bot = grid[j + 1][i] * (1 - fx) + grid[j + 1][i + 1] * fx
        return top * (1 - fy) + bot * fy

    return at


NOISE = value_noise(25)


def drift(x, y):
    # A long soft heap, higher on its windward side, with a grain of noise.
    r = math.hypot(x / 0.95, (y - 0.1 * x) / 0.55)
    base = max(0.0, 1 - r) ** 0.8
    return base * (0.8 + 0.2 * NOISE(x, y)) * (1.05 - 0.25 * x)


def make_brushes() -> dict[str, list[list[float]]]:
    out = PKG / "christmas-brushes" / "brushes"
    shapes = {"snowflake": snowflake, "star": star, "fir": fir, "snow-drift": drift}
    return {name: grey(out / f"{name}.png", 256, f) for name, f in shapes.items()}


def colour_image(path: Path, w: int, h: int, pixel) -> None:
    rows = []
    for j in range(h):
        row = bytearray()
        for i in range(w):
            row += bytes(max(0, min(255, int(c))) for c in pixel(i, j))
        rows.append(bytes(row))
    png(path, w, h, rows, colour=True)


def mix(a, b, t):
    return tuple(a[k] + (b[k] - a[k]) * t for k in range(3))


def make_brush_pictures(brushes) -> None:
    pkg = PKG / "christmas-brushes"
    flake = brushes["snowflake"]
    red, white = (150, 28, 36), (250, 250, 252)
    colour_image(pkg / "icon.png", 256, 256, lambda i, j: mix(red, white, flake[j][i]))
    names = ["snowflake", "star", "fir", "snow-drift"]
    night = (22, 34, 58)

    def preview(i, j):
        k, x = divmod(i, 256)
        return mix(night, white, brushes[names[k]][j][x]) if k < 4 else night

    colour_image(pkg / "previews" / "1.png", 1024, 256, preview)


def make_palette_pictures() -> None:
    import json

    pkg = PKG / "winter-colours"
    pals = []
    for p in sorted((pkg / "composites").glob("*.json")):
        sat = json.loads(p.read_text())["nodes"]["satmap"]["params"]
        pals.append({"ground": [[g["at"], g["color"]] for g in sat["ground"]], "rock": [[g["at"], g["color"]] for g in sat["rock"]]})

    def hexc(s):
        return tuple(int(s[k:k + 2], 16) for k in (1, 3, 5))

    def grad(stops, t):
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                return mix(hexc(c0), hexc(c1), 0 if t1 == t0 else (t - t0) / (t1 - t0))
        return hexc(stops[-1][1])

    # Each palette as two bands, ground over rock, from low (left) to high.
    w, band = 768, 64
    h = band * 2 * len(pals)

    def pixel(i, j):
        p = pals[j // (2 * band)]
        return grad(p["ground"] if (j // band) % 2 == 0 else p["rock"], i / (w - 1))

    colour_image(pkg / "previews" / "1.png", w, h, pixel)
    first = pals[0]
    colour_image(pkg / "icon.png", 128, 128, lambda i, j: grad(first["ground"] if i + j < 128 else first["rock"], 1 - j / 127))


# ------------------------------------------------------------------- NBT


def nbt_string(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">H", len(b)) + b


def nbt_payload(tag: int, v) -> bytes:
    if tag == 3:
        return struct.pack(">i", v)
    if tag == 8:
        return nbt_string(v)
    if tag == 9:
        inner, items = v
        return struct.pack(">bi", inner, len(items)) + b"".join(nbt_payload(inner, x) for x in items)
    if tag == 10:
        return b"".join(struct.pack(">b", t) + nbt_string(k) + nbt_payload(t, x) for k, (t, x) in v.items()) + b"\x00"
    raise ValueError(tag)


def structure(path: Path, blocks: dict[tuple[int, int, int], str]) -> None:
    """A structure block's .nbt; cells left out are structure voids."""
    xs, ys, zs = zip(*blocks)
    size = [max(xs) + 1, max(ys) + 1, max(zs) + 1]
    palette = sorted(set(blocks.values()))
    index = {b: k for k, b in enumerate(palette)}

    def state(name):
        name, _, props = name.partition("[")
        c = {"Name": (8, name)}
        if props:
            c["Properties"] = (10, {k: (8, v) for k, v in (p.split("=") for p in props.rstrip("]").split(","))})
        return c

    root = {
        "DataVersion": (3, 3955),
        "size": (9, (3, size)),
        "palette": (9, (10, [state(b) for b in palette])),
        "blocks": (9, (10, [{"pos": (9, (3, list(p))), "state": (3, index[b])} for p, b in sorted(blocks.items())])),
        "entities": (9, (10, [])),
    }
    raw = b"\x0a" + nbt_string("") + nbt_payload(10, root)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())


def market_stall(roof_a: str, roof_b: str) -> dict:
    """A 5 × 5 stall: three layers of foundation, a spruce floor, four posts,
    a counter at the back, a striped roof; open to the south (+z)."""
    b = {}
    for x in range(5):
        for z in range(5):
            for y in range(3):
                b[(x, y, z)] = "minecraft:stone_bricks" if y == 2 else "minecraft:cobblestone"
            b[(x, 3, z)] = "minecraft:spruce_planks"
            for y in range(4, 7):
                b[(x, y, z)] = "minecraft:air"
            b[(x, 7, z)] = roof_a if x % 2 == 0 else roof_b
    for x, z in ((0, 0), (4, 0), (0, 4), (4, 4)):
        for y in range(4, 7):
            b[(x, y, z)] = "minecraft:spruce_log"
    for x in range(1, 4):
        b[(x, 4, 1)] = "minecraft:spruce_slab[type=top]"
        b[(x, 6, 0)] = "minecraft:lantern[hanging=true]" if x == 2 else "minecraft:air"
    b[(1, 5, 1)] = "minecraft:cake"
    b[(3, 5, 1)] = "minecraft:barrel[facing=up]"
    return b


def lamppost() -> dict:
    b = {(1, y, 1): "minecraft:spruce_fence" for y in range(0, 3)}
    b[(1, 3, 1)] = "minecraft:spruce_fence"
    b[(1, 4, 1)] = "minecraft:lantern"
    b[(1, 3, 0)] = "minecraft:red_wool"
    b[(1, 3, 2)] = "minecraft:red_wool"
    return b


def christmas_tree() -> dict:
    b = {}
    c = 3
    for y in range(0, 9):
        b[(c, y, c)] = "minecraft:spruce_log" if y < 7 else "minecraft:spruce_leaves[persistent=true]"
    for y, r in ((2, 3), (3, 2), (4, 2), (5, 1), (6, 1), (7, 1)):
        for x in range(c - r, c + r + 1):
            for z in range(c - r, c + r + 1):
                if (x, z) != (c, c) and abs(x - c) + abs(z - c) <= r + (1 if r > 1 else 0):
                    b[(x, y, z)] = "minecraft:spruce_leaves[persistent=true]"
    for (x, y, z), block in (((1, 3, 3), "minecraft:red_wool"), ((5, 3, 3), "minecraft:gold_block"), ((3, 4, 1), "minecraft:red_wool"), ((3, 4, 5), "minecraft:gold_block"), ((2, 6, 3), "minecraft:glowstone")):
        b[(x, y, z)] = block
    b[(c, 9, c)] = "minecraft:gold_block"
    return b


def make_village() -> None:
    v = PKG / "christmas-market" / "village" / "Christmas Market"
    structure(v / "market" / "stall_red.nbt", market_stall("minecraft:red_wool", "minecraft:white_wool"))
    structure(v / "market" / "stall_green.nbt", market_stall("minecraft:green_wool", "minecraft:white_wool"))
    structure(v / "props" / "lamppost_1.nbt", lamppost())
    structure(v / "props" / "christmas_tree_1.nbt", christmas_tree())


if __name__ == "__main__":
    brushes = make_brushes()
    make_brush_pictures(brushes)
    make_palette_pictures()
    make_village()
    print("made the example packages' pictures and structures")

#!/usr/bin/env python3
"""Massif package tool: checks packages, packs them, builds index.json.

Standard library only (jsonschema is used too when installed). It mirrors
what `massif-cli check-package` does in Massif, so that a creator gets the
same verdict here, in the pull request's check and in the app.

    python3 tools/massif_pkg.py check packages/massif/mountains-brushes
    python3 tools/massif_pkg.py check --changed origin/main      (the packages a branch changes)
    python3 tools/massif_pkg.py pack packages/massif/mountains-brushes --out dist
    python3 tools/massif_pkg.py index --site site --dist dist     (used by the publish workflow)

Exit status 1 when a check fails.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "massif-package.schema.json"
MANIFEST = "massif-package.json"
FORMAT = 1

KINDS = ["village-pack", "architecture-pack", "structure", "brush-pack", "tree-pack", "material-pack", "preset", "graph-template", "shader", "extension", "map"]
CODE_KINDS = {"extension", "architecture-pack"}
# The categories Massif can use now; the others come with later versions.
SUPPORTED = {"structure", "brush-pack", "tree-pack", "material-pack", "preset", "graph-template", "map", "extension"}
# What an extension may ask in this version of the Extension API (export hooks).
EXTENSION_PERMISSIONS = {"map.read", "export.hooks"}
# Those that come with Massif 1.5, whose villages define them.
WITH_1_5 = {"village-pack", "architecture-pack"}
PERMISSIONS = ["map.read", "map.write", "terrain.nodes", "world.tools", "export.hooks", "files.pick", "files.saves"]

# Limits, as Massif's own `.massifpack` reader has them.
MAX_PACKAGE_BYTES = 64 << 20
MAX_FILE_BYTES = 32 << 20
MAX_FILES = 2048
MAX_MANIFEST_BYTES = 64 << 10
MAX_PATH = 200
MAX_BRUSHES = 200
MAX_BRUSH_SIDE = 4096
MAX_PREVIEW_SIDE = 2048
MAX_PREVIEWS = 8
MAX_COVER_FACTS = 3
MAX_COVER_FACT = 24

ID_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?$")
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$")
COMPARATOR_RE = re.compile(r"^(>=|<=|>|<|=|\^|~)?(.+)$")
PATH_PART_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9 _.()-]*$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
BLOCK_RE = re.compile(r"^([a-z0-9_.-]+):[a-z0-9_./-]+$")
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
GITHUB_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
MOD_RE = re.compile(r"^[a-z0-9_.-]{1,64}$")

# Licences the check accepts: OSI and Creative Commons ones that let others
# share the package again (no NoDerivatives, no "use only").
LICENCES = {
    "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-4.0", "CC-BY-NC-SA-4.0",
    "CC-BY-3.0", "CC-BY-SA-3.0", "MIT", "MIT-0", "Apache-2.0", "MPL-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Unlicense", "0BSD",
    "GPL-3.0-only", "GPL-3.0-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "AGPL-3.0-only", "AGPL-3.0-or-later", "Zlib",
}

# Files a package may hold, whatever its kind, and those of each kind.
COMMON_EXT = {".md", ".txt", ".png", ".jpg", ".jpeg", ".json"}
KIND_EXT = {
    "village-pack": {".schem", ".schematic", ".nbt", ".litematic", ".bp"},
    "architecture-pack": {".luau", ".lua", ".schem", ".nbt"},
    "structure": {".schem", ".schematic", ".nbt", ".litematic", ".bp"},
    "brush-pack": set(),
    "tree-pack": {".massifpack"},
    "material-pack": {".massifpack"},
    "preset": set(),
    "graph-template": set(),
    "shader": set(),
    "extension": {".luau", ".lua"},
    "map": {".massif"},
}
COMMON_NAMES = {"LICENSE", "LICENCE", "NOTICE", "CHANGELOG"}
SCHEMATIC_EXT = {".schem", ".schematic", ".nbt", ".litematic", ".bp"}

# What Massif's sandbox refuses: found in code, the script would fail when
# run, so the check says it now. This is a lint, not the security barrier:
# the sandbox is.
FORBIDDEN_CODE = [
    (re.compile(r"\b(getfenv|setfenv|loadstring|newproxy|collectgarbage)\s*\("), "is not available in Massif's sandbox"),
    (re.compile(r"(?<![\w.:])load\s*\("), "load() of text is not available in Massif's sandbox"),
    (re.compile(r"\bdebug\s*\."), "the debug library is not available"),
    (re.compile(r"\bio\s*\."), "the io library is not available: read files through Massif"),
    (re.compile(r"\bos\s*\.\s*(?!clock\b|time\b|date\b)\w+"), "only os.clock, os.time and os.date are available"),
    (re.compile(r"\bstring\s*\.\s*dump\b"), "string.dump is not available"),
    (re.compile(r"\brequire\s*\(?\s*[\"'](?!\./)"), "require only reaches the package's own files, written \"./name\""),
    (re.compile(r"\b(socket|http|ffi|package\s*\.\s*loadlib)\b"), "the network and native libraries are not available"),
]


@dataclass
class Report:
    package: Path
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    manifest: dict | None = None

    def error(self, msg: str, file: str | None = None) -> None:
        self.errors.append(f"{file}: {msg}" if file else msg)

    def warn(self, msg: str, file: str | None = None) -> None:
        self.warnings.append(f"{file}: {msg}" if file else msg)


# ---------------------------------------------------------------- versions


def parse_version(text: str):
    m = SEMVER_RE.match(text or "")
    if not m:
        return None
    pre = m.group(4)
    pre_key = () if pre is None else tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    # A release sorts after its pre-releases.
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 1 if pre is None else 0, pre_key)


def parse_range(text: str):
    """A range as a list of (operator, version), or None."""
    if not isinstance(text, str) or not text.strip():
        return None
    out = []
    parts = text.split(" ")
    for part in parts:
        m = COMPARATOR_RE.match(part)
        if not m:
            return None
        op, ver = m.group(1) or "=", parse_version(m.group(2))
        if ver is None or (op in "^~" and len(parts) > 1):
            return None
        if op == "^":
            major, minor, patch = ver[:3]
            upper = (major + 1, 0, 0, 0, ()) if major else ((0, minor + 1, 0, 0, ()) if minor else (0, 0, patch + 1, 0, ()))
            out += [(">=", ver), ("<", upper)]
        elif op == "~":
            out += [(">=", ver), ("<", (ver[0], ver[1] + 1, 0, 0, ()))]
        else:
            out.append((op, ver))
    return out


def satisfies(version: str, rng: str) -> bool:
    v, r = parse_version(version), parse_range(rng)
    if v is None or r is None:
        return False
    # A pre-release only matches a range naming a pre-release of the same version.
    if v[3] == 0 and not any(c[1][3] == 0 and c[1][:3] == v[:3] for c in r):
        return False
    ops = {">=": v.__ge__, "<=": v.__le__, ">": v.__gt__, "<": v.__lt__, "=": v.__eq__}
    return all(ops[op](ver) for op, ver in r)


# ------------------------------------------------------------------ images


def image_size(path: Path):
    """(kind, width, height) of a PNG or JPEG, or None."""
    with open(path, "rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            w, h = struct.unpack(">II", head[16:24])
            return "png", w, h
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                marker = f.read(2)
                if len(marker) < 2 or marker[0] != 0xFF:
                    return None
                if marker[1] in (0xD8, 0x01) or 0xD0 <= marker[1] <= 0xD7:
                    continue
                size = f.read(2)
                if len(size) < 2:
                    return None
                n = struct.unpack(">H", size)[0]
                if 0xC0 <= marker[1] <= 0xCF and marker[1] not in (0xC4, 0xC8, 0xCC):
                    data = f.read(5)
                    h, w = struct.unpack(">HH", data[1:5])
                    return "jpeg", w, h
                f.seek(n - 2, 1)
    return None


def check_image(rep: Report, pkg: Path, rel: str, max_side: int, square: tuple[int, int] | None = None) -> None:
    p = pkg / rel
    if not p.is_file():
        rep.error("is named in the manifest but missing", rel)
        return
    size = image_size(p)
    if size is None:
        rep.error("is not a PNG or JPEG image", rel)
        return
    _, w, h = size
    if w == 0 or h == 0 or w > max_side or h > max_side:
        rep.error(f"is {w} × {h}: at most {max_side} pixels on a side", rel)
    if square and (w != h or not square[0] <= w <= square[1]):
        rep.error(f"is {w} × {h}: an icon is square, {square[0]} to {square[1]} pixels", rel)


# ---------------------------------------------------------------- manifest


def load_json(rep: Report, path: Path, rel: str, limit: int = MAX_FILE_BYTES):
    if path.stat().st_size > limit:
        rep.error(f"is larger than {limit >> 10} KiB", rel)
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        rep.error(f"is not valid JSON: {e}", rel)
        return None


def valid_path(text) -> bool:
    if not isinstance(text, str) or not text or len(text) > MAX_PATH:
        return False
    return all(PATH_PART_RE.match(part) for part in text.split("/"))


def check_manifest(rep: Report, m: dict) -> None:
    f = MANIFEST
    if not isinstance(m, dict):
        rep.error("must be a JSON object", f)
        return
    known = {"$schema", "format", "id", "name", "version", "kind", "summary", "description", "authors", "licence", "massif", "minecraft",
             "tags", "icon", "previews", "cover", "homepage", "source", "dependencies", "mods", "entry", "permissions", "content"}
    for k in m:
        if k not in known:
            rep.error(f"unknown field \"{k}\"" + (" (write \"licence\")" if k == "license" else ""), f)
    for k in ["format", "id", "name", "version", "kind", "summary", "authors", "licence", "massif"]:
        if k not in m:
            rep.error(f"\"{k}\" is required", f)
    if "format" in m and m["format"] != FORMAT:
        rep.error(f"\"format\" must be {FORMAT}", f)
    if "id" in m and not (isinstance(m["id"], str) and ID_RE.match(m["id"])):
        rep.error("\"id\" must be namespace.name, lowercase letters, digits and hyphens (massif.mountains-brushes)", f)
    for k, n in [("name", 64), ("summary", 140), ("description", 8000)]:
        if k in m and not (isinstance(m[k], str) and m[k].strip() and len(m[k]) <= n):
            rep.error(f"\"{k}\" must be text of 1 to {n} characters", f)
    if "version" in m and parse_version(m["version"]) is None:
        rep.error("\"version\" must be a semantic version, such as 1.0.0", f)
    if "kind" in m and m["kind"] not in KINDS:
        rep.error(f"\"kind\" must be one of {', '.join(KINDS)}", f)
    for k in ["massif", "minecraft"]:
        if k in m and parse_range(m[k]) is None:
            rep.error(f"\"{k}\" must be a version range, such as >=1.4.0", f)
    authors = m.get("authors")
    if "authors" in m:
        if not isinstance(authors, list) or not 1 <= len(authors) <= 16:
            rep.error("\"authors\" must list 1 to 16 authors", f)
        else:
            for a in authors:
                if not isinstance(a, dict) or not isinstance(a.get("name"), str) or not 0 < len(a["name"]) <= 64 or set(a) - {"name", "github", "url"}:
                    rep.error("each author is { \"name\", \"github\"?, \"url\"? }", f)
                elif "github" in a and not (isinstance(a["github"], str) and GITHUB_RE.match(a["github"])):
                    rep.error(f"author {a['name']}: \"github\" must be a GitHub login", f)
    if "licence" in m:
        lic = m["licence"]
        ids = re.split(r" (?:OR|AND|WITH) ", lic) if isinstance(lic, str) else [None]
        bad = [i for i in ids if i not in LICENCES]
        if bad:
            rep.error(f"licence {', '.join(map(str, bad))} is not one the repository accepts (see CONTRIBUTING.md)", f)
    tags = m.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 8 or len(set(map(str, tags))) != len(tags) or not all(isinstance(t, str) and TAG_RE.match(t) for t in tags):
        rep.error("\"tags\" are up to 8 different lowercase words", f)
    for k in ["homepage", "source"]:
        if k in m and not (isinstance(m[k], str) and m[k].startswith("https://") and len(m[k]) <= 300 and " " not in m[k]):
            rep.error(f"\"{k}\" must be an https:// link", f)
    deps = m.get("dependencies", {})
    if not isinstance(deps, dict) or len(deps) > 32 or not all(isinstance(k, str) and ID_RE.match(k) and parse_range(v) is not None for k, v in deps.items()):
        rep.error("\"dependencies\" maps package ids to version ranges", f)
    elif m.get("id") in deps:
        rep.error("a package cannot depend on itself", f)
    mods = m.get("mods", [])
    if not isinstance(mods, list) or len(mods) > 32 or not all(
        isinstance(x, dict) and isinstance(x.get("id"), str) and MOD_RE.match(x["id"]) and isinstance(x.get("name"), str) and not set(x) - {"id", "name", "url", "required"} for x in mods
    ):
        rep.error("each mod is { \"id\", \"name\", \"url\"?, \"required\"? }", f)
    code = m.get("kind") in CODE_KINDS
    if code:
        if not valid_path(m.get("entry")) or not str(m.get("entry")).endswith((".luau", ".lua")):
            rep.error("code needs an \"entry\": the .luau or .lua script Massif runs", f)
        perms = m.get("permissions")
        if not isinstance(perms, list) or len(set(map(str, perms))) != len(perms):
            rep.error("code needs \"permissions\": a list, empty if it needs none", f)
        else:
            for p in perms:
                if p not in PERMISSIONS:
                    rep.error(f"unknown permission \"{p}\" (known: {', '.join(PERMISSIONS)})", f)
    else:
        for k in ["entry", "permissions"]:
            if k in m:
                rep.error(f"\"{k}\" is only for code (extension, architecture-pack)", f)
    if "content" in m and not isinstance(m["content"], dict):
        rep.error("\"content\" must be an object", f)
    if "icon" in m and not valid_path(m["icon"]):
        rep.error("\"icon\" must be a path inside the package", f)
    if "cover" in m:
        c = m["cover"]
        if not isinstance(c, dict) or any(k not in ("show", "facts") for k in c):
            rep.error("\"cover\" is an object of \"show\" and \"facts\"", f)
        else:
            facts = c.get("facts", [])
            if not isinstance(facts, list) or len(facts) > MAX_COVER_FACTS or not all(isinstance(x, str) and 1 <= len(x) <= MAX_COVER_FACT for x in facts):
                rep.error(f"\"cover\" has at most {MAX_COVER_FACTS} \"facts\" of 1 to {MAX_COVER_FACT} characters", f)
            if "show" in c and (not isinstance(c["show"], str) or not c["show"].strip() or (m.get("kind") != "tree-pack" and not valid_path(c["show"]))):
                rep.error("\"cover\"'s \"show\" is a path inside the package (a tree's name for trees)", f)
    prev = m.get("previews", [])
    if not isinstance(prev, list) or len(prev) > MAX_PREVIEWS or not all(valid_path(p) for p in prev):
        rep.error(f"\"previews\" are up to {MAX_PREVIEWS} paths inside the package", f)


def check_schema(rep: Report, m: dict) -> None:
    """The JSON Schema too, when jsonschema is installed (the CI installs it)."""
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return
    schema = json.loads(SCHEMA.read_text())
    for e in jsonschema.Draft202012Validator(schema).iter_errors(m):
        where = "/".join(map(str, e.absolute_path)) or "manifest"
        rep.error(f"schema: {where}: {e.message}", MANIFEST)


# ------------------------------------------------------------------- files


def walk(rep: Report, pkg: Path) -> list[str]:
    """Every file of the package, relative, checked for what any package must be."""
    files, total, seen = [], 0, {}
    for dirpath, dirnames, filenames in os.walk(pkg, followlinks=False):
        d = Path(dirpath)
        for name in list(dirnames):
            rel = (d / name).relative_to(pkg).as_posix()
            if (d / name).is_symlink():
                rep.error("is a link: packages hold plain files only", rel)
                dirnames.remove(name)
            elif name.startswith("."):
                rep.error("is hidden: leave it out of the package", rel)
                dirnames.remove(name)
        dirnames.sort()
        for name in sorted(filenames):
            p = d / name
            rel = p.relative_to(pkg).as_posix()
            if name == ".DS_Store":
                rep.error("is macOS's folder file: delete it", rel)
                continue
            if p.is_symlink() or not p.is_file():
                rep.error("is a link or not a plain file", rel)
                continue
            if not valid_path(rel):
                rep.error("has a name Massif refuses: letters, digits, spaces, _ . ( ) -, not starting with . or -", rel)
                continue
            low = rel.lower()
            if low in seen:
                rep.error(f"differs from {seen[low]} only by case: they would clash on Windows and macOS", rel)
            seen[low] = rel
            if p.stat().st_mode & 0o111:
                rep.warn("is executable: it is packed as a plain file", rel)
            size = p.stat().st_size
            if size > MAX_FILE_BYTES:
                rep.error(f"is larger than {MAX_FILE_BYTES >> 20} MB", rel)
            total += size
            files.append(rel)
    if len(files) > MAX_FILES:
        rep.error(f"the package holds {len(files)} files: at most {MAX_FILES}")
    if total > MAX_PACKAGE_BYTES:
        rep.error(f"the package holds {total >> 20} MB: at most {MAX_PACKAGE_BYTES >> 20} MB")
    return files


def check_files(rep: Report, pkg: Path, m: dict, files: list[str]) -> None:
    kind = m.get("kind")
    allowed = COMMON_EXT | KIND_EXT.get(kind, set())
    for rel in files:
        stem, ext = Path(rel).stem, Path(rel).suffix.lower()
        if ext not in allowed and not (stem.upper() in COMMON_NAMES and ext in ("", ".md", ".txt")):
            rep.error(f"a {kind} may not hold {ext or 'extensionless'} files", rel)
        if ext in (".png", ".jpg", ".jpeg") and image_size(pkg / rel) is None:
            rep.error("is not a PNG or JPEG image, whatever its name", rel)
    if "icon" in m and valid_path(m["icon"]):
        check_image(rep, pkg, m["icon"], 512, square=(64, 512))
    for p in m.get("previews", []) if isinstance(m.get("previews"), list) else []:
        if valid_path(p):
            check_image(rep, pkg, p, MAX_PREVIEW_SIDE)
    show = m.get("cover", {}).get("show") if isinstance(m.get("cover"), dict) else None
    if isinstance(show, str) and m.get("kind") != "tree-pack" and valid_path(show) and not (pkg / show).is_file():
        rep.error(f"\"cover\" shows {show}, which the package does not hold", MANIFEST)
    if "description" not in m and not (pkg / "README.md").is_file():
        rep.warn("no \"description\" and no README.md: the package's page will only show its summary")


# ------------------------------------------------------------------- kinds


def blocks_in(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            yield from blocks_in(v)


def check_block(rep: Report, m: dict, block, rel: str) -> None:
    mods = {x.get("id") for x in m.get("mods", []) if isinstance(x, dict)}
    match = BLOCK_RE.match(block) if isinstance(block, str) else None
    if not match:
        rep.error(f"\"{block}\" is not a block id such as minecraft:stone", rel)
    elif match.group(1) != "minecraft" and match.group(1) not in mods:
        rep.error(f"{block} comes from the mod \"{match.group(1)}\": name it in the manifest's \"mods\"", rel)


def check_stops(rep: Report, stops, what: str, rel: str, value_ok) -> None:
    if not isinstance(stops, list) or not stops:
        rep.error(f"\"{what}\" must list stops [height, value]", rel)
        return
    last = -1.0
    for s in stops:
        if not (isinstance(s, list) and len(s) == 2 and isinstance(s[0], (int, float)) and 0 <= s[0] <= 1 and value_ok(s[1])):
            rep.error(f"\"{what}\": each stop is [height from 0 to 1, value], got {json.dumps(s)}", rel)
            return
        if s[0] < last:
            rep.error(f"\"{what}\": stops must go up in height", rel)
            return
        last = s[0]


def check_palette(rep: Report, m: dict, pal, rel: str) -> None:
    if not isinstance(pal, dict):
        rep.error("a palette is a JSON object", rel)
        return
    extra = set(pal) - {"name", "ground", "rock", "sediment", "gully", "blocks"}
    if extra:
        rep.error(f"unknown field(s) {', '.join(sorted(extra))}", rel)
    if not (isinstance(pal.get("name"), str) and 0 < len(pal["name"]) <= 64):
        rep.error("\"name\" must be text of 1 to 64 characters", rel)
    is_hex = lambda v: isinstance(v, str) and bool(HEX_RE.match(v))  # noqa: E731
    check_stops(rep, pal.get("ground"), "ground", rel, is_hex)
    check_stops(rep, pal.get("rock"), "rock", rel, is_hex)
    for k in ["sediment", "gully"]:
        if not is_hex(pal.get(k)):
            rep.error(f"\"{k}\" must be a colour #rrggbb", rel)
    blocks = pal.get("blocks")
    if blocks is None:
        return
    if not isinstance(blocks, dict) or set(blocks) - {"ground", "rock", "strata", "scree", "sediment", "gully"}:
        rep.error("\"blocks\" holds ground, rock, strata, scree, sediment and gully", rel)
        return
    is_str = lambda v: isinstance(v, str)  # noqa: E731
    for k in ["ground", "rock"]:
        check_stops(rep, blocks.get(k), f"blocks.{k}", rel, is_str)
    for k in ["scree", "sediment", "gully"]:
        if not is_str(blocks.get(k)):
            rep.error(f"\"blocks.{k}\" must be a block id", rel)
    if not isinstance(blocks.get("strata", []), list):
        rep.error("\"blocks.strata\" must list block ids", rel)
    for k in ["ground", "rock"]:
        for s in blocks.get(k) or []:
            if isinstance(s, list) and len(s) == 2:
                check_block(rep, m, s[1], rel)
    for b in list(blocks_in(blocks.get("strata", []))) + [blocks.get(k) for k in ["scree", "sediment", "gully"] if is_str(blocks.get(k))]:
        check_block(rep, m, b, rel)


def check_code(rep: Report, pkg: Path, files: list[str]) -> None:
    for rel in files:
        if not rel.endswith((".lua", ".luau")):
            continue
        text = (pkg / rel).read_text(encoding="utf-8", errors="replace")
        in_block = False
        for n, line in enumerate(text.splitlines(), 1):
            # Leave comments out, roughly: --[[ … ]] blocks and -- to the end of the line.
            if in_block:
                if "]]" in line:
                    in_block, line = False, line.split("]]", 1)[1]
                else:
                    continue
            if "--[[" in line:
                head, tail = line.split("--[[", 1)
                in_block = "]]" not in tail
                line = head
            line = line.split("--", 1)[0]
            for rx, why in FORBIDDEN_CODE:
                hit = rx.search(line)
                if hit:
                    rep.error(f"line {n}: {hit.group(0).strip()} — {why}", rel)


def check_kind(rep: Report, pkg: Path, m: dict, files: list[str]) -> None:
    kind = m.get("kind")
    under = lambda d: [f for f in files if f.startswith(d + "/")]  # noqa: E731
    if kind == "brush-pack":
        imgs = [f for f in under("brushes") if f.lower().endswith((".png", ".jpg", ".jpeg"))]
        if not imgs:
            rep.error("a brush pack holds its images under brushes/")
        if len(imgs) > MAX_BRUSHES:
            rep.error(f"{len(imgs)} brushes: at most {MAX_BRUSHES}")
        for f in imgs:
            size = image_size(pkg / f)
            if size and max(size[1:]) > MAX_BRUSH_SIDE:
                rep.error(f"is {size[1]} × {size[2]}: at most {MAX_BRUSH_SIDE} pixels on a side", f)
            elif size and max(size[1:]) > 1024:
                rep.warn(f"is {size[1]} × {size[2]}: Massif keeps brushes at 1024 pixels at most", f)
    elif kind in ("tree-pack", "material-pack"):
        if "pack.massifpack" not in files:
            rep.error("trees and materials are one file, pack.massifpack, as Packs ▸ Share makes it")
        else:
            try:
                with zipfile.ZipFile(pkg / "pack.massifpack") as z:
                    if len(z.infolist()) > 2048:
                        rep.error("holds more than 2048 entries", "pack.massifpack")
                    man = json.loads(z.read("manifest.json"))
                    if man.get("format") != "massif-pack":
                        rep.error("is not a Massif pack (its manifest's format is not massif-pack)", "pack.massifpack")
                    content = json.loads(z.read("content.json"))
                    if kind == "tree-pack" and not content.get("object_layers"):
                        rep.error("holds no object layer of trees", "pack.massifpack")
                    if kind == "material-pack" and not (content.get("covers") or content.get("terrains")):
                        rep.error("holds no terrain or ground cover", "pack.massifpack")
            except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, UnicodeDecodeError):
                rep.error("is not a .massifpack Massif can read", "pack.massifpack")
    elif kind == "structure":
        if not [f for f in under("structures") if Path(f).suffix.lower() in SCHEMATIC_EXT]:
            rep.error("structures are schematics under structures/")
        for f in files:
            if Path(f).suffix.lower() in SCHEMATIC_EXT and not f.startswith("structures/"):
                rep.error("schematics belong under structures/", f)
    elif kind == "map":
        maps = [f for f in files if f.lower().endswith(".massif")]
        if maps != ["map.massif"]:
            rep.error("a map package holds one map, map.massif")
    elif kind == "village-pack":
        schems = [f for f in under("village") if Path(f).suffix.lower() in SCHEMATIC_EXT]
        if not schems:
            rep.error("a village pack holds its themes under village/: type folders of schematics (see Massif's docs/village-packs.md)")
        for f in schems:
            ext = Path(f).suffix.lower()
            with open(pkg / f, "rb") as fh:
                head = fh.read(2)
            if ext in (".schem", ".schematic", ".litematic") and head != b"\x1f\x8b":
                rep.error("is not a gzipped schematic", f)
            if ext == ".nbt" and head not in (b"\x1f\x8b", b"\x0a\x00"):
                rep.error("is not a structure file (NBT)", f)
        for f in [f for f in under("village") if f.endswith("village.json")]:
            v = load_json(rep, pkg / f, f, 256 << 10)
            if v is not None and not isinstance(v, dict):
                rep.error("must be a JSON object", f)
            elif v is not None:
                for b in re.findall(r'"([a-z0-9_.-]+:[a-z0-9_./-]+)"', json.dumps(v)):
                    check_block(rep, m, b, f)
        stray = [f for f in files if Path(f).suffix.lower() in SCHEMATIC_EXT and not f.startswith("village/")]
        for f in stray:
            rep.error("schematics belong under village/", f)
    elif kind == "graph-template":
        graphs = [f for f in under("graphs") if f.endswith(".terrain.json")]
        composites = [f for f in under("composites") if f.endswith(".json")]
        palettes = [f for f in under("palettes") if f.endswith(".json")]
        if not graphs and not composites and not palettes:
            rep.error("node graphs are graphs under graphs/ (*.terrain.json), composites under composites/ (*.json) or SatMap palettes under palettes/ (*.json)")
        hexc = re.compile(r"^#[0-9a-fA-F]{6}$")
        def gradient(g):
            return isinstance(g, list) and 2 <= len(g) <= 32 and all(isinstance(s, dict) and isinstance(s.get("at"), (int, float)) and 0 <= s["at"] <= 1 and isinstance(s.get("color"), str) and hexc.match(s["color"]) for s in g)
        for f in palettes:
            p = load_json(rep, pkg / f, f)
            ok = (
                isinstance(p, dict)
                and isinstance(p.get("label"), str) and 0 < len(p["label"].strip()) <= 40
                and isinstance(p.get("help", ""), str) and len(p.get("help", "")) <= 200
                and gradient(p.get("ground")) and gradient(p.get("rock"))
                and all(isinstance(p.get(k), str) and hexc.match(p[k]) for k in ("sediment", "gully"))
                and isinstance(p.get("blocks", ""), str)
                and isinstance(p.get("shift", 0), (int, float)) and -1 <= p.get("shift", 0) <= 1
                and all(isinstance(p.get(k, 0), (int, float)) and 0 <= p.get(k, 0) <= 90 for k in ("rock_from", "rock_to"))
            )
            if p is not None and not ok:
                rep.error("is not a SatMap palette: a label (40 characters at most), help, the ground's and the rock's gradients (stops of at and #rrggbb color), sediment and gully colours, and blocks (a palette Massif ships, e.g. volcanic), and an optional shift (-1 to 1), rock_from and rock_to (degrees)", f)
        for f in composites:
            c = load_json(rep, pkg / f, f)
            if c is not None and not (isinstance(c, dict) and isinstance(c.get("label"), str) and isinstance(c.get("nodes"), dict)):
                rep.error("is not a composite: a label and nodes, as Massif's own composites are written", f)
        for f in graphs:
            g = load_json(rep, pkg / f, f)
            if g is not None and not (isinstance(g, dict) and isinstance(g.get("nodes"), dict) and "format" in g):
                rep.error("is not a terrain graph saved by the Terrain Generator", f)
    elif kind == "preset":
        presets = [f for f in under("presets") if f.endswith(".json")]
        if not presets:
            rep.error("presets are JSON files under presets/<tool>/: presets/pattern/*.json for the Pattern tool's grounds")
        for f in presets:
            if not f.startswith("presets/pattern/"):
                rep.error("Massif reads the Pattern tool's presets only, under presets/pattern/", f)
                continue
            p = load_json(rep, pkg / f, f)
            ok = (
                isinstance(p, dict)
                and isinstance(p.get("name"), str)
                and 0 < len(p["name"].strip()) and len(p["name"]) <= 64
                and isinstance(p.get("pattern"), dict)
                and isinstance(p.get("terrains"), list)
                and len(p["terrains"]) > 0
                and all(isinstance(t, list) and len(t) == 2 and isinstance(t[0], str) and isinstance(t[1], (int, float)) for t in p["terrains"])
            )
            if p is not None and not ok:
                rep.error("is not a ground of the Pattern tool: a name, a pattern and its terrains with their weights", f)
    if kind not in SUPPORTED and kind in KINDS:
        when = "Massif 1.5" if kind in WITH_1_5 else "a later version of Massif"
        rep.error(f"{kind} packages come with {when}: they cannot be published yet")
    if kind == "extension":
        for p in m.get("permissions") or []:
            if p in PERMISSIONS and p not in EXTENSION_PERMISSIONS:
                rep.error(f"the permission \"{p}\" comes with a later version of the Extension API: this one runs export hooks (\"map.read\", \"export.hooks\")")
    if kind in CODE_KINDS:
        check_code(rep, pkg, files)
        if not m.get("source"):
            rep.warn("code without a \"source\" link: reviewers and users like to read it")


# ---------------------------------------------------------------- registry


def load_index(path: Path | None) -> dict:
    if path and path.is_file():
        return json.loads(path.read_text())
    return {"format": FORMAT, "packages": []}


def index_versions(index: dict, pid: str) -> list[dict]:
    for p in index.get("packages", []):
        if p.get("id") == pid:
            return p.get("versions", [])
    return []


def check_registry(rep: Report, pkg: Path, m: dict, index: dict, author: str | None, repo_packages: dict[str, dict]) -> None:
    pid = m.get("id")
    if not isinstance(pid, str) or not ID_RE.match(pid):
        return
    ns, name = pid.split(".", 1)
    if pkg.parent.name != ns or pkg.name != name:
        rep.error(f"the package of id {pid} belongs in packages/{ns}/{name}/")
    published = index_versions(index, pid)
    version = m.get("version")
    if published and parse_version(version):
        same = [v for v in published if v.get("version") == version]
        if same:
            built = pack_bytes(pkg)[1]
            if same[0].get("sha256") != built:
                rep.error(f"version {version} is published already and versions are final: raise \"version\" for a change")
        else:
            latest = max((v["version"] for v in published if parse_version(v.get("version"))), key=parse_version, default=None)
            if latest and parse_version(version) < parse_version(latest):
                rep.error(f"version {version} is lower than the latest published, {latest}")
    # Dependencies: in the index, or in the repository (landing together).
    for dep, rng in (m.get("dependencies") or {}).items():
        if not isinstance(rng, str) or parse_range(rng) is None:
            continue
        versions = [v.get("version") for v in index_versions(index, dep)]
        if dep in repo_packages:
            versions.append(repo_packages[dep].get("version"))
        if not any(satisfies(v, rng) for v in versions if v):
            rep.error(f"depends on {dep} {rng}, which neither the index nor the repository has")
    # Namespaces: who may publish under which.
    owners_file = ROOT / "namespaces.json"
    if author and owners_file.is_file():
        owners = json.loads(owners_file.read_text()).get("namespaces", {})
        reserved_file = ROOT / "reserved.json"
        reserved = json.loads(reserved_file.read_text()).get("reserved", {}) if reserved_file.is_file() else {}
        if ns in reserved and ns not in owners:
            rep.error(f"the namespace \"{ns}\" is kept for {reserved[ns]}: ask a maintainer if it is yours")
        elif ns in owners and author.lower() not in [o.lower() for o in owners[ns]]:
            rep.error(f"the namespace \"{ns}\" belongs to {', '.join(owners[ns])}: publish under a namespace of your own")
        elif ns not in owners:
            rep.warn(f"\"{ns}\" is a new namespace: add it to namespaces.json with your GitHub login in this pull request")


def check_package(pkg: Path, index: dict, author: str | None = None, repo_packages: dict | None = None) -> Report:
    rep = Report(pkg)
    mpath = pkg / MANIFEST
    if not mpath.is_file():
        rep.error(f"no {MANIFEST} in {pkg}")
        return rep
    m = load_json(rep, mpath, MANIFEST, MAX_MANIFEST_BYTES)
    if m is None:
        return rep
    rep.manifest = m
    check_manifest(rep, m)
    check_schema(rep, m)
    files = walk(rep, pkg)
    if isinstance(m, dict):
        check_files(rep, pkg, m, files)
        check_kind(rep, pkg, m, files)
        check_registry(rep, pkg, m, index, author, repo_packages or {})
    return rep


def repo_manifests() -> dict[str, dict]:
    out = {}
    for mp in sorted((ROOT / "packages").glob(f"*/*/{MANIFEST}")):
        try:
            m = json.loads(mp.read_text())
            out[m["id"]] = m
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return out


# ------------------------------------------------------------------ packing


ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def pack_bytes(pkg: Path) -> tuple[bytes, str]:
    """The package's zip, the same bytes for the same files, and its SHA-256."""
    buf = io.BytesIO()
    files = []
    for dirpath, dirnames, filenames in os.walk(pkg):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in filenames:
            if not name.startswith("."):
                files.append((Path(dirpath) / name).relative_to(pkg).as_posix())
    with zipfile.ZipFile(buf, "w") as z:
        for rel in sorted(files):
            info = zipfile.ZipInfo(rel, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            z.writestr(info, (pkg / rel).read_bytes(), compresslevel=9)
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()


def asset_name(pid: str, version: str) -> str:
    return f"{pid}-{version}.zip"


def release_tag(pid: str, version: str) -> str:
    return f"{pid}-v{version}"


# ------------------------------------------------------------------- index


def read_ratings(ids: list[str]) -> dict:
    """Each package's 👍 and 👎, from its issue labelled `rating` (its title
    the package's id) on the repository, opening the issues still missing.
    Runs only in the workflow (GITHUB_REPOSITORY and GH_TOKEN set); anywhere
    else, or when GitHub cannot be reached, no package has a rating."""
    import urllib.request
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not repo or not token:
        return {}
    def call(path: str, body: dict | None = None):
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}", data=json.dumps(body).encode() if body else None, method="POST" if body else "GET")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/vnd.github+json")
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    out = {}
    try:
        page = 1
        while True:
            issues = call(f"issues?labels=rating&state=all&per_page=100&page={page}")
            for i in issues:
                pid = i["title"].strip()
                if pid in ids and pid not in out:
                    out[pid] = {"up": i["reactions"]["+1"], "down": i["reactions"]["-1"], "url": i["html_url"]}
            if len(issues) < 100:
                break
            page += 1
        for pid in ids:
            if pid not in out:
                i = call("issues", {"title": pid, "labels": ["rating"], "body": f"Rate **{pid}** with 👍 or 👎 on this issue: Massif's Workshop shows the share of 👍 once five people have voted. Comments and bug reports are welcome below."})
                out[pid] = {"up": 0, "down": 0, "url": i["html_url"]}
    except Exception as e:  # the index is published all the same
        print(f"::warning::ratings not read: {e}")
    return out


def build_index(site: Path, dist: Path, releases_url: str, pages_url: str, local: bool = False) -> int:
    """Add the packages of the repository that are not in site/index.json yet.

    Writes the new zips into dist/ and their list into dist/new.tsv (tag,
    file, title) for the workflow to publish as releases before it pushes
    the index. Versions already in the index are never changed, except for
    their certified and yanked marks.

    With `local`, every location is relative to the index and the zips are
    written beside it: a test index Massif reads from the disk
    (MASSIF_PACKAGE_INDEX=site/index.json), with no GitHub at all."""
    if local:
        releases_url = pages_url = ""
    index_path = site / "index.json"
    index = load_index(index_path)
    by_id = {p["id"]: p for p in index.get("packages", [])}
    certified = json.loads((ROOT / "certified.json").read_text()).get("certified", {}) if (ROOT / "certified.json").is_file() else {}
    yanked = set(json.loads((ROOT / "yanked.json").read_text()).get("yanked", [])) if (ROOT / "yanked.json").is_file() else set()
    dist.mkdir(parents=True, exist_ok=True)
    new, failed = [], False
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for mp in sorted((ROOT / "packages").glob(f"*/*/{MANIFEST}")):
        pkg = mp.parent
        rep = check_package(pkg, index)
        if rep.errors:
            print(f"::error::{pkg.relative_to(ROOT)} fails its check; left out of the index")
            for e in rep.errors:
                print(f"  {e}")
            failed = True
            continue
        m = rep.manifest
        pid, version = m["id"], m["version"]
        entry = by_id.setdefault(pid, {"id": pid, "versions": []})
        if any(v["version"] == version for v in entry["versions"]):
            continue
        data, sha = pack_bytes(pkg)
        (dist / asset_name(pid, version)).write_bytes(data)
        if local:
            (site / asset_name(pid, version)).parent.mkdir(parents=True, exist_ok=True)
            (site / asset_name(pid, version)).write_bytes(data)
        assets = site / "packages" / pid / version
        if assets.exists():
            shutil.rmtree(assets)
        assets.mkdir(parents=True)
        pics = {}
        for key in ["icon", *[f"previews/{i}" for i in range(len(m.get("previews", [])))]]:
            src = m["icon"] if key == "icon" and "icon" in m else (m["previews"][int(key.split("/")[1])] if key != "icon" else None)
            if src:
                dst = f"{key.replace('/', '-')}{Path(src).suffix.lower()}"
                shutil.copyfile(pkg / src, assets / dst)
                pics[key] = f"{pages_url}/packages/{pid}/{version}/{dst}".lstrip("/")
        readme = m.get("description")
        if readme is None and (pkg / "README.md").is_file():
            shutil.copyfile(pkg / "README.md", assets / "README.md")
            readme_url = f"{pages_url}/packages/{pid}/{version}/README.md".lstrip("/")
        else:
            readme_url = None
        v = {
            "version": version,
            "name": m["name"],
            "summary": m["summary"],
            "massif": m["massif"],
            "url": asset_name(pid, version) if local else f"{releases_url}/{release_tag(pid, version)}/{asset_name(pid, version)}",
            "sha256": sha,
            "size": len(data),
            "published": now,
        }
        for k in ["minecraft", "dependencies", "mods", "permissions"]:
            if m.get(k):
                v[k] = m[k]
        if "icon" in pics:
            v["icon"] = pics["icon"]
        if len(pics) > ("icon" in pics):
            v["previews"] = [pics[k] for k in sorted(pics) if k != "icon"]
        cover = m.get("cover")
        if isinstance(cover, dict):
            c = {}
            show = cover.get("show")
            if show and m["kind"] == "tree-pack":
                c["show"] = show
            elif show:
                dst = f"cover{Path(show).suffix.lower()}"
                shutil.copyfile(pkg / show, assets / dst)
                c["art"] = f"{pages_url}/packages/{pid}/{version}/{dst}".lstrip("/")
            if cover.get("facts"):
                c["facts"] = cover["facts"]
            if c:
                v["cover"] = c
        if readme is not None:
            v["description"] = readme
        elif readme_url:
            v["readme"] = readme_url
        entry["versions"].append(v)
        for k in ["kind", "authors", "licence", "tags", "homepage", "source"]:
            if k in m:
                entry[k] = m[k]
        new.append((release_tag(pid, version), asset_name(pid, version), f"{m['name']} {version}"))
    # Marks maintainers set, on every version; the latest and sorting.
    for entry in by_id.values():
        for v in entry["versions"]:
            key = f"{entry['id']}@{v['version']}"
            v["certified"] = certified.get(key, {}).get("sha256") == v["sha256"]
            v["yanked"] = key in yanked
        entry["versions"].sort(key=lambda v: parse_version(v["version"]), reverse=True)
        live = [v for v in entry["versions"] if not v["yanked"]]
        stable = [v for v in live if parse_version(v["version"])[3] == 1]
        latest = (stable or live or entry["versions"])[0]
        entry["latest"] = latest["version"]
        entry["name"], entry["summary"] = latest["name"], latest["summary"]
        entry["official"] = entry["id"].startswith("massif.")
    # When each package came out, and how people rate it.
    ratings = read_ratings(sorted(by_id))
    for entry in by_id.values():
        dates = [v["published"] for v in entry["versions"] if v.get("published")]
        if dates:
            entry["created"] = min(dates)
        entry.pop("rating", None)
        r = ratings.get(entry["id"])
        if r:
            entry["votes"] = r["up"] + r["down"]
            if entry["votes"]:
                entry["rating"] = round(r["up"] / entry["votes"], 3)
            entry["rate"] = r["url"]
    index = {"format": FORMAT, "generated": now, "packages": sorted(by_id.values(), key=lambda p: p["id"])}
    site.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n")
    (site / "schema").mkdir(exist_ok=True)
    shutil.copyfile(SCHEMA, site / "schema" / SCHEMA.name)
    (site / ".nojekyll").write_text("")
    with open(dist / "new.tsv", "w") as f:
        for row in new:
            f.write("\t".join(row) + "\n")
    print(f"index: {len(by_id)} packages, {len(new)} new version(s)")
    return 1 if failed else 0


# --------------------------------------------------------------------- cli


def changed_packages(base: str) -> list[Path]:
    out = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    dirs = set()
    for line in out.splitlines():
        parts = line.split("/")
        if len(parts) >= 4 and parts[0] == "packages":
            d = ROOT / parts[0] / parts[1] / parts[2]
            if d.is_dir():
                dirs.add(d)
    return sorted(dirs)


def annotate(kind: str, msg: str, pkg: Path) -> str:
    if os.environ.get("GITHUB_ACTIONS"):
        file = pkg.relative_to(ROOT).as_posix() if pkg.is_relative_to(ROOT) else str(pkg)
        if ": " in msg and "/" not in msg.split(": ", 1)[0] and "." in msg.split(": ", 1)[0]:
            file = f"{file}/{msg.split(': ', 1)[0]}"
        return f"::{kind} file={file}::{msg}"
    return f"  {kind}: {msg}"


def cmd_check(args) -> int:
    index = load_index(Path(args.index) if args.index else None)
    pkgs = [Path(p).resolve() for p in args.packages]
    if args.changed:
        pkgs += changed_packages(args.changed)
    if not pkgs:
        print("no package to check")
        return 0
    repo = repo_manifests()
    failed = 0
    summary = ["| Package | Version | Kind | Verdict |", "|---|---|---|---|"]
    for pkg in pkgs:
        rep = check_package(pkg, index, args.author, repo)
        m = rep.manifest if isinstance(rep.manifest, dict) else {}
        verdict = "❌ " + f"{len(rep.errors)} error(s)" if rep.errors else ("⚠️ passes, with notes" if rep.warnings else "✅ passes")
        print(f"{pkg.name}: {'FAILS' if rep.errors else 'passes'}")
        for e in rep.errors:
            print(annotate("error", e, pkg))
        for w in rep.warnings:
            print(annotate("warning", w, pkg))
        summary.append(f"| `{m.get('id', pkg.name)}` | {m.get('version', '?')} | {m.get('kind', '?')} | {verdict} |")
        failed += bool(rep.errors)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("## Package check\n\n" + "\n".join(summary) + "\n")
    return 1 if failed else 0


def cmd_pack(args) -> int:
    pkg = Path(args.package).resolve()
    rep = check_package(pkg, load_index(None))
    if rep.errors:
        for e in rep.errors:
            print(f"  error: {e}")
        return 1
    data, sha = pack_bytes(pkg)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = asset_name(rep.manifest["id"], rep.manifest["version"])
    (out / name).write_bytes(data)
    print(f"{out / name}  {len(data)} bytes  sha256 {sha}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check packages")
    c.add_argument("packages", nargs="*")
    c.add_argument("--changed", metavar="BASE", help="also the packages changed since BASE (git)")
    c.add_argument("--index", help="the published index.json, to check versions and dependencies")
    c.add_argument("--author", help="the GitHub login of the pull request's author, to check namespaces")
    c.set_defaults(func=cmd_check)
    p = sub.add_parser("pack", help="make a package's zip")
    p.add_argument("package")
    p.add_argument("--out", default="dist")
    p.set_defaults(func=cmd_pack)
    i = sub.add_parser("index", help="add new versions to the index (publish workflow)")
    i.add_argument("--site", default="site")
    i.add_argument("--dist", default="dist")
    i.add_argument("--releases-url", default="https://github.com/M-U-C-K-A/Massif-extensions/releases/download")
    i.add_argument("--pages-url", default="https://m-u-c-k-a.github.io/Massif-extensions")
    i.add_argument("--local", action="store_true", help="a test index read from the disk: zips beside it, locations relative")
    i.set_defaults(func=lambda a: build_index(Path(a.site), Path(a.dist), a.releases_url, a.pages_url, a.local))
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

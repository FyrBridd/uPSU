# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether the board's parts fit the floor plan of design section 6, before any layout.

Each fitted part, test points left out, goes to a region of the plan: the channel area's back (22 x 50 mm, the
input side), middle (46 x 50 mm: T1 with the isolator and T2 beside it) and front (42 x 50 mm, the isolated side),
or the test area beside it (150 x 120 mm less the channel area). A part's area is its courtyard's bounding box
with 40% more for tracks and vias; a part rated on its copper (6 cm² under a MOSFET's drain or tab, 3 cm² under a
current resistor) takes that copper on top instead, if it is larger. Tall parts (over 2.5 mm), the parts of the two
high-current loops, the hot parts, magnetics and connectors go on top; T1's core takes both sides; everything else
goes below, and on top only once the bottom is full.

    report(nl) -> Fit(top_mm2, bottom_mm2, free_top_mm2, free_bottom_mm2, by_region)
"""
import csv
import functools
import pathlib
import re
import sys
from typing import NamedTuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import kicad  # noqa: E402
from sheet import _get, _is, _parse  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "hardware" / "lib"

EXTRA = 1.4                 # tracks and vias
TALL = 2.5                  # mm: taller than this goes on top
CAPACITY = {"back": 22 * 50, "middle": 46 * 50, "front": 42 * 50, "beside": 150 * 120 - 50 * 110}   # mm², a side
# Sheets by reference hundreds, and the region each goes to; the input sheet's protection and monitor go beside,
# its 10 V rail to the back; flyback and housekeeping split by side of the barrier
SHEET_REGION = {1: "back", 2: "beside", 3: "back", 5: "middle", 7: "front", 8: "front", 9: "front", 10: "beside"}
INPUT_BESIDE = {"J101", "J102", "F101", "D101", "C101", "R101", "Q101", "U104", "C115", "C116", "C117", "L101",
                "R102", "U101", "C102"}
MIDDLE = {"T401", "T601"}
BOTH_SIDES = {"T401"}       # T1's core stands 3.7 mm above the board and 4.4 mm below it (design section 6)
# Copper a part's rating needs, mm² on top (parts.csv's max_w conditions; Q803: the linear sheet)
COPPER = {"Q401": 600, "Q402": 600, "Q803": 600, "R101": 300, "R401": 300, "R801": 300}
# The high-current loops (design section 6) and the hot parts: on top whatever their height
LOOPS = {"Q401", "R401", "D401", "D402", "D403", "Q402", "U801", "Q803", "Q804", "R409", "R425", "R405", "C408"}


class Region(NamedTuple):
    capacity: float
    top: float
    bottom: float
    on_top: list
    below: list


class Fit(NamedTuple):
    top_mm2: float
    bottom_mm2: float
    free_top_mm2: float
    free_bottom_mm2: float
    by_region: dict


@functools.cache
def _heights() -> dict[str, float]:
    with open(LIB / "parts.csv", newline="") as f:
        return {row["mpn"]: float(row["height_mm"] or 0) for row in csv.DictReader(f)}


def _footprint_path(ref: str) -> pathlib.Path:
    lib, name = ref.split(":")
    if lib == "upsu":
        return LIB / "upsu.pretty" / f"{name}.kicad_mod"
    return kicad.shared(f"footprints/{lib}.pretty/{name}.kicad_mod")


@functools.cache
def courtyard(footprint: str) -> tuple[float, float]:
    """Width and height of the bounding box of the footprint's courtyard, front and back, in mm, as drawn (not
    turned)."""
    xs, ys = [], []

    def walk(node):
        for x in node:
            if not isinstance(x, list):
                continue
            layer = _get(x, "layer")
            if layer and str(layer[1]).endswith("CrtYd"):
                for key in ("start", "end", "center", "mid"):
                    point = _get(x, key)
                    if point:
                        xs.append(float(point[1]))
                        ys.append(float(point[2]))
                pts = _get(x, "pts")
                for p in pts[1:] if pts else []:
                    if _is(p, "xy"):
                        xs.append(float(p[1]))
                        ys.append(float(p[2]))
                if _is(x, "fp_circle") and _get(x, "center") and _get(x, "end"):
                    c, e = _get(x, "center"), _get(x, "end")
                    r = ((float(e[1]) - float(c[1])) ** 2 + (float(e[2]) - float(c[2])) ** 2) ** 0.5
                    xs.extend((float(c[1]) - r, float(c[1]) + r))
                    ys.extend((float(c[2]) - r, float(c[2]) + r))
            walk(x)

    node = _parse(_footprint_path(footprint).read_text())
    walk(node)
    if not xs:      # a net tie has none: its pads and 0.25 mm round them
        for x in node:
            if _is(x, "pad"):
                at, size = _get(x, "at"), _get(x, "size")
                for sx in (-1, 1):
                    xs.append(float(at[1]) + sx * (float(size[1]) / 2 + 0.25))
                    ys.append(float(at[2]) + sx * (float(size[2]) / 2 + 0.25))
    if not xs:
        raise ValueError(f"{footprint} has no courtyard and no pads")
    return max(xs) - min(xs), max(ys) - min(ys)


def region(part, sides: dict[str, str]) -> str:
    number = int(re.sub(r"\D", "", part.ref))
    if part.ref in MIDDLE:
        return "middle"
    if number // 100 == 1:
        return "beside" if part.ref in INPUT_BESIDE else "back"
    if number // 100 in (4, 6):
        nets = [sides.get(n) for n in part.pins.values()]
        return "front" if "isolated" in nets else "back"
    return SHEET_REGION[number // 100]


@functools.cache
def outline(footprint: str) -> float:
    """The courtyard's own area where it is one polygon on a side (T1's is a cross); otherwise its bounding box."""
    polys = []
    for x in _parse(_footprint_path(footprint).read_text()):
        layer = _get(x, "layer") if isinstance(x, list) else None
        if _is(x, "fp_poly") and layer and str(layer[1]).endswith("CrtYd"):
            pts = [(float(p[1]), float(p[2])) for p in _get(x, "pts")[1:] if _is(p, "xy")]
            polys.append(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2)
    if polys:
        return max(polys)
    w, h = courtyard(footprint)
    return w * h


def area(part) -> float:
    """mm² on a side: the courtyard with 40% for tracks and vias (T1 has none under it: design section 6), or the
    copper its rating needs."""
    extra = 1.0 if part.ref in BOTH_SIDES else EXTRA
    return max(outline(part.footprint) * extra, COPPER.get(part.ref, 0))


def on_top(part) -> bool:
    return (part.ref in LOOPS or part.ref in COPPER or _heights().get(part.mpn, 0) > TALL
            or part.ref[0] in "JLTF" or part.ref.startswith("SW"))


def report(nl, sides: dict[str, str] | None = None) -> Fit:
    """sides: "input" or "isolated" for each net (tests/test_hw_board.py's side()); without it every flyback and
    housekeeping part goes to the back."""
    sides = sides or {}
    parts = [p for p in nl.parts.values() if not p.dnp and p.symbol != "Connector:TestPoint"]
    by_region = {}
    for name, capacity in CAPACITY.items():
        mine = sorted((p for p in parts if region(p, sides) == name), key=lambda p: -area(p))
        top = [p for p in mine if on_top(p) or p.ref in BOTH_SIDES]
        below = [p for p in mine if p.ref in BOTH_SIDES]
        t, b = sum(area(p) for p in top), sum(area(p) for p in below)
        for p in mine:
            if p in top:
                continue
            if b + area(p) <= capacity:
                below.append(p)
                b += area(p)
            else:
                top.append(p)
                t += area(p)
        by_region[name] = Region(capacity, t, b, [p.ref for p in top], [p.ref for p in below])
    top = sum(r.top for r in by_region.values())
    bottom = sum(r.bottom for r in by_region.values())
    room = sum(CAPACITY.values())
    return Fit(top, bottom, room - top, room - bottom, by_region)

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""How long the module comes out at its width, before any layout (module design section 6).

Each part, fitted or not (an unfitted part's pads still take room), test points left out, goes to a region of the
floor plan: the back (the input side, with the inlet's header), the middle (T1 with the isolator and T2 beside it)
or the front (the isolated side, with the outlet's header). The side of the barrier each net is on comes from the
netlist (side()). A part's area is its courtyard's own area (the polygon's, where the courtyard is one polygon on a
side, else its bounding box) with 40% more for tracks and vias. Copper a part's rating needs is counted one of two
ways: "outer", on the outer layers as the datasheet measured it (6 cm² under a MOSFET's drain or tab on top, the
LT3081's backside copper below), or "inner", carried by inner layers through vias, so that only the part's own
topside copper is on top. A current resistor's 3 cm² of pad copper is on top either way. Tall parts (over 2.5 mm),
the parts of the two high-current loops, the hot parts, magnetics and connectors go on top; every part with through-
hole pads (T1, the two mating headers, the test jumper's header) takes both sides, and so do the four M3 holes;
everything else goes below until the two sides are equal, and is then shared between them. A region is as long as
its fuller side's area needs at the module's width, and the middle at least as long as T1's windings.

This is a sum of areas. It does not place anything: it cannot see a shape that leaves a gap beside it.

    report(nl, copper="outer") -> Fit(top_mm2, bottom_mm2, free_top_mm2, free_bottom_mm2, by_region)
    length(nl, copper="inner") -> Length(back, middle, front, total), mm
"""
import csv
import functools
import math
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
WIDTH = 56.0                # mm: three modules side by side between the case's ribs (module design section 6)
GOAL, LIMIT = 125.0, 150.0  # mm: the module's length wanted, and the most accepted
T1_LENGTH = 46.0            # mm along the module: T1's windings, the least the middle can be
REGIONS = ("back", "middle", "front")
# Sheets by reference hundreds, and the region each goes to; flyback and housekeeping split by side of the barrier
SHEET_REGION = {1: "back", 3: "back", 5: "middle", 7: "front", 8: "front", 9: "front", 10: "front"}
SPLIT_SHEETS = (4, 6)
MIDDLE = {"T401", "T601"}
# The parts with through-hole pads: T1, the mating headers (bodies below), the test jumper's header (body on top)
BOTH_SIDES = {"T401", "J101", "J1001", "J103"}
T1_CORE = {"T401": 3.7}     # mm its core stands above the board; 4.4 mm below it (channel design section 6)
# The four M3 supports, not in the netlist: a 6 mm keep-out circle each, on both sides
HOLES = {"back": 2, "middle": 0, "front": 2}
HOLE_MM2 = math.pi * 6.0 ** 2 / 4
# mm below the board of a through-hole part fitted on top: J103's tails, 3.2 at most (Hanxia HX PZ2.54-1x2P ZZ rev A,
# 3.00 ±0.2), less the 1.6 mm board
TAILS = {"J103": 1.6}
# No part to buy or fit, so no height
COPPER_ONLY = {"Jumper:SolderJumper_2_Open", "Jumper:SolderJumper_2_Bridged", "Device:NetTie_2"}
# Copper a part's rating needs, mm² on top: on an outer layer only as the datasheet measured it ("outer"), or on
# top either way ("pads"). Q401, Q402: parts.csv's max_w on 6 cm²; Q803: the linear sheet; U801: the LT3081's
# 225 mm² topside row (3081fc p. 19, Table 5; tests/test_hw_board.py's thermal sum); R401: 3 cm² of pad copper.
# R801 needs none: 0.2 W of its 3 W
COPPER = {"Q401": (600, "outer"), "Q402": (600, "outer"), "Q803": (600, "outer"), "U801": (225, "pads"),
          "R401": (300, "pads")}
# Copper a part's rating needs below it, on the bottom layer as the datasheet measured it: the LT3081's 2500 mm²
# backside (Table 5), which inner layers carry in the "inner" count
COPPER_BELOW = {"U801": 2500}
WAYS = ("outer", "inner")
# The high-current loops (channel design section 6) and the hot parts: on top whatever their height
LOOPS = {"Q401", "R401", "D401", "D402", "D403", "D405", "JP402", "Q402", "U801", "Q803", "Q804", "R409", "R425", "R405",
         "C408"}


class Region(NamedTuple):
    length: float       # mm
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


class Length(NamedTuple):
    back: float
    middle: float
    front: float
    total: float


@functools.cache
def _heights() -> dict[str, float]:
    """By part number, of the parts that have a height on record."""
    with open(LIB / "parts.csv", newline="") as f:
        return {row["mpn"]: float(row["height_mm"]) for row in csv.DictReader(f) if row["height_mm"]}


def height(part) -> float | None:
    """mm above the side the part is on (T1: its core above the top), or None with none on record."""
    if part.ref in T1_CORE:
        return T1_CORE[part.ref]
    return 0.0 if part.symbol in COPPER_ONLY else _heights().get(part.mpn)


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


# The only parts that may join the input side to the isolated side (channel design section 2)
BARRIER = {"T401": "T1, the flyback transformer", "T601": "T2, the housekeeping transformer",
           "U501": "ISO7762F, the isolator", "U504": "TLP2361, the MID watcher's optocoupler",
           "C504": "the barrier capacitor, not fitted"}


def groups(nl, leave_out=()) -> dict[str, str]:
    """Each net's group: nets joined through any part, fitted or not, except those left out."""
    parent = {net: net for p in nl.parts.values() for net in p.pins.values()}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for p in nl.parts.values():
        if p.ref in leave_out:
            continue
        nets = list(p.pins.values())
        for a, b in zip(nets, nets[1:]):
            parent[root(a)] = root(b)
    return {net: root(net) for net in parent}


def side(nl) -> dict[str, str]:
    """"input" or "isolated" for every net that reaches GNDP or COM without crossing the barrier."""
    g = groups(nl, BARRIER)
    names = {g[nl.name("GNDP")]: "input", g[nl.name("COM")]: "isolated"}
    return {net: names[r] for net, r in g.items() if r in names}


def pads(footprint: str) -> list[tuple[str, float, float]]:
    """(number, x, y) of each numbered copper pad, as drawn."""
    found = []
    for x in _parse(_footprint_path(footprint).read_text()):
        if _is(x, "pad") and x[1] and x[2] in ("smd", "thru_hole"):
            at = _get(x, "at")
            found.append((str(x[1]), float(at[1]), float(at[2])))
    return found


def along_barrier(part, sides: dict[str, str]) -> float:
    """mm the part takes along the barrier: its courtyard across the axis that parts its input pads from its
    isolated ones (the barrier passes between them)."""
    w, h = courtyard(part.footprint)
    found = []
    for axis, extent in ((1, h), (2, w)):       # pads parted along x: the barrier runs along y, and the reverse
        by = {s: [pad[axis] for pad in pads(part.footprint) if sides.get(part.pins.get(pad[0])) == s]
              for s in ("input", "isolated")}
        gap = max(min(by["isolated"]) - max(by["input"]), min(by["input"]) - max(by["isolated"]))
        if gap > 0:
            found.append((gap, extent))
    assert found, f"{part.ref}: no line parts its input pads from its isolated ones"
    return max(found)[1]


def region(part, sides: dict[str, str]) -> str:
    number = int(re.sub(r"\D", "", part.ref))
    if part.ref in MIDDLE:
        return "middle"
    if number // 100 in SPLIT_SHEETS:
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


def area(part, copper: str = "outer") -> float:
    """mm² on top: the courtyard with 40% for tracks and vias (T1 has none under it: channel design section 6),
    or the copper its rating needs there, if larger."""
    extra = 1.0 if part.ref in T1_CORE else EXTRA
    need, where = COPPER.get(part.ref, (0, "pads"))
    return max(outline(part.footprint) * extra, need if where == "pads" or copper == "outer" else 0)


def below(part, copper: str = "outer") -> float:
    """mm² the part's rating takes on the bottom layer, under it."""
    return COPPER_BELOW.get(part.ref, 0) if copper == "outer" else 0


def on_top(part) -> bool:
    return (part.ref in LOOPS or part.ref in COPPER or _heights().get(part.mpn, 0) > TALL
            or part.ref[0] in "JLTF" or part.ref.startswith("SW"))


def report(nl, copper: str = "outer") -> Fit:
    """copper: "outer" or "inner", as this file's notes say. The free area is what the length found leaves."""
    assert copper in WAYS
    sides = side(nl)
    parts = [p for p in nl.parts.values() if p.symbol != "Connector:TestPoint"]
    by_region = {}
    for name in REGIONS:
        mine = sorted((p for p in parts if region(p, sides) == name), key=lambda p: (-area(p, copper), p.ref))
        top = [p for p in mine if on_top(p) or p.ref in BOTH_SIDES]
        under = [p for p in mine if p.ref in BOTH_SIDES]
        holes = HOLES[name] * HOLE_MM2
        t = holes + sum(area(p, copper) for p in top)
        b = holes + sum(area(p, copper) for p in under) + sum(below(p, copper) for p in mine)
        for p in mine:      # the largest first, so the smallest even out the two sides
            if p in top:
                continue
            if b <= t:
                under.append(p)
                b += area(p, copper)
            else:
                top.append(p)
                t += area(p, copper)
        least = T1_LENGTH if name == "middle" else 0.0
        by_region[name] = Region(max(t / WIDTH, b / WIDTH, least), t, b, [p.ref for p in top], [p.ref for p in under])
    top = sum(r.top for r in by_region.values())
    bottom = sum(r.bottom for r in by_region.values())
    room = WIDTH * sum(r.length for r in by_region.values())
    return Fit(top, bottom, room - top, room - bottom, by_region)


def length(nl, copper: str = "inner") -> Length:
    """mm along the module that each region takes, and all three."""
    lengths = [r.length for r in report(nl, copper).by_region.values()]
    return Length(*lengths, sum(lengths))

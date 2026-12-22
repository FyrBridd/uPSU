# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws T1's footprint, hardware/lib/upsu.pretty/T1_E32-6-20.kicad_mod, from simulation/planar.py's T1.

    .venv/bin/python hardware/tools/t1_footprint.py

T1 is printed in the board (design section 5). Its primary has 3 turns on F.Cu and 3 on In1.Cu, its secondary 5 on
In2.Cu and 5 on B.Cu, round the centre leg of a Ferroxcube E32/6/20 whose three legs pass through slots in the board.
tests/test_hw_t1.py reads the written file and checks it against planar.T1 and the core's datasheet.

Placement: the origin is the centre of the centre leg. The legs run along x; the primary connects at the back (-x),
the input side, and the secondary at the front (+x), the isolated side. Every turn is a rectangle round the centre
leg. Inside the core each winding fills its window exactly as planar.py takes it: the first turn edge_p or edge_s
from the legs, track(T1, winding) wide, T1.space apart.

Core: Ferroxcube E32/6/20 (product specification, 2016, p. 1). The legs are taken at their largest and the window
at its smallest: centre leg C 6.48 mm at most, depth F 20.73 mm at most, outer legs from B/2 = 12.45 mm (B at least
24.90 mm) to A/2 = 16.195 mm (A at most 32.39 mm). The window is then (24.90 - 6.48) / 2 = 9.21 mm, planar's width.
Each slot is its leg's outline with 0.2 mm all round.

How each winding is laid:
    Seen from the top, both run clockwise on the screen (KiCad's y points down) from their dotted end, so that
    V(S1, S2) = n V(P1, P2) as in simulation/models/t1.inc. P1 is at the back top corner, P2 at the back bottom, S1
    at the front bottom and S2 at the front top.
    The first layer of each winding runs inwards from its terminal, a via column joins it to the second at the inner
    turn, and the second runs outwards to the other terminal. Each layer steps from one turn to the next on the
    crossing at its own end (the primary's at the back, the secondary's at the front), each step one pitch at its
    own height, so that the tracks stay T1.space apart there too. Every pass through a window keeps its turn.
    A via or terminal is copper on every layer. On the board's surfaces (F.Cu, B.Cu) the other winding keeps 1.5 mm
    from it (creepage); on the inner layers 0.4 mm of board separates them (design section 2: at least 1.5 mm along a
    surface and 0.4 mm through the board). Where the other winding passes a via column, its turns step outwards
    over the length they must, each turn one pitch (track and space) further than the one inside it.
    Secondary vias and terminals also keep 1.0 mm from the core's outline in plan, because the E half lies only the
    0.5 mm insulating sheet above the board's top; primary ones keep the primary's 0.5 mm.
    The courtyard is the core's outline with the 2 mm that no other part or test point may enter (design section 10),
    together with the copper and slots and 0.25 mm.

KiCad joins pads 1 and 2, and 3 and 4, through the footprint's own copper (a net tie). The via columns carry the
number of their winding's first terminal.
"""
import math
import pathlib
import subprocess
import sys
import tempfile
import uuid
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "simulation"))
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import kicad  # noqa: E402
import planar  # noqa: E402
from sheet import Q, _dump  # noqa: E402

NAME = "T1_E32-6-20"
PATH = ROOT / "hardware" / "lib" / "upsu.pretty" / f"{NAME}.kicad_mod"

# Ferroxcube E32/6/20, product specification 2016, p. 1, in mm
A_MAX, B_MIN, C_MAX, F_MAX = 32.39, 24.90, 6.48, 20.73
LEG_X = F_MAX / 2               # every leg spans |x| <= 10.365
POST_Y = C_MAX / 2              # centre leg |y| <= 3.24
WINDOW_IN, OUTER_Y = B_MIN / 2, A_MAX / 2     # outer legs 12.45 <= |y| <= 16.195
SLOT = 0.2                      # brief: each slot is 0.2 mm larger than its leg all round
KEEP_OUT = 2.0                  # design section 10: no part within 2 mm of the core's outline
COURTYARD = 0.25

T1 = planar.T1
LAYERS = {"P": ("F.Cu", "In1.Cu"), "S": ("In2.Cu", "B.Cu")}
SURFACE = ("F.Cu", "B.Cu")
CREEPAGE, THROUGH = 1.5, 0.4    # design section 2
CORE_CLEAR = {"P": T1.edge_p, "S": T1.edge_s}
MARGIN = 0.05                   # added to each clearance this script sets

# Vias that join a winding's two layers: drill, pad, pitch along the column, number; four in a column at the inner
# turn's inner edge. The primary carries about 4 A RMS at full load, the secondary about 2.5 A.
VIA = {"P": (0.4, 0.8, 1.0, 4), "S": (0.3, 0.6, 0.8, 4)}
TERMINAL = (1.2, 2.4)           # drill and pad of each terminal; all four are plated through
NUMBERS = {"P": ("1", "2"), "S": ("3", "4")}


class Track(NamedTuple):
    layer: str
    winding: str
    start: tuple
    end: tuple
    width: float


class Hole(NamedTuple):
    number: str
    winding: str
    at: tuple
    drill: float
    pad: float
    terminal: bool


def _w(winding):
    return planar.track(T1, winding)


def _pitch(winding):
    return _w(winding) + T1.space


def _turns(winding):
    return (T1.np if winding == "P" else T1.ns) // 2


def _d(winding, k):
    """Centreline of turn k (0 innermost) from the face of the centre leg."""
    edge = T1.edge_p if winding == "P" else T1.edge_s
    return edge + _w(winding) / 2 + k * _pitch(winding)


def _x(winding, k):
    return LEG_X + _d(winding, k)


def _y(winding, k):
    return POST_Y + _d(winding, k)


def _vias(winding):
    """The join column: at the inner turn's inner edge, on the crossing at the winding's own end."""
    drill, pad, pitch, count = VIA[winding]
    side = -1 if winding == "P" else 1
    x = side * (LEG_X + CORE_CLEAR[winding] + MARGIN + pad / 2)
    ys = [(i - (count - 1) / 2) * pitch for i in range(count)]
    return [Hole(NUMBERS[winding][0], winding, (round(x, 4), round(y, 4)), drill, pad, False) for y in ys]


def _bulge(winding, layer, holes):
    """Where this winding's turns pass the other winding's via column on this layer: how far they step outwards,
    and over what half-length each turn, innermost first, does so."""
    clear = (CREEPAGE if layer in SURFACE else THROUGH) + MARGIN
    w = _w(winding)
    near = min(holes, key=lambda h: abs(h.at[0]))
    hx, r = abs(near.at[0]), near.pad / 2
    top = max(abs(h.at[1]) for h in holes)
    x0 = _x(winding, 0)
    need = clear + r + w / 2
    delta = max(0.0, need - (x0 - hx))
    reach = math.sqrt(max(need ** 2 - (x0 - hx) ** 2, 0.0))
    first = top + reach
    return delta, [first + k * _pitch(winding) for k in range(_turns(winding))]


def _crossing(winding, k, side, delta, half, down):
    """Points of turn k's crossing at one end (side -1 back, +1 front) from one corner to the other, stepping out by
    delta over |y| <= half. down: travelling towards +y."""
    x, y = side * _x(winding, k), _y(winding, k)
    s = 1 if down else -1
    if not delta:
        return [(x, -s * y), (x, s * y)]
    out = x + side * delta
    return [(x, -s * y), (x, -s * half), (out, -s * half), (out, s * half), (x, s * half), (x, s * y)]


def _layer_path(winding, first, holes, bulge):
    """The centreline of one layer: from the outer corner its terminal joins, inwards to the via column (first layer);
    or from the via column outwards to the other terminal's corner (second layer). Clockwise on the screen.

    own is the end where the winding steps and has its vias (-1 back, +1 front); sign is the way the winding travels
    along that crossing (-1 up, +1 down). A lap enters its first window at (own X, sign Y) and reaches its own
    crossing again at (own X, -sign Y)."""
    n, pitch = _turns(winding), _pitch(winding)
    own = sign = -1 if winding == "P" else 1
    delta, half = bulge
    ys = [h.at[1] for h in holes]
    ahead = min(ys) if sign < 0 else max(ys)     # the via reached last along the crossing
    behind = max(ys) if sign < 0 else min(ys)

    def lap(k):
        x, y = _x(winding, k), _y(winding, k)
        return ([(own * x, sign * y), (-own * x, sign * y)] + _crossing(winding, k, -own, delta, half[k], sign < 0)
                + [(-own * x, -sign * y), (own * x, -sign * y)])

    if first:
        pts = []
        for k in range(n - 1, -1, -1):
            pts += lap(k)
            at = ahead + sign * k * pitch
            pts += [(own * _x(winding, k), at)] + ([(own * _x(winding, k - 1), at)] if k else [])
    else:
        pts = [(own * _x(winding, 0), behind)]
        for k in range(n):
            pts += lap(k)
            if k < n - 1:
                at = behind - sign * (k + 1) * pitch
                pts += [(own * _x(winding, k), at), (own * _x(winding, k + 1), at)]
    return _clean(pts)


def _clean(pts):
    out = []
    for p in pts:
        p = (round(p[0], 4), round(p[1], 4))
        if not out or p != out[-1]:
            out.append(p)
    # drop points in the middle of a straight run
    keep = [out[0]]
    for a, b, c in zip(out, out[1:], out[2:]):
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) or (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0:
            keep.append(b)
    return keep + [out[-1]]


def design():
    """Tracks, holes, slots, outline and courtyard of the footprint."""
    holes = {w: _vias(w) for w in "PS"}
    terminals = []
    tracks = []
    for winding, other in (("P", "S"), ("S", "P")):
        n = _turns(winding)
        x, y = _x(winding, n - 1), _y(winding, n - 1)
        side = -1 if winding == "P" else 1
        # terminals 4 mm beyond the outer corners, in line with the outer crossing
        pads = [(round(side * (x + 0.4), 4), round(-(y + 4.0), 4)), (round(side * (x + 0.4), 4), round(y + 4.0, 4))]
        if winding == "S":
            pads = pads[::-1]       # S1 at the front bottom, S2 at the front top
        for number, at in zip(NUMBERS[winding], pads):
            terminals.append(Hole(number, winding, at, *TERMINAL, True))
        for i, layer in enumerate(LAYERS[winding]):
            path = _layer_path(winding, i == 0, holes[winding], _bulge(winding, layer, holes[other]))
            pad = pads[0] if i == 0 else pads[1]
            path = [pad] + path if i == 0 else path + [pad]
            tracks += [Track(layer, winding, a, b, round(_w(winding), 4)) for a, b in zip(path, path[1:])]
    legs = [(-LEG_X, -POST_Y, LEG_X, POST_Y), (-LEG_X, WINDOW_IN, LEG_X, OUTER_Y), (-LEG_X, -OUTER_Y, LEG_X, -WINDOW_IN)]
    slots = [(a - SLOT, b - SLOT, c + SLOT, d + SLOT) for a, b, c, d in legs]
    every = holes["P"] + holes["S"] + terminals
    xs = [p for t in tracks for p in (t.start[0] - t.width / 2, t.end[0] + t.width / 2, t.start[0] + t.width / 2,
                                      t.end[0] - t.width / 2)] + [h.at[0] + s * h.pad / 2 for h in every for s in (-1, 1)]
    ys = [p for t in tracks for p in (t.start[1] - t.width / 2, t.end[1] + t.width / 2, t.start[1] + t.width / 2,
                                      t.end[1] - t.width / 2)] + [h.at[1] + s * h.pad / 2 for h in every for s in (-1, 1)]
    ys += [s[1] for s in slots] + [s[3] for s in slots]
    wide = (min(xs) - COURTYARD, min(ys) - COURTYARD, max(xs) + COURTYARD, max(ys) + COURTYARD)
    core = (-LEG_X - KEEP_OUT, -OUTER_Y - KEEP_OUT, LEG_X + KEEP_OUT, OUTER_Y + KEEP_OUT)
    courtyard = _cross(wide, core)
    return dict(tracks=tracks, holes=every, legs=legs, slots=slots, core=(-LEG_X, -OUTER_Y, LEG_X, OUTER_Y),
                courtyard=courtyard)


def _cross(wide, tall):
    """Outline of the union of a wide and a tall rectangle, both centred near the origin, clockwise from top left."""
    (a0, b0, a1, b1), (c0, d0, c1, d1) = wide, tall
    if d0 >= b0 and d1 <= b1:       # the tall one does not stick out
        return [(a0, b0), (a1, b0), (a1, b1), (a0, b1)]
    return [(a0, b0), (c0, b0), (c0, d0), (c1, d0), (c1, b0), (a1, b0), (a1, b1), (c1, b1), (c1, d1), (c0, d1),
            (c0, b1), (a0, b1)]


def _r(x):
    return round(x, 4)


def text(d=None) -> str:
    """The footprint file, before KiCad normalises it."""
    d = d or design()
    space = uuid.uuid5(uuid.NAMESPACE_URL, f"upsu:{NAME}")
    count = iter(range(10 ** 6))

    def uid():
        return ["uuid", Q(uuid.uuid5(space, str(next(count))))]

    def font(size=1.0):
        return ["effects", ["font", ["size", size, size], ["thickness", 0.15]]]

    w_p, w_s = (round(_w(w), 3) for w in "PS")
    descr = (f"T1, planar flyback transformer printed in the board (design section 5): primary 3 + 3 turns on F.Cu "
             f"and In1.Cu, {w_p} mm wide; secondary 5 + 5 on In2.Cu and B.Cu, {w_s} mm wide; {T1.space} mm between "
             f"turns; {T1.edge_p} and {T1.edge_s} mm from the legs (simulation/planar.py). Core Ferroxcube E32/6/20 "
             f"with PLT32/20/3.2 (E32/6/20 product specification 2016, p. 1: A 32.39 max, B 24.90 min, C 6.48 max, "
             f"F 20.73 max); slots 0.2 mm round each leg. Courtyard keeps other parts 2 mm from the core. "
             f"Drawn by hardware/tools/t1_footprint.py")
    node = ["footprint", Q(NAME), ["version", 20240108], ["generator", Q("upsu")], ["generator_version", Q("1")],
            ["layer", Q("F.Cu")], ["descr", Q(descr)], ["tags", Q("transformer planar E32 printed winding")],
            ["property", Q("Reference"), Q("REF**"), ["at", 0, _r(d["core"][1] - 3.0), 0], ["layer", Q("F.SilkS")],
             uid(), font()],
            ["property", Q("Value"), Q(NAME), ["at", 0, _r(d["core"][3] + 3.0), 0], ["layer", Q("F.Fab")], uid(), font()],
            *(["property", Q(key), Q(""), ["at", 0, 0, 0], ["layer", Q("F.Fab")], ["hide", "yes"], uid(),
               ["effects", ["font", ["size", 1.27, 1.27]]]] for key in ("Datasheet", "Description")),
            ["attr", "through_hole", "exclude_from_pos_files"],
            ["net_tie_pad_groups", Q("1, 2"), Q("3, 4")]]
    for t in d["tracks"]:
        node.append(["fp_line", ["start", _r(t.start[0]), _r(t.start[1])], ["end", _r(t.end[0]), _r(t.end[1])],
                     ["stroke", ["width", t.width], ["type", "solid"]], ["layer", Q(t.layer)], uid()])
    for x0, y0, x1, y1 in d["slots"]:
        node.append(["fp_rect", ["start", _r(x0), _r(y0)], ["end", _r(x1), _r(y1)], ["stroke", ["width", 0.05], ["type", "solid"]],
                     ["fill", "no"], ["layer", Q("Edge.Cuts")], uid()])
    x0, y0, x1, y1 = d["core"]
    for layer in ("F.Fab", "B.Fab"):
        node.append(["fp_rect", ["start", _r(x0), _r(y0)], ["end", _r(x1), _r(y1)], ["stroke", ["width", 0.1], ["type", "solid"]],
                     ["fill", "no"], ["layer", Q(layer)], uid()])
    # silkscreen: the core's outline 0.2 mm outside it, on both sides, so the core's place is seen on the board
    for layer in ("F.SilkS", "B.SilkS"):
        node.append(["fp_rect", ["start", _r(x0 - 0.2), _r(y0 - 0.2)], ["end", _r(x1 + 0.2), _r(y1 + 0.2)],
                     ["stroke", ["width", 0.12], ["type", "solid"]], ["fill", "no"], ["layer", Q(layer)], uid()])
    for layer in ("F.CrtYd", "B.CrtYd"):
        node.append(["fp_poly", ["pts", *(["xy", _r(x), _r(y)] for x, y in d["courtyard"])],
                     ["stroke", ["width", 0.05], ["type", "solid"]], ["fill", "no"], ["layer", Q(layer)], uid()])
    for h in d["holes"]:
        layers = ["layers", Q("*.Cu"), Q("*.Mask")] if h.terminal else ["layers", Q("*.Cu")]
        node.append(["pad", Q(h.number), "thru_hole", "circle", ["at", _r(h.at[0]), _r(h.at[1])], ["size", h.pad, h.pad],
                     ["drill", h.drill], layers, uid()])
    return _dump(node) + "\n"


def write(path: pathlib.Path = PATH):
    """Writes the footprint and has KiCad normalise it, as the other footprints in upsu.pretty were."""
    with tempfile.TemporaryDirectory() as tmp:
        raw, out = pathlib.Path(tmp) / "raw.pretty", pathlib.Path(tmp) / "out.pretty"
        raw.mkdir()
        (raw / f"{NAME}.kicad_mod").write_text(text())
        kicad.cli("fp", "upgrade", "--force", "-o", out, raw, cwd=pathlib.Path(tmp))
        path.write_text((out / f"{NAME}.kicad_mod").read_text())


if __name__ == "__main__":
    write()
    print(PATH)

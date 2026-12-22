# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""T1's footprint, read from the library file, against simulation/planar.py's T1 and the core's datasheet.

The windings are copper drawn in the footprint: segments with a width on F.Cu and In1.Cu (primary) and In2.Cu and
B.Cu (secondary). Pads are plated holes, copper on every layer: pads 1 and 2 and the vias numbered 1 belong to the
primary, pads 3 and 4 and the vias numbered 3 to the secondary. hardware/tools/t1_footprint.py draws it; these
tests take the core's sizes from its datasheet themselves.
"""
import math
import pathlib

import pytest

import planar
import sheet
from sheet import _get, _is, _parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = sheet.LIB / "upsu.pretty" / "T1_E32-6-20.kicad_mod"
T1 = planar.T1

# Ferroxcube E32/6/20, product specification 2016, p. 1, in mm: legs at their largest, window at its smallest
A_MAX, B_MIN, C_MAX, F_MAX = 32.39, 24.90, 6.48, 20.73
LEGS = [(-F_MAX / 2, -C_MAX / 2, F_MAX / 2, C_MAX / 2),
        (-F_MAX / 2, B_MIN / 2, F_MAX / 2, A_MAX / 2),
        (-F_MAX / 2, -A_MAX / 2, F_MAX / 2, -B_MIN / 2)]
CORE = (-F_MAX / 2, -A_MAX / 2, F_MAX / 2, A_MAX / 2)      # the E half's and the plate's outline in plan

WINDING = {"F.Cu": "P", "In1.Cu": "P", "In2.Cu": "S", "B.Cu": "S"}
LAYERS = {"P": ("F.Cu", "In1.Cu"), "S": ("In2.Cu", "B.Cu")}
OF_PAD = {"1": "P", "2": "P", "3": "S", "4": "S"}
TURNS = {"P": T1.np, "S": T1.ns}
EDGE = {"P": T1.edge_p, "S": T1.edge_s}
# Design section 2: at least 1.5 mm along a surface and 0.4 mm through the board
CREEPAGE, THROUGH = 1.5, 0.4
SURFACES = ("F.Cu", "B.Cu")


def test_core_window_is_planars():
    assert (B_MIN - C_MAX) / 2 == pytest.approx(T1.width)
    assert (C_MAX, F_MAX) == pytest.approx((T1.post[0] + .13, T1.post[1] + .41))   # nominal 6.35 and 20.32 +tol


# ---------------------------------------------------------------------------------------------------- reading


class Copper:
    """A capsule: the segment from a to b, widened by r on each side. A pad is one with a == b."""

    def __init__(self, a, b, r, layer=None, winding=None, number=None):
        self.a, self.b, self.r, self.layer, self.winding, self.number = a, b, r, layer, winding, number

    def length(self):
        return math.dist(self.a, self.b)


def _point_segment(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def _cross(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _segments(a, b, c, d):
    if _cross(a, b, c, d):
        return 0.0
    return min(_point_segment(a, c, d), _point_segment(b, c, d), _point_segment(c, a, b), _point_segment(d, a, b))


def gap(p: Copper, q: Copper) -> float:
    """Copper to copper."""
    return _segments(p.a, p.b, q.a, q.b) - p.r - q.r


def to_rect(p: Copper, rect) -> float:
    """Copper to a filled rectangle; negative or zero if it reaches into it."""
    x0, y0, x1, y1 = rect
    inside = lambda q: x0 <= q[0] <= x1 and y0 <= q[1] <= y1
    if inside(p.a) or inside(p.b):
        return -p.r
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return min(_segments(p.a, p.b, c, d) for c, d in zip(corners, corners[1:] + corners[:1])) - p.r


def read(file=FILE) -> dict:
    """Tracks, pads, slots, courtyards and net-tie groups of the footprint file."""
    node = _parse(file.read_text())
    tracks, pads, cuts, yards = [], [], [], []
    for x in node:
        if _is(x, "fp_line") and _get(x, "layer")[1] in WINDING:
            layer = str(_get(x, "layer")[1])
            a = tuple(float(v) for v in _get(x, "start")[1:3])
            b = tuple(float(v) for v in _get(x, "end")[1:3])
            width = float(_get(_get(x, "stroke"), "width")[1])
            tracks.append(Copper(a, b, width / 2, layer, WINDING[layer]))
        elif _is(x, "pad"):
            at = tuple(float(v) for v in _get(x, "at")[1:3])
            size = float(_get(x, "size")[1])
            assert x[2] == "thru_hole" and _get(x, "layers")[1] == "*.Cu", f"pad {x[1]} is not plated through"
            pad = Copper(at, at, size / 2, None, OF_PAD[str(x[1])], str(x[1]))
            pad.drill = float(_get(x, "drill")[1])
            pad.terminal = "*.Mask" in _get(x, "layers")[1:]
            pads.append(pad)
        elif _is(x, "fp_rect") and _get(x, "layer")[1] == "Edge.Cuts":
            (x0, y0), (x1, y1) = (tuple(float(v) for v in _get(x, k)[1:3]) for k in ("start", "end"))
            cuts.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
        elif _is(x, "fp_poly") and str(_get(x, "layer")[1]).endswith("CrtYd"):
            yards.append((str(_get(x, "layer")[1]), [(float(p[1]), float(p[2])) for p in _get(x, "pts")[1:]]))
    groups = [str(g) for g in (_get(node, "net_tie_pad_groups") or [])[1:]]
    return dict(tracks=tracks, pads=pads, cuts=cuts, yards=yards, groups=groups)


@pytest.fixture(scope="module")
def fp():
    return read()


def _on(fp, layer):
    """Copper on a layer: its tracks, and every pad, which is on all layers."""
    return [t for t in fp["tracks"] if t.layer == layer] + fp["pads"]


def chain(fp, layer, start):
    """The layer's tracks in order from the point start, each pointing along the way."""
    todo = [t for t in fp["tracks"] if t.layer == layer]
    out, here = [], start
    while todo:
        found = [t for t in todo if math.dist(t.a, here) < 1e-3 or math.dist(t.b, here) < 1e-3]
        if not found:
            break
        assert len(found) == 1, f"{layer} branches at {here}"
        t = found[0]
        todo.remove(t)
        if math.dist(t.b, here) < 1e-3:
            t = Copper(t.b, t.a, t.r, t.layer, t.winding)
        out.append(t)
        here = t.b
    assert not todo, f"{layer}: {len(todo)} tracks are not on the one path from {start}"
    return out


def _terminal(fp, number):
    return next(p for p in fp["pads"] if p.number == number and p.terminal)


def path(fp, winding):
    """A winding's whole track from its first terminal to its second: the first layer, a step across the via
    column, then the second layer."""
    first, second = (_terminal(fp, n) for n in (("1", "2") if winding == "P" else ("3", "4")))
    one = chain(fp, LAYERS[winding][0], first.a)
    ends = [p for t in fp["tracks"] if t.layer == LAYERS[winding][1] for p in (t.a, t.b)]
    loose = [p for p in ends if sum(math.dist(p, q) < 1e-3 for q in ends) == 1 and math.dist(p, second.a) > 1e-3]
    assert len(loose) == 1
    two = chain(fp, LAYERS[winding][1], loose[0])
    assert math.dist(two[-1].b, second.a) < 1e-3, f"{LAYERS[winding][1]} does not end at pad {second.number}"
    return one, two


# ---------------------------------------------------------------------------------------------------- the tests


@pytest.mark.parametrize("winding", "PS")
def test_track_widths_are_planars(fp, winding):
    widths = [2 * t.r for t in fp["tracks"] if t.winding == winding]
    assert widths and widths == pytest.approx([planar.track(T1, winding)] * len(widths), abs=1e-3)


@pytest.mark.parametrize("layer", WINDING)
def test_each_window_holds_the_layer_as_planar_lays_it(fp, layer):
    """Across each window, at the middle of the core: the layer's turns, edge_p or edge_s from the legs, track(T1)
    wide and T1.space apart, in both windows."""
    w = WINDING[layer]
    width = planar.track(T1, w)
    for side in (-1, 1):
        ys = sorted(side * t.a[1] for t in fp["tracks"] if t.layer == layer and t.a[1] == t.b[1]
                    and min(t.a[0], t.b[0]) < 0 < max(t.a[0], t.b[0]) and side * t.a[1] > 0)
        assert len(ys) == TURNS[w] // 2
        edges = [(y - width / 2, y + width / 2) for y in ys]
        assert edges[0][0] - C_MAX / 2 == pytest.approx(EDGE[w], abs=1e-3)
        assert B_MIN / 2 - edges[-1][1] >= EDGE[w] - 1e-3
        assert [b[0] - a[1] for a, b in zip(edges, edges[1:])] == pytest.approx([T1.space] * (len(ys) - 1), abs=1e-3)


@pytest.mark.parametrize("layer", WINDING)
def test_turns_are_at_least_their_space_apart_everywhere(fp, layer):
    """Two pieces of a layer's track may come closer than track and space only where the path between them is a
    short jog of its own; anywhere else they are different turns. A pad of the same winding is either on the track
    (its centre within the track) or at least T1.space from it."""
    w = WINDING[layer]
    width = planar.track(T1, w)
    one, two = path(fp, w)
    track = one if layer == LAYERS[w][0] else two
    for i, p in enumerate(track):
        for j in range(i + 2, len(track)):
            between = sum(t.length() for t in track[i + 1:j])
            if between > 2 * (width + T1.space):
                assert gap(p, track[j]) >= T1.space - 1e-4, f"{layer}: {p.a}-{p.b} and {track[j].a}-{track[j].b}"
    for pad in (p for p in fp["pads"] if p.winding == w):
        on = [t for t in track if _point_segment(pad.a, t.a, t.b) <= t.r + 1e-4]
        if not on:
            assert min(gap(pad, t) for t in track) >= T1.space - 1e-4, f"{layer}: pad {pad.number} at {pad.a}"


@pytest.mark.parametrize("layer", WINDING)
def test_copper_keeps_its_distance_from_the_legs(fp, layer):
    """0.5 mm for the primary and 1.0 mm for the secondary (planar.T1.edge_p and edge_s), pads included."""
    for item in _on(fp, layer):
        for leg in LEGS:
            assert to_rect(item, leg) >= EDGE[item.winding] - 1e-4, f"{layer} {item.winding} at {item.a}"


def test_three_slots_take_the_legs_with_0_2_mm_all_round(fp):
    grown = sorted((x0 - .2, y0 - .2, x1 + .2, y1 + .2) for x0, y0, x1, y1 in LEGS)
    assert sorted(fp["cuts"]) == [pytest.approx(g, abs=1e-3) for g in grown]


def test_windings_keep_1_5_mm_along_the_surfaces_and_at_vias(fp):
    """On F.Cu and B.Cu every piece of copper of one winding, its pads included, is 1.5 mm or more from the other's.
    A pad is a plated hole, copper on every layer: on the inner layers 0.4 mm of board at least lies between it and
    the other winding (design section 2), and pad to pad is 1.5 mm or more."""
    for layer in WINDING:
        items = _on(fp, layer)
        need = CREEPAGE if layer in SURFACES else THROUGH
        for p in (i for i in items if i.winding == "P"):
            for q in (i for i in items if i.winding == "S"):
                if layer in SURFACES or p.layer is None or q.layer is None:
                    least = CREEPAGE if p.layer is None and q.layer is None else need
                    assert gap(p, q) >= least - 1e-4, f"{layer}: P at {p.a}, S at {q.a}: {gap(p, q):.3f} mm"


def test_vias_keep_off_the_core(fp):
    """The E half lies on a 0.5 mm sheet over the board's top, so a plated hole keeps the winding's own distance
    from the core's outline in plan: 0.5 mm primary and 1.0 mm secondary."""
    for pad in fp["pads"]:
        assert to_rect(pad, CORE) >= EDGE[pad.winding] - 1e-4, f"pad {pad.number} at {pad.a}"


@pytest.mark.parametrize("winding", "PS")
def test_turns_go_round_the_centre_leg_one_way(fp, winding):
    """Added up from the first terminal to the second, the track's angle round the centre leg makes 6 turns for the
    primary and 10 for the secondary, the same way round for both (the dots at P1 and S1, simulation/models/t1.inc).
    Both layers run along the via column, so the step from one to the other goes back along it. Every piece of track,
    apart from the two leads to the terminals, turns that way or not at all."""
    one, two = path(fp, winding)
    across = Copper(one[-1].b, two[0].a, 0)
    pieces = one + [across] + two

    def angle(p):
        a = math.atan2(p.b[1], p.b[0]) - math.atan2(p.a[1], p.a[0])
        return (a + math.pi) % (2 * math.pi) - math.pi

    turns = sum(map(angle, pieces)) / (2 * math.pi)
    assert round(turns) == TURNS[winding] and abs(turns - TURNS[winding]) < .3, turns
    assert turns > 0
    assert all(angle(p) >= -1e-9 for p in one[1:] + two[:-1])


@pytest.mark.parametrize("winding", "PS")
def test_vias_join_the_two_layers_at_the_inner_turn(fp, winding):
    one, two = path(fp, winding)
    vias = [p for p in fp["pads"] if p.winding == winding and not p.terminal]
    assert len(vias) >= 3
    for via in vias:
        assert _point_segment(via.a, one[-1].a, one[-1].b) + via.r <= one[-1].r + 1e-4
        assert _point_segment(via.a, two[0].a, two[0].b) + via.r <= two[0].r + 1e-4


def test_terminals_primary_at_the_back_secondary_at_the_front(fp):
    """The primary connects at the input side's end (-x), the secondary at the isolated side's (+x); P1 top left,
    then round the part as the pads of tests/test_hw_parts.py run: P2, S1, S2."""
    at = {n: _terminal(fp, n).a for n in "1234"}
    assert at["1"][0] < -F_MAX / 2 and at["2"][0] < -F_MAX / 2 and at["3"][0] > F_MAX / 2 and at["4"][0] > F_MAX / 2
    assert at["1"][1] < 0 < at["2"][1] and at["4"][1] < 0 < at["3"][1]
    assert fp["groups"] == ["1, 2", "3, 4"]


def _inside(poly, p):
    """Point in polygon, edges included."""
    x, y = p
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if _point_segment(p, (x0, y0), (x1, y1)) < 1e-6:
            return True
    inside = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def test_courtyard_keeps_other_parts_2_mm_from_the_core_on_both_sides(fp):
    """Design section 10: no parts or test points within 2 mm of the core's outline on either side. The courtyard
    also holds all of the footprint's copper and slots."""
    assert sorted(layer for layer, _ in fp["yards"]) == ["B.CrtYd", "F.CrtYd"]
    x0, y0, x1, y1 = CORE
    for _, poly in fp["yards"]:
        for corner in ((x0 - 2, y0 - 2), (x1 + 2, y0 - 2), (x1 + 2, y1 + 2), (x0 - 2, y1 + 2)):
            assert _inside(poly, corner)
        for item in fp["tracks"] + fp["pads"]:
            for p in (item.a, item.b):
                for dx, dy in ((item.r, 0), (-item.r, 0), (0, item.r), (0, -item.r)):
                    assert _inside(poly, (p[0] + dx, p[1] + dy))
        for cx0, cy0, cx1, cy1 in fp["cuts"]:
            assert all(_inside(poly, c) for c in ((cx0, cy0), (cx1, cy1)))

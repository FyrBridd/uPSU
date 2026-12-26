# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Estimates for a transformer whose windings are printed on the circuit board.

Inside the core, leakage comes from Roth's double Fourier series for the window, which
assumes a perfect core on all four sides. Where the turns pass outside the core it comes
from the same conductors in open space. Run this file to print the figures for T1.

Lengths are in millimetres, results in SI units. Connections, vias, the heating near the
core gap and losses that rise with frequency are not included.
"""
from itertools import product
from math import pi
from typing import NamedTuple

import numpy as np

MU0, E0, RHO20 = 4e-7 * pi, 8.854e-12, 1.72e-8


class Layer(NamedTuple):
    winding: str      # "P" or "S"
    turns: int
    y: float          # bottom of the copper, from the core's back
    thickness: float


class Design(NamedTuple):
    """Primary on the first two copper layers, secondary on the last two."""
    np: int; ns: int
    outer: float; inner: float; prepreg: float; middle: float   # copper and insulation
    er: float
    edge_p: float; edge_s: float    # copper to the core's legs
    space: float                    # between turns
    clear: float                    # board to the core's back, set by an insulating sheet
    width: float; height: float     # core window
    in_core: float; turn: float     # mean turn: the part inside the core, and all of it
    post: tuple; area: float; al: float    # centre post, area in mm2, ungapped nH per turn squared
    spacer: float                   # film under every leg
    shift: float = 0.0              # secondary misplaced sideways


# E32/6/20 with a PLT32/20/3.2 plate (Ferroxcube). al: 8750 nH +-25%, an E half in 3C95 on a plate with no gap
# (Ferroxcube data handbook, E32/6/20 page dated 2013 Jul 31, p. 357). The 7690 nH on the core's own datasheet is for
# two E halves (the same handbook, p. 356). Board: JLCPCB 4 layers, 1.6 mm, 2 oz
# throughout, stack-up JLC041622-7628. The mean turn includes 5 mm for the vias that join
# the layers, at the ends of the board's tongue.
T1 = Design(np=6, ns=10, outer=.070, inner=.061, prepreg=.435, middle=.5, er=4.41,
            edge_p=.5, edge_s=1.0, space=.2, clear=.5, width=9.21, height=3.18,
            in_core=40.6, turn=88.0, post=(6.35, 20.32), area=130.0, al=8750e-9, spacer=.14)
# As a fraction, or in mm for lengths that do not scale with the part
TOLERANCE = dict(outer=.15, inner=.15, prepreg=.15, middle=.10, er=.05)


def layers(d):
    y, out = d.clear, []
    half = {"P": d.np // 2, "S": d.ns // 2}
    for winding, copper, below in (("P", d.outer, d.prepreg), ("P", d.inner, d.middle),
                                   ("S", d.inner, d.prepreg), ("S", d.outer, 0)):
        out.append(Layer(winding, half[winding], y, copper))
        y += copper + below
    return out


def track(d, winding):
    """Width of one turn."""
    edge, turns = (d.edge_p, d.np // 2) if winding == "P" else (d.edge_s, d.ns // 2)
    return (d.width - 2 * edge - (turns - 1) * d.space) / turns


def bars(lay, np_, ns, width, edge_p, edge_s, space=.2, shift=0.0):
    """Conductors as (x0, x1, y0, y1, current) for 1 A in the primary."""
    out = []
    for winding, turns, y, copper in lay:
        edge = edge_p if winding == "P" else edge_s
        w = (width - 2 * edge - (turns - 1) * space) / turns
        for k in range(turns):
            x = edge + k * (w + space) + (shift if winding == "S" else 0)
            out.append((x, x + w, y, y + copper, 1.0 if winding == "P" else -np_ / ns))
    return out


def core_distance(d):
    """Shortest distance from each winding to the core, at any face."""
    board = 2 * (d.outer + d.inner + d.prepreg) + d.middle
    below = d.height + d.spacer - d.clear - board
    return min(d.edge_p, d.clear), min(d.edge_s, below)


def window_inductance(lay, np_, ns, width, height, edge_p, edge_s, space=.2, shift=0.0,
                      m=200, n=800):
    """Leakage per metre of turn inside the core, seen from the primary."""
    km, kn = np.arange(m) * pi / width, np.arange(n) * pi / height

    def integral(k, a, b):
        return np.concatenate(([b - a], (np.sin(k[1:] * b) - np.sin(k[1:] * a)) / k[1:]))

    total = np.zeros((m, n))
    for x0, x1, y0, y1, amps in bars(lay, np_, ns, width, edge_p, edge_s, space, shift):
        total += amps / ((x1 - x0) * (y1 - y0)) * np.outer(integral(km, x0, x1), integral(kn, y0, y1))
    weight = np.full((m, n), 4.0)
    weight[0], weight[:, 0] = 2, 2
    k2 = km[:, None] ** 2 + kn[None, :] ** 2
    k2[0, 0], weight[0, 0] = 1, 0      # no net current
    return MU0 * float(np.sum(weight * total ** 2 / k2)) / (width * height)


def open_inductance(conductors):
    """The same per metre with no core, from filaments. The currents must add to zero."""
    x, y, amps, self_d = [], [], [], []
    for x0, x1, y0, y1, i in conductors:
        n = max(1, round((x1 - x0) / .15))
        w = (x1 - x0) / n
        for k in range(n):
            x.append(x0 + (k + .5) * w)
            y.append((y0 + y1) / 2)
            amps.append(i / n)
            self_d.append(.2235 * (w + y1 - y0))
    x, y, amps = map(np.array, (x, y, amps))
    dist = np.hypot(x[:, None] - x, y[:, None] - y)
    np.fill_diagonal(dist, self_d)
    return float(-MU0 / (2 * pi) * amps @ np.log(dist) @ amps)


def leakage(d):
    lay = layers(d)
    inside = window_inductance(lay, d.np, d.ns, d.width, d.height, d.edge_p, d.edge_s, d.space, d.shift)
    outside = open_inductance(bars(lay, d.np, d.ns, d.width, d.edge_p, d.edge_s, d.space, d.shift))
    return (inside * d.in_core + outside * (d.turn - d.in_core)) * 1e-3


def capacitance(d):
    """Between the windings, as plates the width of the wider one."""
    plate = d.width - 2 * min(d.edge_p, d.edge_s)
    return E0 * d.er * d.turn * plate / d.middle * 1e-3


def resistance(d, celsius=20):
    """DC resistance of the primary and the secondary."""
    rho = RHO20 * (1 + .00393 * (celsius - 20))
    return tuple(rho * turns / 2 * d.turn / track(d, w) * (1 / d.outer + 1 / d.inner) * 1e3
                 for w, turns in (("P", d.np), ("S", d.ns)))


def inductance(d, spacer):
    """With a film of this thickness under every leg. Fringing widens each gap by its own length.

    With 0.14 mm of film this gives 20.1 uH. In the 2026-12-24 study a 2D finite-element solution gave 22.4-23.1 uH and
    OpenMagnetics 21.0 uH. So the film is set by measurement, to give 20 uH +-10%: 0.16-0.18 mm is expected."""
    a, b = d.post
    gap = 2 * spacer * 1e3 / (MU0 * (a + spacer) * (b + spacer))   # the outer legs add up to the post
    return d.np ** 2 / (1 / d.al + gap)


def corners(d):
    """The design with every tolerance at either end."""
    return [d._replace(**{k: getattr(d, k) * (1 + s * v) for (k, v), s in zip(TOLERANCE.items(), signs)})
            for signs in product((-1, 1), repeat=len(TOLERANCE))]


def least_leakage(d):
    """With every tolerance at either end. For ideal turns, as leakage()."""
    return min(map(leakage, corners(d)))


def worst_case(d):
    """The highest of each figure, with every tolerance at either end."""
    every = corners(d)
    return dict(leakage=max(map(leakage, every)), capacitance=max(map(capacitance, every)),
                primary_ohms=max(resistance(c)[0] for c in every),
                flux_at_10A=1.1 * 20e-6 * 10 / (d.np * d.area * 1e-6))


if __name__ == "__main__":
    worst = worst_case(T1)
    rp, rs = resistance(T1)
    print(f"Tracks         {track(T1, 'P'):.2f} mm primary, {track(T1, 'S'):.2f} mm secondary")
    print(f"Leakage        {leakage(T1) * 1e6:.2f} uH, {least_leakage(T1) * 1e6:.3f} to {worst['leakage'] * 1e6:.3f}")
    print(f"Capacitance    {capacitance(T1) * 1e12:.0f} pF, at most {worst['capacitance'] * 1e12:.0f}")
    print(f"Resistance     {rp * 1e3:.0f} and {rs * 1e3:.0f} mOhm at 20 C; "
          f"{resistance(T1, 90)[0] * 1e3:.0f} and {resistance(T1, 90)[1] * 1e3:.0f} at 90 C")
    print("To the core    {:.2f} mm primary, {:.2f} mm secondary".format(*core_distance(T1)))
    print(f"Inductance     {inductance(T1, T1.spacer) * 1e6:.1f} uH with {T1.spacer} mm of film")
    print(f"Flux at 10 A   {worst['flux_at_10A']:.2f} T with 22 uH")

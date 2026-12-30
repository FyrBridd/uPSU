# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping sheet simulated from the bridge's start: the clock's logic, the driver, the series resistor and
blocking capacitor, T2, and the bridge and pumps that make +9V3 and -9V3.

ngspice runs a circuit written here from the sheet's netlist: each value is read from the fitted part, and what a
part does beyond its value comes from its datasheet, with the source given in tests/test_hw_housekeeping.py or here.
The logic is ideal and timed in Python: the oscillator's edges, the toggle flip-flop, the stopped-clock monostable,
and EN from the sync flip-flop and the supervisor, each scaled by VCLK and driven through the output's resistance.
Q drives INA and /Q INB straight. The driver (thresholds with hysteresis, UVLO, its output resistances and body
diodes), T2 and the rails are analogue. The regulators are loads: the LT3032-5 passes its output current plus its
ground current, and the TPS560430X takes constant power above its start threshold.

Two corners, each at the lowest and the highest oscillator frequency (test_hw_housekeeping):
- low: 10 V at 9.7 V and VCLK at 3.267 V, the highest loads, the driver's and T2's largest resistances and T2's
  largest leakage, the monostable's shortest window with the least delays, the diodes at their largest forward
  voltage and -40 °C, the capacitors at their smallest and ceramics at half (DC bias);
- high: 10 V at 10.3 V and VCLK at 3.333 V, the lowest loads, the smallest resistances and leakage, the
  monostable's longest window with the most delays (the latest stop), typical diodes at 25 °C, the capacitors at
  their largest.

Every run starts with the rails and the blocking capacitor empty and the bridge stopped: the supervisor releases
EN 20 µs in, and the sync flip-flop raises it at the next fall of the clock. So each run measures the start too.

The driver's output rating, SLUSBP4C p. 4: 0.3 A DC and 5 A for 0.5 µs. A pulse of the bridge lasts at most one
clock period, 1.26 µs; at a current no higher than I it carries at most I² x 1.26 µs, inside the rating's
(5 A)² x 0.5 µs while I <= 5 A x sqrt(0.5 / 1.26) = 3.15 A. Running, the current must stay inside 0.3 A RMS. The
start exceeds 0.3 A RMS for a while: an accepted exception, guarded by test_start_stays_inside_the_accepted_exception.
"""
import bisect
import functools
import math
import re

import numpy as np
import pytest

import netlist
import sim
import spice
from known_open import KnownOpen, keep
from netlist import kind
from test_hw_housekeeping import (ET_SHARE, LDO_START, LTC6900_DUTY, LTC6900_V_MIN, LVC_VCC_MIN, RAIL_RATING, SHEET,
                                  SUP_VALID, SUP_VIT, T2_ET, T2_L, T_SKEW, UCC_EN_PULL, UCC_VEN_H, UCC_VEN_L, UCC_VIN_H,
                                  UCC_VIN_H_MIN, UCC_VIN_L, UCC_VOFF, UCC_VON, V10, V_CLK, drifted, fault_limit,
                                  on_net, oscillator, stop_delay, window)
from hw_common import CLASS_2_DRIFT, PARTS, span

pytestmark = pytest.mark.xdist_group("housekeeping_rails")

# Loads, highest and lowest, A (W for the TPS560430X's input). Estimates; design section 4.5 gives 0.92 W in all.
# 3V3: STM32G474 56 mA at most at 125 °C and 170 MHz with its peripherals off (DS12288 Rev 6, Table 21, p. 89),
# 20 mA more for its peripherals (assumed); ISO7762F 9.4 mA at most per side at 3.3 V (SLLSER1H, p. 16); AD7124-4
# about 1 mA and DAC80502 about 1.5 mA (typical); logic 2 mA (assumed). 90 mA, taken as 100 mA. Lowest 5 mA, the
# controller held in reset (assumed).
I_3V3 = (100e-3, 5e-3)
# TPS560430X efficiency, assumed: 75% at the highest load and 90% at the lowest, each the side that moves its rail
# the way that corner tests. The datasheet gives no curve for 3.3 V from 9 V.
EFFICIENCY = (0.75, 0.90)
# +5V: three LTC2057HV at 1.4 mA, LM339 2 mA, TLV3501 5 mA, REF5025 about 1 mA, REF3425 0.1 mA: 12.3 mA, taken as
# 15 mA. -5V: the amplifiers' 4.2 mA and the 8 mA sink (design section 4.4): 12.2 mA, taken as 15 mA. Lowest: 5 mA
# and the 8 mA sink with 2 mA, 10 mA.
I_5P, I_5N = (15e-3, 5e-3), (15e-3, 10e-3)
# LT3032 ground current (3032ff, p. 4): at most 0.5 mA at 10 mA and 1.8 mA at 50 mA; 1 mA each side at 15 mA, and
# 0.3 mA at 5-10 mA.
I_GND = (1e-3, 0.3e-3)
# Straight from +9V3: the synchronous rectifier's UCC27517A driving a BSC093N15NS5, 40.7 nC at most (Infineon, p. 2)
# at 200 kHz (design section 4.3), 8.1 mA, and its own 0.2 mA; lowest, not switching, 0.2 mA.
I_9V3 = (8.3e-3, 0.2e-3)
# The board's summed loads (tests/test_hw_board.py LOADS; task 16 ruling 1), each over its sum, by about 5% where not said
# otherwise, and taken at both corners, with the LT3032's ground current and the TPS560430X's efficiency at their worst (1 mA, 75%): 3V3
# 100.4 mA (the STM32G474 at 125 °C with its peripherals, 76.4 mA) as 105 mA; -5V 14.7 mA as
# 15.5 mA; +5V 5.83 mA with the carrier's (tests/test_hw_join.py) as 6 mA; straight from +9V3 21.2 mA (the rectifier's
# driver, trips_output, VDAC, VAMP) as 21.5 mA. The last two both load T2's positive rail and nothing else, so only their
# sum counts here. It was 5 + 22.5 mA until the bleed's own gate driver took 1 mA more from +5V: the same 27.5 mA, so the
# simulation is the same and only its margin is less. All that +9V3 then gives by the sums is 88.9 mA of 91.5 mA.
BOARD = (("3V3", 105e-3), ("+5V", 6e-3), ("-5V", 15.5e-3), ("+9V3", 21.5e-3))
# What the bridge then takes from 10V at its most (the low corner, 9.7 V), A: the driver's outputs only; its own
# IDD is counted in tests/test_hw_board.py. Simulated, held by test_board_loads_stay_inside_every_rating.
BOARD_10V = 106.6e-3
# TPS560430X start (SLVSE22B p. 5): on at 4.0 V at most.
TPS_ON = 4.0
# What the regulators need: the LT3032-5 holds ±3% from 6 V to 20 V either side (3032ff p. 3), which also covers its
# 0.27 V dropout (p. 4) and the TPS560430X's 4 V. At most 14 V (brief).
RAIL_MIN = 6.0
# Running, both raw rails at least 7.5 V: the rectifier's gate driver runs from +9V3 (review ruling AB, fix round 2).
RAIL_FLOOR = 7.5

# UCC27524A, TI SLUSBP4C p. 6, D package: pull-up 2.5-7.5 Ohm and pull-down 0.15-1 Ohm at 10 mA, VDD = 12 V; at
# 10 V taken as no worse (assumed). The pull-up figure is the PMOS alone (note 2); the NMOS that helps it at turn-on
# is left out, which slows the rise a little. Each output has body diodes to VDD and GND. VIN_L 1.0-1.4 V.
R_OH, R_OL = (7.5, 2.5), (1.0, 0.15)
VIN_L_MAX = 1.4
I_PULSE, T_PULSE, I_DC = 5.0, 0.5e-6, 0.3      # p. 4
# The logic's output resistance: VOH at least 2.4 V at 16 mA from 3 V (SCES794G p. 7), 37.5 Ohm at most; 10 Ohm
# taken as the least (assumed).
R_LVC = (37.5, 10.0)
EDGE = 1e-9                 # the logic's edges, PWL
T_FF, T_EN = 4e-9, (3e-9, 9.2e-9)   # flip-flop CLK to Q; inverter and flip-flop to EN (3.3 + 5.9 ns at most)
# From the monostable's end to EN low: at the low corner its least delay and the flip-flop's, 2 + 1.7 ns (SCES586E
# p. 7, SCES794G p. 7); at the high corner the most, with the driver's from EN (stop_delay).
T_MONO_MIN = 3.7e-9
# T2, Würth 760301105 p. 1: 260 µH at least; leakage at most 1.7 µH; each winding at most 0.6 Ohm at 20 °C, taken
# at 125 °C (x 1.41); 9 pF between windings. Least leakage and resistance are not given: 0.5 µH and 0.3 Ohm assumed.
T2_LEAK = (1.7e-6, 0.5e-6)
T2_R = (0.6 * 1.41, 0.3)
T2_CWW = 9e-12
# PMEG6020ER (Nexperia, 1 January 2023, p. 4): at most 340 mV at 0.1 A, 460 mV at 1 A, 530 mV at 2 A, 25 °C; 240 pF at
# 1 V (p. 5). The low corner fits those maxima and runs at -40 °C; the high one is the typical model of
# test_hw_input_surge.py at 25 °C. p. 2: 2 A average forward current and no repetitive peak; 2 A is taken as the
# peak limit.
DIODE = ("D(IS=2.26e-7 N=1 RS=0.06 CJO=416p VJ=0.5 M=0.5 EG=0.69 XTI=2)",
         "D(IS=2e-6 N=1.05 RS=60m CJO=150p VJ=0.5 M=0.5 EG=0.69 XTI=2)")
DIODE_PEAK = 2.0
BODY = "D(IS=1e-12 RS=0.1)"
TEMP = (-40, 25)
# On the smallest value at low, the largest at high. The high corner is at 25 °C, so it has no temperature term; the
# start with 15% more, the edge of X5R's and X7R's class, is known open: test_start_with_the_ceramics_at_their_most
CERAMIC = (0.5, 1.0)
ESR = 5e-3
# VCLK's regulator: off below 1.8 V on 10V (its EN divider at 0.9 V), on 200-600 µs after 10V passes 2.7 V; then
# 10V less 0.1 V, at most VCLK.
LDO_OFF, LDO_IN_MIN, LDO_DROPOUT = 1.8, 2.7, 0.1
T_PHL = 10e-6               # TPS3809: RESET falls within 10 µs of VDD falling below VIT- (SLVS228D p. 6)

STOP, WINDOW = 3e-3, 0.5e-3
RELEASE = 20e-6
START = 0.3e-3              # the start's RMS is taken over this
SETTLED = 1e-3              # the rails have charged this long after the start
# The start: an accepted exception to the driver's 0.3 A DC rating, not a datasheet limit (review rulings, fix round
# 2; design section 12, R617). From an empty blocking capacitor and empty rails the primary carries more than 0.3 A
# RMS for a while. Guarded a little above what the drawn circuit gives: the RMS over the first 0.3 ms, the time until
# the RMS over one bridge period (two clock periods) stays at or below 0.3 A, and the peak.
START_RMS_MAX, START_SETTLE_MAX, START_PEAK_MAX = 0.85, 420e-6, 1.45
# A winding current with a mean of 1 mA would offset T2's flux by 260 µH x 1 mA = 0.26 µVs, 1% of 25.2 µVs.
I_MEAN_MAX = 1e-3

CORNERS = ("low", "high")
EDGES = ("slowest", "fastest")


def node(nl, net: str) -> str:
    if net == nl.name("GNDP"):
        return "0"
    return "n_" + re.sub(r"\W", lambda m: {"+": "p", "-": "m"}.get(m[0], "_"), net)


def raw_parts(nl) -> list:
    """The fitted capacitors and diodes reached from T2's secondary, short of the regulated rails."""
    t2 = nl.one("760301105")
    stop = {nl.name(n) for n in ("+5V", "-5V", "3V3")}
    reached, found = {t2.pins["3"], t2.pins["4"]}, {}
    while True:
        more = [p for p in nl.parts.values() if not p.dnp and p.ref not in found
                and (kind(p) == "C" or p.symbol == "Device:D") and reached & set(p.pins.values())
                and not stop & set(p.pins.values())]
        if not more:
            return list(found.values())
        for p in more:
            found[p.ref] = p
            reached |= set(p.pins.values())


def series(nl):
    """The resistor from OUTA and the net between it and the blocking capacitor."""
    out_a = nl.on(nl.one("UCC27524A"), "OUTA")
    leg = on_net(nl, out_a, "R")[0]
    return leg, next(net for net in leg.pins.values() if net != out_a)


# ---------------------------------------------------------------------------------------------------- the logic


def pwl(points) -> str:
    return "PWL(" + " ".join(f"{t:.12g} {v:.6g}" for t, v in points) + ")"


# ngspice searches a PWL list from its start at every step, so a run of 100 ms needs its long lists shorter. A list of
# up to LONG points is written as it is.
LONG = 20000


def thin(points) -> list:
    """The PWL list without the points that lie on the line between their neighbours, if it is long."""
    if len(points) <= LONG // 4:
        return list(points)
    kept = [points[0]]
    for p, (t2, v2) in zip(points[1:], points[2:]):
        t0, v0 = kept[-1]
        if abs(v0 + (v2 - v0) * (p[0] - t0) / (t2 - t0) - p[1]) > 1e-9:
            kept.append(p)
    return kept + [points[-1]]


def square(name: str, points) -> list:
    """The source of node s<name> for a list from steps(). A long one that ends in an even square wave has that part
    drawn by a PULSE source in series, with the same edges."""
    times = [t for t, _ in points[1::2]]
    if len(points) <= LONG:
        return [f"V{name} s{name} 0 {pwl(points)}"]
    gaps = np.diff(times)
    uneven = np.flatnonzero(np.abs(gaps - gaps[-1]) > 1e-12)
    k = int(uneven[-1]) + 1 if len(uneven) else 0
    half = (times[-1] - times[k]) / (len(times) - 1 - k)
    head = points[:1 + 2 * k]
    return [f"V{name} s{name} t{name} {pwl(head)}",
            f"V{name}_t t{name} 0 PULSE(0 {1 - 2 * head[-1][1]} {times[k]:.12g} {EDGE} {EDGE} {half - EDGE:.12g} "
            f"{2 * half:.12g})"]


def at(points, t: float) -> float:
    """A PWL list's value at t."""
    if t <= points[0][0]:
        return points[0][1]
    i = bisect.bisect_left(points, t, key=lambda p: p[0])
    if i == len(points):
        return points[-1][1]
    (t0, v0), (t1, v1) = points[i - 1], points[i]
    return v1 if t1 == t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def cross(points, level: float) -> list:
    """Each time the PWL list crosses level, with True if it rises."""
    return [(t0 + (level - v0) * (t1 - t0) / (v1 - v0), v1 > v0)
            for (t0, v0), (t1, v1) in zip(points, points[1:]) if (v0 - level) * (v1 - level) < 0]


def steps(changes, first: int) -> list:
    """0 and 1 changing at the given times, as PWL points with 1 ns edges."""
    points, level = [(0, first)], first
    for t, new in sorted(changes):
        if new != level:
            points += [(t, level), (t + EDGE, new)]
            level = new
    return points


def supplies(sc: dict, c: int):
    """10V as the scenario gives it, and VCLK from its regulator."""
    vdd = sc.get("vdd", ((0, V10[c]),))
    if len(vdd) == 1:
        return vdd, ((0, V_CLK[c]),)
    start = sc.get("ldo_start", LDO_START)
    grid = sorted({t for t, _ in vdd} | {i * 5e-6 for i in range(int(sc["stop"] / 5e-6) + 1)})
    on, vclk = (-1.0 if vdd[0][1] >= LDO_IN_MIN else None), []
    for t in grid:
        v = at(vdd, t)
        if v < LDO_OFF:
            on = None
        elif on is None and v >= LDO_IN_MIN:
            on = t
        ramp = 0 if on is None else min(1, (t - on) / start) * V_CLK[c]
        vclk.append((t, max(0.0, min(V_CLK[c], v - LDO_DROPOUT, ramp))))
    return vdd, vclk


def logic(sc: dict, c: int, f_osc: float, vclk) -> tuple[list, list]:
    """The toggle flip-flop's Q (INA; INB is its inverse) and the sync flip-flop's /Q (EN), each 0 or 1.

    The oscillator runs while VCLK is at least 2.7 V, from its start-up delay after VCLK first gets there; it stops
    at the scenario's clock_stop and, if clock_resume is given, starts again then. The toggle flip-flop flips on
    each rise and wakes as q0 whenever VCLK comes back. The supervisor holds the monostable cleared until `release`,
    from VCLK = 1.65 V up, and again from 10 µs after VCLK falls below VIT- (its 120 ms delay outlasts every run);
    below 1.65 V the sync flip-flop's output is taken as high, the worst. The monostable is triggered by each rise,
    and by its /CLR rising while the clock is high; it runs out one window after its last trigger, which presets
    the sync flip-flop at once: EN low. Otherwise EN takes /HK_OFF at each fall of the clock while the monostable's
    Q is high. The window is the shortest at the low corner and the longest at the high one, each with its delays.

    With `mismatch`, Q falls 10 ns late (INA falls and INB rises late): one half cycle 20 ns longer than the next, the
    most the delays' spread allows (T_SKEW)."""
    period, duty = 1 / f_osc, 0.5 + (LTC6900_DUTY if c else -LTC6900_DUTY)
    stop, halt, resume = sc["stop"], sc.get("clock_stop", math.inf), sc.get("clock_resume", math.inf)
    runs, begun = [], None
    for i in range(int(stop / 1e-6) + 1):
        t = i * 1e-6
        if at(vclk, t) >= LTC6900_V_MIN and begun is None:
            begun = t + (sc.get("osc_delay", 0.0) if t > 0 else 0.0)
            runs.append([begun, stop])
        elif at(vclk, t) < LTC6900_V_MIN and begun is not None:
            runs[-1][1], begun = t, None
    rises = []
    for a, b in runs:
        t = a
        while t < b:
            if t <= halt:
                rises.append(t)
            elif t < resume:
                t = resume
                continue
            else:
                rises.append(t)
            t += period
    q0 = sc.get("q0", 0)
    q, toggles = q0, []
    late = T_SKEW / 2 if sc.get("mismatch") else 0.0
    for t, what in sorted([(t, "rise") for t in rises] + [(t, "wake") for t, up in cross(vclk, SUP_VALID) if up]):
        q = q0 if what == "wake" else q ^ 1
        toggles.append((t + (T_FF + (late if q == 0 else 0) if what == "rise" else 0), q))
    falls = [t + T_PHL for t, up in cross(vclk, SUP_VIT[1]) if not up]
    valid = 0.0 if at(vclk, 0) >= LVC_VCC_MIN else min(t for t, up in cross(vclk, LVC_VCC_MIN) if up)
    release = max(sc.get("release", RELEASE), valid)

    def reset(t):
        return t < release or any(t >= x for x in falls)

    def hk_off(t):
        return any(a <= t < b for a, b in sc.get("hk_off", ()))

    def osc_high(t):
        return any(r <= t < r + duty * period for r in rises)

    width, delay = window(netlist.read(SHEET))[c], (T_MONO_MIN, stop_delay())[c]
    triggers = sorted([r for r in rises if not reset(r)] + ([release] if osc_high(release) and not reset(release)
                                                             else []))
    timeouts = [a + width + delay for a, b in zip(triggers, triggers[1:] + [math.inf]) if b - a > width]

    def mono(t):
        i = bisect.bisect_right(triggers, t)
        return not reset(t) and i > 0 and t < triggers[i - 1] + width

    events = [(t + duty * period, "edge") for t in rises] + [(x, "reset") for x in falls]
    events += [(t, "up" if up else "down") for t, up in cross(vclk, LVC_VCC_MIN)]
    events += [(t, "timeout") for t in timeouts]
    first = 0 if at(vclk, 0) >= LVC_VCC_MIN else 1
    en, state, powered = [], first, first == 0
    for t, what in sorted(events):
        if what in ("up", "down"):
            powered = what == "up"
        if not powered:
            state = 1
        elif what == "timeout" or reset(t) or not mono(t):
            state = 0
        elif what == "edge":
            state = 0 if hk_off(t) else 1
        en.append((t + (T_EN[c] if what == "edge" else 0), state))
    return steps(toggles, q0), steps(en, first)


def hyst(name: str, vin: str, high: float, low: float) -> list:
    """A state node from 0 to 1: 1 once vin passes high, 0 once below low, held between; 2 ns to move."""
    u = lambda x, w: f"(0.5+0.5*tanh(({x})/{w}))"
    target = f"max({u(f'{vin}-{high}', 0.005)},{u(f'{vin}-{low}', 0.005)}*{u(f'v({name})-0.5', 0.05)})"
    return [f"B{name} 0 {name} I=({target}-v({name}))*1e-3", f"C{name} {name} 0 2e-12"]


def push_pull(out: str, supply: str, state: str, r_up: float, r_down: float) -> list:
    return [f"B{out}_u {supply} {out} I={state}*(v({supply})-v({out}))/{r_up}",
            f"B{out}_d {out} 0 I=(1-{state})*v({out})/{r_down}"]


# ---------------------------------------------------------------------------------------------------- the circuit


def circuit(nl, c: int, f_osc: float, sc: dict) -> str:
    """c: 0 low, 1 high."""
    drv, t2 = nl.one("UCC27524A"), nl.one("760301105")
    n = functools.partial(node, nl)
    out = {"a": n(nl.on(drv, "OUTA")), "b": n(nl.on(drv, "OUTB"))}
    p1, p6 = n(t2.pins["1"]), n(t2.pins["6"])
    leg, mid = series(nl)
    block = [p for p in nl.between(mid, t2.pins["1"]) if kind(p) == "C"][0]
    en_down = [p for p in nl.between(nl.on(drv, "ENA"), "GNDP") if kind(p) == "R"][0]
    vdd, vclk = supplies(sc, c)
    qa, en = logic(sc, c, f_osc, vclk)
    vin = ((UCC_VIN_H, VIN_L_MAX), (UCC_VIN_H_MIN, UCC_VIN_L))[c]
    ven = ((UCC_VEN_H[1], UCC_VEN_L[1]), (UCC_VEN_H[0], UCC_VEN_L[0]))[c]
    uvlo = ((UCC_VON[1], UCC_VOFF[1]), (UCC_VON[0], UCC_VOFF[0]))[c]
    lines = [f".model dsch {DIODE[c]}", f".model dbody {BODY}",
             f".options temp={TEMP[c]} tnom=25",
             ".options method=gear reltol=2e-3 abstol=1e-6 vntol=1e-5 chgtol=1e-9 itl4=200",
             f"Vvdd vdd_s 0 {pwl(vdd)}", "Rvdd vdd_s vdd 10m",
             f"Vclk vclk 0 {pwl(thin(vclk))}",
             *square("qa", qa), *square("qb", [(t, 1 - v) for t, v in qa]), f"Ven sen 0 {pwl(en)}",
             # EN: the sync flip-flop's /Q, the pull-down, both pull-ups to VDD
             "Ben en_l 0 V=v(vclk)*v(sen)", f"Ren en_l en {R_LVC[c]}",
             f"R{en_down.ref} en 0 {span(en_down)[1 - c]}", f"Renpu en vdd {UCC_EN_PULL}", "Cen en 0 10p",
             *hyst("suv", "v(vdd)", *uvlo)]
    for x in ("a", "b"):
        # INA from Q and INB from /Q: each output's resistance into the driver's input
        lines += [f"Bq{x} lq{x} 0 V=v(vclk)*v(sq{x})", f"Ro{x} lq{x} in{x} {R_LVC[c]}", f"Cin{x} in{x} 0 5p",
                  *hyst(f"se{x}", "v(en)", *ven), *hyst(f"si{x}", f"v(in{x})", *vin),
                  *push_pull(out[x], "vdd", f"v(suv)*v(se{x})*v(si{x})", R_OH[c], R_OL[c]),
                  f"Dbh{x} {out[x]} vdd dbody", f"Dbl{x} 0 {out[x]} dbody"]
    leak, rw = T2_LEAK[c], T2_R[c]
    lines += [f"R{leg.ref} {out['a']} {n(mid)} {drifted(leg)[1 - c]}",
              f"C{block.ref} {n(mid)} blk {span(block)[c] * (1 + sc.get('drift', 0))}", f"Rblk blk {p1} {ESR}",
              # T2: winding 1-6 and 3-4, coupled by its leakage; Vpri and Vsec measure the windings' currents
              f"Vpri {p1} w1 0", f"Rw1 w1 l1 {rw}", f"L1 l1 {p6} {T2_L}",
              f"Vsec {n(t2.pins['3'])} w3 0", f"Rw3 w3 l3 {rw}", f"L2 l3 {n(t2.pins['4'])} {T2_L}",
              f"K1 L1 L2 {math.sqrt(1 - leak / T2_L)}", f"Cww l1 l3 {T2_CWW}",
              f"Rcom {n(nl.name('COM'))} 0 1meg",
              # T2's flux linkage, primary side: the integral of the voltage across L1
              f"Bflux 0 flux I=v(l1)-v({p6})", "Cflux flux 0 1", "Rflux flux 0 1e12"]
    for p in raw_parts(nl):
        if kind(p) == "C":
            lo, hi = span(p)
            value = (lo * CERAMIC[0] if c == 0 else hi * CERAMIC[1]) * (1 + sc.get("drift", 0))
            x, y = (n(net) for net in p.pins.values())
            lines += [f"C{p.ref} {x} {p.ref}_e {value}", f"R{p.ref} {p.ref}_e {y} {ESR}"]
        else:
            lines += [f"V{p.ref} {n(nl.on(p, 'A'))} {p.ref}_a 0", f"D{p.ref} {p.ref}_a {n(nl.on(p, 'K'))} dsch"]
    com, pos, neg = n(nl.name("COM")), n(nl.name("+9V3")), n(nl.name("-9V3"))
    # the scenario's loads (BOARD) at both corners, or the corner's own
    loads = dict(sc.get("loads", ()))
    i_3v3, i_5p, i_5n, i_9v3 = (loads.get(rail, own[c]) for rail, own in
                                (("3V3", I_3V3), ("+5V", I_5P), ("-5V", I_5N), ("+9V3", I_9V3)))
    efficiency, i_gnd = (EFFICIENCY[0], I_GND[0]) if loads else (EFFICIENCY[c], I_GND[c])
    p_tps = 3.3 * i_3v3 / efficiency
    on = f"0.5*(1+tanh((v({pos})-v({com})-{TPS_ON - 0.2})/0.05))"
    lines += [f"Bpos {pos} {com} I={i_5p + i_gnd + i_9v3}*tanh(max(v({pos})-v({com}),0)/0.5)"
              f"+{p_tps}/max(v({pos})-v({com}),{TPS_ON - 0.2})*{on}",
              f"Bneg {com} {neg} I={i_5n + i_gnd}*tanh(max(v({com})-v({neg}),0)/0.5)"]
    return "\n".join(lines)


@functools.cache
def run(name: str, corner: str, edge: str, **scenario) -> dict:
    """One scenario at one corner and clock. The window is the last 0.5 ms unless given; `late` the last 50 µs."""
    nl = netlist.read(SHEET)
    c = CORNERS.index(corner)
    f_osc = oscillator(nl)[EDGES.index(edge)]
    stop = scenario["stop"]
    start, end = scenario.get("window", (stop - WINDOW, stop))
    late = scenario.get("late", stop - 50e-6)
    n = functools.partial(node, nl)
    drv = nl.one("UCC27524A")
    a, b = n(nl.on(drv, "OUTA")), n(nl.on(drv, "OUTB"))
    mid = n(series(nl)[1])
    com, pos, neg = n(nl.name("COM")), n(nl.name("+9V3")), n(nl.name("-9V3"))
    diodes = [p.ref.lower() for p in raw_parts(nl) if kind(p) != "C"]
    measures = f"""
let vpos = v({pos}) - v({com})
let vneg = v({com}) - v({neg})
meas tran pos_min min vpos from={start} to={end}
meas tran neg_min min vneg from={start} to={end}
meas tran pos_peak max vpos
meas tran neg_peak max vneg
meas tran sec_mean avg i(vsec) from={start} to={end}
meas tran pri_mean avg i(vpri) from={start} to={end}
meas tran pri_rms rms i(vpri) from={start} to={end}
meas tran vdd_mean avg i(vvdd) from={start} to={end}
meas tran start_rms rms i(vpri) from={RELEASE} to={RELEASE + START}
let i2 = i(vpri) * i(vpri)
meas tran start_i2t integ i2 from={RELEASE} to={RELEASE + 3 * START}
meas tran ipri_max max i(vpri)
meas tran ipri_min min i(vpri)
meas tran isec_max max i(vsec)
meas tran isec_min min i(vsec)
meas tran flux_hi max v(flux)
meas tran flux_lo min v(flux)
meas tran flux_set_hi max v(flux) from={RELEASE + SETTLED} to={stop}
meas tran flux_set_lo min v(flux) from={RELEASE + SETTLED} to={stop}
let vblock = v({mid}) - v(blk)
meas tran block_max max vblock
meas tran block_min min vblock
meas tran block_late avg vblock from={late} to={stop}
meas tran ripple_hi max vblock from={start} to={end}
meas tran ripple_lo min vblock from={start} to={end}
meas tran outa_late max v({a}) from={late} to={stop}
meas tran outb_late max v({b}) from={late} to={stop}
let over_a = v({a}) - v(vdd)
let over_b = v({b}) - v(vdd)
meas tran over_a max over_a
meas tran over_b max over_b
meas tran under_a min v({a})
meas tran under_b min v({b})
set wr_vecnames
set wr_singlescale
wrdata waves.txt i(vpri)
""" + "".join(f"meas tran id_{d}_max max i(v{d})\n" for d in diodes)
    result = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "",
                                     "circuit": circuit(nl, c, f_osc, scenario),
                                     "step": "10n", "stop": f"{stop} 0 {scenario.get('tmax', '40n')} uic",
                                     "measures": measures})
    m = dict(result.meas)
    m["diode_peak"] = max(m.pop(f"id_{d}_max") for d in diodes)
    m["start_settle"] = settle(result.waves, 2 / f_osc)
    print(name, corner, edge, {k: f"{v:.4g}" for k, v in m.items()})
    return m


def settle(waves: dict, span: float) -> float:
    """From the supervisor's release, how long until the primary's RMS current over the last `span` stays at or below
    the driver's 0.3 A DC rating for good."""
    time, i = waves["time"], waves["i(vpri)"]
    energy = np.concatenate(([0.0], np.cumsum(np.diff(time) * (i[1:] ** 2 + i[:-1] ** 2) / 2)))
    ends = np.arange(RELEASE + span, time[-1], 0.2e-6)
    rms = np.sqrt((np.interp(ends, time, energy) - np.interp(ends - span, time, energy)) / span)
    over = ends[rms > I_DC]
    return float(over[-1] - RELEASE) if len(over) else 0.0


def flux_limit() -> float:
    """0.6 of T2's volt-seconds, less what the delays' spread could add to a pulse at the highest 10 V."""
    return ET_SHARE * T2_ET - V10[1] * T_SKEW


def pulse_limit() -> float:
    """The highest current a whole pulse may carry and stay inside the pulsed rating's I²t."""
    return I_PULSE * math.sqrt(T_PULSE * oscillator(netlist.read(SHEET))[0])


def steady(corner: str, edge: str) -> dict:
    return run("steady", corner, edge, stop=STOP)


def board(corner: str, edge: str) -> dict:
    """As steady, with the board's summed loads (BOARD) at both corners."""
    return run("board", corner, edge, stop=STOP, loads=BOARD)


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_raw_rails_stay_inside_what_the_regulators_need(corner, edge):
    m = steady(corner, edge)
    assert m["pos_min"] >= RAIL_FLOOR and m["neg_min"] >= RAIL_FLOOR, m
    assert max(m["pos_peak"], m["neg_peak"]) <= RAIL_RATING, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_winding_carries_no_dc(corner, edge):
    m = steady(corner, edge)
    assert abs(m["sec_mean"]) <= I_MEAN_MAX and abs(m["pri_mean"]) <= I_MEAN_MAX, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_t2_stays_inside_its_volt_seconds_from_the_start(corner, edge):
    """From the start, with the blocking capacitor empty, and running: the flux stays inside 0.6 x 25.2 µVs."""
    m = steady(corner, edge)
    assert max(m["flux_hi"], -m["flux_lo"]) <= flux_limit(), m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_driver_current_stays_inside_its_ratings(corner, edge):
    """Every pulse, the start's included, inside the pulsed rating; running, inside 0.3 A RMS."""
    m = steady(corner, edge)
    assert max(m["ipri_max"], -m["ipri_min"]) <= pulse_limit(), m
    assert m["pri_rms"] <= I_DC, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_rectifier_peaks_stay_inside_2a(corner, edge):
    m = steady(corner, edge)
    assert m["diode_peak"] <= DIODE_PEAK, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_start_stays_inside_the_accepted_exception(corner, edge):
    """Guards an accepted exception, not a datasheet limit: the driver's 0.3 A DC rating is exceeded at each start,
    for a time and at an RMS no larger than here. Without R617 the start is far worse."""
    m = steady(corner, edge)
    assert m["start_rms"] <= START_RMS_MAX and m["start_settle"] <= START_SETTLE_MAX, m
    assert max(m["ipri_max"], -m["ipri_min"]) <= START_PEAK_MAX, m


def test_series_resistor_runs_inside_its_rating():
    """Running, the series resistor dissipates the primary's RMS current squared at its largest value: at most half
    its rating."""
    leg = series(netlist.read(SHEET))[0]
    worst = max(steady(c, e)["pri_rms"] for c in CORNERS for e in EDGES)
    assert worst ** 2 * drifted(leg)[1] <= float(PARTS[leg.mpn]["max_w"]) / 2, worst


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_unequal_half_cycles_keep_t2_inside_its_rating(corner, edge):
    """INA and INB come straight from the toggle flip-flop, so the halves differ only by the delays' spread: at worst
    one half 20 ns longer than the next (T_SKEW). The blocking capacitor takes the DC, the halves then differ a little
    in height, and the rectifier takes more from one than the other: the secondary carries DC, and T2's core carries
    it as a flux offset of 260 µH x the mean current. So the mean is asserted through the flux only (review ruling
    AA, fix round 2): once the rails have charged, inside the running limit, 14.91 µVs; while they charge at the
    start, inside 25.2 µVs less the spread, 24.99 µVs. With no skew the secondary mean stays inside 1 mA
    (test_winding_carries_no_dc)."""
    m = run("skew", corner, edge, stop=STOP, mismatch=True)
    print("skew", corner, edge, "secondary mean", m["sec_mean"], "offset", T2_L * m["sec_mean"])
    assert max(m["flux_set_hi"], -m["flux_set_lo"]) <= flux_limit(), m
    assert max(m["flux_hi"], -m["flux_lo"]) <= fault_limit(), m


# Known open (task 16 ruling 1): what the board's loads miss, by corner
BOARD_FLOOR_OPEN = {"low": "known open: at the board's loads +9V3 falls to 7.44 V at the low corner, against the 7.5 V "
                           "the rectifier's gate driver needs (review ruling AB); 7.55 V at the board's sums without "
                           "the 5% (task 16 fix report)"}
BOARD_START_OPEN = {"high": "known open: at the board's loads the start's RMS over a bridge period stays above 0.3 A "
                            "for 0.455 ms at the high corner, against the 0.42 ms the accepted exception allows "
                            "(task 16 fix report)"}


# The figures each known-open case gives now (task 16 report), which it must keep: simulated, so within a band
BOARD_FLOOR_RECORDED = {("low", "slowest"): 7.442, ("low", "fastest"): 7.457}       # V, the lower raw rail
BOARD_START_RECORDED = {("high", "slowest"): 0.454e-3, ("high", "fastest"): 0.455e-3}  # s above 0.3 A RMS
FLOOR_BAND, START_BAND = 0.01, 0.005e-3


def corners(known: dict) -> list:
    return [pytest.param(c, marks=pytest.mark.xfail(strict=True, raises=KnownOpen, reason=known[c])) if c in known
            else c for c in CORNERS]


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_board_loads_stay_inside_every_rating(corner, edge):
    """The checks above, at the board's summed loads (BOARD) at both corners: both raw rails at most 14 V; no DC in
    the windings; T2 inside its volt-seconds; the driver inside its pulsed and RMS ratings; the rectifiers inside 2 A;
    the start's RMS and peak inside the accepted exception; R617 inside half its rating; 10V's draw inside BOARD_10V.
    The raw rails' floor and the start's length follow. tests/test_hw_board.py takes BOARD as what housekeeping was
    simulated at."""
    m = board(corner, edge)
    leg = series(netlist.read(SHEET))[0]
    assert max(m["pos_peak"], m["neg_peak"]) <= RAIL_RATING, m
    assert abs(m["sec_mean"]) <= I_MEAN_MAX and abs(m["pri_mean"]) <= I_MEAN_MAX, m
    assert max(m["flux_hi"], -m["flux_lo"]) <= flux_limit(), m
    assert max(m["ipri_max"], -m["ipri_min"]) <= min(pulse_limit(), START_PEAK_MAX), m
    assert m["pri_rms"] <= I_DC and m["pri_rms"] ** 2 * drifted(leg)[1] <= float(PARTS[leg.mpn]["max_w"]) / 2, m
    assert m["diode_peak"] <= DIODE_PEAK, m
    assert m["start_rms"] <= START_RMS_MAX, m
    assert -m["vdd_mean"] <= BOARD_10V, f"{-m['vdd_mean'] * 1e3:.2f} mA from 10V"


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", corners(BOARD_FLOOR_OPEN))
def test_board_loads_keep_both_raw_rails_at_7v5(corner, edge):
    """Both raw rails at least 7.5 V at the board's loads, so each regulator has its input and dropout and the
    rectifier's gate driver its supply."""
    m = board(corner, edge)
    figures = f"+9V3 {m['pos_min']:.3f} V, -9V3 {m['neg_min']:.3f} V against {RAIL_FLOOR} V"
    if corner in BOARD_FLOOR_OPEN:
        assert min(m["pos_min"], m["neg_min"]) == pytest.approx(BOARD_FLOOR_RECORDED[corner, edge],
                                                                abs=FLOOR_BAND), f"{figures}: not as recorded"
    if min(m["pos_min"], m["neg_min"]) < RAIL_FLOOR:
        raise (KnownOpen if corner in BOARD_FLOOR_OPEN else AssertionError)(figures)


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", corners(BOARD_START_OPEN))
def test_board_loads_start_inside_the_accepted_exception(corner, edge):
    """The start's length above 0.3 A RMS at the board's loads, against the exception's guard."""
    m = board(corner, edge)
    figures = f"{m['start_settle'] * 1e3:.3f} ms against {START_SETTLE_MAX * 1e3:.2f} ms"
    if corner in BOARD_START_OPEN:
        assert m["start_settle"] == pytest.approx(BOARD_START_RECORDED[corner, edge], abs=START_BAND), \
            f"{figures}: not as recorded"
    if m["start_settle"] > START_SETTLE_MAX:
        raise (KnownOpen if corner in BOARD_START_OPEN else AssertionError)(figures)


# Known open (task 13 review): the start with every ceramic at the edge of its class. s above 0.3 A RMS, simulated
CLASS_EDGE_RECORDED = {("steady", "slowest"): 0.429e-3, ("steady", "fastest"): 0.430e-3,
                       ("board", "slowest"): 0.522e-3, ("board", "fastest"): 0.524e-3}
CLASS_EDGE_BAND = 0.002e-3
CLASS_EDGE_OPEN = ("known open: with every ceramic of the bridge and the raw rails at its tolerance's most and 15% "
                   "more, the edge of X5R's and X7R's class over temperature, the start's RMS over a bridge period "
                   "stays above 0.3 A for 0.430 ms at the high corner and 0.524 ms at the board's loads, against the "
                   "0.42 ms the accepted exception allows. Found by task 13, not made by it: the 1206 parts before had "
                   "the same nominal values and tolerance. No credit is taken for the capacitance lost to DC bias")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=CLASS_EDGE_OPEN)
@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("loads", ["steady", "board"])
def test_start_with_the_ceramics_at_their_most(loads, edge):
    """The high corner with C606 and the raw rails' ceramics 15% over their tolerance's most: the start's length
    against the accepted exception, at the corner's own loads and at the board's. Its RMS and its peak stay inside."""
    at_loads = {"loads": BOARD} if loads == "board" else {}
    m = run(f"class_edge_{loads}", "high", edge, stop=STOP, drift=CLASS_2_DRIFT, **at_loads)
    assert m["start_rms"] <= START_RMS_MAX and max(m["ipri_max"], -m["ipri_min"]) <= START_PEAK_MAX, m
    figures = f"{m['start_settle'] * 1e3:.4f} ms against {START_SETTLE_MAX * 1e3:.2f} ms"
    keep(m["start_settle"], CLASS_EDGE_RECORDED[loads, edge], CLASS_EDGE_BAND, figures)
    if m["start_settle"] > START_SETTLE_MAX:
        raise KnownOpen(figures)

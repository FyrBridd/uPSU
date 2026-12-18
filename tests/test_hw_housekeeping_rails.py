# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping sheet simulated from the bridge's start: the clock's logic, the coupled inputs, the driver, the
series resistor and blocking capacitor, T2, and the bridge and pumps that make +9V3 and -9V3.

ngspice runs a circuit written here from the sheet's netlist: each value is read from the fitted part, and what a
part does beyond its value comes from its datasheet, with the source given in tests/test_hw_housekeeping.py or here.
The logic is ideal and timed in Python: the oscillator's edges, the toggle flip-flop, and EN from the sync flip-flop
and the supervisor, each scaled by VCLK and driven through the output's resistance. The coupling networks, the
Schmitt buffers, the driver (thresholds with hysteresis, UVLO, its output resistances and body diodes), T2 and the
rails are analogue. The regulators are loads: the LT3032-5 passes its output current plus its ground current, and
the TPS560430X takes constant power above its start threshold.

Two corners, each at the lowest and the highest oscillator frequency (test_hw_housekeeping):
- low: 10 V at 9.7 V and VCLK at 3.267 V, the highest loads, the driver's and T2's largest resistances and T2's
  largest leakage, the shortest coupling time constant with the buffer's highest thresholds (the shortest pulses),
  the diodes at their largest forward voltage and -40 °C, the capacitors at their smallest and ceramics at half
  (DC bias);
- high: 10 V at 10.3 V and VCLK at 3.333 V, the lowest loads, the smallest resistances and leakage, the longest
  time constant with the lowest thresholds (the latest stop), typical diodes at 25 °C, the capacitors at their
  largest.

Every run starts with the rails and the blocking capacitor empty and the bridge stopped: the supervisor releases
EN 20 µs in, and the sync flip-flop raises it at the next fall of the clock. So each run measures the start too.

The driver's output rating, SLUSBP4C p. 4: 0.3 A DC and 5 A for 0.5 µs. A pulse of the bridge lasts at most one
clock period, 1.26 µs; at a current no higher than I it carries at most I² x 1.26 µs, inside the rating's
(5 A)² x 0.5 µs while I <= 5 A x sqrt(0.5 / 1.26) = 3.15 A. Running, the current must stay inside 0.3 A RMS. The
start's RMS and I²t are reported, not limited: see the task report.
"""
import functools
import math
import re

import pytest

import netlist
import sim
import spice
from netlist import kind
from test_hw_housekeeping import (BAT_CT0, ET_SHARE, LDO_START, LTC6900_DUTY, LTC6900_V_MIN, LVC_VCC_MIN, NP0_DRIFT,
                                  RAIL_RATING, SHEET, ST_CI, ST_VT_MINUS, ST_VT_PLUS, SUP_VALID, SUP_VIT, T2_ET, T2_L,
                                  T_SKEW, UCC_EN_PULL, UCC_VEN_H, UCC_VEN_L, UCC_VIN_H, UCC_VIN_H_MIN, UCC_VIN_L,
                                  UCC_VOFF, UCC_VON, V10, V_CLK, chain, drifted, on_net, oscillator)
from test_hw_input import PARTS, span

pytestmark = pytest.mark.xdist_group("housekeeping_rails")

# Loads, highest and lowest, A (W for the TPS560430X's input). Estimates; design section 4.5 gives 0.85 W in all.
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
# TPS560430X start (SLVSE22B p. 5): on at 4.0 V at most.
TPS_ON = 4.0
# What the regulators need: the LT3032-5 holds ±3% from 6 V to 20 V either side (3032ff p. 3), which also covers its
# 0.27 V dropout (p. 4) and the TPS560430X's 4 V. At most 14 V (brief).
RAIL_MIN = 6.0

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
# BAT54WS clamps (p. 1): fitted to 0.32 V at 1 mA and 0.4 V at 10 mA for the low corner, so the high pulse starts
# lowest; the high corner a strong diode, about 0.23 V at 10 mA. Their capacitance is in the node's.
CLAMP = ("D(IS=4.2e-9 N=1 RS=2 EG=0.69 XTI=2)", "D(IS=2e-6 N=1 RS=1 EG=0.69 XTI=2)")
BODY = "D(IS=1e-12 RS=0.1)"
TEMP = (-40, 25)
CERAMIC = (0.5, 1.0)        # on the smallest value at low, the largest at high
ESR = 5e-3
# VCLK's regulator: off below 1.8 V on 10V (its EN divider at 0.9 V), on 200-600 µs after 10V passes 2.7 V; then
# 10V less 0.1 V, at most VCLK.
LDO_OFF, LDO_IN_MIN, LDO_DROPOUT = 1.8, 2.7, 0.1
T_PHL = 10e-6               # TPS3809: RESET falls within 10 µs of VDD falling below VIT- (SLVS228D p. 6)

STOP, WINDOW = 3e-3, 0.5e-3
RELEASE = 20e-6
START = 0.3e-3              # the start's RMS is taken over this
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


def at(points, t: float) -> float:
    """A PWL list's value at t."""
    if t <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t <= t1:
            return v1 if t1 == t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return points[-1][1]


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
    """The toggle flip-flop's Q and the sync flip-flop's /Q (EN), each 0 or 1.

    The oscillator runs while VCLK is at least 2.7 V, from its start-up delay after VCLK first gets there, and stops
    for good at the scenario's clock_stop. The toggle flip-flop flips on each rise and wakes as q0 whenever VCLK
    comes back. The supervisor holds EN low until `release`, from VCLK = 1.65 V up, and again from 10 µs after VCLK
    falls below VIT- (its 120 ms delay outlasts every run); below 1.65 V the sync flip-flop's output is taken as
    high, the worst. Otherwise EN takes /HK_OFF at each fall of the clock."""
    period, duty = 1 / f_osc, 0.5 + (LTC6900_DUTY if c else -LTC6900_DUTY)
    stop, halt = sc["stop"], sc.get("clock_stop", math.inf)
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
        while t < b and t <= halt:
            rises.append(t)
            t += period
    q0 = sc.get("q0", 0)
    q, toggles = q0, []
    for t, what in sorted([(t, "rise") for t in rises] + [(t, "wake") for t, up in cross(vclk, SUP_VALID) if up]):
        q = q0 if what == "wake" else q ^ 1
        toggles.append((t + (T_FF if what == "rise" else 0), q))
    falls = [t + T_PHL for t, up in cross(vclk, SUP_VIT[1]) if not up]
    valid = 0.0 if at(vclk, 0) >= LVC_VCC_MIN else min(t for t, up in cross(vclk, LVC_VCC_MIN) if up)
    release = max(sc.get("release", RELEASE), valid)

    def reset(t):
        return t < release or any(t >= x for x in falls)

    def hk_off(t):
        return any(a <= t < b for a, b in sc.get("hk_off", ()))

    events = [(t + duty * period, "edge") for t in rises] + [(x, "reset") for x in falls]
    events += [(t, "up" if up else "down") for t, up in cross(vclk, LVC_VCC_MIN)]
    first = 0 if at(vclk, 0) >= LVC_VCC_MIN else 1
    en, state = [], first
    for t, what in sorted(events):
        if what == "down":
            state = 1
        elif reset(t):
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
    vt = ((ST_VT_PLUS[1], ST_VT_MINUS[1]), (ST_VT_PLUS[0], ST_VT_MINUS[0]))[c]
    lines = [f".model dsch {DIODE[c]}", f".model dclamp {CLAMP[c]}", f".model dbody {BODY}",
             f".options temp={TEMP[c]} tnom=25",
             ".options method=gear reltol=2e-3 abstol=1e-6 vntol=1e-5 chgtol=1e-9 itl4=200",
             f"Vvdd vdd_s 0 {pwl(vdd)}", "Rvdd vdd_s vdd 10m",
             f"Vclk vclk 0 {pwl(vclk)}",
             f"Vqa sqa 0 {pwl(qa)}", f"Vqb sqb 0 {pwl([(t, 1 - v) for t, v in qa])}", f"Ven sen 0 {pwl(en)}",
             # EN: the sync flip-flop's /Q, the pull-down, both pull-ups to VDD
             "Ben en_l 0 V=v(vclk)*v(sen)", f"Ren en_l en {R_LVC[c]}",
             f"R{en_down.ref} en 0 {span(en_down)[1 - c]}", f"Renpu en vdd {UCC_EN_PULL}", "Cen en 0 10p",
             *hyst("suv", "v(vdd)", *uvlo)]
    for x, pin in (("a", "INA"), ("b", "INB")):
        ch = chain(nl, pin)
        c_ac = span(ch["c_ac"])[c] * (1 + (NP0_DRIFT if c else -NP0_DRIFT))
        c_node = (ST_CI + BAT_CT0) if c else 0.1e-12
        lines += [f"Bq{x} lq{x} 0 V=v(vclk)*v(sq{x})", f"Ro{x} lq{x} q{x} {R_LVC[c]}",
                  f"R{ch['r_s'].ref} q{x} s{x} {span(ch['r_s'])[1 - c]}",
                  f"C{ch['c_ac'].ref} s{x} nd{x} {c_ac}", f"R{ch['r_dc'].ref} nd{x} 0 {drifted(ch['r_dc'])[c]}",
                  f"Cnd{x} nd{x} 0 {c_node}", f"D{ch['clamp'].ref} 0 nd{x} dclamp",
                  *hyst(f"st{x}", f"v(nd{x})", *vt),
                  *push_pull(f"y{x}", "vclk", f"v(st{x})", R_LVC[c], R_LVC[c]),
                  f"Ry{x} y{x} in{x} 1", f"Cin{x} in{x} 0 5p",
                  *hyst(f"se{x}", "v(en)", *ven), *hyst(f"si{x}", f"v(in{x})", *vin),
                  *push_pull(out[x], "vdd", f"v(suv)*v(se{x})*v(si{x})", R_OH[c], R_OL[c]),
                  f"Dbh{x} {out[x]} vdd dbody", f"Dbl{x} 0 {out[x]} dbody"]
    leak, rw = T2_LEAK[c], T2_R[c]
    lines += [f"R{leg.ref} {out['a']} {n(mid)} {span(leg)[1 - c]}",
              f"C{block.ref} {n(mid)} blk {span(block)[c]}", f"Rblk blk {p1} {ESR}",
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
            value = lo * CERAMIC[0] if c == 0 else hi * CERAMIC[1]
            x, y = (n(net) for net in p.pins.values())
            lines += [f"C{p.ref} {x} {p.ref}_e {value}", f"R{p.ref} {p.ref}_e {y} {ESR}"]
        else:
            lines += [f"V{p.ref} {n(nl.on(p, 'A'))} {p.ref}_a 0", f"D{p.ref} {p.ref}_a {n(nl.on(p, 'K'))} dsch"]
    com, pos, neg = n(nl.name("COM")), n(nl.name("+9V3")), n(nl.name("-9V3"))
    p_tps = 3.3 * I_3V3[c] / EFFICIENCY[c]
    on = f"0.5*(1+tanh((v({pos})-v({com})-{TPS_ON - 0.2})/0.05))"
    lines += [f"Bpos {pos} {com} I={I_5P[c] + I_GND[c] + I_9V3[c]}*tanh(max(v({pos})-v({com}),0)/0.5)"
              f"+{p_tps}/max(v({pos})-v({com}),{TPS_ON - 0.2})*{on}",
              f"Bneg {com} {neg} I={I_5N[c] + I_GND[c]}*tanh(max(v({com})-v({neg}),0)/0.5)"]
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
meas tran start_rms rms i(vpri) from={RELEASE} to={RELEASE + START}
let i2 = i(vpri) * i(vpri)
meas tran start_i2t integ i2 from={RELEASE} to={RELEASE + 3 * START}
meas tran ipri_max max i(vpri)
meas tran ipri_min min i(vpri)
meas tran isec_max max i(vsec)
meas tran isec_min min i(vsec)
meas tran flux_hi max v(flux)
meas tran flux_lo min v(flux)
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
""" + "".join(f"meas tran id_{d}_max max i(v{d})\n" for d in diodes)
    result = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "",
                                     "circuit": circuit(nl, c, f_osc, scenario),
                                     "step": "10n", "stop": f"{stop} 0 40n uic", "measures": measures})
    m = dict(result.meas)
    m["diode_peak"] = max(m.pop(f"id_{d}_max") for d in diodes)
    print(name, corner, edge, {k: f"{v:.4g}" for k, v in m.items()})
    return m


def flux_limit() -> float:
    """0.6 of T2's volt-seconds, less what the delays' spread could add to a pulse at the highest 10 V."""
    return ET_SHARE * T2_ET - V10[1] * T_SKEW


def pulse_limit() -> float:
    """The highest current a whole pulse may carry and stay inside the pulsed rating's I²t."""
    return I_PULSE * math.sqrt(T_PULSE * oscillator(netlist.read(SHEET))[0])


def steady(corner: str, edge: str) -> dict:
    return run("steady", corner, edge, stop=STOP)


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_raw_rails_stay_inside_what_the_regulators_need(corner, edge):
    m = steady(corner, edge)
    assert m["pos_min"] >= RAIL_MIN and m["neg_min"] >= RAIL_MIN, m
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


def test_series_resistor_runs_inside_its_rating():
    """Running, the series resistor dissipates the primary's RMS current squared at its largest value: at most half
    its rating."""
    leg = series(netlist.read(SHEET))[0]
    worst = max(steady(c, e)["pri_rms"] for c in CORNERS for e in EDGES)
    assert worst ** 2 * span(leg)[1] <= float(PARTS[leg.mpn]["max_w"]) / 2, worst

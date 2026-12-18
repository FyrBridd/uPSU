# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping sheet's raw rails, simulated: the bridge driver, the blocking capacitor, T2, and the bridge and
pumps that make +9V3 and -9V3, at the highest and the lowest load.

ngspice runs a circuit written here from the sheet's netlist: each value is read from the fitted part, and what a
part does beyond its value comes from its datasheet, with the source given. The regulators are loads: the LT3032-5
passes its output current plus its ground current, and the TPS560430X takes constant power above its start
threshold.

Two corners, each at the lowest and the highest bridge frequency (half the oscillator's, test_hw_housekeeping):
- low: 10 V at 9.7 V, the highest loads, the driver's and T2's largest resistances and T2's largest leakage, the
  diodes at their largest forward voltage and -40 °C, the capacitors at their smallest and ceramics at half
  (DC bias);
- high: 10 V at 10.3 V, the lowest loads, the smallest resistances and leakage, typical diodes at 25 °C, the
  capacitors at their largest.
"""
import functools
import math
import re

import pytest

import netlist
import sim
import spice
from netlist import kind
from test_hw_housekeeping import ET_SHARE, RAIL_RATING, SHEET, T2_ET, T2_L, V10, oscillator
from test_hw_input import span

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

# UCC27524A, TI SLUSBP4C p. 6: pull-up at most 8.5 Ohm and pull-down at most 1.1 Ohm at 50 mA (VDD = 12 V); at
# least 2.5 and 0.15 Ohm at 10 mA. One of each is in the bridge's path at any time. At 10 V the pull-up is taken as
# no worse than at 12 V (assumed).
R_DRIVER = (8.5 + 1.1, 2.5 + 0.15)
T_EDGE = 10e-9
# T2, Würth 760301105 p. 1: 260 µH at least; leakage at most 1.7 µH; each winding at most 0.6 Ohm at 20 °C, taken
# at 125 °C (x 1.41); 9 pF between windings. Least leakage and resistance are not given: 0.5 µH and 0.3 Ohm assumed.
T2_LEAK = (1.7e-6, 0.5e-6)
T2_R = (0.6 * 1.41, 0.3)
T2_CWW = 9e-12
# PMEG6020ER (Nexperia, 1 January 2023, p. 4): at most 340 mV at 0.1 A, 460 mV at 1 A, 530 mV at 2 A, 25 °C; 240 pF at
# 1 V (p. 5). The low corner fits those maxima and runs at -40 °C; the high one is the typical model of
# test_hw_input_surge.py at 25 °C.
DIODE = ("D(IS=2.26e-7 N=1 RS=0.06 CJO=416p VJ=0.5 M=0.5 EG=0.69 XTI=2)",
         "D(IS=2e-6 N=1.05 RS=60m CJO=150p VJ=0.5 M=0.5 EG=0.69 XTI=2)")
TEMP = (-40, 25)
CERAMIC = (0.5, 1.0)        # on the smallest value at low, the largest at high
ESR = 5e-3

STOP, WINDOW = 3e-3, 0.5e-3
# A winding current with a mean of 1 mA would offset T2's flux by 260 µH x 1 mA = 0.26 µVs, 1% of 25.2 µVs.
I_MEAN_MAX = 1e-3
I_OUT_MAX = 0.3             # A, UCC27524A each output's DC current at most (p. 4); taken as RMS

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


def circuit(nl, corner: int, f_bridge: float) -> str:
    """corner: 0 low, 1 high."""
    drv, t2 = nl.one("UCC27524A"), nl.one("760301105")
    n = functools.partial(node, nl)
    a, b, p1 = n(nl.on(drv, "OUTA")), n(nl.on(drv, "OUTB")), n(t2.pins["1"])
    assert b == n(t2.pins["6"])
    block = [p for p in nl.between(nl.on(drv, "OUTA"), t2.pins["1"]) if kind(p) == "C"][0]
    v, period = V10[corner], 1 / f_bridge
    half = period / 2
    leak, rw = T2_LEAK[corner], T2_R[corner]
    lines = [f".model dsch {DIODE[corner]}", f".options temp={TEMP[corner]} tnom=25",
             # the bridge: each output from 0 to 10 V through its share of the driver's resistance, opposite
             f"Va a_i 0 PULSE(0 {v} 0 {T_EDGE} {T_EDGE} {half - T_EDGE} {period})",
             f"Vb b_i 0 PULSE({v} 0 0 {T_EDGE} {T_EDGE} {half - T_EDGE} {period})",
             f"Ra a_i {a} {R_DRIVER[corner] / 2}", f"Rb b_i {b} {R_DRIVER[corner] / 2}",
             f"C{block.ref} {a} blk {span(block)[corner]}", f"Rblk blk {p1} {ESR}",
             # T2: winding 1-6 and 3-4, coupled by its leakage; Vpri and Vsec measure the windings' currents
             f"Vpri {p1} w1 0", f"Rw1 w1 l1 {rw}", f"L1 l1 {b} {T2_L}",
             f"Vsec {n(t2.pins['3'])} w3 0", f"Rw3 w3 l3 {rw}", f"L2 l3 {n(t2.pins['4'])} {T2_L}",
             f"K1 L1 L2 {math.sqrt(1 - leak / T2_L)}", f"Cww l1 l3 {T2_CWW}",
             f"Rcom {n(nl.name('COM'))} 0 1meg",
             # T2's flux linkage, primary side: the integral of the voltage across L1
             f"Bflux 0 flux I=v(l1)-v({b})", "Cflux flux 0 1", "Rflux flux 0 1e12"]
    for p in raw_parts(nl):
        if kind(p) == "C":
            lo, hi = span(p)
            c = lo * CERAMIC[0] if corner == 0 else hi * CERAMIC[1]
            x, y = (n(net) for net in p.pins.values())
            lines += [f"C{p.ref} {x} {p.ref}_e {c}", f"R{p.ref} {p.ref}_e {y} {ESR}"]
        else:
            lines.append(f"D{p.ref} {n(nl.on(p, 'A'))} {n(nl.on(p, 'K'))} dsch")
    com, pos, neg = n(nl.name("COM")), n(nl.name("+9V3")), n(nl.name("-9V3"))
    p_tps = 3.3 * I_3V3[corner] / EFFICIENCY[corner]
    on = f"0.5*(1+tanh((v({pos})-v({com})-{TPS_ON - 0.2})/0.05))"
    lines += [f"Bpos {pos} {com} I={I_5P[corner] + I_GND[corner] + I_9V3[corner]}*tanh(max(v({pos})-v({com}),0)/0.5)"
              f"+{p_tps}/max(v({pos})-v({com}),{TPS_ON - 0.2})*{on}",
              f"Bneg {com} {neg} I={I_5N[corner] + I_GND[corner]}*tanh(max(v({com})-v({neg}),0)/0.5)"]
    return "\n".join(lines)


@functools.cache
def run(corner: str, edge: str) -> dict:
    nl = netlist.read(SHEET)
    c = CORNERS.index(corner)
    f_bridge = oscillator(nl)[EDGES.index(edge)] / 2
    periods = int(WINDOW * f_bridge)
    start = STOP - periods / f_bridge
    n = functools.partial(node, nl)
    com, pos, neg = n(nl.name("COM")), n(nl.name("+9V3")), n(nl.name("-9V3"))
    measures = f"""
let vpos = v({pos}) - v({com})
let vneg = v({com}) - v({neg})
meas tran pos_min min vpos from={start} to={STOP}
meas tran pos_max max vpos from={start} to={STOP}
meas tran neg_min min vneg from={start} to={STOP}
meas tran neg_max max vneg from={start} to={STOP}
meas tran pos_peak max vpos
meas tran neg_peak max vneg
meas tran pos_at_6v when vpos=6 rise=1
meas tran neg_at_6v when vneg=6 rise=1
meas tran sec_mean avg i(vsec) from={start} to={STOP}
meas tran pri_mean avg i(vpri) from={start} to={STOP}
meas tran pri_rms rms i(vpri) from={start} to={STOP}
meas tran flux_max max v(flux) from={start} to={STOP}
meas tran flux_min min v(flux) from={start} to={STOP}
meas tran flux_hi max v(flux)
meas tran flux_lo min v(flux)
let p10 = -(v(a_i) * i(va) + v(b_i) * i(vb))
meas tran p10_mean avg p10 from={start} to={STOP}
"""
    result = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "", "circuit": circuit(nl, c, f_bridge),
                                     "step": "10n", "stop": f"{STOP} 0 10n uic", "measures": measures})
    m = dict(result.meas)
    m["f_bridge"] = f_bridge
    print(corner, edge, {k: f"{v:.4g}" for k, v in m.items()})
    return m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_raw_rails_stay_inside_what_the_regulators_need(corner, edge):
    m = run(corner, edge)
    assert m["pos_min"] >= RAIL_MIN and m["neg_min"] >= RAIL_MIN, m
    assert max(m["pos_peak"], m["neg_peak"]) <= RAIL_RATING, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_winding_carries_no_dc(corner, edge):
    m = run(corner, edge)
    assert abs(m["sec_mean"]) <= I_MEAN_MAX and abs(m["pri_mean"]) <= I_MEAN_MAX, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_t2_stays_inside_its_volt_seconds(corner, edge):
    """Running, the flux swings by at most 0.6 x 25.2 µVs; from the start, when the blocking capacitor is empty, it
    goes no further than that from zero either."""
    m = run(corner, edge)
    limit = ET_SHARE * T2_ET
    assert m["flux_max"] - m["flux_min"] <= limit, m
    assert max(m["flux_hi"], -m["flux_lo"]) <= limit, m


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("corner", CORNERS)
def test_driver_outputs_carry_at_most_0a3(corner, edge):
    m = run(corner, edge)
    assert m["pri_rms"] <= I_OUT_MAX, m

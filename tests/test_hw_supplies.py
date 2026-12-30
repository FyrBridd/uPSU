# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module's two supplies, VIN and 10V, which come from two sources: either alone, and either order of arrival and
removal (module design, section 5). What each check proves, and no more:

- 10V alone: nothing made from 10V reaches T1, so T1 carries nothing over. MID is not at 0 V, though: the isolated rails
  feed it to at most 3.30 V through the linear stage. OUT stays under 1 V because the 8 mA sink takes far more than all
  that can be pushed into it (test_ten_volts_alone_leaves_the_output_under_1_v).
- VIN alone: a diode from the gate to 10V holds the gate under half the MOSFET's lowest threshold, with 10V at 0 V. The
  diode's drop is a datasheet maximum at 0.6 A, 25 °C; the cold's share of it is assumed, and the current is an estimate
  from a typical curve, 120 times smaller. With 10V held part of the way up, under the level where the unpowered driver
  starts to work, the diode holds the gate only to that level plus its drop: no test covers that.
- 10V stepping: VCLK rises slowly enough for its supervisor, with VCLK's capacitance estimated from typical curves.
- 10V sagging: a supervisor on 10V clears RUN while the gate is still fully driven, for a fall as fast as the module's own
  load makes on its own capacitors, whose value is estimated from typical curves too. A short on 10V falls faster
  than that, and is not covered.
- VIN returning is simulated, with the 9 A trip's threshold, its delay and T1's inductance nominal and at the project's
  own worst corners, each at 0.325 and 0.43 µH of leakage, both modelled: the floor (ideal turns at the least board
  tolerance) and the drawn copper at the worst (tests/hw_common.py). The highest instant, a ring, passes 10.3 A at the
  high corner at either leakage (11.09 A at most), and in five of the eight nominal cases at the floor (10.67 A at
  most): known open. The other nominal cases are inside, the nearest by 0.08 A at the floor and by 0.04 A at 0.43 µH.
  The ring's timing, 165-235 ns into the pulse, was read from waveforms; no test holds it. The current as the drive ends
  is inside 7.5-10.3 A in every case but one, 10.42 A: known open too (ENDS_RECORDED).

The other checks are sums from the module's netlist, each figure at its datasheet's worst or labelled where it is not. The
ceramics' capacitance is no datasheet bound anywhere here: it is a typical bias curve less the project's own allowance
(tests/hw_common.py). For 10V resting at the supervisor's threshold, and rising slowly, there are simulations instead, of
the drawn trips_input sheet with the inlet's supervisor. 10V's rise is in tests/test_hw_housekeeping_events.py.
"""
import re

import numpy as np
import pytest

import netlist
import sim
import test_hw_board as board
from fit import BARRIER, side
from hw_common import DT, LEAKAGE_FLOOR, LEAKAGES, OVP, PARTS, Network, ceramic, spread
from known_open import KnownOpen
from netlist import kind, si
from test_hw_board import keep, total
from test_hw_carrier import SHEET as CARRIER, VIN_MAX, VIN_RISE_MAX, bulk
from test_hw_connectors import CURRENT
from test_hw_flyback import UCC_VOH_DROP
from test_hw_housekeeping import LDO_DROP, LDO_EN_ON, SUP_DELAY, SUP_I, SUP_VALID, SUP_VIT, V10
from test_hw_inlet import RF, SHEET as INLET, one, val
from test_hw_join import MODULE, series
from test_hw_trips_input import (C_STABLE, I_LIMIT, L_SHUNT, LDO_MAX, ON_TIME, RISE_SLOWEST, SHEET as TRIPS, SLOWEST,
                                 TERMINAL, TRIP_9A, edges, peak_sum, supervisor_10v, trace)
from test_mid_loop import CARRIER_BULK, CARRIER_DAMPING, CARRIER_DAMPING_TOL, carrier_input
from test_power_stage import BLANKINGS, MODEL_FILTER, late_trip, t1_model

VCLK_RISE = 21.74e-6        # s/V: VCLK's fastest rise, the sum below: test_hw_housekeeping_events.py starts the bridge on it
MADE_FROM_10V = ("10V", "3V3P", "VCLK")     # 10V and what the module's two TPS70933 make of it
# BSC070N10NS5, Infineon Rev 2.3, p. 4: Crss 28 pF at most, given at VDS 50 V only; VGS(th) 2.2 V at least, 25 °C.
# Over the range that VIN crosses, Crss is larger: diagram 11 (p. 8, typical) has 45 pF at 30 V, 140 pF at 10 V and 510 pF
# at 0 V. CRSS_LOW is that last, scaled by the table's most over its typical, 28 / 16: an estimate and no bound.
CRSS, VTH_MIN = 28e-12, 2.2
CRSS_LOW = 510e-12 * 28 / 16
# ES1D-E3/61T, Vishay 88586, 1 April 2020, p. 2: VF at most 0.865 V at 0.6 A, 25 °C; IR at most 100 µA at 200 V and 100 °C
# (5 µA at 25 °C); 10 pF at 4 V, typical. DIODE_COLD, V: VF's rise from 25 to 0 °C, the coldest ambient, at 2 mV/K:
# assumed, no datasheet figure
DIODE_VF, DIODE_IR, DIODE_COLD = (0.865, 0.6), (100e-6, 200.0, 100.0), 25 * 2e-3
# UCC27517A, TI SLUSBQ0C p. 6: VOFF, the falling UVLO threshold, 3.45 V at least, -40 to 140 °C; under it the output is
# held low whatever the inputs (p. 12)
UCC27517A_VOFF_MIN = 3.45
C_LEAST = 1.5e-6         # F: the TPS70933's output capacitance at the least, effective (SBVS186G p. 15)
LDO_DROP_150 = (1.4, 150e-3)     # V, A: the TPS70933's dropout at most at 150 mA (SBVS186H p. 5); LDO_DROP: 50 mA
VGS_SPECIFIED = 6.0     # V: BSC070N10NS5 Rev 2.3 p. 4: RDS(on) is given at VGS 10 V and 6 V (10.2 mOhm at most, 20 A)

# TPS3809K33, TI SLVS228D: p. 5: RESET's low level 0.2 V at most (from VDD 1.1 V), its high level VDD - 0.2 V at the least;
# recommended supply 6 V at most, 6.5 V absolute; p. 6: td is given for VDD 0.2 V or more over the threshold; RESET low
# within 10 µs of VDD going from 0.2 V over the lowest threshold to 0.2 V under it. SUP_HYST, V: typical only. td and the
# 10 µs are given at 25 °C only, and the part's range ends at 85 °C, while the sums here take the board to 90 °C: neither
# gap is in any sum
SUP_OUT, SUP_REC, SUP_OVERDRIVE, SUP_FALL, SUP_HYST = 0.2, 6.0, 0.2, 10e-6, 40e-3
# SN74LVC1G11, SCES487J: inputs 0-5.5 V recommended (p. 5), whatever VCC; Ioff 10 µA at most with VCC at 0 (p. 6); at VCC
# 3-3.6 V high from 2.0 V and low to 0.8 V (p. 5)
LVC_IN_MAX, LVC_IOFF, LVC_LEVELS = 5.5, 10e-6, (0.8, 2.0)


@pytest.fixture(scope="module")
def nl():
    return netlist.read(MODULE)


@pytest.fixture(scope="module")
def trips():
    return netlist.read(TRIPS)


@pytest.fixture(scope="module")
def inlet():
    return netlist.read(INLET)


def on(nl, nets) -> list:
    """Every part, fitted or not, with a pin on one of the nets, but the connector and the test points."""
    return [p for p in nl.parts.values() if set(nets) & set(p.pins.values()) and p.ref != "J101"
            and p.symbol != "Connector:TestPoint"]


# ------------------------------------------------------------------------------------------------ either supply alone


def test_nothing_joins_10v_or_3v3p_to_vin(nl):
    """No part, fitted or not, has a pin on VIN and another on 10V, 3V3P or VCLK; nor has any part one on the nets that
    VIN reaches through two-pin parts (T1's link, the clamp). So no IC supplied from 10V sees VIN on a pin."""
    fed = {nl.name(n) for n in MADE_FROM_10V}
    reached = set(series(nl, "VIN", fed | {nl.name("GNDP")}))
    assert nl.name("VIN") in reached and not reached & (fed | {nl.name("GNDP")}), reached
    assert [p.ref for p in on(nl, reached) if fed & set(p.pins.values())] == []
    supplied = {p.ref for p in on(nl, fed) if p.ref.startswith("U")}
    assert {"U103", "U401", "U302", "U603"} <= supplied
    assert not supplied & {p.ref for p in on(nl, reached)}


def gate_ohms(nl) -> float:
    """What holds Q401's gate to GNDP with the driver not driving, Ohm, at its largest: R404, to the source, and R401."""
    q = nl.one("BSC070N10NS5")
    gate, source = nl.on(q, "G"), nl.on(q, "S")
    shunt = nl.one("RLP25FEGR010")
    assert {shunt.pins["1"], shunt.pins["4"]} == {source, nl.name("GNDP")}
    return val(one(nl, gate, source)) * (1 + RF) + si(shunt.value, "Ω") + TERMINAL


def gate_diodes(nl) -> list:
    """The diodes with their anode on Q401's gate and their cathode on 10V."""
    gate = nl.on(nl.one("BSC070N10NS5"), "G")
    return [p for p in on(nl, [gate]) if p.symbol.startswith(("Diode:", "Device:D")) and not p.dnp
            and (nl.on(p, "A"), nl.on(p, "K")) == (gate, nl.name("10V"))]


def least_10v(nl) -> float:
    """10V's capacitance at its least, F: the hybrid at -20%, the ceramics each less tolerance, bias and temperature.
    The bias part is a typical curve less the project's own allowance, not a datasheet bound (tests/hw_common.py)."""
    caps = [p for p in nl.between("10V", "GNDP") if kind(p) == "C" and not p.dnp]
    (hybrid,) = [p for p in caps if p.mpn.startswith("EEHZ")]
    return 0.8 * val(hybrid) + sum(val(p) * ceramic(p, V10[1])[0] for p in caps if p is not hybrid)


def test_vin_alone_cannot_lift_the_gate(nl):
    """10V at 0 V, VIN rising as fast as the carrier's surge case gives. The driver has no supply, so its datasheet
    promises nothing of its output. The current through the MOSFET's reverse-transfer capacitance lifts the gate by less
    than half the lowest threshold. Two things take it: the resistance to GNDP, where 28 pF alone would lift the gate to
    1.57 V, and the diode to 10V, which holds the gate to its drop over 10V whatever the resistance does. The diode's
    drop is its datasheet's most at 0.6 A and 25 °C: less current drops less. The current itself is an estimate, from
    CRSS_LOW, but the pass does not hang on it: the capacitance would have to be 120 times that, 109 nF, to reach 0.6 A.
    The drop's rise in the cold is assumed, 2 mV/K; the limit is met up to 9.4 mV/K. All of VIN's charge then goes into
    10V's own capacitance, an estimate from typical curves, which it hardly lifts."""
    ohms, amps = gate_ohms(nl), CRSS * VIN_RISE_MAX
    volts = amps * ohms
    figures = f"{amps * 1e6:.0f} µA x {ohms / 1e3:.2f} kOhm = {volts:.2f} V"
    if gate_diodes(nl):
        (d,) = gate_diodes(nl)
        assert d.mpn == "ES1D-E3/61T", "DIODE_VF is that part's"
        most = CRSS_LOW * VIN_RISE_MAX
        assert most <= DIODE_VF[1], f"{most * 1e3:.2f} mA"
        lift = CRSS_LOW * VIN_MAX / least_10v(nl)
        volts = DIODE_VF[0] + DIODE_COLD + lift
        sim.note("cold_most", (VTH_MIN / 2 - DIODE_VF[0] - lift) / 25)       # V/K: the cold drift that meets the limit
        sim.note("crss_most", DIODE_VF[1] / VIN_RISE_MAX)
        figures = f"{most * 1e3:.2f} mA into the diode: {volts:.3f} V"
    sim.note("gate_lift", volts)
    assert volts < VTH_MIN / 2, f"{figures} against {VTH_MIN / 2:.2f} V"


def test_the_gate_diodes_leakage_cannot_lift_the_gate(nl):
    """10V up, anywhere from 0 to 10.3 V, and the driver not driving: the diode's reverse current runs into the gate's
    resistance to GNDP, at its largest. The current is the datasheet's most at 200 V and 100 °C, harder than anything it
    meets here: 10.3 V, and a board at 90 °C at the most. Even so the lift is 1.02 V, 0.08 V under the limit."""
    (d,) = gate_diodes(nl)
    assert d.mpn == "ES1D-E3/61T", "DIODE_IR is that part's"
    amps, volts, junction = DIODE_IR
    assert V10[1] <= volts and 25 + DT <= junction
    lift = amps * gate_ohms(nl)
    sim.note("leakage_lift", lift)
    assert lift < VTH_MIN / 2, f"{lift:.3f} V"


def test_the_gate_never_passes_the_10v_rail_through_the_diode(nl):
    """With the rail up the diode is never forward biased by the driver: the driver that makes the gate's level takes its
    supply from the net at the diode's cathode, so no level it gives, from GNDP to its supply, is over the cathode's; and
    the gate meets nothing but that driver, through one resistor, its resistor to the source, and the diode."""
    (d,) = gate_diodes(nl)
    q = nl.one("BSC070N10NS5")
    gate = nl.on(q, "G")
    rest = [p for p in on(nl, [gate]) if p.ref not in (d.ref, q.ref)]
    assert all(kind(p) == "R" for p in rest) and len(rest) == 2, rest
    (series_,) = [p for p in rest if nl.on(q, "S") not in p.pins.values()]
    (u,) = [p for p in on(nl, set(series_.pins.values()) - {gate}) if p.ref.startswith("U")]
    assert u.mpn.startswith("UCC27517A")
    assert nl.on(u, "VDD") == nl.on(d, "K") == nl.name("10V") and nl.on(u, "GND") == nl.name("GNDP")
    assert float(PARTS[d.mpn]["max_v"]) >= V10[1]


def test_ten_volts_alone_switches_nothing(nl):
    """That T1 carries nothing over, and no more: MID is still fed from the isolated rails (the next test). VIN is at
    0 V. Only the barrier's parts have pins on both sides; of the fitted ones the isolator passes signals, its
    isolated side fed from 3V3, and the MID watcher's optocoupler light from its LED, which is on the isolated side, to
    its output, fed from 3V3P: so power crosses to the isolated side in T1 and T2 alone. MID is on T1's side of that. T1's primary, and all
    it reaches through two-pin parts, meets only VIN's capacitors, the clamp and the MOSFET's drain: nothing made from
    10V. So GATE_DRV may run, but T1 has nothing to carry over; all that feeds the isolated side comes through T2."""
    sides = side(nl)
    across = {p.ref for p in nl.parts.values() if {sides.get(n) for n in p.pins.values()} >= {"input", "isolated"}}
    assert across == set(BARRIER)
    assert {r for r in across if not nl.parts[r].dnp} == {"T401", "T601", "U501", "U504"}
    iso = nl.parts["U501"]
    powered = {net for pin, net in iso.pins.items() if nl.types[iso.ref, pin].startswith("power")}
    assert powered == {nl.name(n) for n in ("3V3P", "GNDP", "3V3", "COM")}
    opto = nl.parts["U504"]
    assert opto.mpn.startswith("TLP2361")
    assert {pin for pin, net in opto.pins.items() if sides.get(net) == "isolated"} == {"1", "3"}, "the LED"
    t1, t2 = nl.parts["T401"], nl.parts["T601"]
    isolated = {t.ref: {n for n in t.pins.values() if sides.get(n) == "isolated"} for t in (t1, t2)}
    assert isolated["T401"] == {nl.name("VSW"), nl.name("MID")}
    assert not isolated["T401"] & isolated["T601"] and sides[nl.name("MID")] == "isolated"

    fed = {nl.name(n) for n in MADE_FROM_10V}
    gndp = nl.name("GNDP")
    primary = [nl.on(t1, "P1"), nl.on(t1, "P2")]
    reached = set().union(*(series(nl, n, fed | {gndp}) for n in primary)) | {nl.name("VIN")}
    q = nl.one("BSC070N10NS5")
    for p in on(nl, reached):
        nets = set(p.pins.values())
        assert not nets & fed, p.ref
        capacitor = kind(p) == "C" and nets <= reached | {gndp}
        assert p.ref in (t1.ref, q.ref) or nets <= reached or capacitor, p.ref
    assert nl.on(q, "D") in reached and not {nl.on(q, "G"), nl.on(q, "S")} & reached


MID_FED = 3.299             # V, MID at the most with 10V alone: backfeed()'s solution, within 5 mV. The MID watcher's
                            # divider loads it: 3.942 V without
SINK_5V, SINK_VBE = 4.85, 0.75      # V: -5V at its least and Q804's VBE at its most (linear sheet; test_hw_linear.py)


def test_ten_volts_alone_leaves_the_output_under_1_v(nl, monkeypatch):
    """10V alone, so the isolated rails are up and T1 carries nothing: MID and OUT have no supply.
    tests/test_hw_board.py's backfeed() finds what the live rails push into them, each amplifier's output at VAMP and
    each controller pin high, whatever the firmware does. VAMP is then +9V3's, not MID's.

    MID is lifted, to 3.30 V at the most, by the amplifiers' outputs through the clamp transistors, R824 and R838, and
    the LT3081's SET pin. OUT: all that can be pushed into MID, VSW and OUT, with the three held at 0 V, where most
    flows, is taken as reaching OUT, for the LT3081 may pass on what its IN and SET get. Q804's sink, at its least,
    takes more than ten times that, so OUT is not lifted above 0 V. The sink counts because its supply, -5V, comes from
    the same T2 as the rails that push; if -5V alone is missing, Q802 holds SET down and Q803 loads OUT (linear sheet).
    Without the sink and the LT3081's path OUT would be at 0.94 V, and with that path higher. Nothing outside the module
    is taken to feed OUT."""
    monkeypatch.setattr(board, "RAILS", {**board.RAILS, "VAMP": (0.0, board.RAILS["+9V3"][1])})
    monkeypatch.setattr(board, "MEAN", {})      # VSW is not at MID's running level
    # a junction from MID or OUT into a live rail would only hold them down: these two are left out
    monkeypatch.setattr(board, "VF_HIGH", {**board.VF_HIGH, "BC857B": (1e3, "off"), "SMCJ20A": (1e3, "off")})
    lost = ("MID", "MID_F", "VSW", "OUT", "OUT_SENSE")
    mid = board.backfeed(nl, lost)[0][nl.name("MID")]
    _, into = board.backfeed(nl, lost, held={n: 0.0 for n in lost})
    pushed = sum(a for a in into.values() if a > 0)
    q = nl.one("BCP56")
    assert (nl.on(q, "C"), nl.on(q, "B")) == (nl.name("OUT_B"), nl.name("COM"))
    assert one(nl, "OUT_B", "OUT").value == "0"
    sink = (SINK_5V - SINK_VBE) / Network(nl, nl.on(q, "E"), "-5V").most
    figures = f"{pushed * 1e3:.3f} mA pushed in against the sink's {sink * 1e3:.2f} mA; MID up to {mid:.3f} V"
    print(figures)
    sim.note("pushed", pushed)
    assert pushed <= sink / 10, figures
    keep(mid, MID_FED, 5e-3, figures)


# ------------------------------------------------------------------------------------------------------- 10V arriving


def test_a_10v_step_cannot_outrun_the_clock_supervisor(nl):
    """test_3v3p_rises_no_faster_than_the_supervisor_is_given_for's sum, for VCLK: 10V steps, and U606's largest current
    limit, a datasheet maximum, goes into VCLK's least capacitance, each part less its tolerance, DC bias and temperature.
    That capacitance is an estimate and no datasheet bound: a typical bias curve less the project's own allowance.
    (VCLK's loads, which slow the rise, are left out.) The rise must be 15 µs/V or slower for U609 to give
    RESET low during it."""
    ldo, sup = nl.parts["U606"], nl.parts["U609"]
    vclk, gndp = nl.name("VCLK"), nl.name("GNDP")
    assert ldo.mpn.startswith("TPS70933") and nl.on(ldo, "IN") == nl.name("10V") and nl.on(ldo, "OUT") == vclk
    assert sup.mpn.startswith("TPS3809K33") and nl.on(sup, "VCC") == vclk
    caps = [p for p in on(nl, [vclk]) if kind(p) == "C" and not p.dnp]
    assert all(set(p.pins.values()) == {vclk, gndp} for p in caps), caps
    least = sum(val(p) * ceramic(p, LDO_MAX)[0] for p in caps)
    rise = least / I_LIMIT
    figures = f"{least * 1e6:.3f} µF at {I_LIMIT} A: {rise * 1e6:.2f} µs/V against {RISE_SLOWEST * 1e6:.0f}"
    sim.note("vclk_rise", rise)
    keep(rise, VCLK_RISE, 0.05e-6, figures)
    assert rise >= RISE_SLOWEST, figures


def test_vclk_stays_inside_the_regulators_output_range(nl):
    """The TPS70933 is stable with 1.5 to 47 µF effective at its output (SBVS186G section 8.1.1, p. 15): VCLK's
    capacitors, each at its least (tolerance, bias, temperature) and at its most. The bias part of the least is a typical
    curve less the project's own allowance, not a datasheet bound."""
    caps = [p for p in nl.between("VCLK", "GNDP") if kind(p) == "C" and not p.dnp]
    assert "CL32A106KBJNNNE" in {p.mpn for p in caps}, "the 10 µF that slows VCLK's rise"
    least, most = (sum(val(p) * ceramic(p, LDO_MAX)[i] for p in caps) for i in (0, 1))
    sim.note("vclk_least", least)
    sim.note("vclk_most", most)
    assert C_LEAST <= least and most <= C_STABLE, f"{least * 1e6:.2f}-{most * 1e6:.2f} µF"


# ------------------------------------------------------------------------------------------------- the order of leaving


def test_10v_leaving_first_stops_the_gate_before_the_logic_fails(nl):
    """10V falls, VIN stays at 29.4 V. The gate driver's lockout, at its lowest falling threshold, acts while 3V3P is
    still over the highest threshold of the supervisor that clears RUN. 3V3P is 10V less the regulator's dropout at
    3V3P's largest load, 16.27 mA; a capacitor on 3V3P only holds it higher. The datasheet gives the dropout at two
    currents, 0.65 V at most at 50 mA and 1.4 V at 150 mA (TPS709, SBVS186H p. 5), and none lower, so three readings:
    in plain proportion to 50 mA's figure, 0.212 V, a margin of 0.248 V;
    on the line through the two maxima, 0.397 V, a margin of 0.063 V: used here;
    the full 0.65 V, as for 50 mA, which would miss by 0.19 V."""
    drv, ldo, sup = nl.one("BSC070N10NS5"), nl.parts["U103"], nl.parts["U314"]
    gate = nl.on(drv, "G")
    (r,) = [p for p in on(nl, [gate]) if kind(p) == "R" and nl.on(drv, "S") not in p.pins.values()]
    (u,) = [p for p in on(nl, set(r.pins.values()) - {gate}) if p.ref.startswith("U")]
    assert u.mpn.startswith("UCC27517A") and nl.on(u, "VDD") == nl.name("10V")
    assert ldo.mpn.startswith("TPS70933")
    assert (nl.on(ldo, "IN"), nl.on(ldo, "OUT")) == (nl.name("10V"), nl.name("3V3P"))
    assert sup.mpn.startswith("TPS3809K33") and sup.pins["3"] == nl.name("3V3P")
    logic = [p for ref, _ in nl.net("GATE_DRV") for p in [nl.parts[ref]] if p.mpn.startswith("SN74LVC")]
    assert logic and all(nl.name("3V3P") in p.pins.values() for p in logic)
    en = nl.on(ldo, "EN")
    top, bottom = val(one(nl, "10V", en)) * (1 + RF), val(one(nl, en, "GNDP")) * (1 - RF)
    assert UCC27517A_VOFF_MIN * bottom / (top + bottom) >= LDO_EN_ON, "the regulator is still on"
    (v1, i1), (v2, i2) = LDO_DROP, LDO_DROP_150
    dropout = v1 + (total("3V3P") - i1) * (v2 - v1) / (i2 - i1)
    needed = SUP_VIT[1] + dropout
    figures = f"off at {UCC27517A_VOFF_MIN} V; the supervisor at {SUP_VIT[1]} + {dropout:.3f} = {needed:.3f} V"
    sim.note("margin", UCC27517A_VOFF_MIN - needed)
    assert UCC27517A_VOFF_MIN > needed, figures


class Supervisor:
    """10V's supervisor, from the drawing: 10V, a divider, its capacitor, a TPS3809K33 whose supply is the tap."""

    def __init__(self, nl):
        self.part = supervisor_10v(nl)
        self.tap = nl.on(self.part, "VCC")
        assert nl.on(self.part, "GND") == nl.name("GNDP")
        self.top, self.bottom = Network(nl, "10V", self.tap), Network(nl, self.tap, "GNDP")
        self.c = Network(nl, self.tap, "GNDP", "C")
        # nothing else is on the tap: what the sums below leave out
        meets = {r for r, _ in nl.net(self.tap) if nl.parts[r].symbol != "Connector:TestPoint"}
        assert meets == {self.part.ref, *self.top.refs, *self.bottom.refs, *self.c.refs}

    def rail(self, volts: float, most: bool) -> float:
        """10V with the part's supply at volts: at its most, with the divider's ratio at its largest and the part's own
        supply current, 25 µA at the most, through the upper arm; at its least, the other end and no current."""
        top, bottom = (self.top.most, self.bottom.least) if most else (self.top.least, self.bottom.most)
        return volts * (1 + top / bottom) + most * SUP_I * top

    def supply(self, rail: float, most: bool) -> float:
        """The part's supply with 10V at rail."""
        top, bottom = (self.top.least, self.bottom.most) if most else (self.top.most, self.bottom.least)
        return (rail / top - (0 if most else SUP_I)) / (1 / top + 1 / bottom)

    def tau(self, most: bool) -> float:
        """The divider's time constant with its capacitor, s."""
        (c,) = self.c.parts
        ohms = 1 / (1 / self.top.value() + 1 / self.bottom.value())
        # both arms at one end is further than their spread allows the pair to be
        return ohms * (1 + (1 if most else -1) * max(spread(p) for p in self.top.parts + self.bottom.parts)) \
            * val(c) * ceramic(c, V_TAP)[most]


V_TAP = 4.0     # V: over the tap's highest with 10V in its range, for its capacitor's bias


def test_a_sagging_10v_never_leaves_the_gate_half_driven(nl):
    """The lowest 10V at which the gate can still run is at or above the lowest gate voltage that the MOSFET's
    on-resistance is given at, plus the driver's drop. Three things stop the gate as 10V falls: the driver's own lockout,
    U314, which clears RUN once 3V3P is under its threshold (3V3P is never above 10V), and the supervisor on 10V, which
    clears RUN through V10_OK. This is where they act on a slow sag; the next test has the lag. Nothing else on the
    module reads 10V: its ICs are the two drivers and two regulators, its diode is the gate's, and its resistors only
    divide it for the regulators' EN and the supervisor."""
    v10 = nl.name("10V")
    levels, taps = [UCC27517A_VOFF_MIN, SUP_VIT[0]], set()
    if any(netlist._short(p.pins["2"]) == "V10_OK" for p in nl.parts.values() if p.mpn.startswith("TPS3809K33")):
        sup = Supervisor(nl)
        (clear,) = [nl.parts[r] for r, pin in nl.net("RUN_CLR_N") if nl.parts[r].mpn.startswith("SN74LVC1G11")]
        (latch,) = [nl.parts[r] for r, pin in nl.net("RUN_CLR_N") if nl.parts[r].mpn.startswith("SN74LVC1G74")]
        assert nl.name("V10_OK") in {clear.pins[n] for n in "136"} and clear.pins["4"] == latch.pins["6"]
        levels.append(sup.rail(SUP_VIT[0], False))
        taps.add(sup.tap)
    stops = max(levels)
    needed = VGS_SPECIFIED + UCC_VOH_DROP
    assert needed <= V10[0], "10V in its range drives the gate fully"
    sim.note("gate_stops", stops)
    assert stops >= needed, \
        f"the gate runs down to {stops:.2f} V on 10V against {VGS_SPECIFIED} + {UCC_VOH_DROP} = {needed:.2f} V"
    parts = [p for p in on(nl, [v10]) if kind(p) != "C"]
    assert sorted(p.mpn[:9] for p in parts if kind(p) != "R") \
        == ["ES1D-E3/6", "TPS70933D", "TPS70933D", "UCC27517A", "UCC27524A"], "a new part reads 10V: revisit this"
    enables = {nl.on(nl.parts[u], "EN") for u in ("U103", "U606")}
    assert {n for p in parts if kind(p) == "R" for n in p.pins.values()} == {v10} | enables | taps


def test_a_falling_10v_stops_the_gate_in_time(nl):
    """10V loses its source and falls by the module's own draw, up to about 0.15 A (module design, section 5: a budget
    for the pins, tests/test_hw_connectors.py, neither summed from the loads here nor measured), out of its own
    capacitors at their least, an estimate: a typical bias curve less the project's own allowance, not a datasheet bound.
    The supervisor's supply lags 10V by the divider's time constant at the most (a ramp's lag through an RC never passes
    that). RESET follows within 10 µs of the supply reaching 0.2 V under the lowest threshold, which is what the datasheet
    gives the 10 µs for, at 25 °C only. So RUN is clear with 10V still over what drives the gate fully. The threshold's
    range ends at 85 °C; the board may reach 90 °C. A fall by more current, a short on 10V, is not covered."""
    sup = Supervisor(nl)
    fall = CURRENT["inlet", "10V"] / least_10v(nl)
    late = sup.tau(True) + SUP_FALL
    seen = sup.rail(SUP_VIT[0] - SUP_OVERDRIVE, False)
    at = seen - fall * late
    needed = VGS_SPECIFIED + UCC_VOH_DROP
    sim.note("sag_stops", at)
    sim.note("sag_rate_most", (seen - needed) / late)
    assert at >= needed, f"{fall / 1e3:.2f} V/ms for {late * 1e6:.0f} µs: {at:.2f} V against {needed:.2f} V"


# ----------------------------------------------------------------------------------------------- 10V's supervisor


def test_the_10v_supervisor_acts_between_6_13_and_9_7_v(nl):
    """Its threshold on the rail, from the datasheet's range (-40 to 85 °C; the board may reach 90 °C), the divider's
    tolerance and drift, and the part's supply current at its most through the upper arm: at the least over what drives
    the gate fully, and at the most, with the 0.2 V more that the release delay is given for, under 10V's lowest. The
    hysteresis, 40 mV, is typical only, and the 0.2 V is five times it."""
    sup = Supervisor(nl)
    least, most = sup.rail(SUP_VIT[0], False), sup.rail(SUP_VIT[1], True)
    released = sup.rail(SUP_VIT[1] + SUP_OVERDRIVE, True)
    for name, volts in (("acts_least", least), ("acts_most", most), ("released", released)):
        sim.note(name, volts)
    assert VGS_SPECIFIED + UCC_VOH_DROP < least and most < released < V10[0], f"{least:.3f}-{most:.3f}, {released:.3f} V"
    assert SUP_HYST < SUP_OVERDRIVE


def test_the_10v_supervisor_is_valid_before_the_drivers_lockout_ends(nl):
    """The rail at which the supervisor's supply reaches the 1.1 V from which its output is defined, at its most, is
    under the driver's lockout at its least: below it the driver holds the gate low whatever RUN does."""
    volts = Supervisor(nl).rail(SUP_VALID, True)
    sim.note("valid_from", volts)
    assert volts < UCC27517A_VOFF_MIN, f"{volts:.3f} V"


def test_the_10v_supervisor_releases_120_ms_after_10v_returns(nl):
    """Its supply with 10V anywhere in its range is over the threshold's most by the 0.2 V that the delay is given for,
    so V10_OK is low for 120 ms at the least after 10V is back over the threshold: longer than 10V's slowest given rise,
    0.1 s (module design, section 5). The datasheet gives the 120 ms at 25 °C only, and the part's range ends at 85 °C
    where the board may reach 90 °C. It resets at power-up too: a step on 10V raises its supply no faster than the
    15 µs/V its power-up reset is given for. The capacitor in that sum is at its least by a typical bias curve less the
    project's own allowance, not a datasheet bound."""
    sup = Supervisor(nl)
    assert sup.supply(V10[0], False) >= SUP_VIT[1] + SUP_OVERDRIVE
    assert SUP_DELAY == 120e-3 and SUP_DELAY > 0.1
    rise = sup.tau(False) / sup.supply(V10[1], True)            # an RC's steepest is at the start of the step
    sim.note("tap_rise", rise)
    assert rise >= RISE_SLOWEST, f"{rise * 1e6:.1f} µs/V"


def test_the_10v_supervisors_pins_stay_inside_their_ratings(nl):
    """With 10V at 10.3 V its supply is inside the recommended 6 V, and at the 10 V converter's overshoot too. Its
    output, no higher than its supply, is inside what U327's input takes, 5.5 V whatever VCC, and passes at most 10 µA
    into it with 3V3P at 0 V, which the resistor on 3V3P holds to under half of the 1.1 V where U314's output is defined.
    Its high, 0.2 V under its supply, and its low, 0.2 V, are inside the input's levels."""
    sup = Supervisor(nl)
    for rail in (V10[1], V10[1] * OVP):
        assert sup.supply(rail, True) <= min(SUP_REC, LVC_IN_MAX), f"{sup.supply(rail, True):.2f} V"
    sim.note("supply_most", sup.supply(V10[1], True))
    assert LVC_IOFF * val(one(nl, "3V3P", "GNDP")) * (1 + RF) <= SUP_VALID / 2
    assert sup.supply(V10[0], False) - SUP_OUT >= LVC_LEVELS[1] and SUP_OUT <= LVC_LEVELS[0]
    assert SUP_VIT[0] - SUP_OUT >= LVC_LEVELS[1], "as it releases"


def nominal(inlet, volts: float) -> float:
    """10V with the supervisor's supply at volts: the drawn values, with the model's own 200 kOhm across the supply."""
    sup = Supervisor(inlet)
    top, bottom = sup.top.value(), sup.bottom.value()
    return volts * (1 + top / bottom + top / 200e3)


GATE_TRAIN = "PULSE(0 3.3 {at} 2n 2n 3u {period})"      # GATE_P: short pulses, all through the run
RELEASE = SUP_DELAY             # s: the datasheet's shortest: it lets RUN go soonest


def test_10v_resting_at_the_threshold_clears_run_once(trips, inlet):
    """The drawn trips_input sheet with the inlet's supervisor and no hysteresis, which the datasheet gives as typical
    only. 10V starts 20 mV over the threshold, with 20 mV of 100 kHz ripple; RUN is set once both supervisors have let
    go; from 0.135 s 10V falls at 1 V/s, to 40 mV under the threshold, and rests there. RUN falls once, and GATE_DRV has
    no edge after it, though the gate signal goes on. 10V returns at 0.21 s: an edge of RUN_SET before the supervisor's
    release does nothing, and the release sets nothing by itself; the next edge sets RUN, and the gate runs again."""
    level = nominal(inlet, 2.93)
    back = 0.21
    wave = (f"PWL(0 {level + 0.02} 0.135 {level + 0.02} 0.195 {level - 0.04} {back} {level - 0.04} {back + 1e-3} 10)")
    w = trace(trips, ["RUN", "V10_OK", "GATE_DRV"], f"{back + 0.17}", tmax="2u",
              v10=(inlet, wave, f"vit=2.93 hys=0 td={RELEASE}", "SIN(0 0.02 100k)"),
              params={trips.one("TPS3809").ref: f"td={RELEASE}"},
              drives={"RUN_OFF": "0", "TEST_FITTED": "0", "GATE_P": GATE_TRAIN.format(at="10u", period="1m"),
                      "RUN_SET": f"PWL(0 0 0.13 0 {0.13 + 1e-8} 3.3 0.14 3.3 {0.14 + 1e-8} 0 "
                                 f"{back + 0.03} 0 {back + 0.03 + 1e-8} 3.3 {back + 0.04} 3.3 {back + 0.04 + 1e-8} 0 "
                                 f"{back + 0.15} 0 {back + 0.15 + 1e-8} 3.3)"})
    up, down = edges(w, "RUN")
    ok_up, ok_down = edges(w, "V10_OK")
    gate_up, gate_down = edges(w, "GATE_DRV")
    print(f"RUN up {up}, down {down}; V10_OK up {ok_up}, down {ok_down}; {len(gate_up)} gate pulses")
    assert len(up) == 2 and len(down) == 1, (up, down)
    assert 0.13 <= up[0] < 0.1301 and 0.135 < down[0] < back
    assert ok_up[0] >= RELEASE and back + RELEASE <= ok_up[-1] <= back + 0.13, ok_up
    assert back + 0.15 <= up[1] < back + 0.1501, "only an edge after the release sets RUN"
    assert [t for t in gate_up if up[0] < t < down[0]], "the gate ran"
    assert not [t for t in gate_up + gate_down if down[0] + 1e-7 < t < up[1]], "an edge on GATE_DRV with RUN clear"
    assert [t for t in gate_up if t > up[1]], "the gate runs again"


def test_10v_rising_slowly_never_drives_the_gate_half_on(trips, inlet):
    """10V rises from 0 at 1 V/s with RUN_SET toggling and the gate signal pulsing all the time. 3V3P follows 10V less
    0.2 V, an assumed dropout, up to 3.3 V, so its own supervisor, U314, lets go with 10V at about 3.3 V. GATE_DRV has
    no edge until 10V is over 6.13 V and its supervisor has let go, with the shortest delay; then the gate runs, so
    the run could have shown one."""
    stop = nominal(inlet, 2.93) + 0.3
    w = trace(trips, ["RUN", "V10_OK", "GATE_DRV"], f"{stop}", tmax="100u", supply="PWL(0 0 0.2 0 3.5 3.3)",
              v10=(inlet, f"PWL(0 0 {stop} {stop})", f"vit=2.93 hys=0 td={RELEASE}", "0"),
              params={trips.one("TPS3809").ref: f"td={RELEASE}"},
              drives={"RUN_OFF": "0", "TEST_FITTED": "0", "GATE_P": GATE_TRAIN.format(at="1m", period="7m"),
                      "RUN_SET": "PULSE(0 3.3 5m 10n 10n 10m 20m)"})
    first, released = min(edges(w, "GATE_DRV")[0]), edges(w, "V10_OK", 1.65)[0][-1]
    print(f"GATE_DRV first at 10V = {first:.3f} V, V10_OK high from {released:.3f} V")
    assert first > released > VGS_SPECIFIED + UCC_VOH_DROP      # 1 V/s: the time is the rail
    assert first < released + 0.03, "the gate runs once it may"


# ------------------------------------------------------------------------------------------------------ VIN returning

PERIOD = 5e-6                   # s: firmware's 200 kHz
TIMED = 4.5e-6                  # s: trips.inc's on-time limit is 4.6 µs; a shorter pulse was ended by the trip
TURN_OFF = 50e-9                # s: the drive ends at most this long before v(gate) is at half
RUN = 200e-6                    # s
STEP_AT = 21e-6                 # s: a gate pulse begins here
NETWORKS = {"base": "", "carrier": carrier_input("small")}
# T1's inductance, µH, and the end of peak_sum()'s tolerances, with it: nominal; what ends a pulse at the most current;
# and at the least
TRIP_CORNERS = {"nominal": (20, 0), "high": (board.L_T1_MIN * 1e6, 1), "low": (board.L_T1_MAX * 1e6, -1)}
MODEL_STEP = 21e-9              # s: the delay of trips.inc's filter on ipri (MODEL_FILTER) to a step
# The highest instant, A, in the cases that pass the window, simulated: at each leakage (µH), corner, network and phase,
# with the blanking at its least and its most; None is inside
RING_RECORDED = {
    (LEAKAGE_FLOOR, "nominal", "base", 0.0): (10.33, 10.67), (LEAKAGE_FLOOR, "nominal", "base", 0.5): (None, 10.56),
    (LEAKAGE_FLOOR, "nominal", "carrier", 0.0): (None, 10.33),      # inside at 302 ns: see ENDS_RECORDED
    (LEAKAGE_FLOOR, "nominal", "carrier", 0.5): (None, 10.39),
    (LEAKAGE_FLOOR, "high", "base", 0.0): (10.93, 11.09), (LEAKAGE_FLOOR, "high", "base", 0.5): (10.80, 10.97),
    (LEAKAGE_FLOOR, "high", "carrier", 0.0): (10.61, 10.67), (LEAKAGE_FLOOR, "high", "carrier", 0.5): (10.76, 10.81),
    (0.43, "high", "base", 0.0): (10.78, 10.79), (0.43, "high", "base", 0.5): (10.65, 10.65),
    (0.43, "high", "carrier", 0.0): (10.47, 10.47), (0.43, "high", "carrier", 0.5): (10.63, 10.63)}
# The current as the drive ends, A, in the one case where it passes the window. Simulated.
# This case, and the ring of 10.33 A above (nominal, carrier, 0.0, the longest blanking), were inside at 302 ns, the old
# sheet's longest blanking. The model adds about 62 ns of its own filter and gate delay to tblank, which the sheet's sum
# (317 ns) already contains, so the model is hard by about that much. In a trial at 257 ns, that no test holds, this
# case's drive ended at 9.87 A at the most, and the other's ring was 10.09 A
ENDS_RECORDED = {(LEAKAGE_FLOOR, "high", "base", 0.0, "317n"): 10.42}
RING_PARTS = {"nominal": "nominal parts", "high": "T1 at 18.3 µH and the 9 A trip at its highest"}
RING_LEAKAGES = {LEAKAGE_FLOOR: "its modelled floor (ideal turns at the least board tolerance)",
                 0.43: "the drawn copper's modelled worst"}
RING_CLOSES = {"nominal": "A measured leakage of 0.43 µH, the drawn copper's modelled worst, would close all of these: the "
                          "last comes inside there (10.26 A); at 0.42 µH it read 10.31 A, in a trial run that no "
                          "test holds",
               "high": "It is over at both leakages, so measuring T1's leakage does not close it"}
RING_OPEN = ("known open: VIN returning with the gate commanded, {parts}, T1's leakage at {leakage} µH, {which}: once "
             "the trip has begun to end pulses, the primary's current rings to {rings} A 165-235 ns after turn-on (read "
             "from waveforms; no test holds the timing) in later pulses, over the window's 10.3 A and under T1's 11.4 A "
             "point; the current as the drive ends stays inside the window, but for one case at 0.325 µH, T1 and the trip "
             "at their worst and 317 ns of blanking (10.42 A, ENDS_RECORDED). A threshold lower by the {over:.2f} A that "
             "the highest is over would put the low corner, 7.68 A at the least, under 7.5 A, so that alone does not "
             "close it. {closes}. Related to C1 (Ruling BG), "
             "pulses the blanking lets through, but not the same: this is at 200 kHz (channel design, section 12)")
CIRCUIT = """
{t1}
.include {models}/power.inc
.include {models}/trips.inc
* simulation/models/source.inc's bench supply, below its limit, its level a step
Vs a 0 PWL(0 0 {at} 0 {top} {vin})
Rs a c 0.03
Dout c vin dstep
.model dstep d is=1e-9 n=0.1 rs=1m
Xpow vin 0 mid com gate sr zero ipri vsw power vin0=0 mid0=0 {network}
{sense}
Xtr mid out com isense 0 vsw thr gin srin rst gate sr kill tripped trips tblank={blanking}
Vzero zero com 0
Vsrin srin com 0
Vrst rst com 0
Vout out com 0
Vthr thr com 1
Vcom com 0 0
Rload mid com 1e6
Vg gin 0 PULSE(0 1 1u 5n 5n {width} {period})
"""


def test_the_carriers_parameters_are_the_drawn_carriers():
    """The input network that tests/test_mid_loop.py gives power.inc, against the carrier's sheet."""
    c, r = bulk(netlist.read(CARRIER))
    assert (val(c), val(r)) == (CARRIER_BULK, CARRIER_DAMPING)
    assert re.search(rf"{CARRIER_DAMPING_TOL * 100:.0f} ?%", PARTS[r.mpn]["description"])


def sense(way: int) -> str:
    """From power.inc's ipri to trips.inc's, so that its 9 A trip acts at peak_sum()'s threshold: the sum at no slope.
    High: a comparator there after the filter, late by the rest of the sum's delay; trips.inc then sees 20 A. Low: the
    threshold moved; trips.inc's own delay is shorter than the sum's least, which lowers the current, the worse way."""
    if way == 0:
        return "Vsense ipri isense 0"
    trips = netlist.read(TRIPS)
    threshold = peak_sum(trips, 0.0, way, False)
    if way < 0:
        return f"Vsense ipri isense {threshold - 9:.6g}"
    return late_trip(*high_trip(trips))


def high_trip(trips) -> tuple[float, float]:
    """The 9 A trip at its highest: its threshold, A, and how much later than trips.inc's it acts, s."""
    threshold = peak_sum(trips, 0.0, 1, False)
    late = (peak_sum(trips, SLOWEST, 1, False) - threshold) / (SLOWEST * 1e6) - MODEL_FILTER - MODEL_STEP
    assert late > 0
    return threshold, late


def ring_recorded(leakage: float, corner: str, network: str, phase: float, blanking: str) -> float | None:
    """The recorded highest instant of a known-open case, A; None for a case that must be inside the window."""
    return RING_RECORDED.get((leakage, corner, network, phase), (None, None))[BLANKINGS.index(blanking)]


def ring_open(leakage: float, corner: str) -> str:
    rings = [a for (l, c, *_), pair in RING_RECORDED.items() if (l, c) == (leakage, corner) for a in pair if a]
    return RING_OPEN.format(parts=RING_PARTS[corner], leakage=leakage, which=RING_LEAKAGES[leakage],
                            rings=f"{min(rings):.2f}-{max(rings):.2f}", over=max(rings) - TRIP_9A[SLOWEST][1],
                            closes=RING_CLOSES[corner])


def ring_cases() -> list:
    cases = []
    for leakage in LEAKAGES:
        for corner in TRIP_CORNERS:
            for network in NETWORKS:
                for phase, name in ((0.0, "at_a_pulse"), (0.5, "in_a_pulse")):
                    for blanking in BLANKINGS:
                        case, marks = (leakage, corner, network, phase, blanking), []
                        if ring_recorded(*case):
                            marks = [pytest.mark.xfail(strict=True, raises=KnownOpen, reason=ring_open(leakage, corner))]
                        cases.append(pytest.param(*case, marks=marks,
                                                  id=f"{leakage}uH-{corner}-{network}-{name}-{blanking}"))
    return cases


@pytest.mark.parametrize("leakage,corner,network,phase,blanking", ring_cases())
def test_vin_returning_meets_the_9a_trip(leakage, corner, network, phase, blanking):
    """tests/test_power_stage.py's per-pulse case, MID empty, with 10V up and the gate already commanded for the longest
    on-time the limit allows, 4.9 µs in 5 µs, while VIN steps from 0 to 29.4 V at VIN_RISE_MAX. A pulse ends on the 9 A
    trip or on the on-time limit, whichever comes first; those the trip ends must end inside the window, and no instant
    of any pulse may pass its top. T1 and the trip are at TRIP_CORNERS, T1's leakage at
    LEAKAGES, the blanking at both its ends, the rest nominal.

    peak_sum() gives the current as the drive ends on a clean ramp, 7.64-9.62 A, and the first tripped pulse here agrees
    (9.62 A at the high corner). The highest instant is another thing: in later pulses the secondary's snubber and
    capacitance, seen through T1, add a ring on top of the current already there, early in the pulse."""
    at = STEP_AT + phase * PERIOD
    inductance, way = TRIP_CORNERS[corner]
    lsh = " lsh=1p" if way > 0 else ""          # peak_sum() leaves R401's inductance out at its high end
    assert way > 0 or L_SHUNT == 1e-9, "power.inc's lsh"
    circuit = CIRCUIT.format(t1=t1_model(leakage, inductance), sense=sense(way), models=sim.MODELS, at=at,
                             top=at + VIN_MAX / VIN_RISE_MAX, vin=VIN_MAX, network=NETWORKS[network] + lsh,
                             blanking=blanking, width=ON_TIME[1], period=PERIOD)
    r = sim.run("drawn", None, {"lib": sim.MODELS / "options.inc", "subckt": "", "circuit": circuit, "step": "5n",
                                "stop": f"{RUN} uic", "measures": """
meas tran i_pk max i(v.xpow.vpri)
meas tran vin_pk max v(xpow.vf)
set wr_vecnames
set wr_singlescale
wrdata waves.txt i(v.xpow.vpri) v(gate) v(xpow.vf)"""})
    t, i, gate = (r.waves[n] for n in ("time", "i(v.xpow.vpri)", "v(gate)"))
    pulses = [(t >= a) & (t < a + PERIOD) for a in np.arange(1e-6, RUN - PERIOD, PERIOD)]
    peaks = np.array([i[p].max() for p in pulses])
    widths = np.array([np.trapezoid(gate[p], t[p]) for p in pulses])
    ends = []                                   # A, as the trip ends each pulse
    for p, width in zip(pulses, widths):
        if width < TIMED:
            off = t[p][np.flatnonzero(gate[p] >= 0.5)[-1]]
            ends.append(i[(t >= off - TURN_OFF) & (t <= off)].max())
    figures = (f"{leakage} µH {corner} {network} {phase} {blanking}: "
               f"ends {min(ends, default=0):.2f}-{max(ends, default=0):.2f} A, highest instant {peaks.max():.3f} A; "
               f"peaks {peaks.round(2)}, on for {(widths * 1e6).round(2)} µs")
    print(figures)
    sim.note("end_least", min(ends, default=0.0))
    sim.note("end_most", max(ends, default=0.0))
    low, high = TRIP_9A[SLOWEST]
    assert peaks[:int(at / PERIOD) - 1].max() < 0.1, "no current before VIN"
    assert ends and low <= min(ends), figures
    ends_recorded = ENDS_RECORDED.get((leakage, corner, network, phase, blanking))
    if ends_recorded:
        keep(max(ends), ends_recorded, 0.05, figures)
    else:
        assert max(ends) <= high, figures
    recorded = ring_recorded(leakage, corner, network, phase, blanking)
    if recorded:
        keep(peaks.max(), recorded, 0.05, figures)
        if max(peaks.max(), max(ends)) > high:
            raise KnownOpen(figures)
    assert peaks.max() <= high, figures

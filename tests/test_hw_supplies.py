# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module's two supplies, VIN and 10V, which come from two sources: either alone, and either order of arrival and
removal (module design, section 5). What each check proves, and no more:

- 10V alone: nothing made from 10V reaches T1, so T1 carries nothing over. MID is not at 0 V, though: the isolated rails
  feed it to at most 3.30 V through the linear stage. OUT stays under 1 V because the 8 mA sink takes far more than all
  that can be pushed into it (test_ten_volts_alone_leaves_the_output_under_1_v).
- VIN alone, 10V stepping and 10V sagging each miss a worst-case sum: three strict known-open items.
- VIN returning is simulated, with the 9 A trip's threshold, its delay and T1's inductance nominal and at the project's
  own worst corners, each at 0.325 and 0.43 µH of leakage, both modelled: the floor (ideal turns at the least board
  tolerance) and the drawn copper at the worst (tests/hw_common.py). The highest instant, a ring, passes 10.3 A at the
  high corner at either leakage (11.09 A at most), and in five of the eight nominal cases at the floor (10.67 A at
  most): known open. The other nominal cases are inside, the nearest by 0.08 A at the floor and by 0.04 A at 0.43 µH.
  The ring's timing, 165-235 ns into the pulse, was read from waveforms; no test holds it. The current as the drive ends
  is inside 7.5-10.3 A in every case but one, 10.42 A: known open too (ENDS_RECORDED).

The other checks are sums from the module's netlist with every figure at its worst. 10V's rise is in
tests/test_hw_housekeeping_events.py.
"""
import re

import numpy as np
import pytest

import netlist
import sim
import test_hw_board as board
from fit import BARRIER, side
from hw_common import LEAKAGE_FLOOR, LEAKAGES, PARTS, Network, ceramic
from known_open import KnownOpen
from netlist import kind, si
from test_hw_board import keep, total
from test_hw_carrier import SHEET as CARRIER, VIN_MAX, VIN_RISE_MAX, bulk
from test_hw_flyback import UCC_VOH_DROP
from test_hw_housekeeping import LDO_DROP, LDO_EN_ON, SUP_VIT, V10
from test_hw_inlet import RF, one, val
from test_hw_join import MODULE, series
from test_hw_trips_input import (I_LIMIT, L_SHUNT, LDO_MAX, ON_TIME, RISE_SLOWEST, SHEET as TRIPS, SLOWEST, TERMINAL,
                                 TRIP_9A, peak_sum)
from test_mid_loop import CARRIER_BULK, CARRIER_DAMPING, CARRIER_DAMPING_TOL, carrier_input
from test_power_stage import BLANKINGS, MODEL_FILTER, late_trip, t1_model

MADE_FROM_10V = ("10V", "3V3P", "VCLK")     # 10V and what the module's two TPS70933 make of it
# BSC070N10NS5, Infineon Rev 2.3, p. 4: Crss 28 pF at most, given at VDS 50 V only; VGS(th) 2.2 V at least, 25 °C.
# Diagram 11 (p. 8, typical) has Crss rising to 45 pF at 30 V, 140 pF at 10 V and 510 pF at 0 V, so over the range
# that VIN crosses 28 pF is not the largest: the sum in test_vin_alone_cannot_lift_the_gate is on the kind side.
CRSS, VTH_MIN = 28e-12, 2.2
# UCC27517A, TI SLUSBQ0C p. 6: VOFF, the falling UVLO threshold, 3.45 V at least, -40 to 140 °C; under it the output is
# held low whatever the inputs (p. 12)
UCC27517A_VOFF_MIN = 3.45
LDO_DROP_150 = (1.4, 150e-3)     # V, A: the TPS70933's dropout at most at 150 mA (SBVS186H p. 5); LDO_DROP: 50 mA
VGS_SPECIFIED = 6.0     # V: BSC070N10NS5 Rev 2.3 p. 4: RDS(on) is given at VGS 10 V and 6 V (10.2 mOhm at most, 20 A)

# Known open (channel design, section 12). Each figure is a sum, so its test fails if a part change makes it worse, or
# cures it.
LIFT_RECORDED = 1.5654      # V on the gate
LIFT_OPEN = ("known open: with 10V at 0 V and VIN rising at 5.5 V/µs, the MOSFET's reverse-transfer capacitance lifts "
             "its gate to 1.57 V against 1.10 V, half the lowest threshold. The unpowered driver's output diode to 10V "
             "probably clamps the gate, but its datasheet does not say so. A fix must meet the charge over VIN's whole "
             "rise, where the capacitance is larger, and not only this static sum: an estimate from the typical curve, "
             "that no test holds, peaks at 1.64 V, and at 2.83 V with the curve scaled by 1.75; scaled, 1 kOhm at the "
             "gate still gives 1.17 V and 470 Ohm 0.74 V (channel design, section 12)")
VCLK_RECORDED = 7.277e-6    # s/V
VCLK_OPEN = ("known open: when 10V steps, U606's 500 mA into VCLK's least capacitance, 3.64 µF, raises VCLK at 7.3 "
             "µs/V. The TPS3809 (U609) gives RESET low during power-up only for 15 µs/V or slower. 3.9 µF more on VCLK "
             "at its least would close it. A 10 µF 50 V 1210 part in C625's place would give about 15.3 µs/V, 2% of "
             "margin: that is on the capacitor's typical bias curve less an allowance, not a datasheet bound, and no "
             "test holds it. If RESET is released at once, the bridge starts inside its flux and current limits "
             "(test_an_unheld_power_up_stays_inside_the_limits); a RESET that toggles during the rise is not covered "
             "(channel design, section 12)")
SAG_RECORDED = 3.45         # V on 10V
SAG_OPEN = ("known open: as 10V sags, nothing stops the gate until the driver's lockout, 3.45 V at the least, but the "
            "MOSFET's on-resistance is given down to a 6 V gate only, 6.13 V on 10V with the driver's drop. A "
            "supervisor on 10V that stops the gate between 6.13 and 9.7 V would close it (channel design, section 12)")


@pytest.fixture(scope="module")
def nl():
    return netlist.read(MODULE)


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


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=LIFT_OPEN)
def test_vin_alone_cannot_lift_the_gate(nl):
    """10V at 0 V, VIN rising as fast as the carrier's surge case gives. The driver has no supply, so its datasheet
    promises nothing of its output, and only R404 holds the gate, to the source and through R401 to GNDP. The current
    through the MOSFET's reverse-transfer capacitance, all of it in that resistance, lifts the gate by less than half
    the lowest threshold."""
    q = nl.one("BSC070N10NS5")
    gate, source = nl.on(q, "G"), nl.on(q, "S")
    shunt = nl.one("RLP25FEGR010")
    assert {shunt.pins["1"], shunt.pins["4"]} == {source, nl.name("GNDP")}
    ohms = val(one(nl, gate, source)) * (1 + RF) + si(shunt.value, "Ω") + TERMINAL
    volts = CRSS * VIN_RISE_MAX * ohms
    figures = f"{CRSS * VIN_RISE_MAX * 1e6:.0f} µA x {ohms / 1e3:.2f} kOhm = {volts:.2f} V against {VTH_MIN / 2:.2f} V"
    sim.note("gate_lift", volts)
    keep(volts, LIFT_RECORDED, 5e-4, figures)
    if volts >= VTH_MIN / 2:
        raise KnownOpen(figures)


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


MID_FED = 3.295             # V, MID at the most with 10V alone: backfeed()'s solution, within 5 mV. The MID watcher's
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


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=VCLK_OPEN)
def test_a_10v_step_cannot_outrun_the_clock_supervisor(nl):
    """test_3v3p_rises_no_faster_than_the_supervisor_is_given_for's sum, for VCLK: 10V steps, and U606's largest current
    limit goes into VCLK's least capacitance, each part less its tolerance, DC bias and temperature. (VCLK's loads,
    which slow the rise, are left out.) The rise must be 15 µs/V or slower for U609 to give RESET low during it."""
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
    keep(rise, VCLK_RECORDED, 5e-9, figures)
    if rise < RISE_SLOWEST:
        raise KnownOpen(figures)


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


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=SAG_OPEN)
def test_a_sagging_10v_never_leaves_the_gate_half_driven(nl):
    """The lowest 10V at which the gate can still run is at or above the lowest gate voltage that the MOSFET's
    on-resistance is given at, plus the driver's drop. Two things stop the gate as 10V falls: the driver's own lockout,
    and U314, which clears RUN once 3V3P is under its threshold (3V3P is never above 10V). Nothing else on the module
    reads 10V: its ICs are the two drivers and two regulators, and its resistors only divide it for the regulators'
    EN."""
    v10 = nl.name("10V")
    parts = [p for p in on(nl, [v10]) if kind(p) != "C"]
    assert sorted(p.mpn[:9] for p in parts if kind(p) != "R") == ["TPS70933D", "TPS70933D", "UCC27517A", "UCC27524A"], \
        "a new part reads 10V: revisit this known-open item"
    enables = {nl.on(nl.parts[u], "EN") for u in ("U103", "U606")}
    assert {n for p in parts if kind(p) == "R" for n in p.pins.values()} == {v10} | enables
    stops = max(UCC27517A_VOFF_MIN, SUP_VIT[0])
    needed = VGS_SPECIFIED + UCC_VOH_DROP
    assert needed <= V10[0], "10V in its range drives the gate fully"
    figures = f"the gate runs down to {stops:.2f} V on 10V against {VGS_SPECIFIED} + {UCC_VOH_DROP} = {needed:.2f} V"
    sim.note("gate_stops", stops)
    keep(stops, SAG_RECORDED, 1e-9, figures)
    if stops < needed:
        raise KnownOpen(figures)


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

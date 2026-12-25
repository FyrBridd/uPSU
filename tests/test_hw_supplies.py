# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module's two supplies, VIN and 10V, which come from two sources: either alone, and either order of arrival and
removal (module design, section 5). The gate stays off, or does no harm, and MID and the output are not fed.

The sums read the module's netlist and take every figure at its worst. The last test simulates the power stage and its
trips. 10V's rise is in tests/test_hw_housekeeping_events.py.
"""
import re

import numpy as np
import pytest

import netlist
import sim
from fit import BARRIER, side
from hw_common import PARTS
from netlist import kind, si
from test_hw_board import total
from test_hw_carrier import SHEET as CARRIER, VIN_MAX, VIN_RISE_MAX, bulk
from test_hw_housekeeping import LDO_DROP, LDO_EN_ON, SUP_VIT
from test_hw_inlet import RF, one, val
from test_hw_join import MODULE, series
from test_hw_trips_input import ON_TIME, TERMINAL, TRIP_9A, SLOWEST
from test_mid_loop import CARRIER_BULK, CARRIER_DAMPING, CARRIER_DAMPING_TOL, carrier_input
from test_power_stage import BLANKINGS

MADE_FROM_10V = ("10V", "3V3P", "VCLK")     # 10V and what the module's two TPS70933 make of it
# BSC070N10NS5, Infineon Rev 2.3, p. 4: Crss 28 pF at most, given at VDS 50 V only; VGS(th) 2.2 V at least, 25 °C.
# Diagram 11 (p. 8, typical) has Crss rising to 45 pF at 30 V, 140 pF at 10 V and 510 pF at 0 V, so over the range
# that VIN crosses 28 pF is not the largest: the sum in test_vin_alone_cannot_lift_the_gate is on the kind side.
CRSS, VTH_MIN = 28e-12, 2.2
# UCC27517A, TI SLUSBQ0C p. 6: VOFF, the falling UVLO threshold, 3.45 V at least, -40 to 140 °C; under it the output is
# held low whatever the inputs (p. 12)
UCC27517A_VOFF_MIN = 3.45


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
    assert volts < VTH_MIN / 2, figures


def test_ten_volts_alone_switches_nothing(nl):
    """VIN at 0 V. Only the barrier's parts have pins on both sides; of the fitted ones the isolator passes signals, its
    isolated side fed from 3V3, so power crosses in T1 and T2 alone. MID is on T1's side of that. T1's primary, and all
    it reaches through two-pin parts, meets only VIN's capacitors, the clamp and the MOSFET's drain: nothing made from
    10V. So GATE_DRV may run, but T1 has nothing to carry over, and what feeds the isolated side comes through T2."""
    sides = side(nl)
    across = {p.ref for p in nl.parts.values() if {sides.get(n) for n in p.pins.values()} >= {"input", "isolated"}}
    assert across == set(BARRIER)
    assert {r for r in across if not nl.parts[r].dnp} == {"T401", "T601", "U501"}
    iso = nl.parts["U501"]
    powered = {net for pin, net in iso.pins.items() if nl.types[iso.ref, pin].startswith("power")}
    assert powered == {nl.name(n) for n in ("3V3P", "GNDP", "3V3", "COM")}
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


# ------------------------------------------------------------------------------------------------- the order of leaving


def test_10v_leaving_first_stops_the_gate_before_the_logic_fails(nl):
    """10V falls, VIN stays at 29.4 V. The gate driver's lockout, at its lowest falling threshold, acts while 3V3P is
    still over the highest threshold of the supervisor that clears RUN. 3V3P is 10V less the regulator's dropout:
    0.65 V at most at 50 mA, in proportion to the current (TPS709, SBVS186H p. 12), at 3V3P's largest load. A capacitor
    on 3V3P only holds it higher."""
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
    dropout = LDO_DROP[0] * total("3V3P") / LDO_DROP[1]
    needed = SUP_VIT[1] + dropout
    figures = f"off at {UCC27517A_VOFF_MIN} V; the supervisor at {SUP_VIT[1]} + {dropout:.3f} = {needed:.3f} V"
    sim.note("margin", UCC27517A_VOFF_MIN - needed)
    assert UCC27517A_VOFF_MIN > needed, figures


# ------------------------------------------------------------------------------------------------------ VIN returning

PERIOD = 5e-6                   # s: firmware's 200 kHz
TIMED = 4.5e-6                  # s: trips.inc's on-time limit is 4.6 µs; a shorter pulse was ended by the trip
RUN = 200e-6                    # s
STEP_AT = 21e-6                 # s: a gate pulse begins here
NETWORKS = {"base": "", "carrier": carrier_input("small")}
CIRCUIT = """
.include {models}/t1.inc
.include {models}/power.inc
.include {models}/trips.inc
* simulation/models/source.inc's bench supply, below its limit, its level a step
Vs a 0 PWL(0 0 {at} 0 {top} {vin})
Rs a c 0.03
Dout c vin dstep
.model dstep d is=1e-9 n=0.1 rs=1m
Xpow vin 0 mid com gate sr zero ipri vsw power vin0=0 mid0=0 {network}
Xtr mid out com ipri 0 vsw thr gin srin rst gate sr kill tripped trips tblank={blanking}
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


@pytest.mark.parametrize("blanking", BLANKINGS)
@pytest.mark.parametrize("phase", [0.0, 0.5], ids=["at_a_pulse", "in_a_pulse"])
@pytest.mark.parametrize("network", NETWORKS)
def test_vin_returning_meets_the_9a_trip(network, phase, blanking):
    """tests/test_power_stage.py's per-pulse case, MID empty, with 10V up and the gate already commanded for the longest
    on-time the limit allows, 4.9 µs in 5 µs, while VIN steps from 0 to 29.4 V at VIN_RISE_MAX. A pulse ends on the 9 A
    trip or on the on-time limit, whichever comes first. Every pulse's peak is under the window's top; those that reach
    the trip end inside the window."""
    at = STEP_AT + phase * PERIOD
    circuit = CIRCUIT.format(models=sim.MODELS, at=at, top=at + VIN_MAX / VIN_RISE_MAX, vin=VIN_MAX,
                             network=NETWORKS[network], blanking=blanking, width=ON_TIME[1], period=PERIOD)
    r = sim.run("drawn", None, {"lib": sim.MODELS / "options.inc", "subckt": "", "circuit": circuit, "step": "5n",
                                "stop": f"{RUN} uic", "measures": """
meas tran i_pk max i(v.xpow.vpri)
meas tran vin_pk max v(xpow.vf)
set wr_vecnames
set wr_singlescale
wrdata waves.txt i(v.xpow.vpri) v(gate) v(xpow.vf)"""})
    t, i = r.waves["time"], r.waves["i(v.xpow.vpri)"]
    pulses = [(t >= a) & (t < a + PERIOD) for a in np.arange(1e-6, RUN - PERIOD, PERIOD)]
    peaks = np.array([i[p].max() for p in pulses])
    widths = np.array([np.trapezoid(r.waves["v(gate)"][p], t[p]) for p in pulses])
    tripped = peaks[widths < TIMED]
    figures = f"{network} {phase} {blanking}: peaks {peaks.round(2)} A, on for {(widths * 1e6).round(2)} µs, {r.meas}"
    print(figures)
    sim.note("trip_least", tripped.min(initial=np.inf))
    low, high = TRIP_9A[SLOWEST]
    assert peaks[:int(at / PERIOD) - 1].max() < 0.1, "no current before VIN"
    assert peaks.max() <= high, figures
    assert len(tripped) and tripped.min() >= low, figures

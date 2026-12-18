# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The flyback sheet: T1, the primary MOSFET and its driver, the rectifier and its driver, the clamp, the snubber,
the MID capacitors, the bleed and the ripple filter (design section 4.3).

Every check reads the fitted parts from the sheet's netlist. Datasheet figures carry their source and page.
tests/test_hw_flyback_bleed.py simulates the bleed's time limiter.
"""
import math
import pathlib
import re

import pytest

import kicad
import netlist
from netlist import kind, si
from test_hw_input import PARTS, other, span

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "flyback.kicad_sch"
PORTS = ["GATE_DRV", "ISENSE", "RECT_DRV", "VSW", "MID", "MID_F", "+9V3", "+5V", "3V3", "COM", "BLEED_CMD"]

VIN_MIN, VIN_MAX = 4.5, 29.4    # V (design section 2)
MID_V = 32.0                    # V, MID as regulated (design section 4.3)
N = 10 / 6                      # T1's turns ratio, secondary to primary (design section 4.3)
# Rails, worst case: 10V (input sheet), +9V3 as the rectifier's driver must take it (housekeeping, brief), +5V and
# 3V3 (housekeeping.py: LT3032-5 4.83-5.17 V, TPS560430X 3.248-3.377 V).
V10 = (9.7, 10.3)
V9V3 = (7.5, 10.2)
V5 = (4.83, 5.17)
V3V3 = (3.248, 3.377)
# Highest voltages the power stage reaches, the limits of tests/test_power_stage.py: drain 80 V, VSW 120 V.
DRAIN_PEAK, VSW_PEAK = 80.0, 120.0
MID_MAX = 35.5                  # V, the highest MID the output trips allow (Task 13: MID 34.5-35.5 V)

# Ceramic capacitors' DC bias: Samsung CL32A106KBJNNNE, product page data (typical, 25 °C): 42.81% of the value
# left at 29.4 V and 38.78% at 32 V. X5R: ±15% from -55 to 85 °C (Samsung specification p. 2). Tolerance 10%.
DC_BIAS = {"CL32A106KBJNNNE": {29.4: 0.4281, 32.0: 0.3878}}
X5R_TEMP = 0.85
# What design sections 4.1 and 4.3 ask the ceramics to leave
CERAMIC_LEFT = {"VIN": (29.4, 15e-6), "MID": (32.0, 12e-6), "MID_F": (32.0, 22e-6)}

# BSC093N15NS5, Infineon Rev 2.2, p. 3: RDS(on) at most 9.3 mOhm at VGS 10 V and 10.5 mOhm at 8 V, 25 °C; no
# maximum is given below 8 V. p. 6, Diagram 6 (typical, 25 °C, low current): about 7.8 mOhm at 10 V, 8.7 at 8 V,
# 10.3 at 7 V. p. 3: VGS(th) at most 4.6 V.
SR_RDS_MAX = {10.0: 9.3e-3, 8.0: 10.5e-3}
SR_RDS_TYP = {7.0: 10.3e-3, 8.0: 8.7e-3, 10.0: 7.8e-3}
SR_VTH_MAX = 4.6
# UCC27517A, TI SLUSBQ0C p. 6: VOH at most 130 mV below VDD at 10 mA with VDD 4.5 V (90 mV at 12 V)
UCC_VOH_DROP = 0.13
# The simulation's MOSFET (simulation/models/power.inc, subckt fet): exp(-13.8155 + 18.4207) A/V when fully on
MODEL_RDS = 1 / math.exp(-13.8155 + 18.4207)

# CRGP2512, TE 9-1773463-9 (03/2018) p. 5, single impulse (50 pulses a minute apart, less than 1% shift): about
# 30 W for 0.25 s, read from the chart for 2512 between its 110 W at 10 ms and 17 W at 1 s.
BLEED_PULSE_W, BLEED_PULSE_S = 30.0, 0.25
BLEED_NEED_W = 22.0             # design section 4.3
SNUB_LOSS = 0.9                 # W in the snubber resistor at 29.4 V in (brief; tests/test_power_stage.py)

# Absolute or recommended maxima: UCC27517A VDD 18 V recommended (SLUSBQ0C p. 5); TLV3201 5.5 V (SBOS561C p. 4);
# gate to source ±20 V for all three MOSFETs (BSC070N10NS5 p. 3, BSC093N15NS5 p. 3, NTMFS5C628NL/D p. 1).
UCC_VDD_MAX, TLV_VCC_MAX, VGS_MAX = 18.0, 5.5, 20.0
PULL_DOWN_MAX = 100e3           # pins.md: BLEED_CMD needs a pull-down of 100 kOhm at most


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def resistors(nl, a: str, b: str) -> list:
    return [p for p in nl.between(a, b) if kind(p) == "R"]


def drivers(nl) -> list:
    """(driver, MOSFET) for the primary and the rectifier: each driver's output reaches its MOSFET's gate."""
    pairs = []
    for fet in (nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5")):
        gate = nl.on(fet, "G")
        found = [u for u in nl.parts.values() if u.mpn.startswith("UCC27517A")
                 and any(kind(r) == "R" for r in nl.between(nl.on(u, "OUT"), gate))]
        assert len(found) == 1, f"{fet.ref}: drivers {[u.ref for u in found]}"
        pairs.append((found[0], fet))
    return pairs


def test_references_are_4xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+4\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports():
    """Alone, the sheet has no parent for its ports; KiCad reports nothing else, except that ISENSE's port meets
    only R401 here, and that T1's footprint is not drawn yet (it is made with the board: NO_FOOTPRINT_YET in
    tests/test_hw_parts.py). That exception ends by itself once the footprint exists."""
    found = kicad.erc(SHEET)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == sorted(PORTS)
    t1 = ROOT / "hardware" / "lib" / "upsu.pretty" / "T1_E32-6-20.kicad_mod"
    known = [(v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m]
    expected = [("isolated_pin_label", "/: Hierarchical Label 'ISENSE'")]
    if not t1.exists():
        expected.append(("footprint_link_issues", "/: Symbol T401 [T1]"))
    assert sorted(known) == sorted(expected)


def test_values_are_those_of_section_4_3(nl):
    t1, prim, rect = nl.one("T1"), nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5")
    assert nl.on(t1, "P2") == nl.on(prim, "D")
    assert nl.on(t1, "S1") == nl.on(rect, "D") == nl.name("VSW")
    assert nl.on(rect, "S") == nl.name("COM")
    # 10 mOhm in the source, 3 W, with separate sense pads: 1 and 4 carry the current, 2 is ISENSE
    shunt = nl.one("RLP25FEGR010")
    assert si(shunt.value) == pytest.approx(10e-3) and float(PARTS[shunt.mpn]["max_w"]) >= 3
    assert shunt.pins["1"] == nl.on(prim, "S") and shunt.pins["4"] == nl.name("GNDP")
    assert shunt.pins["2"] == nl.name("ISENSE") and shunt.pins["3"] == nl.name("GNDP")
    # clamp: drain, ES1D, SMCJ20A, SMCJ20A, VIN, all forward from the drain
    es1d = nl.one("ES1D")
    assert es1d.pins["2"] == nl.on(prim, "D")
    tvs = [p for p in nl.parts.values() if p.mpn == "SMCJ20A"]
    assert len(tvs) == 2
    first = [p for p in tvs if p.pins["1"] == es1d.pins["1"]]
    assert len(first) == 1
    second = [p for p in tvs if p is not first[0]][0]
    assert second.pins["1"] == first[0].pins["2"] and second.pins["2"] == nl.name("VIN")
    # snubber: 68 Ohm and 680 pF in series from VSW to COM
    cap = [p for p in nl.parts.values() if kind(p) == "C" and nl.name("VSW") in p.pins.values()]
    assert len(cap) == 1 and si(cap[0].value, "F") == pytest.approx(680e-12)
    middle = other(nl, cap[0], "VSW")
    assert [si(r.value, "Ω") for r in resistors(nl, middle, "COM")] == [68]
    # MID: three EEHZA1H101P, + on MID
    hybrid = [p for p in nl.parts.values() if p.mpn == "EEHZA1H101P"]
    assert len(hybrid) == 3
    assert all(p.pins["1"] == nl.name("MID") and p.pins["2"] == nl.name("COM") for p in hybrid)
    # bleed: 47 Ohm from MID through the switch to COM
    bleed, switch = nl.one("CRGP2512F47R"), nl.one("NTMFS5C628NL")
    assert si(bleed.value, "Ω") == 47 and other(nl, bleed, "MID") == nl.on(switch, "D")
    assert nl.on(switch, "S") == nl.name("COM")
    # ripple filter: 1 µH with 100 Ohm across, MID to MID_F; 47 µF in series with 0.2 Ohm on MID_F
    coil = nl.one("FNR5020S1R0MT")
    assert si(coil.value, "H") == pytest.approx(1e-6)
    assert sorted(coil.pins.values()) == sorted([nl.name("MID"), nl.name("MID_F")])
    assert [si(r.value, "Ω") for r in resistors(nl, "MID", "MID_F")] == [100]
    damped = nl.one("EEHZC1H470P")
    assert damped.pins["1"] == nl.name("MID_F")
    assert [si(r.value, "Ω") for r in resistors(nl, damped.pins["2"], "COM")] == [pytest.approx(0.2)]


def test_t1_polarity_blocks_the_rectifier_while_the_primary_conducts(nl):
    """T1's dots are at P1 and S1: while P1 is above P2, S1 is n times that above S2 (simulation/models/t1.inc).
    With the primary on, P1 is at VIN and P2 near 0, so S1, the rectifier's drain, sits at MID + n x VIN above COM,
    its source: the body diode, from source to drain, is reversed and the rectifier blocks."""
    assert "On-time: V(s1,s2) = n * V(p1,p2)." in (ROOT / "simulation" / "models" / "t1.inc").read_text()
    t1, rect, link = nl.one("T1"), nl.one("BSC093N15NS5"), nl.one("SolderJumper")
    assert sorted(link.pins.values()) == sorted([nl.name("VIN"), nl.on(t1, "P1")])
    assert nl.on(t1, "S2") == nl.name("MID") and nl.on(t1, "S1") == nl.on(rect, "D")
    assert nl.on(rect, "S") == nl.name("COM")
    for vin in (VIN_MIN, VIN_MAX):
        p1_to_p2 = vin
        drain_to_source = MID_V + N * p1_to_p2
        assert drain_to_source > 0


def test_t1_primary_link_is_an_open_solder_jumper(nl):
    link = nl.one("SolderJumper")
    assert link.symbol == "Jumper:SolderJumper_2_Open" and "_Open_" in link.footprint and not link.dnp


def test_capacitor_ratings(nl):
    """On VIN, MID and MID_F: 50 V. On T1's drains (the primary drain and VSW): C0G, 200 V or more."""
    for net in ("VIN", "MID", "MID_F"):
        caps = [p for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()]
        assert caps
        for p in caps:
            assert float(PARTS[p.mpn]["max_v"]) >= 50, f"{p.ref} on {net}"
    prim = nl.one("BSC070N10NS5")
    for net in (nl.on(prim, "D"), nl.name("VSW")):
        for p in (p for p in nl.parts.values() if kind(p) == "C" and net in p.pins.values()):
            d = PARTS[p.mpn]["description"]
            assert re.search(r"\b(C0G|NP0)\b", d) and float(PARTS[p.mpn]["max_v"]) >= 200, p.ref


def ceramic_left(nl, net: str, volts: float) -> float:
    """The ceramics from net to COM or GNDP: their least value, left at volts and at the worst temperature."""
    total = 0.0
    for p in nl.parts.values():
        if kind(p) == "C" and nl.name(net) in p.pins.values() and p.mpn in DC_BIAS:
            assert other(nl, p, net) in (nl.name("COM"), nl.name("GNDP"))
            total += span(p)[0] * DC_BIAS[p.mpn][volts] * X5R_TEMP
    return total


@pytest.mark.parametrize("net", CERAMIC_LEFT)
def test_ceramics_leave_what_the_design_asks(nl, net):
    volts, least = CERAMIC_LEFT[net]
    assert ceramic_left(nl, net, volts) >= least


def test_snubber_resistor_is_rated_2_w(nl):
    cap = [p for p in nl.parts.values() if kind(p) == "C" and nl.name("VSW") in p.pins.values()][0]
    (r,) = resistors(nl, other(nl, cap, "VSW"), "COM")
    rating = float(PARTS[r.mpn]["max_w"])
    assert rating >= 2 and rating >= 2 * SNUB_LOSS


def test_drivers_inputs_and_gates_have_their_resistors(nl):
    """Each driver's input has a resistor to the driver's ground, IN- is held there, its output reaches the gate
    through a gate resistor, and each MOSFET's gate has a resistor to its own source. So with a supply absent
    or rising every gate sits off."""
    for driver, fet in drivers(nl):
        ground = nl.on(driver, "GND")
        assert nl.on(driver, "IN-") == ground
        assert resistors(nl, nl.on(driver, "IN+"), ground), f"{driver.ref} IN+"
        assert len(resistors(nl, nl.on(driver, "OUT"), nl.on(fet, "G"))) == 1
        assert resistors(nl, nl.on(fet, "G"), nl.on(fet, "S")), f"{fet.ref} gate"
    switch = nl.one("NTMFS5C628NL")
    assert resistors(nl, nl.on(switch, "G"), nl.on(switch, "S"))
    comparators = [u for u in nl.parts.values() if u.mpn.startswith("TLV3201")
                   and len(resistors(nl, nl.on(u, "OUT"), nl.on(switch, "G"))) == 1]
    assert len(comparators) == 1


def test_drivers_run_from_their_rails_with_decoupling(nl):
    """Primary driver on 10V and GNDP, the rectifier's on +9V3 and COM; each with 100 nF and 1 µF
    (SLUSBQ0C p. 20: a 0.1 µF ceramic close to VDD and a larger one beside it)."""
    supplies = {"BSC070N10NS5": ("10V", "GNDP"), "BSC093N15NS5": ("+9V3", "COM")}
    for driver, fet in drivers(nl):
        vdd, gnd = supplies[fet.mpn]
        assert nl.on(driver, "VDD") == nl.name(vdd) and nl.on(driver, "GND") == nl.name(gnd)
        caps = sorted(si(p.value, "F") for p in nl.between(vdd, gnd) if kind(p) == "C")
        assert 100e-9 in caps and any(c >= 1e-6 for c in caps), f"{driver.ref}: {caps}"


def test_bleed_cmd_has_its_pull_down(nl):
    found = resistors(nl, "BLEED_CMD", "COM")
    assert len(found) == 1 and span(found[0])[1] <= PULL_DOWN_MAX * 1.01


def test_rectifier_on_resistance_at_its_lowest_gate_drive(nl):
    """+9V3 at its least, 7.5 V, less the driver's drop: 7.37 V on the gate. The datasheet gives no maximum below
    8 V: its nearest is 10.5 mOhm at 8 V, p. 3. Scaled by the typical curve (p. 6, Diagram 6) from 8 V down to
    7.37 V, between 8.7 mOhm at 8 V and 10.3 mOhm at 7 V, the maximum would be about 11.7 mOhm at 25 °C. The
    simulation's MOSFET is 10 mOhm: below both (a concern in the task report)."""
    (driver, fet), = [(d, f) for d, f in drivers(nl) if f.mpn == "BSC093N15NS5"]
    assert nl.on(driver, "VDD") == nl.name("+9V3")
    gate = V9V3[0] - UCC_VOH_DROP
    assert gate == pytest.approx(7.37)
    assert SR_VTH_MAX < gate < min(SR_RDS_MAX)
    typical = SR_RDS_TYP[7.0] + (SR_RDS_TYP[8.0] - SR_RDS_TYP[7.0]) * (gate - 7.0)
    estimate = SR_RDS_MAX[8.0] * typical / SR_RDS_TYP[8.0]
    assert estimate == pytest.approx(11.7e-3, abs=0.1e-3)
    assert MODEL_RDS == pytest.approx(10e-3, rel=1e-3)
    assert MODEL_RDS < SR_RDS_MAX[8.0] < estimate


def test_bleed_resistor_takes_its_pulse(nl):
    """22 W for 250 ms: the datasheet's single impulse chart allows about 30 W. At the highest MID the output
    trips allow, 35.5 V, it takes 26.8 W."""
    bleed = nl.one("CRGP2512F47R")
    hottest = MID_MAX ** 2 / span(bleed)[0]
    assert BLEED_PULSE_W >= BLEED_NEED_W and BLEED_PULSE_W >= hottest and BLEED_PULSE_S >= 0.25


def test_voltage_ratings(nl):
    prim, rect, switch = nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5"), nl.one("NTMFS5C628NL")
    assert float(PARTS[prim.mpn]["max_v"]) >= DRAIN_PEAK
    assert float(PARTS[rect.mpn]["max_v"]) >= VSW_PEAK
    assert float(PARTS[switch.mpn]["max_v"]) >= MID_MAX
    assert float(PARTS[nl.one("ES1D").mpn]["max_v"]) >= DRAIN_PEAK
    # gates: the driver's or comparator's supply at most
    assert max(V10[1], V9V3[1], V5[1]) <= VGS_MAX
    assert max(V10[1], V9V3[1]) <= UCC_VDD_MAX
    for u in (p for p in nl.parts.values() if p.mpn.startswith("TLV3201")):
        assert nl.on(u, "VCC") in (nl.name("+5V"), nl.name("3V3")) and V5[1] <= TLV_VCC_MAX
    # every capacitor on a rail of this sheet is rated for it
    for net, volts in (("10V", V10[1]), ("+9V3", V9V3[1]), ("+5V", V5[1]), ("3V3", V3V3[1])):
        for p in (p for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()):
            assert float(PARTS[p.mpn]["max_v"]) >= volts, p.ref

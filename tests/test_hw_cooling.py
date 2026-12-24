# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The base board's cooling sheet, parked in hardware/base/: the fan's switch and the thermostat, from the old primary
sheet (hardware/base/README.md). "The Nucleo" is the primary controller, which the base board will carry.

The netlist checks find each block by its wiring and do every sum from the drawn values at its worst. Datasheets:
BAS116 (Nexperia, 5 August 2020); AO3416 (AOS Rev 5); TMP709 SBOS583B.
"""
import math
import re

import pytest

import erc
import kicad
import netlist
from netlist import kind
from test_hw_inlet import DECOUPLING, DT, NUC_3V3, PULL_MAX, RF, caps, one, val
from test_hw_input import PARTS, ROOT, V3V3B

SHEET = ROOT / "hardware" / "base" / "cooling.kicad_sch"
PORTS = ["FAN", "FAN_TEMP", "3V3B", "NUC_3V3"]
RT = 0.001 + 25e-6 * DT                     # RT0603BRD: 0.1%, 25 ppm/K
V10 = (9.72, 10.28)                         # hardware/base/draw/input.py: LM51581 with 1% resistors
# BAS116 (Nexperia, 5 August 2020): pins 1 A, 2 n.c., 3 K (p. 1); IF 215 mA (p. 2); VF at most 0.9 V at 1 mA and
# 1.25 V at 150 mA, 25 °C (p. 3; it falls when hot); IR at most 80 nA at 75 V, 150 °C (p. 3), so at most that here
BAS116_VF_1MA, BAS116_VF_150MA, BAS116_IR = 0.9, 1.25, 80e-9
BAS116_VF_COLD = BAS116_VF_1MA + 0.05       # at 0 °C: about 2 mV/K more than at 25 °C (Fig. 2, p. 3)
# The fan's MOSFET by MPN: (the least VGS its on-resistance is specified at, VGS(th) at most, VDS, gate leakage).
# AO3416 (AOS Rev 5): RDS(on) at most 34 mOhm at VGS 1.8 V, VGS(th) 0.4-1.1 V, IGSS ±10 µA at ±8 V (p. 2);
# VDS 20 V (p. 1). AO3400A (AOS Rev 3): 48 mOhm at VGS 2.5 V, VGS(th) at most 1.45 V, 100 nA (p. 2); 30 V (p. 1).
FAN_FETS = {"AO3416": (1.8, 1.1, 20.0, 10e-6), "AO3400A": (2.5, 1.45, 30.0, 100e-9)}
D205_VF = 0.53                              # PMEG6020ER at 2 A (cooling.py), the fan's turn-off kick above 10V
# TMP709 SBOS583B: RSET(kOhm) = 0.0012 T^2 - 0.9308 T + 96.147 (p. 9); ±3 °C from 60 to 100 °C (p. 5);
# HYST to VCC gives 10 °C (p. 9); OT leaks at most 1 µA (p. 5); ICC at most 55 µA (p. 5)
TMP709_ACCURACY = 3.0
AMBIENT_MAX = 55.0                          # °C, the brief


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def diode(nl, mpn: str, anode: str, cathode: str):
    """The diode of that mpn from anode to cathode; a BAS116 has A on pin 1 and K on pin 3, a Device:D K on 1."""
    found = []
    for p in nl.parts.values():
        if not p.mpn.startswith(mpn):
            continue
        a, k = (p.pins.get("1"), p.pins.get("3")) if p.mpn.startswith("BAS116") else (p.pins["2"], p.pins["1"])
        if (a, k) == (nl.name(anode), nl.name(cathode)):
            found.append(p)
    assert len(found) == 1, f"{mpn} {anode} to {cathode}: {[p.ref for p in found]}"
    return found[0]


# ----------------------------------------------------------------------------------------------- the sheet


def test_references_are_2xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+2\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_ports_and_global_labels():
    """10V and GNDP are global labels, as on the input sheet; every other net that leaves is a port."""
    text = SHEET.read_text()
    assert set(re.findall(r'\(global_label "([^"]+)"', text)) == {"10V", "GNDP"}
    assert set(re.findall(r'\(hierarchical_label "([^"]+)"', text)) == set(PORTS)
    assert set(re.findall(r'\(lib_id "power:([^"]+)"', text)) == set()


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. NUC_3V3 meets one pin here, R211's, which KiCad calls isolated.
    KiCad reports nothing else. Power pins on a supply that another
    sheet drives, or that has no regulator yet, are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} == set(PORTS)
    rest = [(v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m]
    assert rest == [("isolated_pin_label", "/: Hierarchical Label 'NUC_3V3'")]


def test_fan_and_fan_temp_have_test_points(nl):
    for net in ("FAN", "FAN_TEMP"):
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


# ----------------------------------------------------------------------------------------------- fan and thermostat


def test_fan_runs_unless_the_nucleo_turns_it_off(nl):
    """J: pin 1 on 10V, pin 2 on the MOSFET's drain, with a PMEG6020ER across the fan. FAN drives the gate through
    a resistor, and is pulled up through a resistor and a BAS116 from 3V3B. With the Nucleo missing the gate sits at
    3.234 V less the BAS116's 0.95 V (0 °C) less the gate's leakage through both resistors; that, and the Nucleo's
    3.0 V less its leakage through one, must reach the VGS at which the MOSFET's on-resistance is specified."""
    fets = [p for p in nl.parts.values()
            if p.symbol.startswith("Transistor_FET:") and p.pins.get("3") == nl.name("FAN_D")]
    assert len(fets) == 1
    q = fets[0]
    vgs, vth, vds, igss = next(v for m, v in FAN_FETS.items() if q.mpn.startswith(m))
    assert nl.on(q, "S") == nl.name("GNDP")
    gate, drain = nl.on(q, "G"), nl.on(q, "D")
    one(nl, "FAN", gate)
    fan = [p for p in nl.parts.values() if p.mpn.startswith("B2B-XH")]
    assert len(fan) == 1 and (fan[0].pins["1"], fan[0].pins["2"]) == (nl.name("10V"), drain)
    diode(nl, "PMEG6020ER", drain, "10V")
    feed = diode(nl, "BAS116", "3V3B", nl.name("FAN_PU"))
    up, series = one(nl, feed.pins["3"], "FAN"), one(nl, "FAN", gate)
    assert val(up) <= PULL_MAX
    alone = V3V3B[0] - BAS116_VF_COLD - igss * (val(up) + val(series)) * (1 + RF)
    driven = NUC_3V3[0] - igss * val(series) * (1 + RF)
    assert min(alone, driven) >= vgs, f"gate {alone:.2f} V without the Nucleo, {driven:.2f} V with it; RDS at {vgs} V"
    assert vth < vgs
    assert V10[1] + D205_VF <= vds * 0.8


def tmp709_trip(rset_ohms: float) -> float:
    k = rset_ohms / 1e3
    return (0.9308 - math.sqrt(0.9308 ** 2 - 4 * 0.0012 * (96.147 - k))) / (2 * 0.0012)


def test_thermostat_is_read_by_the_controller(nl):
    """A TMP709 on 3V3B: SET to GNDP through 44.2 kOhm 0.1% trips at 60.5 °C (57.5-63.5 °C), above the 55 °C
    ambient; HYST to VCC: 10 °C. OT is FAN_TEMP, pulled up to the Nucleo's own 3.3 V so that it cannot feed an
    unpowered 3V3B. The controller reads it; the thermostat does not switch the fan itself (design section 12)."""
    u = nl.one("TMP709")
    assert nl.on(u, "VCC") == nl.name("3V3B") == nl.on(u, "HYST")
    assert nl.on(u, "GND") == nl.name("GNDP")
    assert DECOUPLING in caps(nl, "3V3B", "GNDP")
    rset = one(nl, nl.on(u, "SET"), "GNDP")
    lo, hi = sorted(tmp709_trip(val(rset) * (1 + s * RT)) for s in (-1, 1))
    assert lo - TMP709_ACCURACY > AMBIENT_MAX and hi + TMP709_ACCURACY <= 70.0, f"{lo:.1f}-{hi:.1f} °C"
    assert nl.on(u, "~{OT}") == nl.name("FAN_TEMP")
    assert val(one(nl, "FAN_TEMP", "NUC_3V3")) <= PULL_MAX
    assert not [p for p in nl.between("FAN_TEMP", "3V3B") if kind(p) == "R"]


def test_supply_loads(nl):
    """For the base board's 3.3 V regulator: 3V3B feeds the TMP709 (55 µA) and the fan's pull-up while FAN is low
    ((3.3 - 0.3) / 10 kOhm). 10V feeds the fan."""
    pu = one(nl, "FAN_PU", "FAN")
    assert V3V3B[1] / (val(pu) * (1 - RF)) <= 0.5e-3

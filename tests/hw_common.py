# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Helpers and figures that the tests of the module's, the carrier's and the base board's sheets share. The helpers
read a netlist (hardware/tools/netlist.py) and the parts library, whatever sheet it came from.
"""
import csv
import pathlib
import re

import netlist
from netlist import kind, si

ROOT = pathlib.Path(__file__).resolve().parent.parent
with open(ROOT / "hardware" / "lib" / "parts.csv", newline="") as f:
    PARTS = {row["mpn"]: row for row in csv.DictReader(f)}

# The 10 V converter's overshoot: the LM51581's FB rising, at most, times its set level (TI SNVSBZ7 p. 8)
OVP = 1.13
FLYBACK_CERAMIC_V = 50.0        # the 10 µF ceramics on VIN on the flyback sheet (design section 4.1)
# The flyback's input ripple at full load. Worst input is 20 V at 1.5 A (tests/test_power_stage.py, open loop): the
# primary's current is 3.76 A RMS on 2.63 A mean, so its ripple is sqrt(3.76² - 2.63²) = 2.68 A RMS.
FLYBACK_RIPPLE_RMS = 2.68


def tol(part) -> float:
    """The tolerance in parts.csv's description, such as "1%"."""
    m = re.search(r"(\d+(?:\.\d+)?) ?%", PARTS[part.mpn]["description"])
    assert m, f"{part.ref} ({part.mpn}): no tolerance in parts.csv"
    return float(m[1]) / 100


def span(part) -> tuple[float, float]:
    """Smallest and largest value of a resistor or capacitor."""
    value, t = si(part.value, netlist.UNITS[kind(part)]), tol(part)
    return value * (1 - t), value * (1 + t)


def only(parts: list, letter: str):
    """The one part of the kind (R, C or L) in the list."""
    found = [p for p in parts if kind(p) == letter]
    assert len(found) == 1, f"{len(found)} of kind {letter}: {[p.ref for p in parts]}"
    return found[0]


def other(nl, part, net: str) -> str:
    """The net on a two-pin part's other pin."""
    nets = list(part.pins.values())
    assert len(nets) == 2 and nl.name(net) in nets, f"{part.ref} is not on {net}"
    nets.remove(nl.name(net))
    return nets[0]


def refs(nl, net: str) -> set[str]:
    return {ref for ref, _ in nl.net(net)}


# ------------------------------------------------------------------------------------------------- the isolated rails

V3V3_MAX, V9V3_MIN = 3.377, 7.5


def raw_rails(loads: dict[str, float], lt3032_gnd: float, buck_efficiency: float) -> dict[str, float]:
    """The current T2's rectified rails give, from +9V3 at its least: straight, the LT3032's positive side and its
    ground current, and the buck's input; from -9V3: the LT3032's negative side and ground current."""
    buck = V3V3_MAX * loads["3V3"] / buck_efficiency / V9V3_MIN
    return {"+9V3": loads["+9V3"] + loads["+5V"] + lt3032_gnd + buck, "-9V3": loads["-9V3"] + loads["-5V"] + lt3032_gnd}


def check_rail(rail: str, loads: dict[str, float], simulated: dict[str, float], buck_efficiency: float) -> None:
    """The rail's loads, in A, against those tests/test_hw_housekeeping_rails.py runs housekeeping at, where it checks
    the regulators, the driver and T2; the raw rails' floor at those loads is known open there. On a raw rail, what T2
    and its rectifiers see is the sum: straight, through the LT3032 and through the buck."""
    if rail in ("+9V3", "-9V3"):
        gnd = simulated["LT3032_GND"]
        loads, simulated = (raw_rails(x, gnd, buck_efficiency) for x in (loads, {**simulated, "-9V3": 0.0}))
    assert loads[rail] <= simulated[rail], f"{rail}: {loads[rail] * 1e3:.2f} mA against {simulated[rail] * 1e3:.2f} mA"

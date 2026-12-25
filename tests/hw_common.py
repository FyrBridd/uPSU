# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Helpers and figures that the tests of the module's, the carrier's and the base board's sheets share. The helpers
read a netlist (hardware/tools/netlist.py) and the parts library, whatever sheet it came from.
"""
import csv
import pathlib
import re

import numpy as np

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


# -------------------------------------------------------------------------------- a value made of several resistors

# Temperature coefficient by order code, in ppm/K, the first that fits. RT0603 (Yageo, 0.1%): the letter after BR.
# UNI-ROYAL's 0603WAF (series sheet V.3 of 12 February 2019, p. 6): 100 above 10 Ohm; its 10 Ohm part is taken at the
# 400 of its JLCPCB listing (200 in the series sheet). The rest by their listings.
PPM_PER_K = (("RT0603BRB", 10), ("RT0603BRD", 25), ("RT0603BRE", 50), ("0603WAF100J", 400), ("0603WAF", 100),
             ("RC0603FR-0710ML", 100), ("1206W4F2102", 100), ("1206W4F1652", 100))
DT = 65.0                       # K: the board from 25 °C to 90 °C, its hottest


def spread(part) -> float:
    """How far a resistor may be from its value: the tolerance and the drift over DT of the part fitted."""
    ppm = next((v for k, v in PPM_PER_K if part.mpn.startswith(k)), None)
    assert ppm is not None, f"{part.ref} ({part.mpn}): give its temperature coefficient in PPM_PER_K"
    return tol(part) + ppm * 1e-6 * DT


class Network:
    """The fitted resistors that make one value between two nets: one part, or several in series or parallel through
    nets that meet nothing else (a test point apart)."""

    def __init__(self, nl, a: str, b: str):
        self.a, self.b = nl.name(a), nl.name(b)
        fitted = {r: p for r, p in nl.parts.items() if not p.dnp and p.symbol != "Connector:TestPoint"}
        joined = {}
        for p in fitted.values():
            for net in p.pins.values():
                joined.setdefault(net, set()).add(p.ref)

        def inner(net):
            return net not in (self.a, self.b) and all(kind(fitted[r]) == "R" and len(set(fitted[r].pins.values())) == 2
                                                       for r in joined[net])
        self.parts, seen = [], set()
        for ref in sorted(joined.get(self.a, ())):
            if ref in seen or kind(fitted[ref]) != "R":
                continue
            group, ends, todo = set(), set(), [ref]
            while todo:
                r = todo.pop()
                if r in group:
                    continue
                group.add(r)
                for net in fitted[r].pins.values():
                    if inner(net):
                        todo += joined[net]
                    else:
                        ends.add(net)
            seen |= group
            if ends == {self.a, self.b}:
                self.parts += [fitted[r] for r in sorted(group)]

    @property
    def refs(self) -> list[str]:
        return [p.ref for p in self.parts]

    def ohms(self, factor=lambda part: 1.0) -> float:
        """The value with each part at its own value times factor(part)."""
        assert self.parts, f"no resistor makes {self.a} to {self.b}"
        nets = sorted({n for p in self.parts for n in p.pins.values()} - {self.b})
        g = np.zeros((len(nets), len(nets)))
        for p in self.parts:
            x, y = p.pins.values()
            s = 1 / (si(p.value, "Ω") * factor(p))
            for m, n in ((x, y), (y, x)):
                if m in nets:
                    g[nets.index(m), nets.index(m)] += s
                    if n in nets:
                        g[nets.index(m), nets.index(n)] -= s
        amps = np.zeros(len(nets))
        amps[nets.index(self.a)] = 1.0
        return round(float(np.linalg.solve(g, amps)[nets.index(self.a)]), 9)

    @property
    def least(self) -> float:
        return self.ohms(lambda p: 1 - spread(p))

    @property
    def most(self) -> float:
        return self.ohms(lambda p: 1 + spread(p))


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

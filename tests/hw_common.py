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
# T1's leakage, µH, both ends modelled and T1 still to be measured. The two are not a matching pair:
# - LEAKAGE_FLOOR: ideal turns at the least board tolerance, simulation/planar.py (tests/test_planar.py ties it). The
#   2026-12-24 study puts the drawn copper above ideal turns, and gives no low-tolerance figure for the drawn copper.
# - 0.43: the drawn copper at the worst board tolerance, by the study (module design, section 8); t1.inc's own.
# The high end is the worst for the clamp and the efficiency at full power; the floor is for the primary's peaks.
LEAKAGE_FLOOR = 0.325
LEAKAGES = (LEAKAGE_FLOOR, 0.43)
# The flyback's input ripple at full load. Its worst input is 20 V at 1.5 A, and it is highest at LEAKAGE_FLOOR: the
# primary's current is 3.7701 A RMS with the MID watcher's rest current, and the source gives 2.645 A on average
# (tests/test_power_stage.py holds both). So at most sqrt(3.771² - 2.64²) = 2.69 A RMS.
FLYBACK_IPRI_RMS, FLYBACK_IIN_MEAN = 3.771, 2.64
FLYBACK_RIPPLE_RMS = (FLYBACK_IPRI_RMS ** 2 - FLYBACK_IIN_MEAN ** 2) ** 0.5
# R405, the rectifier's snubber, at full load from 29.4 V: 0.938 W at LEAKAGE_FLOOR, 0.913 W at 0.43 µH
SNUBBER_W = 0.94
# The primary clamp's heat at full load from 20 V, its worst input, at 0.43 µH, simulated: tests/test_power_stage.py
# holds it both ways, so that what rests on it is redone when it moves
CLAMP_W = 1.776
# The primary clamp's two SMCJ20A, D402 and D403, are in series, so they share its heat as their voltages. Breakdown at
# 1 mA and 25 °C, V: Littelfuse SMCJ series, revised 11/20/15, p. 2. It gives no tighter bound for two parts together.
# CLAMP_SHARE is the most one part can take of what the two take: 24.5 / (24.5 + 22.2) = 0.525
SMCJ20A_VBR = (22.2, 24.5)
CLAMP_SHARE = SMCJ20A_VBR[1] / sum(SMCJ20A_VBR)

# The least gate period (protection gaps design 5.1), from the trips_input sheet's sums, which
# tests/test_hw_trips_input.py::test_hw_common_holds_the_drawn_least_period keeps equal to the drawn sheet. Each is
# (least, most), s: the least time between two accepted rises of the gate signal, and the most after an accepted rise
# until the next is sure to be accepted. Without the test jumper, and with it.
# The least is a bound: every part at the datasheet limit that makes it short, and nothing at all where a datasheet
# gives only a typical figure or none: no delay for the comparators and the switch (the 3 ns and 1 ns that other sums
# of that sheet assume are not in it), and no capacitance on the ramp but its capacitor's own (not the switch's 10 pF,
# typical in SCDS410D p. 7, nor the comparators' inputs, nor the layout). No gate train reaches the MOSFET faster.
# The most is a sum and no bound: each part's greatest delay and tolerance from its datasheet, but the switch's
# typical 10 pF on the ramp and nothing for the comparators' inputs or the layout. Each pF more on the ramp makes it
# about 2.05 ns longer. READY_STRAY_LEFT, F, is what that sum can carry beyond the 10 pF before it reaches the 4.85 µs
# by which the ramp must be ready (READY_BY): a figure of the same test's sum, not a limit and not a datasheet's. The
# simulations, measured from the gate signal's rise and with a step between the grounds, are ready later than the sum
# (tests/test_hw_trips_input.py::test_the_ramp_is_ready_within_4_85_us), so they have less of it left.
LEAST_PERIOD = (4.0986e-6, 4.7802e-6)
LEAST_PERIOD_TEST = (9.6566e-6, 10.6178e-6)
READY_STRAY_LEFT = 34.0e-12
# The most the least period's logic adds to the gate's own delay, s: (to its rise, to its fall)
GATE_PATH_ADDED = (22.0e-9, 6.2e-9)
# MID's fastest rise over any 100 µs, V/s, without and with the test jumper: the longest pulses at LEAST_PERIOD's and
# LEAST_PERIOD_TEST's least, from an empty MID. Simulated, and no bound: the trip at its nominal 9 A (13 A), T1 at 20 µH,
# MID's 312 µF in the model (less than MID_LEAST). tests/test_power_stage.py::test_mid_rises_no_faster_than_recorded
# keeps it within 5%. MID rises fastest while it is low; over 33 V it is about half as fast (8.8e3, in a trial run)
MID_RISE_MAX = {False: 17.7e3, True: 18.7e3}
# V/s: the same over 35.6 V, where the MID watcher acts, at the corner that charges MID fastest
# (test_mid_rises_slower_over_35_6_v_than_from_empty holds it)
MID_RISE_LEVEL = {False: 9.18e3, True: 8.81e3}
# The MID watcher (protection gaps design, section 6), from the drawn board's sums, which
# tests/test_hw_watcher.py::test_hw_common_holds_the_drawn_watcher keeps equal to them.
# WATCH_LEVEL: (least, most) V on MID at which it acts. WATCH_DELAY: s, the most from MID at that level to the last
# instant the gate is on. Most of it is an estimate of the shunt reference's speed from a typical
# plot, and no bound. WATCH_RELEASE: V, the lowest MID at which the watcher lets go: the least level, which has no
# hysteresis taken off it, because the circuit has none by design. WATCH_REST: A from MID at 32 V, at the most.
WATCH_LEVEL = (35.70, 38.29)
WATCH_DELAY = 205.0e-6
WATCH_RELEASE = 35.70
WATCH_REST = 0.740e-3
# s: the shunt reference's part of WATCH_DELAY, and the pass marks for it on the first board, without and with the test
# jumper: with a response that long MID stays under 40 V at every corner simulated, with 0.08 V to spare
# (tests/test_power_stage.py::test_mid_stays_under_40_v_at_the_references_pass_mark)
WATCH_REFERENCE = 192.0e-6
WATCH_MARKS = {False: 180e-6, True: 190e-6}
# MID's and MID_F's capacitance at its least, F: tests/test_hw_board.py's mid_least(), which keeps it
MID_LEAST = 316e-6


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


# --------------------------------------------------------------- a value made of several resistors or capacitors

# Temperature coefficient by order code, in ppm/K, the first that fits. RT0603 (Yageo, 0.1%): the letter after BR.
# UNI-ROYAL's 0603WAF (series sheet V.3 of 12 February 2019, p. 6): 100 above 10 Ohm; its 10 Ohm part is taken at the
# 400 of its JLCPCB listing (200 in the series sheet). The rest by their listings. C0G capacitors: Yageo's CC0603 NP0.
PPM_PER_K = (("RT0603BRB", 10), ("RT0603BRD", 25), ("RT0603BRE", 50), ("0603WAF100J", 400), ("0603WAF", 100),
             ("RC0603FR-0710ML", 100), ("1206W4F2102", 100), ("1206W4F1652", 100),
             ("CC0603FRNPO", 30), ("CC0603JRNPO", 30))
DT = 65.0                       # K: the board from 25 °C to 90 °C, its hottest


def spread(part) -> float:
    """How far a resistor or a C0G capacitor may be from its value: the fitted part's tolerance and drift over DT."""
    ppm = next((v for k, v in PPM_PER_K if part.mpn.startswith(k)), None)
    assert ppm is not None, f"{part.ref} ({part.mpn}): give its temperature coefficient in PPM_PER_K"
    return tol(part) + ppm * 1e-6 * DT


# X5R and X7R lose capacitance under DC. No maker here gives a limit for it, only a typical curve at 25 °C: Samsung's
# product pages (product.samsungsem.com/mlcc, "typical data for design reference only", read 2026-12-26), as (V, the
# part of the 0 V value left). To that is added an allowance of our own: 5 points of the value where the curve is the
# fitted part's, 10 where it is an equivalent part's, because the fitted part's maker (FH, Yageo) publishes none.
BIAS = {
    "CL32A106KBJNNNE": (0.05, ((0, 1.0), (2.5, 1.0), (5, 0.987), (5.5, 0.977), (10.3, 0.868), (20, 0.619), (30, 0.418),
                               (35.5, 0.335))),
    "CL10A105KB8NNNC": (0.05, ((0, 1.0), (1.25, 0.981), (2.5, 0.893), (3.3, 0.816), (5, 0.655), (5.5, 0.613),
                               (10.3, 0.341), (20, 0.153), (30, 0.093))),
    "CL10B474KA8NNNC": (0.05, ((0, 1.0), (3.3, 1.0), (5, 0.961), (10.3, 0.792), (20, 0.494))),
    "1206B475K500NT": (0.10, ((0, 1.0), (3.3, 0.999), (5, 0.967), (5.5, 0.956), (10.3, 0.838), (20, 0.585),
                              (30, 0.392), (35.5, 0.316))),                     # Samsung CL31B475KBHNNN's
    "CC0603KRX7R9BB104": (0.10, ((0, 1.0), (5, 1.0), (5.5, 0.999), (10.3, 0.951), (20, 0.811), (30, 0.646),
                                 (35.5, 0.556))),                               # Samsung CL10B104KB8NNN's
}
CLASS_2_DRIFT = 0.15            # X5R and X7R: at most ±15% over their temperature range


def ceramic(part, volts: float) -> tuple[float, float]:
    """The least and the most of an X5R or X7R capacitor's value left with volts across it, as factors. Least: its
    tolerance, its curve in BIAS less the allowance, and 15% for temperature. Most: its tolerance and 15%, no bias."""
    allowance, curve = BIAS[part.mpn]
    assert 0 <= volts <= curve[-1][0], f"{part.ref}: {volts} V is outside its curve"
    left = float(np.interp(volts, *zip(*curve))) - allowance
    return (1 - tol(part)) * left * (1 - CLASS_2_DRIFT), (1 + tol(part)) * (1 + CLASS_2_DRIFT)


SCHMITT_GATES = {"1": "7", "3": "5", "6": "2"}      # SN74LVC3G17: 1A-1Y, 2A-2Y, 3A-3Y (SCES470F p. 3)


def mid_filter(nl) -> tuple:
    """The inlet's path from MID_OVER_N to MID_OK, read from the inlet's netlist or the module's: (the series resistor,
    the capacitor to GNDP, the Schmitt buffer, its input pin, its output pin)."""
    found = [(p, a, y) for p in nl.parts.values() if p.mpn.startswith("SN74LVC3G17")
             for a, y in SCHMITT_GATES.items() if p.pins[y] == nl.name("MID_OK")]
    assert len(found) == 1, "one Schmitt buffer drives MID_OK"
    buf, a, y = found[0]
    return Network(nl, "MID_OVER_N", buf.pins[a]), Network(nl, buf.pins[a], "GNDP", "C"), buf, a, y


class Network:
    """The fitted resistors (or with letter "C" the capacitors) that make one value between two nets: one part, or
    several in series or parallel through nets that meet nothing else (a test point apart)."""

    def __init__(self, nl, a: str, b: str, letter: str = "R"):
        self.a, self.b, self.letter = nl.name(a), nl.name(b), letter
        fitted = {r: p for r, p in nl.parts.items() if not p.dnp and p.symbol != "Connector:TestPoint"}
        joined = {}
        for p in fitted.values():
            for net in p.pins.values():
                joined.setdefault(net, set()).add(p.ref)

        def inner(net):
            return net not in (self.a, self.b) and all(kind(fitted[r]) == letter and len(set(fitted[r].pins.values())) == 2
                                                       for r in joined[net])
        self.parts, seen = [], set()
        for ref in sorted(joined.get(self.a, ())):
            if ref in seen or kind(fitted[ref]) != letter:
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

    def _impedance(self, siemens) -> float:
        """The impedance from a to b, siemens(part) giving each part's admittance."""
        assert self.parts, f"no {'resistor' if self.letter == 'R' else 'capacitor'} makes {self.a} to {self.b}"
        nets = sorted({n for p in self.parts for n in p.pins.values()} - {self.b})
        g = np.zeros((len(nets), len(nets)))
        for p in self.parts:
            x, y = p.pins.values()
            s = siemens(p)
            for m, n in ((x, y), (y, x)):
                if m in nets:
                    g[nets.index(m), nets.index(m)] += s
                    if n in nets:
                        g[nets.index(m), nets.index(n)] -= s
        amps = np.zeros(len(nets))
        amps[nets.index(self.a)] = 1.0
        return float(np.linalg.solve(g, amps)[nets.index(self.a)])

    def ohms(self, factor=lambda part: 1.0) -> float:
        """The resistance with each part at its own value times factor(part)."""
        return round(self._impedance(lambda p: 1 / (si(p.value, "Ω") * factor(p))), 9)

    def farads(self, factor=lambda part: 1.0) -> float:
        """The capacitance with each part at its own value times factor(part)."""
        return 1 / self._impedance(lambda p: si(p.value, "F") * factor(p))

    def value(self, factor=lambda part: 1.0) -> float:
        return self.ohms(factor) if self.letter == "R" else self.farads(factor)

    @property
    def least(self) -> float:
        return self.value(lambda p: 1 - spread(p))

    @property
    def most(self) -> float:
        return self.value(lambda p: 1 + spread(p))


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

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module: board.kicad_sch, with the inlet, the channel and its seven sheets, and the outlet under it, read as one
netlist. What needs the board it plugs into as well is in tests/test_hw_join.py.

Checked here: KiCad's ERC on the whole module; that no circuit the modules can share is on it; every port joins the
sheets that share it; only the barrier's parts join the input side to the isolated side; every fitted part can be
ordered or is fitted by hand; no part runs above 80% of its voltage rating or 60% of its power rating; the shared
supplies carry no more than their sources can give; no supply can be lifted by another through a signal; the parts fit
the module's outline (hardware/tools/fit.py); and bom.csv is the schematic's parts list. The sheets' own tests hold the
detailed sums; this file adds what only the whole module shows, and cites those tests where it takes a figure from
them. Known open cases are marked xfail, strictly.
"""
import collections
import csv
import functools
import itertools
import math
import pathlib
import re

import numpy as np
import pytest

import bom
import connectors
import fit
import kicad
import netlist
import test_hw_housekeeping_rails as rails
from hw_common import BIAS, CLAMP_SHARE, CLAMP_W, SNUBBER_W, Network, ceramic, check_rail, spread, tol
from known_open import KnownOpen, keep
from netlist import kind, si

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = ROOT / "hardware" / "channel"
BOARD = HERE / "board.kicad_sch"
with open(ROOT / "hardware" / "lib" / "parts.csv", newline="") as f:
    PARTS = {row["mpn"]: row for row in csv.DictReader(f)}

# A part's sheet is its reference's hundreds: R112 is on inlet, J1001 on outlet (common.md)
SHEETS = {1: "inlet", 3: "trips_input", 4: "flyback", 5: "link", 6: "housekeeping", 7: "trips_output", 8: "linear",
          9: "control", 10: "outlet"}


@functools.cache
def board_netlist():
    return netlist.read(BOARD)


@pytest.fixture(scope="module")
def nl():
    return board_netlist()


def sheet_of(ref: str) -> str:
    return SHEETS[int(re.sub(r"\D", "", ref)) // 100]


def fitted(nl) -> list:
    return [p for p in nl.parts.values() if not p.dnp]


# ------------------------------------------------------------------------------------------------------------ ERC

# What KiCad still reports on the whole module, each with its reason
WARNINGS = {
    ("ground_pin_not_ground", "/channel/link/: Symbol U501 Pin 9 [GND2, Power input, Line]"):
        "the isolator's GND2 is on COM, the isolated side's ground: a hierarchical net, not a ground symbol, because "
        "the isolated side has no global power symbols (common.md)",
}


def test_erc_reports_no_error_and_only_the_listed_warnings():
    found = kicad.erc(BOARD)
    assert [(v.type, v.description, v.where) for v in found if v.severity == "error"] == []
    assert sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v in found) == sorted(WARNINGS)


# -------------------------------------------------------------------------------------- what the module does not have

# The parts of the circuits that module design section 4 keeps off the module, by the start of their part numbers.
# Four more of those circuits' parts are types the module has uses of its own for: ONLY_FOR below.
SHARED = {
    "LM51581": "10 V converter", "SRF1280": "10 V converter's coupled inductor",
    "LM74700": "reverse protection", "INA237": "input monitor", "ERJ-8BWFR010": "input monitor's sense resistor",
    "SPM6530T": "input filter inductor", "RLP25FEER100": "input bulk capacitor's damping resistor",
    "SMCJ30CA": "input suppressor", "0154005": "fuse", "FCR7350": "input and output sockets",
    "NUCLEO": "primary controller", "TS665CJ": "button", "KT-0603Y": "green and amber indicators",
    "AO3416": "fan driver", "B2B-XH": "fan header", "TMP709": "thermostat", "BWSMA": "coaxial output",
    "KF301": "load step's terminals", "SN74LV1T34": "load step's gate driver", "DC3-2.54": "debug header",
}
# A type that a shared circuit used and the module uses too: the nets that tell the shared use, and what it was
ONLY_FOR = {"EEHZA1H101P": (("VIN", "GNDP"), "input bulk capacitor"),
            "NTMFS5C628NL": (("VIN", "OUT_RTN"), "reverse protection and load step"),
            "PMEG6020ER": (("10V",), "10 V converter's rectifier and the fan's diode"),
            "BAS116": (("10V", "3V3P"), "primary controller's supply and the fan's pull-up")}


def test_no_shared_circuit_is_on_the_module(nl):
    """Module design, section 4, the rows whose "Module" is "No"; and no button, indicator, socket or outside
    connector: J101 and J1001 are the only connectors besides the saturation test's jumper, J103, whose warning light
    is the only LED. Fitted or not: a shared part has no place on the module either way."""
    parts = nl.parts.values()
    assert [(p.ref, p.mpn, why) for p in parts for mpn, why in SHARED.items() if p.mpn.startswith(mpn)] == []
    for mpn, (nets, why) in ONLY_FOR.items():
        shared = {nl.name(n) for n in nets}
        assert [p.ref for p in parts if p.mpn.startswith(mpn) and shared & set(p.pins.values())] == [], why
    connecting = {p.ref for p in parts if p.symbol.startswith("Connector") and p.symbol != "Connector:TestPoint"
                  or re.match(r"J\d", p.ref)}
    assert connecting == {"J101", "J103", "J1001"}
    assert {nl.name("3V3P"), nl.name("TEST_J")} == set(nl.parts["J103"].pins.values()), "the test jumper"
    (light,) = [p for p in parts if p.symbol.startswith("Device:LED")]
    assert nl.name("TEST_J_A") in light.pins.values(), "the jumper's warning light"
    assert [p.ref for p in parts if p.symbol.startswith(("Switch:", "Device:Fuse"))] == []


# ---------------------------------------------------------------------------------------------------- the net table

# Each net between sheets and the sheets it joins: the sheets' ports (hierarchical labels) and the input side's four
# global nets. Where common.md's table differs, the sheets and design section 12 rule (task 16 notes).
NET_TABLE = {
    "GNDP": {"inlet", "trips_input", "flyback", "link", "housekeeping"},
    "VIN": {"inlet", "flyback"},
    "10V": {"inlet", "flyback", "housekeeping"},
    "3V3P": {"inlet", "trips_input", "link"},
    "RUN_SET": {"inlet", "trips_input"},
    "RUN_OFF": {"inlet", "trips_input"},
    "RUN": {"inlet", "trips_input"},
    "BUTTON_N": {"inlet", "trips_input"},
    "TEST_PULSE": {"inlet", "trips_input"},
    "TEST_FITTED": {"inlet", "trips_input"},
    "HK_OFF": {"inlet", "housekeeping"},
    "BOOT0_P": {"inlet", "link"},
    "RX_P": {"inlet", "link"},
    "TX_P": {"inlet", "link"},
    "TRIP_PWM_P": {"inlet", "link"},
    "GATE_DRV": {"trips_input", "flyback"},
    "ISENSE": {"trips_input", "flyback"},
    "ISENSE_RTN": {"trips_input", "flyback"},
    "GATE_P": {"trips_input", "link"},
    "OUTPUT_ENABLE_P": {"trips_input", "link"},
    "COM": {"flyback", "link", "housekeeping", "trips_output", "linear", "control", "outlet"},
    "+9V3": {"flyback", "housekeeping", "trips_output", "linear", "control"},
    "-9V3": {"housekeeping", "control"},
    "+5V": {"flyback", "housekeeping", "trips_output", "linear", "control", "outlet"},
    "-5V": {"housekeeping", "trips_output", "linear", "control"},
    "3V3": {"flyback", "link", "housekeeping", "trips_output", "control", "outlet"},
    "MID": {"flyback", "trips_output", "control"},
    "MID_F": {"flyback", "linear"},
    "VSW": {"flyback", "trips_output", "control"},
    "RECT_DRV": {"flyback", "trips_output"},
    "BLEED_CMD": {"flyback", "control"},
    "GATE_OUT": {"link", "trips_output"},
    "OUTPUT_ENABLE": {"link", "trips_output"},
    "TRIP_PWM": {"link", "trips_output"},
    "BOOT0": {"link", "control"},
    "RX": {"link", "control"},
    "TX": {"link", "control"},
    "GATE_CMD": {"trips_output", "control"},
    "RECT_CMD": {"trips_output", "control"},
    "THR": {"trips_output", "control"},
    "TRIPPED": {"trips_output", "control"},
    "TRIP_RESET": {"trips_output", "control"},
    "KILL": {"trips_output", "linear"},
    "OUT": {"trips_output", "linear", "control", "outlet"},
    "DAC_V": {"linear", "control"},
    "DAC_I": {"linear", "control"},
    "IMON": {"linear", "control"},
    "REG_TEMP": {"linear", "control"},
    "SENSE_SEL": {"linear", "control"},
    "OUT_SENSE": {"linear", "control", "outlet"},
    "OUT_RTN": {"linear", "outlet"},
    "LOAD_STEP": {"control", "outlet"},
    "NRST": {"control", "outlet"},
    "SWCLK": {"control", "outlet"},
    "SWDIO": {"control", "outlet"},
}
GLOBALS = ("GNDP", "VIN", "10V", "3V3P")


def labels(kind_: str) -> dict[str, set]:
    """Each label of the kind on the nine sheets, and the sheets that have it."""
    out = collections.defaultdict(set)
    for name in SHEETS.values():
        for label in re.findall(rf'\({kind_}\s+"([^"]*)"', (HERE / f"{name}.kicad_sch").read_text()):
            out[label].add(name)
    return dict(out)


def test_net_table_is_what_the_sheets_draw():
    assert labels("hierarchical_label") == {n: s for n, s in NET_TABLE.items() if n not in GLOBALS}
    assert labels("global_label") == {n: NET_TABLE[n] for n in GLOBALS}


@pytest.mark.parametrize("net", sorted(NET_TABLE))
def test_each_net_joins_the_sheets_it_names(nl, net):
    assert {sheet_of(ref) for ref, _ in nl.net(net)} == NET_TABLE[net]


def test_channel_and_board_join_sheets_by_wires_not_labels_alone():
    """The top sheets carry no local or global labels: every join between sheet symbols is a wire."""
    for top in ("board", "channel"):
        text = (HERE / f"{top}.kicad_sch").read_text()
        assert not re.search(r"\((label|global_label)\s", text), top
        assert len(re.findall(r"\(wire\s", text)) > 0


# ------------------------------------------------------------------------------------------------------ the barrier

# The barrier's parts and the side of each net: hardware/tools/fit.py, whose floor plan rests on them
BARRIER, groups, side = fit.BARRIER, fit.groups, fit.side


def test_only_the_barrier_parts_join_the_two_sides(nl):
    g = groups(nl, BARRIER)
    assert g[nl.name("GNDP")] != g[nl.name("COM")]
    sides = side(nl)
    loose = [net for net in g if net not in sides and not netlist._short(net).startswith("unconnected-")]
    assert loose == [], "nets on neither side"
    for ref in BARRIER:
        assert {sides.get(net) for net in nl.parts[ref].pins.values()} >= {"input", "isolated"}, ref
    assert nl.parts["C504"].dnp


# ---------------------------------------------------------------------------------------------------- order codes


def test_every_fitted_part_has_an_order_code_or_is_fitted_by_hand(nl):
    for p in fitted(nl):
        row = PARTS.get(p.mpn)
        if p.symbol == "Connector:TestPoint":
            continue        # a pad in the copper
        assert row, f"{p.ref}: {p.mpn!r} is not in parts.csv"
        assert re.fullmatch(r"C\d+", p.lcsc) or row["lcsc"] == "by hand", f"{p.ref}: {p.lcsc!r}"
        assert p.lcsc == row["lcsc"], p.ref


# ------------------------------------------------------------------------------------------------- net voltages

# Each supply and power net, lowest and highest in V, steady state, every tolerance at its worst. A short surge is
# the sheets' own business (tests/test_hw_input_surge.py, the clamp sums in tests/test_hw_flyback.py).
RAILS = {
    "GNDP": (0.0, 0.0), "COM": (0.0, 0.0), "QGND": (0.0, 0.0),
    "VIN": (0.0, 29.4),                 # module design section 5: 4.5-29.4 V at J101
    "10V": (0.0, 10.3),                 # module design section 5: 9.7-10.3 V at J101
    "3V3P": (0.0, 3.4), "VCLK": (0.0, 3.4),         # TPS70933, ±1% (tests/test_hw_housekeeping.py)
    "+9V3": (0.0, 10.2), "-9V3": (-10.2, 0.0),      # design section 12: +9V3 is 7.5-10.2 V
    "+5V": (0.0, 5.15), "-5V": (-5.15, 0.0),        # LT3032-5, ±3% (tests/test_hw_housekeeping.py)
    "3V3": (0.0, 3.4), "VDDA": (0.0, 3.4),          # TPS560430X, 3.248-3.377 V
    "MID": (0.0, 35.5), "MID_F": (0.0, 35.5),       # the highest MID the trips allow (design section 4.3)
    "VAMP": (0.0, 35.5),                            # MID_F or +9V3 through a Schottky
    "OUT": (0.0, 33.25), "OUT_SENSE": (0.0, 33.25),  # the OUT trip at its highest: a battery may hold it there
    "VREF": (0.0, 2.5), "VDAC": (0.0, 5.5),         # REF5025; TLV76701 set for 5.3 V (test_hw_control.py)
}
# Nets that switch or are pumped beyond their neighbours, with their reasons
NODES = {
    # VSW: MID 35.5 V plus 29.4 V in through T1's 10:6 while the primary conducts; the body diode below (design 12)
    "VSW": (-0.7, 35.5 + 29.4 * 10 / 6),
    # Q401's drain: VIN plus the clamp's 48 V (two SMCJ20A and an ES1D, design section 4.3)
    "Q401.D": (0.0, 29.4 + 48.0),
    # T2's secondary, rectified to +9V3 by D601-D604; the pumps for -9V3 swing the other way
    "SEC_A": (-0.6, 10.8), "SEC_B": (-0.6, 10.8), "D605.A": (-10.8, 0.6), "D607.A": (-10.8, 0.6),
    # T2's primary: the bridge driver's outputs and the blocking capacitor's far end
    "U603.OUTA": (0.0, 10.3), "U603.OUTB": (0.0, 10.3), "T601.1": (-10.3, 10.3),
    # TPS560430X: switch node and the bootstrap above it
    "U605.SW": (-0.7, 10.2), "U605.CB": (-0.7, 15.2),
    # J101's signals, whichever way they go: the primary controller runs its pins from its own 3.3 V, 3.6 V at most
    # (UM2397 Table 6, p. 13), and any of them may be set as an output
    **{p.signal: (0.0, 3.6) for p in connectors.read() if p.connector == "inlet" and p.direction in ("in", "out")},
}
# Parts through which a net's level spreads to its neighbours: plain passives, diodes, fuses, jumpers, net ties
SPREAD = re.compile(r"Device:(R|C|L|Fuse|D|D_Schottky|NetTie_2|FerriteBead_Small|R_Shunt|C_Polarized)|"
                    r"Jumper:|Diode:|.*SolderJumper")


def net_of(nl, key: str) -> str:
    """A net given by name, or as REF.PIN with the pin's name or number."""
    if re.fullmatch(r"[A-Z]+\d+\.\w+", key):
        ref, pin = key.split(".")
        return nl.on(nl.parts[ref], pin)
    return nl.name(key)


def levels(nl) -> dict[str, tuple[float, float]]:
    """Each net's lowest and highest level. RAILS and NODES are given. Any other net takes the span of the nets it
    meets through a plain passive, diode, fuse or jumper, and of the supplies of any IC it meets; a net that meets
    only transistors takes the span of their other pins. Spans only grow, so this settles."""
    given = {net_of(nl, k): v for k, v in {**RAILS, **NODES}.items()}
    span = dict(given)
    rails = {nl.name(k) for k in RAILS}
    touching = collections.defaultdict(list)
    for p in nl.parts.values():
        for net in set(p.pins.values()):
            touching[net].append(p)

    def hull(spans):
        spans = [s for s in spans if s]
        return (min(s[0] for s in spans), max(s[1] for s in spans)) if spans else None

    while True:
        changed = False
        for net, parts in touching.items():
            if net in given:
                continue
            found = []
            for p in parts:
                others = [n for n in p.pins.values() if n != net]
                if SPREAD.match(p.symbol):
                    found += [span.get(n) for n in others]
                elif p.ref.startswith("U"):
                    found += [span.get(n) for n in p.pins.values() if n in rails]
            new = hull(found)
            if new and new != span.get(net):
                span[net], changed = new, True
        if changed:
            continue
        for net, parts in touching.items():     # nets that only transistors reach
            if net not in span:
                new = hull([span.get(n) for p in parts if p.ref.startswith("Q") for n in p.pins.values() if n != net])
                if new:
                    span[net], changed = new, True
        if not changed:
            return span


# Parts that join two nets with next to no voltage between them: inductors, beads, fuses, net ties, jumpers
SHORT = re.compile(r"Device:(L|L_Core|FerriteBead|FerriteBead_Small|Fuse|NetTie_2)$|Jumper:|.*SolderJumper|.*NetTie")
# Pins that set their net's level: a part's output, or a pin of a transistor, transformer or socket
DRIVING = ("output", "power_out", "bidirectional", "tri_state", "open_collector", "passive", "free")


def drivers(nl, span) -> dict[str, tuple[float, float]]:
    """The nets whose level is set by a part rather than by the resistors on them, with their spans: RAILS and NODES
    as given, an IC's output within its supplies, anything else as levels() found it."""
    rails = {nl.name(k) for k in RAILS}
    given = {net_of(nl, k): v for k, v in {**RAILS, **NODES}.items()}
    found = dict(given)
    for p in fitted(nl):
        for pin, net in p.pins.items():
            if net in given or net not in span:
                continue
            if re.fullmatch(r"(Q|T|J)\d+", p.ref):
                found[net] = span[net]
            elif p.ref.startswith("U") and nl.types.get((p.ref, pin), "").split("+")[0] in DRIVING:
                own = (min(span[n][0] for n in p.pins.values() if n in rails),
                       max(span[n][1] for n in p.pins.values() if n in rails))
                old = found.get(net)
                found[net] = own if not old else (min(old[0], own[0]), max(old[1], own[1]))
    return found


class DC:
    """Every net's level as the sum of the driven nets' levels through the resistors, capacitors and diodes open
    (a clamp only lowers a level, so leaving it out errs high). A level that is a sum over independent sources is
    at its highest with each source at whichever end raises it, so the bounds found here hold at every corner."""

    def __init__(self, nl):
        self.span = levels(nl)
        self.given = {net_of(nl, k) for k in {**RAILS, **NODES}}
        self.driven = drivers(nl, self.span)
        nets = sorted({n for p in nl.parts.values() for n in p.pins.values()})
        root = {n: n for n in nets}

        def find(n):
            while root[n] != n:
                root[n] = root[root[n]]
                n = root[n]
            return n
        for p in fitted(nl):
            zero = kind(p) == "R" and si(p.value, "Ω") == 0
            ends = set(p.pins.values())
            if (SHORT.match(p.symbol) or zero) and len(ends) == 2 and not ends <= self.given:
                a, b = sorted(ends, key=lambda n: (n not in self.driven, n))
                root[find(b)] = find(a)
        self.node = {n: find(n) for n in nets}
        sources = sorted({self.node[n] for n in self.driven})
        self.resistors = [p for p in fitted(nl) if kind(p) == "R" and len(set(p.pins.values())) == 2
                          and si(p.value, "Ω") > 0]
        unknown = sorted({self.node[n] for p in self.resistors for n in p.pins.values()} - set(sources))
        ui = {n: i for i, n in enumerate(unknown)}
        si_ = {n: i for i, n in enumerate(sources)}
        g = np.zeros((len(unknown), len(unknown)))
        h = np.zeros((len(unknown), len(sources)))
        for r in self.resistors:
            a, b = (self.node[n] for n in r.pins.values())
            if a == b:
                continue
            c = 1 / si(r.value, "Ω")
            for x, y in ((a, b), (b, a)):
                if x in ui:
                    g[ui[x], ui[x]] += c
                    if y in ui:
                        g[ui[x], ui[y]] -= c
                    else:
                        h[ui[x], si_[y]] += c
        # A group of resistors that reaches no driven net floats: its nets keep the span levels() gave them
        floating = np.abs(g).sum(axis=1) == 0
        keep = ~floating
        try:
            k = np.linalg.solve(g[np.ix_(keep, keep)], h[keep])
        except np.linalg.LinAlgError:
            k = np.linalg.lstsq(g[np.ix_(keep, keep)], h[keep], rcond=None)[0]
        self.sources = sources
        self.lo = np.array([self.span_of(n)[0] for n in sources])
        self.hi = np.array([self.span_of(n)[1] for n in sources])
        self.weights = {n: np.eye(len(sources))[si_[n]] for n in sources}
        for n, row in zip(np.array(unknown)[keep], k):
            self.weights[n] = row
        for n in np.array(unknown)[floating]:
            self.weights[n] = None

    def span_of(self, node):
        """A group of nets joined by shorts: a given level rules over the levels() found for the rest."""
        found = [self.driven[n] for n, m in self.node.items() if m == node and n in self.driven]
        given = [self.driven[n] for n, m in self.node.items() if m == node and n in self.given]
        found = given or found
        return (min(f[0] for f in found), max(f[1] for f in found))

    def bounds(self, w) -> tuple[float, float]:
        return float(np.minimum(w * self.lo, w * self.hi).sum()), float(np.maximum(w * self.lo, w * self.hi).sum())

    def level(self, net: str) -> tuple[float, float]:
        node = self.node[net]
        w = self.weights.get(node)
        if w is None:
            return self.span.get(net, (0.0, 0.0))
        lo, hi = self.bounds(w)
        return max(lo, self.span[net][0]), min(hi, self.span[net][1])

    def above(self, a: str, b: str) -> float:
        """The most net a can stand above net b."""
        wa, wb = self.weights.get(self.node[a]), self.weights.get(self.node[b])
        if wa is None or wb is None:
            return self.level(a)[1] - self.level(b)[0]
        return self.bounds(wa - wb)[1]

    def across(self, a: str, b: str) -> float:
        """The most that can stand between two nets, either way round."""
        return max(self.above(a, b), self.above(b, a))


# ------------------------------------------------------------------------------------------------------- ratings

VOLTAGE_SHARE, POWER_SHARE = 0.8, 0.6
R_LOW = 0.99        # a resistor at the low end of its 1%: the most power for a given voltage


@pytest.fixture(scope="module")
def dc(nl):
    return DC(nl)


def rating(p, column: str) -> float | None:
    """max_v or max_w from parts.csv; for a resistor with no max_w, the power its description gives ("100 mW")."""
    row = PARTS.get(p.mpn, {})
    if row.get(column):
        return float(row[column])
    m = re.search(r"(\d+(?:\.\d+)?) (m?)W\b", row.get("description", ""))
    if column == "max_w" and kind(p) == "R" and m:
        return float(m[1]) * (1e-3 if m[2] else 1.0)
    return None


# Pairs of pins an IC's rating is for, where it is not simply across its supplies: (pin a, pin b, the most a may
# stand above b, the most b may stand above a, source). Only the LT3081's differ by way; the rest have one figure
IC_PAIRS = {
    "LT3032": [("INP", "GND", 20.0, 20.0, "LT3032 p. 2: IN+ to GND 20 V"),
               ("GND", "INN", 20.0, 20.0, "IN- to GND -20 V")],
    "LT3081": [("IN", "OUT", 40.0, 40.0, "3081fc p. 2: IN to OUT ±40 V"),
               ("IN", "SET", 40.0, 40.0, "3081fc p. 22: IN withstands ±40 V to OUT and to SET"),
               ("SET", "OUT", 10.0, 10.0, "SET relative to OUT ±10 V (note 6: diodes with 400 Ohm clamp SET to OUT)"),
               ("TEMP", "OUT", 1.0, 40.0, "TEMP relative to OUT 1 V, -40 V"),
               ("ILIM", "OUT", 0.2, 0.2, "ILIM relative to OUT ±0.2 V"),
               ("IMON", "OUT", 1.0, 40.0, "IMON relative to OUT 1 V, -40 V")],
}
# Pins an IC's datasheet says may be left open, and are: no voltage is put on them
LEFT_OPEN = {("LT3081", "ILIM"): "3081fc p. 10: if the programmable current limit is not used, leave ILIM open"}
# ICs on a logic or analogue supply held inside the supply's recommended range: that range is their limit, not
# 80% of the absolute rating (the absolute rating is no working figure for a supply pin)
IC_OPERATING = {
    "STM32G474": (3.6, "DS12288: VDD and VDDA 1.71-3.6 V"),
    "AD7124-4": (3.6, "Rev. D p. 9: AVDD 2.9-3.6 V at full power, IOVDD 1.65-3.6 V"),
    "DAC80502": (5.5, "SLASEL1 p. 5: VDD 2.7-5.5 V"),
}
# Suppressors and clamps work at their breakdown by design; their power is checked below
CLAMPS = {
    "D402": "SMCJ20A in the primary clamp; design section 4.3",
    "D403": "SMCJ20A in the primary clamp; design section 4.3",
    "D702": "BZT52C10, KILL's 10 V clamp (trips_output); its current is limited by the 39.2k from MID",
}
# Parts with no voltage rating in parts.csv, and why none is needed
NO_VOLTAGE_RATING = {
    "FB901": "ferrite bead between 3V3 and VDDA: 3.4 V at most, and next to none across it",
    "JP401": "solder jumper, open as fitted",
    "L401": "ripple filter inductor: its DCR drop and the MID ripple, 50 mV at most",
    "L601": "buck inductor: 10.2 V at most across it",
    "NT901": "net tie",
    "R401": "current resistor: 10.3 A x 10 mOhm = 0.10 V",
    "R801": "ballast: 2 A x 50 mOhm = 0.10 V",
    "T401": "T1, the planar transformer: its insulation is the footprint's (tests/test_hw_t1.py, test_planar.py)",
}
# A worst-case figure where the sum over the nets' bounds is too blunt: (volts, why)
VOLTAGE_FIGURES = {
    "C805": (35.6, "U802's compensation: VO to V_CV, which sits at V_FB at DC: VAMP 35.5 V to V_FB, 0 V or a "
                   "diode's 0.1 V below with OUT reversed"),
    "C807": (35.6, "U804's compensation: IO to I_CI, which sits at I_FB at DC; I_FB is IA's 0 V or more"),
    "C818": (5.3, "SD to SDCOM of U802: 2057f p. 2 holds it within -0.3 to 5.3 V, and p. 22 (Table 2) lets both float "
                  "with the capacitor between them"),
    "C819": (5.3, "as C818, for U803"),
    "C820": (5.3, "as C818, for U804"),
    "Q805": (35.6, "PNP clamp, emitter on VO (35.5 V at most), collector through D802 to V_FB (0 V or a little "
                   "under): VCE 35.6 V at most"),
    "Q806": (35.5, "PNP clamp, emitter on OUT_B (MID_F, 35.5 V, at most), collector through 22k and D803 to VSET "
                   "(DAC_V through 10k, 0 V or more)"),
    "Q807": (35.6, "PNP clamp, emitter on IO, collector through D805 to I_FB (IA's 0 V or more)"),
}
# The LT3081's pins beside OUT. Its tab is REG_OUT, which stands above OUT by the ballast's drop
OUT_CURRENT = 1.5       # A: the channel's highest (design, opening line)
CLAMP_VF = 0.6          # V: SET's clamp diode, as the linear sheet takes it (R802's figure below)


def lifted(nl, dc, net: str, amps: float, high: bool) -> float:
    """A net that only resistors and a current output set: its highest (with the output's current) or lowest
    level, each resistor's far end at its own highest or lowest (DC) and each resistor at the end of its own spread
    (tolerance and drift) that moves the net furthest. Resistors in series, with nothing else at the joint, count as one."""
    parts = [p for p in fitted(nl) if p.symbol != "Connector:TestPoint"]

    def follow(p, start):
        """p, and on through each resistor alone at its far end from start: those resistors, and the net reached."""
        end = next(n for n in p.pins.values() if n != start)
        on = [q for q in parts if q is not p and end in q.pins.values()]
        if end in dc.driven or len(on) != 1 or kind(on[0]) != "R" or len(set(on[0].pins.values())) != 2:
            return [p], end
        rest, last = follow(on[0], end)
        return [p, *rest], last

    ends = [follow(p, net) for p in parts
            if kind(p) == "R" and net in p.pins.values() and len(set(p.pins.values())) == 2]
    far = [(chain, dc.level(n)[1 if high else 0]) for chain, n in ends]
    volts = 0.0
    for _ in range(3):          # each resistor's end by which side of the net its far end is
        r = [sum(si(p.value, "Ω") * (1 - spread(p) if (v > volts) == high else 1 + spread(p)) for p in chain)
             for chain, v in far]
        volts = (amps * high + sum(v / x for (_, v), x in zip(far, r))) / sum(1 / x for x in r)
    return volts


def lt3081_figures(nl, dc, p) -> dict[tuple[str, str], tuple[float, str]]:
    """{(a, b): (the most pin a stands above pin b, how)} for the LT3081's pairs, from the sheet's parts: the DC
    bounds give every pin MID_F's 35.5 V, as the LT3081's supply, which says nothing here."""
    names = nl.names(p)
    by = {names.get(n, n): net for n, net in p.pins.items()}
    (ballast,) = [q for q in fitted(nl) if q.symbol == "Device:R_Shunt" and by["OUT"] in q.pins.values()]
    out_lo = RAILS["OUT"][0]
    out_hi = RAILS["OUT"][1] + OUT_CURRENT * si(ballast.value, "Ω") * (2 - R_LOW)
    (resistor,) = [q for q in fitted(nl) if kind(q) == "R" and by["SET"] in q.pins.values()]
    node = next(n for n in resistor.pins.values() if n != by["SET"])
    r_set = si(resistor.value, "Ω") * R_LOW
    # what lifts SET through the clamp: the resistors that feed the far end of the SET resistor from their highest
    feeds = [q for q in fitted(nl) if kind(q) == "R" and q is not resistor and node in q.pins.values()]
    clamp_up = sum(dc.level(next(n for n in q.pins.values() if n != node))[1] / (si(q.value, "Ω") * R_LOW)
                   for q in feeds)
    # SET's clamp: diodes with 400 Ohm (3081fc p. 4, note 6), which gives no tolerance. Taken exactly; with the drawn
    # R802, OUT-SET reaches 80% at 434 Ohm and 10 V at 598 Ohm, and SET's current 80% of 25 mA at 151 Ohm; it stays
    # under 25 mA even at 0 Ohm (22.0 mA). A larger resistance moves the first, a smaller the second. SET-OUT's
    # 0.887 V and SET-IN's 34.213 V (LT3081_EXCEPTIONS) rest on it too.
    set_amps = (out_hi - CLAMP_VF) / (r_set + 400.0)
    imon = next(a for (k, n), (a, _) in CURRENT_OUTPUTS.items() if p.mpn.startswith(k) and n == "IMON")
    temp = next(a for (k, n), (a, _) in CURRENT_OUTPUTS.items() if p.mpn.startswith(k) and n == "TEMP")
    return {
        ("IN", "OUT"): (dc.level(by["IN"])[1] - out_lo, "MID_F at its highest with the output shorted"),
        ("OUT", "IN"): (out_hi - dc.level(by["IN"])[0], "REG_OUT at its highest with MID lost"),
        ("IN", "SET"): (dc.level(by["IN"])[1] - dc.level(by["SET"])[0], "MID_F at its highest with SET held at COM"),
        # SET stands above OUT by no more than SET-OUT below, and OUT above IN by no more than OUT-IN
        ("SET", "IN"): (out_hi - dc.level(by["IN"])[0] + CLAMP_VF + 400.0 * clamp_up,
                        "REG_OUT at its highest with MID lost, plus SET-OUT"),
        ("SET", "OUT"): (CLAMP_VF + 400.0 * clamp_up, "SET's feeds at their highest into the clamp, OUT at 0 V"),
        ("OUT", "SET"): (out_hi - set_amps * r_set, f"OUT held up with SET held at COM: {set_amps * 1e3:.2f} mA "
                                                    f"through the SET resistor and the clamp's 400 Ohm"),
        ("TEMP", "OUT"): (lifted(nl, dc, by["TEMP"], temp, True) - out_lo, "TEMP's current and its neighbours at "
                                                                            "their highest, OUT at 0 V"),
        ("OUT", "TEMP"): (out_hi - lifted(nl, dc, by["TEMP"], 0.0, False), "REG_OUT at its highest"),
        ("IMON", "OUT"): (lifted(nl, dc, by["IMON"], imon, True) - out_lo, "IMON's current and its neighbours at "
                                                                           "their highest, OUT at 0 V"),
        ("OUT", "IMON"): (out_hi - lifted(nl, dc, by["IMON"], 0.0, False), "REG_OUT at its highest"),
        "SET current": (set_amps, "OUT held up with SET held at COM"),
    }


# Ruling BA: the LT3081's pairs that cannot meet 80% with this part at this output, recorded with their figure,
# which the test holds them to either way: (a, b) -> (volts a stands above b, why)
LT3081_EXCEPTIONS = {
    ("IN", "OUT"): (35.5, "the output shorted while MID is at its highest, 35.5 V (89% of 40 V); firmware lowers MID "
                          "after a short"),
    ("OUT", "IN"): (33.326, "a battery or source holding OUT at the OUT trip's 33.25 V with MID lost, with the "
                            "ballast's drop at 1.5 A (83% of 40 V); the LT3081 takes it, passing under 1 mA "
                            "(3081fc p. 22)"),
    ("IN", "SET"): (35.5, "as IN-OUT: KILL or the amplifiers hold SET at COM while MID is at its highest (89% of "
                          "40 V)"),
    ("SET", "IN"): (34.213, "as OUT-IN, with SET at most SET-OUT's 0.887 V above OUT (86% of 40 V)"),
    ("OUT", "IMON"): (33.326, "IMON, a current into 1k to COM, sits near 0 V while the output is at its highest "
                              "(83% of 40 V)"),
    ("OUT", "TEMP"): (33.326, "TEMP, a current into R811 and R845, 1k each, to COM, as IMON (83% of 40 V)"),
}


def pair_figures(nl, dc, p) -> list[tuple[float, float, str]]:
    """(volts, allowed, "a-b") for each way of each of the IC's pairs in IC_PAIRS."""
    pairs = next((v for k, v in IC_PAIRS.items() if p.mpn.startswith(k)), [])
    names = nl.names(p)
    by = {names.get(n, n): net for n, net in p.pins.items()}
    own = lt3081_figures(nl, dc, p) if p.mpn.startswith("LT3081") else None
    found = []
    for a, b, up, down, _ in pairs:
        if any(p.mpn.startswith(k) and pin in (a, b) for k, pin in LEFT_OPEN):
            assert any(by[x].startswith("unconnected-") for x in (a, b)), f"{p.ref}: LEFT_OPEN, but connected"
            continue
        for x, y, rated_v in ((a, b, up), (b, a, down)):
            volts = own[(x, y)][0] if own else dc.above(by[x], by[y])
            found.append((volts, VOLTAGE_SHARE * rated_v, f"{x}-{y}"))
    return found


def stress(nl, dc, sides, p) -> tuple[float, float | None, str]:
    """(the most voltage the part must stand, what it is allowed, between which pins): drain to source, collector
    to emitter, an IC's own pairs or its supplies, or any two pins of any other part on one side of the barrier.
    Allowed is 80% of the rating, or an IC supply's recommended top (IC_OPERATING); None with no rating. The
    LT3081's named exceptions are left to their own test."""
    names = nl.names(p)
    by = {names.get(n, n): net for n, net in p.pins.items()}
    max_v = rating(p, "max_v")
    allowed = VOLTAGE_SHARE * max_v if max_v else None
    if p.ref.startswith("Q"):
        a, b = ("D", "S") if "D" in by else ("C", "E")
        return dc.across(by[a], by[b]), allowed, f"{a}-{b}"
    pairs = [f for f in pair_figures(nl, dc, p)
             if not (p.mpn.startswith("LT3081") and tuple(f[2].split("-")) in LT3081_EXCEPTIONS)]
    if pairs or any(p.mpn.startswith(k) for k in IC_PAIRS):
        return max(pairs, key=lambda f: f[0] / f[1])
    pins = dict(p.pins)
    if p.ref.startswith("U"):
        rails = {nl.name(k) for k in RAILS}
        pins = {n: net for n, net in pins.items() if net in rails}
        operating = next((v for k, (v, _) in IC_OPERATING.items() if p.mpn.startswith(k)), None)
        allowed = operating or allowed
    best = (0.0, allowed, "")
    for (m, a), (n, b) in itertools.combinations(sorted(pins.items()), 2):
        if sides.get(a) == sides.get(b) and dc.across(a, b) > best[0]:
            best = (dc.across(a, b), allowed, f"{names.get(m, m)}-{names.get(n, n)}")
    return best


def rated(nl):
    """The fitted parts a rating applies to: not test points, which are bare copper."""
    return sorted((p for p in fitted(nl) if p.symbol != "Connector:TestPoint"), key=lambda p: p.ref)


def test_no_part_stands_more_than_80_percent_of_its_voltage_rating(nl, dc):
    """Each part's worst voltage, from the nets' bounds (DC), or from VOLTAGE_FIGURES where those bounds are too
    blunt. A figure stands only while the bounds alone would fail, so none outlives its reason.

    Ruling BB: an integrated circuit's supply pins are held inside the recommended operating range at the rail's
    highest (IC_OPERATING), not to 80% of the absolute maximum; the 80% rule is for the voltage ratings of passives,
    discretes and an IC's signal-pin pairs (IC_PAIRS)."""
    sides, found = side(nl), []
    for p in rated(nl):
        if p.ref in CLAMPS or p.ref in NO_VOLTAGE_RATING:
            continue
        volts, allowed, pins = stress(nl, dc, sides, p)
        if allowed is None:
            found.append(f"{p.ref} ({p.mpn}): no max_v, {volts:.1f} V {pins}")
        elif p.ref in VOLTAGE_FIGURES:
            figure = VOLTAGE_FIGURES[p.ref][0]
            if volts <= allowed:
                found.append(f"{p.ref}: the bounds give {volts:.1f} V, inside {allowed:.1f} V; drop its figure")
            elif figure > allowed:
                found.append(f"{p.ref}: {figure:.1f} V against {allowed:.1f} V")
        elif volts > allowed:
            found.append(f"{p.ref} ({p.mpn}): {volts:.2f} V {pins} against {allowed:.2f} V")
    assert found == []


def test_voltage_lists_name_fitted_parts_and_the_unrated_have_no_rating(nl):
    parts = {p.ref: p for p in rated(nl)}
    for ref in {**CLAMPS, **NO_VOLTAGE_RATING, **VOLTAGE_FIGURES}:
        assert ref in parts, ref
    for ref in NO_VOLTAGE_RATING:
        assert rating(parts[ref], "max_v") is None, f"{ref} has a max_v: check it instead"


def lt3081(nl):
    (p,) = [q for q in fitted(nl) if q.mpn.startswith("LT3081")]
    return p


@pytest.mark.parametrize("pair", sorted(LT3081_EXCEPTIONS), ids="-".join)
def test_lt3081_exceptions_keep_their_figures(nl, dc, pair):
    """Ruling BA: each named exception's figure, exactly, and still over 80% of its rating, so a change either way
    is seen."""
    figure, _ = LT3081_EXCEPTIONS[pair]
    volts, why = lt3081_figures(nl, dc, lt3081(nl))[pair]
    allowed = {f[2]: f[1] for f in pair_figures(nl, dc, lt3081(nl))}["-".join(pair)]
    assert volts == pytest.approx(figure, abs=0.005), f"{'-'.join(pair)}: {volts:.3f} V ({why})"
    assert volts > allowed, f"{'-'.join(pair)}: {volts:.2f} V is inside {allowed:.2f} V: drop the exception"


def test_lt3081_set_pin_current_is_inside_80_percent(nl, dc):
    """3081fc p. 2: SET pin current ±25 mA (note 6: its clamp to OUT)."""
    amps, why = lt3081_figures(nl, dc, lt3081(nl))["SET current"]
    assert amps <= VOLTAGE_SHARE * 25e-3, f"{amps * 1e3:.2f} mA ({why})"


# Power where the nets' DC bounds cannot tell it: transistors, suppressors, resistors in series with a capacitor
# (whose current is AC), and resistors the bounds overstate. (watts, rating if not parts.csv's, why)
# D402's 0.43 µH: T1's drawn copper at the worst board tolerance, modelled in the 2026-12-24 study (module design,
# section 8). A modelled figure, still to be measured on the first board. tests/test_power_stage.py simulates the clamp
# at it: 1.776 W at 20 V in, the most of its three inputs. D402 and D403 are in series, so either may be the one at the
# top of the SMCJ20A's breakdown range with the other at the bottom: 1.776 x 24.5 / (24.5 + 22.2) = 0.932 W (CLAMP_W
# and CLAMP_SHARE, tests/hw_common.py). The whole 1.776 W is taken as theirs, though the clamp's diode, D401, has a
# little.
POWER_FIGURES = {
    "D402": (CLAMP_W * CLAMP_SHARE, None, "the clamp's 1.776 W at T1's 0.43 µH, its modelled worst leakage "
                                          "(tests/test_power_stage.py), at the parts' worst split"),
    "D403": (CLAMP_W * CLAMP_SHARE, None, "as D402: only one of the two can be the worse"),
    "Q401": (1.1, None, "design section 6.1: MOSFETs, gate drive and core 0.5-1.1 W in all, taken whole for each"),
    "Q402": (1.1, None, "as Q401"),
    "Q802": (0.006, None, "holds SET with -5V lost: the SET clamp's 17 mA at most, 20 Ohm"),
    "Q803": (0.94, (150 - 25) / 70.0, "the fail-safe load with 33 V held on OUT and -5V lost: 0.94 W "
                                      "(tests/test_hw_linear.py); rated (150 - 25) °C / 70 K/W on its 6 cm² of copper"),
    "Q804": (0.29, None, "the 8 mA sink: 33.75 V x 8.6 mA (linear sheet)"),
    "Q901": (4e-5, None, "shorts DAC_V while the rails are down: 1.02 mA x 36 mV (control sheet)"),
    "R301": (1.1e-3, None, "carries the share of R401's drop round ISENSE_RTN: 0.103 V at the 10.3 A trip"),
    "R401": (1.07, None, "10.3 A, the trip, taken as RMS: 10.3² x 10.1 mOhm"),
    "R405": (SNUBBER_W, None, "the snubber: 0.938 W at 29.4 V in and T1's leakage floor (tests/test_power_stage.py)"),
    "R409": (0.58, None, "the bleed: 11.9 W pulses inside the repeated-pulse curve's 12.7 W (flyback sheet); "
                         "0.58 W on average over any 10 s"),
    "R425": (0.58, None, "as R409"),
    "R410": (2e-3, None, "the bleed's gate: 3600 pF x 5.17² per cycle, a cycle every 86 µs at the fastest"),
    "R412": (2e-4, None, "across L401: its DCR drop at 2 A and MID's 50 mV ripple (tests/test_power_stage.py)"),
    "R413": (2e-3, None, "in series with C427 on MID_F: MID's ripple, 50 mV peak to peak, into 0.2 Ohm"),
    "R617": (0.125, None, "T2's series resistor: at most half its rating (tests/test_hw_housekeeping_rails.py)"),
    "R801": (0.2, None, "ballast: 2 A² x 50 mOhm"),
    "R802": (0.443, None, "a battery holding 33.25 V on OUT with KILL on: ((33.25 - 0.6) / 1.9k)² x 1.5k "
                          "(linear sheet)"),
    "R806": (2e-4, None, "OUT_B to OUT_SENSE: the ballast's 0.1 V at 2 A"),
    "R809": (4.4e-4, None, "IMON: 200 µA/A into 1k, at 3 A, above the LT3081's limit"),
    "R811": (2.8e-5, None, "REG_TEMP: 165 µA at 150 °C (CURRENT_OUTPUTS) into 1k, R845 the same"),
    "R814": (2.9e-3, None, "the divider's lower leg: 35.5 V / 6.6 across 10k"),
    "R818": (2.9e-3, None, "as R814"),
    "R822": (0.017, None, "U802's compensation: the most a full 40.65 V swing could put across 100k"),
    "R830": (5e-3, None, "IA's feedback: 11.5 x IMON, 0.66 V at 3 A, across 11.5k"),
    "R836": (4e-3, None, "U804's compensation: half of ½ x 10 nF x 40.65² = 8 µJ per full swing, a thousand a second"),
    "R845": (2.8e-5, None, "as R811"),
    "R846": (0.030, None, "as R822, across 56k"),
    "R847": (4e-3, None, "as R836, the other half"),
    "R917": (1.5e-6, None, "VREF to the DAC: 0.38 mA at most (control sheet) in 10 Ohm"),
}
# The gate resistors: (the gate's charge, the driver's supply, source). Each takes all the gate's energy, Qg x V at
# every edge pair, the driver's own resistance taken as none (the UCC27517A gives typical figures only, p. 6)
GATE_DRIVE = {"R402": (38e-9, "10V", "Q401's gate charge at 10 V (flyback sheet)"),
              "R406": (40.7e-9, "+9V3", "Q402's gate charge at 10 V (flyback sheet)")}
F_SW = 200e3                    # Hz: the flyback's highest (flyback sheet)
# Every rating and budget here that scales with the switching rate assumes F_SW, which only firmware holds: nothing
# on the board limits how often the gate may pulse (C1, Ruling BG, known open; test_snubber_resistor_at_a_wrong_
# gate_rate here, test_hw_trips_input.py::test_no_gate_train_passes_more_than_the_200_khz_case and
# test_power_stage.py::test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings).
for _ref, (_qg, _rail, _why) in GATE_DRIVE.items():
    POWER_FIGURES[_ref] = (_qg * RAILS[_rail][1] * F_SW, None, f"gate drive: {_why} x {RAILS[_rail][1]} V x "
                                                              f"{F_SW / 1e3:.0f} kHz, all of it here")
# Parts whose figure passes POWER_SHARE, each held by a strict known-open test of its own
POWER_OPEN = {"D402": "test_the_clamp_parts_stay_under_60_percent_at_their_worst_split"}
POWER_OPEN["D403"] = POWER_OPEN["D402"]
# Parts whose power is not a single figure here, and where it is checked
POWER_ELSEWHERE = {
    "U801": "the LT3081: no power rating; its junction is summed in test_lt3081_junction_stays_under_its_limit",
}


def series_rc(nl) -> set[str]:
    """Resistors with an end that meets only capacitors, and any resistor in parallel with them: their current is AC,
    which DC bounds cannot see."""
    found = set()
    for p in fitted(nl):
        if kind(p) != "R":
            continue
        for net in set(p.pins.values()):
            others = [r for r, _ in nl.net(net) if r != p.ref and not nl.parts[r].dnp
                      and nl.parts[r].symbol != "Connector:TestPoint"
                      and not (kind(nl.parts[r]) == "R" and set(nl.parts[r].pins.values()) == set(p.pins.values()))]
            if others and all(kind(nl.parts[r]) == "C" for r in others):
                found.add(p.ref)
    return found


def test_no_part_takes_more_than_60_percent_of_its_power_rating(nl, dc):
    """Every resistor: its worst voltage squared over its least value, unless POWER_FIGURES gives the figure.
    Every other part with a power rating needs a figure. A resistor's figure stands only while the bounds alone
    would fail, or while its current is AC. The parts in POWER_OPEN are over, and checked there."""
    found, ac = [], series_rc(nl)
    for p in rated(nl):
        max_w = rating(p, "max_w")
        if p.ref in POWER_FIGURES:
            watts, own, _ = POWER_FIGURES[p.ref]
            limit = own or max_w
            if watts > POWER_SHARE * limit and p.ref not in POWER_OPEN:
                found.append(f"{p.ref}: {watts:.3f} W against {POWER_SHARE * limit:.3f} W")
            if kind(p) == "R" and p.ref not in ac:
                volts = dc.across(*p.pins.values())
                if volts ** 2 / (si(p.value, "Ω") * R_LOW) <= POWER_SHARE * limit:
                    found.append(f"{p.ref}: the bounds pass alone; drop its figure")
        elif p.ref in POWER_ELSEWHERE:
            continue
        elif kind(p) == "R" and si(p.value, "Ω") > 0:
            assert p.ref not in ac, f"{p.ref} is in series with a capacitor: give its figure"
            assert max_w, f"{p.ref} ({p.mpn}): no power rating"
            watts = dc.across(*p.pins.values()) ** 2 / (si(p.value, "Ω") * R_LOW)
            if watts > POWER_SHARE * max_w:
                found.append(f"{p.ref} {p.value}: {watts:.3f} W against {POWER_SHARE * max_w:.3f} W")
        elif max_w:
            found.append(f"{p.ref} ({p.mpn}): rated {max_w} W, no figure")
    assert found == []


CLAMP_RECORDED = 0.9317     # W in the worse of D402 and D403: a sum on CLAMP_W, which the simulation is held to
CLAMP_OPEN = ("known open, for the owner: at T1's highest modelled leakage, 0.43 µH, the primary's clamp loses 1.776 W at "
              "20 V in, and with one SMCJ20A at 24.5 V and the other at 22.2 V the first takes 0.932 W, over 60% of its "
              "1.5 W (0.9 W) and under the 1.5 W. A third clamp part or a higher clamp voltage would be a fix (module "
              "design, section 8). A measured leakage of 0.41 µH or less would close it: in trial runs that no test "
              "holds, the worse part took 0.883 W at 0.41 µH and 0.907 W at 0.42 µH")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=CLAMP_OPEN)
def test_the_clamp_parts_stay_under_60_percent_at_their_worst_split(nl):
    """D402 and D403, in series in the primary's clamp, with their voltages as far apart as the datasheet allows."""
    assert set(POWER_OPEN) == {"D402", "D403"} and {nl.parts[r].mpn for r in POWER_OPEN} == {"SMCJ20A"}
    for ref in POWER_OPEN:
        watts, _, _ = POWER_FIGURES[ref]
        limit = POWER_SHARE * rating(nl.parts[ref], "max_w")
        figures = f"{ref}: {watts:.4f} W against {limit:.3f} W"
        keep(watts, CLAMP_RECORDED, 5e-5, figures)
    if watts > limit:
        raise KnownOpen(figures)


# C1 (Ruling BG): nothing on the board limits how often the gate may pulse. The snubber's resistor R405 takes C V²
# at every cycle, so at the normal duty its power is in proportion to the gate's rate: POWER_FIGURES' 0.94 W
# (simulated) holds at firmware's 200 kHz only. The sum takes the swing at VSW's highest, MID at its 35.5 V trip.
WRONG_RATE = 1e6            # Hz: a wrong HRTIM period on the channel controller, the review's case
SNUBBER_RECORDED = 4.855    # W at WRONG_RATE: a sum, so exact


def snubber_watts(nl, rate: float) -> tuple[float, float]:
    """R405's power at `rate` from the drawn snubber capacitor, C V² f, and its rating."""
    r = nl.parts["R405"]
    (mid,) = [n for n in set(r.pins.values()) if n != nl.name("COM")]
    (c,) = [p for p in nl.between("VSW", mid) if kind(p) == "C"]
    return si(c.value, "F") * NODES["VSW"][1] ** 2 * rate, rating(r, "max_w")


def test_snubber_resistor_at_200_khz_by_c_v2_f(nl):
    watts, max_w = snubber_watts(nl, F_SW)
    assert watts <= POWER_SHARE * max_w, f"{watts:.3f} W against {POWER_SHARE * max_w:.3f} W"


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason="C1 (Ruling BG): at a wrong gate rate the snubber's "
                                                         "resistor passes its rating; only firmware holds 200 kHz")
def test_snubber_resistor_at_a_wrong_gate_rate(nl):
    """The figure must stay as recorded, so the test fails if the item is cured or gets worse."""
    watts, max_w = snubber_watts(nl, WRONG_RATE)
    highest = POWER_SHARE * max_w / (watts / WRONG_RATE)
    figures = f"R405 {watts:.3f} W at {WRONG_RATE / 1e3:.0f} kHz against {POWER_SHARE * max_w:.2f} W (60% of " \
              f"{max_w} W), which holds up to {highest / 1e3:.0f} kHz"
    assert watts == pytest.approx(SNUBBER_RECORDED, abs=0.0005), figures
    if watts > POWER_SHARE * max_w:
        raise KnownOpen(figures)


def pulse_curve(mpn: str) -> list[tuple[float, float]]:
    """The continuous-pulse curve in a part's parts.csv description, as (seconds, watts) points."""
    m = re.search(r"continuous pulses \([^)]*\) W@s ((?:[\d.]+@[\d.]+ ?)+)", PARTS[mpn]["description"])
    assert m, f"{mpn}: no continuous-pulse curve in parts.csv"
    return sorted((float(s), float(w)) for w, s in (x.split("@") for x in m[1].split()))


def test_gate_resistors_stand_their_pulses(nl):
    """Each edge's peak, the driver's supply across the resistor alone (as GATE_DRIVE), lasts no longer than the
    gate's charge at that current, and stays inside 60% of the continuous-pulse curve at that length (or at the
    curve's shortest, for a shorter pulse). The curve holds while the mean power is inside the rating, which
    test_no_part_takes_more_than_60_percent_of_its_power_rating checks."""
    for ref, (qg, rail, _) in GATE_DRIVE.items():
        p = nl.parts[ref]
        volts, ohms = RAILS[rail][1], si(p.value, "Ω") * R_LOW
        peak, length = volts ** 2 / ohms, qg / (volts / ohms)
        curve = pulse_curve(p.mpn)
        at = max(length, curve[0][0])
        (s0, w0), (s1, w1) = next((a, b) for a, b in zip(curve, curve[1:]) if a[0] <= at <= b[0])
        allowed = w0 * (w1 / w0) ** (np.log(at / s0) / np.log(s1 / s0))
        assert peak <= POWER_SHARE * allowed, f"{ref}: {peak:.0f} W for {length * 1e9:.0f} ns against {allowed:.0f} W"


# The LT3081's junction at the most it dissipates in steady state: MID at its highest headroom above OUT (firmware
# sets 1.6-2.5 V: docs/superpowers/specs/2026-12-15-upsu-design.md, MID), all of it across the LT3081 (the
# ballast's and filter's drops taken as none), at the channel's 1.5 A and the 8 mA sink's 8.6 mA (linear sheet).
# Design section 6.1's 3.0 W is the nominal 2.0 V. A shorted output is a smaller case in steady state: firmware
# lowers MID to its lowest, 1.6 V
LT3081_HEADROOM = 2.5           # V
LT3081_SINK = 8.6e-3            # A
AMBIENT_HOT = 55.0              # °C: the case 30 K over a 25 °C room (linear sheet)
# 3081fc p. 19, Table 5, R package: 16 °C/W with 225 mm² of topside copper, 2500 mm² of backside copper and a 2500 mm²
# board, four layers with 1 oz solid internal planes and 2 oz outer layers, in still air; Tj at most 125 °C for the
# E grade in continuous use (pp. 2, 19)
LT3081_THETA_JA, LT3081_TOP_MM2, LT3081_BACK_MM2, LT3081_TJ_MAX = 16.0, 225, 2500, 125.0


def test_lt3081_junction_stays_under_its_limit(nl):
    """The thermal sum, on Table 5's row, whose copper hardware/tools/fit.py counts in the front region."""
    assert lt3081(nl).mpn.startswith("LT3081ER"), "the E grade's 125 °C"
    watts = LT3081_HEADROOM * (OUT_CURRENT + LT3081_SINK)
    tj = AMBIENT_HOT + watts * LT3081_THETA_JA
    assert tj <= LT3081_TJ_MAX, f"{watts:.2f} W: Tj {tj:.1f} °C"
    ref = lt3081(nl).ref
    assert fit.COPPER[ref][0] == LT3081_TOP_MM2 and fit.COPPER_BELOW[ref] == LT3081_BACK_MM2


# ------------------------------------------------------------------------------------------------- supply budgets

# The STM32G474 at 170 MHz (Range 1 boost) and 125 °C, from DS12288 Rev 6: Table 21 (p. 89), all peripherals
# disabled, 56.0 mA; Table 35 (pp. 109-112), µA/MHz, for the peripherals pins.csv names, with DMA1, DMAMUX and TIM6,
# which firmware is free to use; and Table 66 (p. 139), each ADC's IDDA from VDDA at 4 Msps, 730 µA (its reference
# current, IDDV_S, comes from VREF+, the REF5025, not 3V3)
STM32_RUN = 56.0e-3
STM32_TABLE_35 = {"HRTIM": 69.98, "ADC1/ADC2": 6.24, "ADC3/ADC4/ADC5": 8.21, "USART2": 2.75, "SPI1": 1.99,
                  "GPIOA": 0.09, "GPIOB": 0.10, "GPIOC": 0.10, "DMA1": 2.83, "DMAMUX": 6.71, "TIM6": 1.22,
                  "AHB1 to APB1 bridge": 0.26, "AHB1 to APB2 bridge": 0.39, "SYSCFG/COMP/OPAMP/VREFBUF": 1.63}
STM32_MHZ, STM32_ADCS, STM32_ADC_IDDA = 170, 4, 730e-6
STM32 = STM32_RUN + sum(STM32_TABLE_35.values()) * 1e-6 * STM32_MHZ + STM32_ADCS * STM32_ADC_IDDA
# Each rail's loads by sheet, at most, in A, from each sheet's notes ("Loads") unless said otherwise. What J1001's +5V
# and 3V3 pins feed on the other board: tests/test_hw_join.py
LOADS = {
    "3V3P": {"inlet": (3.4e-3 + 0.33e-3 + 34e-6 + 10e-6, "the test jumper's LED and R116, R114 while the button is "
                                                         "pressed, U105"),
             "trips_input": (3.2e-3, "REF3425 and its load, comparators, switches, logic, R317"),
             "link": (9.5e-3, "ISO7762F VCC1 9.4 mA, U502, U503, R505")},
    "3V3": {"control": (STM32 + 1.1e-3 + 15e-6 + 3.4e-3 + 4 * 0.34e-3 + 34e-6,
                        "STM32G474 76.4 mA (STM32 above), AD7124 1.1 mA, MCP9700A, R913 3.4 mA, four pull-ups "
                        "0.34 mA, R940"),
            "trips_output": (10e-3, "TLV3501 5 mA, comparators, logic, the timers while held"),
            "flyback": (0.49e-3, "U403, the bleed's limiter and request"),
            "link": (7.6e-3, "ISO7762F VCC2 7.5 mA, R502-R504")},
    "+5V": {"flyback": (lambda: 0.19e-3 + hold_down_load(), "U404, U406 and their resistors, R431 read from the board"),
            "trips_output": (0.45e-3, "R734-R735"),
            "control": (0.17e-3, "AIN4's divider")},
    "-5V": {"linear": (14.5e-3, "the amplifiers 5.8 mA, the sink 8.6 mA"), "control": (0.20e-3, "AIN5's divider"),
            "trips_output": (1.1e-6, "R732")},
    # straight from the raw rail, not through a regulator
    "+9V3": {"flyback": (8.4e-3, "the rectifier's gate drive at 200 kHz, which only firmware holds (F_SW)"),
             "trips_output": (3.4e-3, "REF3425, LM2901AV, R714-R715"),
             "control": (3.6e-3, "VDAC: DAC, REF5025, divider, TLV767"),
             "linear": (5.8e-3, "VAMP, while MID_F is under about 9 V")},
    "-9V3": {"control": (0.0, "Q901's gate only")},
}
# What tests/test_hw_housekeeping_rails.py simulates T2's rails at: the board's loads (BOARD, about 5% over the sums
# here) with the LT3032's ground current at its most, in A
SIMULATED = {**dict(rails.BOARD), "LT3032_GND": rails.I_GND[0]}
BUCK_EFFICIENCY = rails.EFFICIENCY[0]   # the TPS560430X at its highest load, as the simulation assumes
LDO_3V3P = 47e-3                # TPS70933 from 10V: (125 - 55) °C / 212.1 °C/W / (10.3 - 3.3) V = 47 mA (input sheet)
HOUSEKEEPING_10V = (rails.BOARD_10V + 3.8e-3, "the bridge's simulated mean at the board's loads, low corner, and the "
                                              "driver's own IDD (task 10 report)")
VCLK_LOAD = 6.5e-3              # tests/test_hw_housekeeping.py vclk_load: the TPS70933's most


def hold_down_load() -> float:
    """R431, the flyback sheet's resistor from +5V to COM, read from the board, at +5V's highest."""
    (r,) = [p for p in board_netlist().between("+5V", "COM") if kind(p) == "R" and sheet_of(p.ref) == "flyback"]
    return RAILS["+5V"][1] / (si(r.value, "Ω") * R_LOW)


def total(rail: str) -> float:
    return sum(i() if callable(i) else i for i, _ in LOADS[rail].values())


def test_3v3p_is_inside_its_regulators_heat_limit():
    assert total("3V3P") <= LDO_3V3P, f"{total('3V3P') * 1e3:.1f} mA"


@pytest.mark.parametrize("rail", ("3V3", "+5V", "-5V"))
def test_isolated_rails_are_inside_what_housekeeping_was_simulated_at(rail):
    check_rail(rail, {r: total(r) for r in LOADS}, SIMULATED, BUCK_EFFICIENCY)


@pytest.mark.parametrize("rail", ("+9V3", "-9V3"))
def test_raw_rails_carry_no_more_than_housekeeping_was_simulated_at(rail):
    check_rail(rail, {r: total(r) for r in LOADS}, SIMULATED, BUCK_EFFICIENCY)


# Known open (Ruling BF): housekeeping's draw at the module's 10V pins, at the board's loads, against the design's 1.0 W
# (section 5.4)
HOUSEKEEPING_TARGET = 1.0       # W from 10V
HOUSEKEEPING_RECORDED = 1.1339  # W: (106.6 + 3.8 + 6.5) mA at 9.7 V, a sum, so exact
HOUSEKEEPING_OPEN = ("known open (Ruling BF): at the board's loads, with 5% added, the bridge, its driver and VCLK "
                     "take 116.9 mA from 10V at the low corner, 1.13 W at 9.7 V, against the 1.0 W the design set "
                     "(section 4.5)")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=HOUSEKEEPING_OPEN)
def test_housekeeping_takes_at_most_1_w():
    amps = HOUSEKEEPING_10V[0] + VCLK_LOAD
    watts = amps * rails.V10[0]
    figures = f"{amps * 1e3:.1f} mA at {rails.V10[0]} V: {watts:.4f} W against {HOUSEKEEPING_TARGET} W"
    keep(watts, HOUSEKEEPING_RECORDED, 5e-5, figures)
    if watts > HOUSEKEEPING_TARGET:
        raise KnownOpen(figures)


def capacitance(nl, rail: str, ground: str) -> float:
    return sum(si(p.value, "F") for p in nl.between(rail, ground) if kind(p) == "C")


def test_3v3p_charging_does_not_reset_housekeeping(nl):
    """When the 3V3P regulator starts, its capacitors (each at its most, charged to 3.4 V) take their charge from
    10V's. Counting only the hybrid capacitor at -20%, 10V still stays far above what keeps VCLK over its supervisor's threshold:
    TPS3809 2.99 V at most plus the TPS70933's 0.65 V dropout (tests/test_hw_housekeeping.py)."""
    charge = 3.4 * sum(si(p.value, "F") * ceramic(p, 0)[1] for p in nl.between("3V3P", "GNDP") if kind(p) == "C")
    hybrid = [p for p in nl.between("10V", "GNDP") if p.mpn.startswith("EEHZ")]
    assert len(hybrid) == 1
    dip = charge / (si(hybrid[0].value, "F") * 0.8)
    assert 9.7 - dip >= 2.99 + 0.65, f"{charge * 1e6:.0f} µC, {dip:.2f} V"



# ----------------------------------------------------------------------------------------------- back-powering

# Supplies that are one for this purpose: VDDA is 3V3 through FB901, VREF comes from VDAC
SAME_SUPPLY = {"VDDA": "3V3", "VREF": "VDAC"}
DRIVING_PINS = ("output", "bidirectional", "tri_state", "power_out")
# Every signal from a part on one supply into an IC on another, on one side of the barrier, and why it cannot lift
# the second supply beyond what its sheet allows. (from, to, net). Those across the connectors: tests/test_hw_join.py
CROSSINGS = {
    ("+5V", "3V3", "BLEED_DRV_N"): "into U405's SEL: the TMUX1102's logic takes 5.5 V whatever VDD (flyback sheet)",
    # crossings() keys a source by its driving part's supply: here U604, the LT3032 on +9V3, whose -5V output is
    # what reaches ZC_REF
    ("+9V3", "3V3", "ZC_REF"): "-5V (U604's output) through R732, 4.7 MOhm: 1.1 µA (trips_output sheet)",
    ("3V3", "+5V", "BLEED_REF"): "into U404's IN- and U406's IN+, whose clamps feed a lost +5V: R431 holds it down "
                                 "(test_kill_rises_with_a_rail_lost)",
    ("3V3", "+9V3", "Net-(U605-FB)"): "the buck's own feedback from its output",
    ("3V3", "+9V3", "RECT_DRV"): "the UCC27517A's inputs take -6 to 20 V whatever VDD (flyback sheet)",
    ("3V3", "VAMP", "SENSE_SEL"): "3V3 comes from +9V3 through U605, and VAMP from +9V3 or MID_F: whenever 3V3 is "
                                  "up, so is VAMP",
    ("3V3", "VDAC", "DAC_SCLK"): "through 10k: 0.31 mA at most into VDD's clamp with VDAC down (control sheet)",
    ("3V3", "VDAC", "DAC_SDIN"): "as DAC_SCLK", ("3V3", "VDAC", "DAC_SYNC"): "as DAC_SCLK",
    ("3V3P", "10V", "GATE_DRV"): "the UCC27517A's inputs take -6 to 20 V whatever VDD (flyback sheet)",
    ("VCLK", "10V", "EN"): "the UCC27524A's inputs and enables take -5 to 20 V whatever VDD (housekeeping sheet)",
    ("VCLK", "10V", "Net-(U602-Q)"): "as EN", ("VCLK", "10V", "~{Q}"): "as EN",
    ("VDAC", "+9V3", "DAC_FB"): "the TLV767's own feedback from its output",
    ("VDAC", "3V3", "ADC_REFP"): "R921, 10k: at most 0.22 mA into an unpowered AVDD (control sheet)",
    ("VDAC", "3V3", "SPI_MOSI"): "the DAC80502 in SPI mode (SPI2C on AGND) never drives SDIN",
    ("VDAC", "3V3", "VREF_ADC"): "R936, 10k, into PB2: counted in test_3v3_is_not_lifted_by_the_clamps_or_vref",
    ("VDAC", "VAMP", "ISET"): "the DAC into U804's +IN through 10k: a junction 0.05 V into conduction (linear sheet)",
    ("VDAC", "VAMP", "VSET"): "as ISET, into U802",
}


def crossings(nl) -> dict[tuple[str, str, str], set[str]]:
    """(the driving supply, the receiving IC's supply, the net) for each signal pin of an IC that meets, directly
    or through one resistor, a supply or an IC output on another supply, on the same side of the barrier."""
    positive = {nl.name(k) for k, (_, hi) in RAILS.items() if hi > 0 and k not in ("MID", "MID_F", "OUT",
                                                                                   "OUT_SENSE", "VIN")}
    grounds = {nl.name(k) for k, span in RAILS.items() if span == (0.0, 0.0)}
    sides = side(nl)

    def supply(p, net):
        return {SAME_SUPPLY.get(n, n) for pin, n in p.pins.items() if n in positive
                and nl.types.get((p.ref, pin), "").startswith("power_in") and sides.get(n) == sides.get(net)}

    def pin_type(r, pin):
        return nl.types.get((r, pin), "").split("+")[0]

    found = collections.defaultdict(set)
    for net in {n for p in fitted(nl) for n in p.pins.values()} - positive - grounds:
        near = [(net, "")]
        for r, _ in nl.net(net):
            p = nl.parts[r]
            if not p.dnp and kind(p) == "R" and len(set(p.pins.values())) == 2:
                near.append((next(n for n in p.pins.values() if n != net), r))
        sources = set()
        for n, via in near:
            if n in positive:
                sources.add((SAME_SUPPLY.get(n, n), via))
            elif n not in grounds:
                sources |= {(s, f"{r} {via}") for r, pin in nl.net(n) if r.startswith("U") and not nl.parts[r].dnp
                            and pin_type(r, pin) in DRIVING_PINS for s in supply(nl.parts[r], n)}
        for r, pin in nl.net(net):
            p = nl.parts[r]
            if r.startswith("U") and not p.dnp and pin_type(r, pin) in ("input", "bidirectional"):
                to = supply(p, net)
                for s, how in sources:
                    if to and s not in to:
                        found[(s, "/".join(sorted(to)), net)].add(f"{how} -> {r}")
    return found


def test_every_signal_between_supplies_is_accounted_for(nl):
    found = crossings(nl)
    assert sorted(set(found) - set(CROSSINGS)) == []
    assert sorted(set(CROSSINGS) - set(found)) == [], "listed but no longer drawn"


def test_3v3_is_not_lifted_by_the_clamps_or_vref(nl):
    """tests/test_hw_control.py's case, with the whole board: VREF also reaches 3V3, through R936 and PB2's clamp,
    while VDAC is up and 3V3 is not (its buck lost alone). 3V3 stays under 0.7 V with a battery holding 33 V on
    OUT and under BOR0's 1.60 V while MID's capacitors still hold 35 V as well."""
    import test_hw_control as control
    p = nl.parts
    rb = si(p["R913"].value, "Ω") * (1 + spread(p["R913"]))

    def source(net, tap, volts):
        top, bot = Network(nl, net, tap).least, Network(nl, tap, "COM").most
        return volts * bot / (top + bot), top * bot / (top + bot)

    def lift(cases):
        g = sum(1 / rth for _, rth in cases)
        return rb * sum((v - control.CLAMP_VF_HOT_LOW) / rth for v, rth in cases) / (1 + rb * g)

    assert nl.between("VREF", "VREF_ADC") == [p["R936"]] and nl.on(nl.one("STM32G474"), "PB2") == nl.name("VREF_ADC")
    vref = (2.50125, Network(nl, "VREF", "VREF_ADC").least)
    battery = [source("OUT", "OUT_ADC", control.OUT_CASE), vref]
    held = battery + [source("MID", "MID_ADC", control.MID_CASE), source("VSW", "VSW_ADC", control.MID_CASE)]
    assert lift(battery) <= 0.7, f"{lift(battery):.3f} V"
    assert lift(held) <= control.BOR0_LOW, f"{lift(held):.3f} V"


# ------------------------------------------------------------------------------------------ a rail lost, held up

R_ON = 0.01             # Ohm: a conducting diode's slope, small beside any resistor here
SAFE_AT = 3.4           # V: a FAIL_SAFE pin passes its current at the logic's highest, less below it
VF_LOW = 0.15           # V: a clamp's or Schottky's least drop, hot, at µA (tests/test_hw_control.py CLAMP_VF_HOT_LOW)
# A diode that holds the lost rail down, at its most: (V, source)
VF_HIGH = {"BAT46WJ": (0.35, "Nexperia BAT46WJ p. 4: 350 mV at most at 10 mA, 25 °C"),
           "PMEG6020ER": (0.34, "Nexperia PMEG6020ER p. 4: 340 mV at most at 0.1 A, 25 °C (housekeeping rails)")}
# Parts whose pins take a voltage above their unpowered supply without a clamp to it: (the pins' electrical types,
# or None for every signal pin; the current each then passes, A; source)
FAIL_SAFE = {
    "SN74LVC": (None, 10e-6, "Ioff: 6.5 V on any input or output with VCC at 0, 10 µA at most (trips_output sheet)"),
    "TMUX110": (("input",), 1e-6, "SEL, its logic input, takes 5.5 V whatever VDD (SCDS410D pp. 4, 17); its "
                                  "leakage taken 1 µA"),
}
# Pins a live IC never drives here, though their type allows it
NOT_DRIVEN = {("DAC80502", "SDIN/SDA"): "SPI mode, SPI2C on AGND: SDIN is an input (control sheet)"}
# Current an IC on a live supply passes through its supply pins into a lost one: (A, source)
SUPPLY_CURRENT = {"LTC2057HV": (1.92e-3, "2057f p. 6: the most to 125 °C (linear sheet)")}
# Current outputs, which no voltage drives: (A at most, source)
CURRENT_OUTPUTS = {("LT3081", "IMON"): (3.0 / 5000, "IOUT / 5000 at 3 A, above the limit (linear sheet)"),
                   ("LT3081", "TEMP"): (165e-6, "1 µA/°C, 150 µA at 150 °C and ±15 µA (3081fc p. 4)")}
# Nets that switch, at their mean: T1's secondary carries no DC, so VSW sits at MID
MEAN = {"VSW": "MID"}


def backfeed(nl, lost: str | tuple[str, ...], held: dict[str, float] | None = None) -> tuple[dict, dict]:
    """Every net's level, steady state, with the rail (or rails) lost and every other supply at its highest (each at
    the end that lifts most). The paths are found here, not listed: every fitted resistor at -1%; every diode, transistor
    junction and MOSFET body diode at VF_LOW, or at VF_HIGH where it holds the lost rail down; every signal pin of
    an IC on the lost rail clamped to it at VF_LOW, unless FAIL_SAFE, which passes its current at SAFE_AT above the
    rail, in proportion below; an IC between a live supply and the lost one passing its SUPPLY_CURRENT; live ICs'
    outputs at their supply's highest, CURRENT_OUTPUTS as currents; capacitors open; inductors, beads, net ties and
    closed jumpers short. Returns (each net's level, the current into the lost rails by the part that carries it).
    `held` sets lost rails at given levels instead, to find the current the rest pushes into them there."""
    lost = (lost,) if isinstance(lost, str) else tuple(lost)
    sides = side(nl)
    grounds = {nl.name(k) for k, span in RAILS.items() if span == (0.0, 0.0)}
    parts = [p for p in fitted(nl) if p.symbol != "Connector:TestPoint"]
    nets = sorted({n for p in parts for n in p.pins.values()} | grounds)
    root = {n: n for n in nets}

    def find(n):
        while root[n] != n:
            root[n] = root[root[n]]
            n = root[n]
        return n
    for p in parts:
        zero = kind(p) == "R" and si(p.value, "Ω") == 0
        if (SHORT.match(p.symbol) and "Open" not in p.symbol) or zero:
            ends = sorted(set(p.pins.values()))
            for n in ends[1:]:
                root[find(n)] = find(ends[0])
    node = {n: find(n) for n in nets}
    gone = {node[nl.name(r)] for r in lost}
    high = {nl.name(k): hi for k, (_, hi) in RAILS.items()}
    sources = {node[n]: v for n, v in high.items() if node[n] not in gone}
    for k, of in MEAN.items():
        sources[node[nl.name(k)]] = RAILS[of][1]
    positive = {n for n, v in high.items() if v > 0}

    def supplies(p, net):
        """The IC's positive supplies on the net's side, and those of them that are lost."""
        own = [n for pin, n in p.pins.items() if n in positive and nl.types.get((p.ref, pin), "").startswith("power_in")
               and sides.get(n) == sides.get(net)]
        return own, sorted({node[n] for n in own} & gone)

    driven, diodes, fixed_amps = {}, [], []      # diodes: (anode, cathode, vf or None, what, slope)
    for p in parts:
        names = nl.names(p)
        by = {names.get(pin, pin): net for pin, net in p.pins.items()}
        if p.ref.startswith("U"):
            for pin, net in p.pins.items():
                type_ = nl.types.get((p.ref, pin), "").split("+")[0]
                if net in grounds or type_.startswith("power") or net.startswith("unconnected-"):
                    continue
                what = f"{p.ref}.{names.get(pin) or pin}"
                own, on_lost = supplies(p, net)
                if on_lost:
                    rule = next((v for k, v in FAIL_SAFE.items() if p.mpn.startswith(k)), None)
                    for rail in on_lost:
                        if rule and (rule[0] is None or type_ in rule[0]):
                            diodes.append((node[net], rail, 0.0, what, SAFE_AT / rule[1]))
                        else:
                            diodes.append((node[net], rail, VF_LOW, what, R_ON))
                    continue
                current = next((v for (k, n), v in CURRENT_OUTPUTS.items() if p.mpn.startswith(k)
                                and names.get(pin) == n), None)
                if current:
                    fixed_amps.append((node[net], current[0], what))
                elif type_ in ("output", "tri_state", "bidirectional") and own and not any(
                        p.mpn.startswith(k) and names.get(pin) == n for k, n in NOT_DRIVEN):
                    level = max(high[n] for n in own)
                    driven[node[net]] = max(driven.get(node[net], level), level)
            low = [n for pin, n in p.pins.items() if node[n] in gone and nl.types.get((p.ref, pin), "") == "power_in"]
            live = [n for pin, n in p.pins.items() if n in positive and node[n] not in gone
                    and nl.types.get((p.ref, pin), "") == "power_in"]
            if low and not set(low) & positive and live:
                figure = next((v for k, v in SUPPLY_CURRENT.items() if p.mpn.startswith(k)), None)
                assert figure, f"{p.ref} ({p.mpn}) passes its supply current into a lost {low[0]}: give its figure"
                fixed_amps.append((node[low[0]], figure[0], f"{p.ref} supply"))
        elif re.match(r"Device:(D|D_Schottky|D_Zener|LED)$|Diode:(BAS21|1N4148WS)$", p.symbol):
            diodes.append((node[by["A"]], node[by["K"]], None, p.ref, R_ON))
        elif p.symbol == "Diode:BAT54S":
            diodes += [(node[by["A"]], node[by["COM"]], None, p.ref, R_ON),
                       (node[by["COM"]], node[by["K"]], None, p.ref, R_ON)]
        elif p.ref.startswith("Q"):
            text = PARTS[p.mpn]["description"]
            if "MOSFET" in text:
                ends = (by["S"], by["D"]) if "N-channel" in text else (by["D"], by["S"])
                diodes.append((node[ends[0]], node[ends[1]], None, p.ref, R_ON))
            else:
                b, c, e = by["B"], by["C"], by["E"]
                pairs = ((b, e), (b, c)) if "NPN" in text else ((e, b), (c, b))
                diodes += [(node[x], node[y], None, p.ref, R_ON) for x, y in pairs]
    for n, v in driven.items():
        if n not in gone:
            sources.setdefault(n, v)
    fixed = set(sources)
    sources.update({node[nl.name(r)]: v for r, v in (held or {}).items()})
    diodes = [(a, k, vf if vf is not None else VF_HIGH[nl.parts[w].mpn.split(",")[0]][0] if a in gone and k not in gone
               else VF_LOW, w, r)
              for a, k, vf, w, r in diodes if a != k and not {a, k} <= fixed]
    resistors = [(p.ref, *(node[n] for n in p.pins.values()), si(p.value, "Ω") * R_LOW) for p in parts
                 if kind(p) == "R" and si(p.value, "Ω") > 0 and len(set(p.pins.values())) == 2]
    resistors = [r for r in resistors if r[1] != r[2]]

    unknown = sorted(set(node.values()) - set(sources))
    ui = {n: i for i, n in enumerate(unknown)}
    size = len(unknown)
    g, i0 = np.eye(size) * 1e-12, np.zeros(size)        # a teraohm to COM: a net that meets nothing sits at 0 V
    for _, a, b, r in resistors:
        for x, y in ((a, b), (b, a)):
            if x in ui:
                g[ui[x], ui[x]] += 1 / r
                if y in ui:
                    g[ui[x], ui[y]] -= 1 / r
                else:
                    i0[ui[x]] += sources[y] / r

    def inject(i, n, amps):
        if n in ui:
            i[ui[n]] += amps
    for n, amps, _ in fixed_amps:
        inject(i0, n, amps)
    on = set()
    for _ in range(5000):
        m, rhs = g.copy(), i0.copy()
        for a, b, vf, _, r in on:           # a conducting diode: its drop and its slope
            for x, y, sign in ((a, b, 1.0), (b, a, -1.0)):
                if x in ui:
                    m[ui[x], ui[x]] += 1 / r
                    if y in ui:
                        m[ui[x], ui[y]] -= 1 / r
                    else:
                        rhs[ui[x]] += sources[y] / r
                    rhs[ui[x]] += sign * vf / r
        v = np.linalg.solve(m, rhs)
        volts = {n: sources[n] if n in sources else v[ui[n]] for n in set(node.values())}
        # turn over the one diode furthest from its state, until none is
        over = {d: volts[d[0]] - volts[d[1]] - d[2] for d in diodes}
        flip = max(diodes, key=lambda d: over[d] if d not in on else -over[d], default=None)
        if flip is None or (over[flip] if flip not in on else -over[flip]) <= 1e-9:
            break
        on ^= {flip}
    else:
        raise AssertionError("the diodes do not settle")
    flow = {d: (volts[d[0]] - volts[d[1]] - d[2]) / d[4] for d in on}
    into = collections.defaultdict(float)
    for ref, a, b, r in resistors:
        if (a in gone) != (b in gone):
            into[ref] += (volts[b] - volts[a]) / r * (1 if a in gone else -1)
    for (a, b, _, w, _), amps in flow.items():
        into[w] += amps if b in gone and a not in gone else -amps if a in gone and b not in gone else 0.0
    for n, amps, w in fixed_amps:
        if n in gone:
            into[w] += amps
    return {n: volts[node[n]] for n in nets}, {w: a for w, a in into.items() if abs(a) > 1e-12}


# KILL is held low by Q702 (TRIP_OK) and Q703 (+5V) in series (trips_output). With 3V3 or +5V lost, the MOSFET
# whose gate that rail drives must sink no more than KILL can lose and still reach linear's lowest high level
# (tests/test_hw_linear.py KILL_HIGH) at MID's lowest case, less the Zener's leakage
MID_LOW_CASE = 3.0      # V: trips_output's lowest case for KILL, 2.80 V at MID 3 V
D702_LEAK = 0.2e-6      # A: BZT52C10 at 7 V (trips_output sheet)
# BSS138LT1G: VGS(th) 0.5 V at least at 1 mA, 25 °C (onsemi Rev 8 p. 2, the sheet's figure; Rev 15 gives 0.85 V).
# Rev 15 Fig. 4 holds the threshold within 0.75-1.25 of its 25 °C value from -55 to 150 °C. Below the threshold
# the current falls a decade per SUBTHRESHOLD, assumed (the datasheet gives none) at 90 °C, the board's hottest
# (trips_output's tolerances): n = 1.66. The slope wants a bench measurement (task 16 ruling 1).
VTH_LEAST, VTH_HOT_SHARE, VTH_CURRENT, SUBTHRESHOLD = 0.5, 0.75, 1e-3, 0.120
# Known open (task 16 report; Ruling BC, for the owner): a lost rail whose lift a small change cannot hold under the
# gate limit
KILL_OPEN = {"3V3": "known open: a lost 3V3 is held at 1.43 V by the ADC clamps and VREF while MID and OUT are up; "
                    "the trip latch sets while 3V3 falls through 1.65 V (test_a_lost_3v3_on_its_own), but U706, on "
                    "3V3, is specified only down to 1.5 V for data retention, so at 1.43 V TRIP_OK may sit up to "
                    "1.43 V, against Q702's 0.146 V (task 16 fix report)"}
# V at the MOSFET's gate: backfeed()'s solution, within 1 mV. A near-nominal figure of a known-open item, not a worst
# case: backfeed() takes every resistor 1% low together, so the ratios cancel, and every part at nominal gives the same
# 1.4302 V. With each resistor at its own spread() to whichever end raised 3V3 when it was moved alone, 1.462 V (by
# hand, 26 December 2026). RECT_RECORDED and WINDOW_RECORDED below rest on the same solution.
KILL_RECORDED = {"3V3": 1.4302}


def kill_chain(nl) -> list:
    """The MOSFETs from KILL to COM, in order."""
    chain, net = [], nl.name("KILL")
    while net != nl.name("COM"):
        (q,) = [p for p in fitted(nl) if p.ref.startswith("Q") and "D" in nl.names(p).values() and nl.on(p, "D") == net]
        chain.append(q)
        net = nl.on(q, "S")
    return chain


def gate_off_limit(nl) -> tuple[float, float]:
    """(the gate voltage at which a BSS138LT1G at its least threshold, hot, sinks no more than KILL can lose, the
    current it may sink)."""
    import test_hw_linear as linear
    sink = (MID_LOW_CASE - linear.KILL_HIGH) / Network(nl, "MID", "KILL").most - D702_LEAK
    return VTH_LEAST * VTH_HOT_SHARE - SUBTHRESHOLD * np.log10(VTH_CURRENT / sink), sink


@pytest.mark.parametrize("lost", [pytest.param(r, marks=pytest.mark.xfail(strict=True, raises=KnownOpen,
                                                                          reason=KILL_OPEN[r]))
                                  if r in KILL_OPEN else r for r in ("+5V", "3V3")])
def test_kill_rises_with_a_rail_lost(nl, lost):
    """With the rail lost and everything else up, held up by every path backfeed() finds: the MOSFET of KILL's
    chain whose gate the rail drives, through a resistor or from an IC on the rail (whose output, below the IC's
    least supply, may sit anywhere up to the lifted rail), stays below gate_off_limit()."""
    levels, into = backfeed(nl, lost)
    limit, sink = gate_off_limit(nl)
    rail = nl.name(lost)
    found = []
    for q in kill_chain(nl):
        gate = nl.on(q, "G")
        via = [p for p in fitted(nl) if kind(p) == "R" and set(p.pins.values()) == {gate, rail}]
        ics = [r for r, pin in nl.net(gate) if r.startswith("U") and not nl.parts[r].dnp
               and nl.types.get((r, pin), "").startswith(("output", "tri_state"))
               and rail in nl.parts[r].pins.values()]
        if via or ics:
            found.append((q.ref, max(levels[gate], levels[rail] if ics else 0.0)))
    assert found, f"no MOSFET of KILL's chain is driven from {lost}"
    paths = ", ".join(f"{w} {a * 1e6:.1f} µA" for w, a in sorted(into.items(), key=lambda x: -x[1]) if a > 0)
    for ref, volts in found:
        figures = (f"{lost} lost, held at {levels[rail]:.3f} V ({paths}): {ref}'s gate at {volts:.3f} V against "
                   f"{limit:.3f} V ({sink * 1e6:.1f} µA)")
        if lost in KILL_OPEN:
            keep(volts, KILL_RECORDED[lost], 0.001, figures)
        if volts > limit:
            raise (KnownOpen if lost in KILL_OPEN else AssertionError)(figures)


def test_a_lost_minus_5v_is_held_down_by_d809(nl):
    """-5V lost: the amplifiers' supply current and every other path backfeed() finds flow out through D809, which
    must hold -5V at its 0.35 V (BAT46WJ at 10 mA, p. 4) or less: the linear sheet's fail-safe load and SET's
    depletion MOSFET (gates on -5V), and the control sheet's AIN5 divider, are drawn for it."""
    levels, into = backfeed(nl, "-5V")
    (d,) = [p for p in nl.between("-5V", "COM") if p.mpn.startswith("BAT46WJ")]
    vf, _ = VF_HIGH["BAT46WJ"]
    assert -into[d.ref] <= 10e-3, f"{-into[d.ref] * 1e3:.2f} mA"
    assert levels[nl.name("-5V")] <= vf + R_ON * 10e-3, f"{levels[nl.name('-5V')]:.3f} V"


# 3V3 lost on its own (task 16 ruling 1, Ruling BC): what the datasheets guarantee at the level backfeed() holds it at
BOR0_FALLING_MIN = 1.60     # STM32G474, DS12288 Table 19 (p. 85): BOR0, falling, 1.60 V at least; on in every mode
                            # but shutdown
ISO_UVLO_FALLING_MIN = 1.7  # ISO7762F, SLLSER1H p. 7: VCC's UVLO, falling, 1.7 V at least; under it the outputs on
                            # the other side take the F default, low (Table 7-2, p. 29), within 0.3 µs (p. 19)
ISO_UNDETERMINED = 2.25     # p. 29 note 1: the outputs are undetermined while 1.7 V < VCC < 2.25 V
SUPERVISOR = (2.87, 0.2, 10e-6)     # TPS3809K33, SLVS228D p. 5: VIT- 2.87 V at least; p. 6: RESET low within 10 µs of
                                    # VDD at VIT- - 0.2 V; p. 5: RESET at most 0.2 V for VDD from 1.1 V
LVC_MIN, LVC_RETENTION = 1.65, 1.5  # SN74LVC1G74, SCES794G p. 6: operating from 1.65 V, data retention only to 1.5 V
UCC_VIN_L_MIN = 1.0         # UCC27517A, SLUSBQ0C p. 6: VIN_L 1.0 V at least; VIN_H 2.2 V typical, 2.4 V at most, no
                            # minimum: below VIN_L the output is low, between VIN_L and VIN_H it is not specified
BLEED_ONE_PULSE = (30.0, 0.25)      # TE CRGP2512F27R, one pulse (parts.csv): 30 W for 0.25 s
TLV3201_MIN = 2.7           # TI SBOS561C p. 1: supply 2.7-5.5 V
DAC_VIH, DAC_VIL = 1.62, 0.45       # DAC80502, SBAS793A p. 4; a write needs SYNC low for 24 SCLK falling edges (p. 24)
T1_SECONDARY = 20e-6 * (10 / 6) ** 2    # T1: 20 µH primary, 6:10 (flyback sheet)


def mid_energy(nl) -> tuple[float, float]:
    """(MID's and MID_F's capacitance at its most, every part +20% (C427 through its damping resistor too), and the
    energy it holds at 35.5 V)."""
    c = 1.2 * sum(si(p.value, "F") for p in fitted(nl) if kind(p) == "C"
                  and {nl.name("MID"), nl.name("MID_F")} & set(p.pins.values()))
    return c, c * RAILS["MID"][1] ** 2 / 2


def test_a_lost_3v3_on_its_own(nl):
    """3V3's regulator stops while +9V3, ±5V, MID and OUT are up: backfeed() holds 3V3 at 1.43 V. For each part
    that 3V3 runs or steers, guaranteed by its datasheet at 1.43 V or not:

    - The STM32 is in reset (guaranteed): 1.43 V is under BOR0's 1.60 V. Its pins' levels in reset are not specified
      below 1.60 V.
    - The primary gate is off (guaranteed): VCC2 of the ISO7762F is under its 1.7 V UVLO, so GATE_P takes the F
      default, low, and the primary's driver gets GATE_DRV only through AND gates on 3V3P. On the way down, while
      3V3 is between 2.25 and 1.7 V, the isolator's outputs are undetermined, for up to 26 ms
      (test_a_falling_3v3_keeps_mid_inside_its_ratings, known open).
    - The trip latch sets while its logic still works (guaranteed): 3V3 falls from VIT- - 0.2 V, 2.67 V, to 1.65 V
      in 0.26 ms at least (its ceramics at their least, the board's 105 mA), and the TPS3809 pulls POR_N low within
      10 µs, so TRIP_SET_N presets U706 and TRIP_OK, GC_OK, RECT_REQ and RECT_DRV go low, and KILL rises, with 3V3
      at 1.65 V or more. POR_N stays at 0.2 V at most down to 1.1 V. At 1.43 V the latch and its gates are below their 1.5 V
      data retention: not specified. TRIP_OK may then rise to 1.43 V and turn Q702 back on: KILL is not guaranteed
      (test_kill_rises_with_a_rail_lost[3V3], known open).
    - The rectifier's driver: not guaranteed off. U713's RECT_DRV is not specified at 1.43 V and may sit at up to
      1.43 V, above the UCC27517A's VIN_L, 1.0 V at least, and VIN_H has no minimum
      (test_a_lost_3v3_leaves_the_rectifier_off, known open).
    - The bleed: not guaranteed either way, and harmless. U403 (TLV3201) is under its 2.7 V supply: BLEED_OK is not
      specified; with it and the controller's pin up to 1.43 V, BLEED_SUM may reach 1.43 V against BLEED_REF at
      1.17 V at least, so U404, on +5V, may turn the bleed on. With the primary off it can only empty MID: 23.9 W at the
      start in 54 Ohm, 11.9 W in each part, falling with a time constant of about 30 ms, inside the one-pulse 30 W
      for 0.25 s.
    - The DAC holds its codes (guaranteed while no write comes): it runs from VDAC (+9V3), so its power-on reset
      does not act. SYNC, pulled up to 3V3, sits at 1.43 V, between VIL 0.45 V and VIH 1.62 V: not specified; a
      write needs SYNC low for 24 SCLK falling edges, which only the controller, in reset, gives.
    - So if KILL does not rise, the analog loops hold the output at the DAC's last setpoint until MID's capacitors
      (573 µF at most, 0.36 J at 35.5 V) discharge into the load, the bleed or the rectifier: the primary adds
      nothing."""
    levels, _ = backfeed(nl, "3V3")
    held = levels[nl.name("3V3")]
    assert held < BOR0_FALLING_MIN and held < ISO_UVLO_FALLING_MIN, f"{held:.3f} V"
    # and what is not specified there: the latch and its gates, the bleed's timer comparator
    assert held < LVC_RETENTION and held < TLV3201_MIN
    iso = nl.one("ISO7762")
    assert iso.mpn.startswith("ISO7762F") and nl.on(iso, "Vcc2") == nl.name("3V3")
    assert nl.on(iso, "OUTE") == nl.name("GATE_P") and nl.on(iso, "Vcc1") == nl.name("3V3P")
    # the latch sets while its logic runs
    c = sum(si(p.value, "F") * ceramic(p, RAILS["3V3"][1])[0] for p in nl.between("3V3", "COM") if kind(p) == "C")
    load = dict(rails.BOARD)["3V3"]
    vit, below, t_phl = SUPERVISOR
    fall = c * (vit - below - LVC_MIN) / load
    assert fall >= 2 * t_phl, f"{fall * 1e6:.0f} µs"
    (sup,) = [p for p in fitted(nl) if p.mpn.startswith("TPS3809") and nl.on(p, "VCC") == nl.name("3V3")]
    assert nl.on(sup, "~{RESET}") == nl.name("POR_N")
    # the bleed, if it turns on, only empties MID
    bleed = [p for p in fitted(nl) if p.mpn.startswith("CRGP2512F27R")]
    r = sum(si(p.value, "Ω") for p in bleed) * 0.977
    _, energy = mid_energy(nl)
    watts, seconds = BLEED_ONE_PULSE
    assert RAILS["MID"][1] ** 2 / r / len(bleed) <= watts
    assert 5 * r * mid_energy(nl)[0] <= seconds and energy / len(bleed) <= watts * seconds
    # the DAC runs from VDAC, which 3V3 does not feed
    dac = nl.one("DAC80502")
    assert nl.on(dac, "VDD") == nl.name("VDAC") and DAC_VIL < held < DAC_VIH


# The isolator's undetermined window (task 16 review 2): each way 3V3 can be lost, with what else goes with it
LOST_3V3 = {"regulator": ("3V3",),
            "HK_OFF": ("3V3", "+5V", "-5V", "+9V3", "-9V3", "VREF", "VDAC")}
R_SPREAD = 1.02             # backfeed() takes resistors 1% low: 1% high passes 2% less current, so 2% longer
VIN_MAX = RAILS["VIN"][1]
T_ON_MAX = 4.748e-6         # the on-time limit at its longest (trips_input sheet) before the least period was
                            # drawn; it is 4.731 µs with it, so this still bounds it and the figures here stand
L_T1_MIN, L_T1_MAX = 18.3e-6, 22e-6     # T1's primary, 20 µH ±10% (design section 5)
TRIP_MAX = 10.3             # A: the 9 A trip at its latest (trips_input sheet; Rulings AM and AR)
MID_TOP = 40.0              # V: the LT3081's IN to OUT and to SET (3081fc pp. 2, 22), with OUT shorted
CAP_TOP = 50.0              # V: MID's capacitors (EEHZA1H101P, CL32A106KBJNNNE)
HYBRID_LEAST = 0.8          # EEHZA1H101P, 20%
CERAMIC_AT_MID = 0.9 * 0.3878 * 0.85    # CL32A106KBJNNNE at 32 V: tolerance, DC bias, X5R (flyback sheet)


def most_capacitance(nl, rails) -> float:
    """The capacitors from the rails to COM or QGND, each at the top of its tolerance (parts.csv), an X5R or X7R one
    15% higher still for its temperature (hw_common.ceramic)."""
    found = 0.0
    for p in fitted(nl):
        if kind(p) == "C" and {nl.name(r) for r in rails} & set(p.pins.values()) \
                and {nl.name("COM"), nl.name("QGND")} & set(p.pins.values()):
            found += si(p.value, "F") * (ceramic(p, 0)[1] if p.mpn in BIAS else 1 + tol(p))
    return found


def undetermined_window(nl, lost) -> float:
    """How long 3V3 takes from 2.25 V to 1.7 V at its longest: its capacitance at the most, no load from the ICs
    (the STM32 in reset, whose least current is not given), and the current the rest of the board, as backfeed()
    finds it, pushes into 3V3 at each level on the way; math.inf if it never gets below 1.7 V."""
    c = most_capacitance(nl, ("3V3", "VDDA", "ADC_AVDD"))
    volts = np.linspace(ISO_UVLO_FALLING_MIN, ISO_UNDETERMINED, 23)
    out = np.array([-sum(backfeed(nl, lost, held={"3V3": v})[1].values()) for v in volts])
    if (out <= 0).any():
        return math.inf
    return float(np.sum((c / out[1:] + c / out[:-1]) / 2 * np.diff(volts))) * R_SPREAD


def mid_least(nl) -> float:
    """MID's and MID_F's capacitance at its least at MID's voltage."""
    c = 0.0
    for p in fitted(nl):
        if kind(p) == "C" and {nl.name("MID"), nl.name("MID_F")} & set(p.pins.values()):
            c += si(p.value, "F") * (HYBRID_LEAST if p.symbol == "Device:C_Polarized" else CERAMIC_AT_MID)
    return c


def mid_hazard_premises(nl) -> None:
    """What the known-open MID items (the falling 3.3 V window, a repeated test pulse) rest on, read from the drawn
    board, so that a drawn cure turns them into failures rather than leaving stale markers (review M3): GATE_OK is
    still the AND of RUN, PULSE_OK and GATE_SRC alone, and GATE_DRV is GATE_OK with the least period's GATE_ON and
    CYCLE and nothing else (the least period holds the rate to one pulse each 4.05 µs, tests/test_hw_trips_input.py,
    which is far above the rates these items need, and limits no count); GATE_SRC is still U308's
    choice of GATE_P or, with the jumper, TEST_PULSE; GATE_P still comes from the ISO7762F (determined only above
    2.25 V); and nothing on the input side senses MID."""
    def driver_of(net):
        (ref,) = [r for r, pin in nl.net(net) if nl.types.get((r, pin), "").startswith("output")]
        return nl.parts[ref]

    def inputs(part):
        return {n for pin, n in part.pins.items() if nl.types.get((part.ref, pin), "").startswith("input")}
    gate = driver_of("GATE_DRV")
    assert gate.mpn.startswith("SN74LVC1G11") and inputs(gate) == {nl.name(n) for n in ("GATE_OK", "GATE_ON",
                                                                                         "CYCLE")}, gate
    ok = driver_of("GATE_OK")
    assert ok.mpn.startswith("SN74LVC1G11") and inputs(ok) == {nl.name(n) for n in ("RUN", "PULSE_OK",
                                                                                     "GATE_SRC")}, ok
    src = driver_of("GATE_SRC")
    assert src.mpn.startswith("SN74LVC1G0832") and inputs(src) == {nl.name(n) for n in ("GATE_P", "TEST_PULSE",
                                                                                        "TEST_FITTED")}, src
    assert driver_of("GATE_P").mpn.startswith("ISO7762F")
    # MID and the signals it reaches through resistors, up to three steps, not through a rail or ground; an IC on
    # one of those nets and on GNDP senses it
    rails = {nl.name(r) for r in [*RAILS, "COM", "QGND", "GNDP"] if r not in ("MID", "MID_F")}
    nets, edge = {nl.name("MID")}, {nl.name("MID")}
    for _ in range(3):
        edge = {n for p in fitted(nl) if kind(p) == "R" and edge & set(p.pins.values())
                for n in p.pins.values()} - nets - rails
        nets |= edge
    sensing = [p.ref for p in fitted(nl) if kind(p) not in ("R", "C") and nets & set(p.pins.values())
               and nl.name("GNDP") in p.pins.values()]
    assert sensing == [], f"the input side senses MID through {sensing}: revisit this known-open item"


# Known open (task 16 review 2)
WINDOW_OPEN = ("known open: while 3V3 falls from 2.25 to 1.7 V the ISO7762F's GATE_P is undetermined (SLLSER1H p. "
               "29, note 1), for up to 26 ms with the regulator lost and 23 ms with housekeeping stopped by HK_OFF. "
               "The input side then ends each pulse at 4.75 µs or 10.3 A, 0.53 mJ from zero current, but limits "
               "their rate only to one each 4.05 µs and not their number, and the isolated trips cannot reach it: "
               "101 pulses, 0.50 ms at "
               "200 kHz or inside the window at any rate above 4.4 kHz, take MID (316 µF at least) from 35.5 V to the "
               "LT3081's 40 V, 368 pulses to its capacitors' 50 V; only the primary's clamp bounds it, at about 80 V "
               "nominal (48 V x 10/6), and with both SMCJ20A at their highest breakdown 83 V at 1 mA and about 89 V at "
               "10 A, and only while the clamp survives (task 16 fix report; final fix report)")


# s: sums by backfeed(), within 10 µs. Near-nominal in the resistors, not a worst case, as KILL_RECORDED: every resistor
# 1% low gives 1% more current and so 1% less time than nominal (26.25 and 23.44 ms). With each resistor at its own
# spread() the way that raises 3V3, 28.3 and 25.0 ms (by hand, 26 December 2026)
WINDOW_RECORDED = {"regulator": 25.98e-3, "HK_OFF": 23.21e-3}
WINDOW_TO_40, WINDOW_TO_50 = 100.89, 368.15                          # pulses from 35.5 V: sums


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=WINDOW_OPEN)
def test_a_falling_3v3_keeps_mid_inside_its_ratings(nl):
    """While 3V3 is between 2.25 and 1.7 V the isolator's outputs are undetermined (SLLSER1H p. 29, note 1): GATE_P
    may be high, low or toggling, and only the input side's own logic governs the primary. 3V3 then gets below
    1.7 V in either way it can be lost, as backfeed() holds it at 1.43 V (regulator) or 1.31 V (HK_OFF, every
    isolated rail lost but MID and OUT); in the HK_OFF case the buck holds 3V3 up until +9V3 falls to its UVLO,
    3.4 V at least (SLVSE22B p. 5), so the window starts as it stops (its drop then taken under 1.15 V, assumed);
    the other lost rails are taken at their own steady levels, their capacitors left out.
    What the input side does by itself (trips_input sheet): GATE_DRV is GATE_SRC (GATE_P, no jumper) and RUN and
    PULSE_OK, for a rise that the least period passes. Each pulse ends at the on-time limit, 4.40-4.73 µs (taken as
    4.75 µs, T_ON_MAX), or at the 9 A trip after 150 ns of blanking: GATE_P held high gives one pulse and no other
    until it has fallen and risen again, whatever RUN does meanwhile (a rise of RUN under it starts none); held low
    none; toggling a pulse at each rise that comes 4.05 µs or more after the last one passed. From zero current a pulse
    stores at most (29.4 V x 4.75 µs)² / (2 x 18.3 µH) = 0.53 mJ, at 7.6 A, under the trip; in continuous conduction
    up to 1/2 x 22 µH x (10.3 A)² = 1.17 mJ.
    OUTPUT_ENABLE_P goes to the isolated side and does not gate the primary. MID, at its least capacitance (the
    hybrids 20% low, the ceramics at 32 V), needs a pulse train only as long as asserted here to pass the LT3081's
    40 V and its capacitors' 50 V. 200 kHz is the controller's rate, and the least period's bound is 247 kHz: any
    rate above the figure given reaches 40 V inside the shorter window. It is a known open while that train fits
    inside either window."""
    mid_hazard_premises(nl)
    windows = {way: undetermined_window(nl, lost) for way, lost in LOST_3V3.items()}
    for way, lost in LOST_3V3.items():
        held = backfeed(nl, lost)[0][nl.name("3V3")]
        assert held < ISO_UVLO_FALLING_MIN, f"{way}: 3V3 held at {held:.3f} V"
    pulse = (VIN_MAX * T_ON_MAX) ** 2 / (2 * L_T1_MIN)
    assert VIN_MAX * T_ON_MAX / L_T1_MIN <= TRIP_MAX
    c = mid_least(nl)
    top = RAILS["MID"][1]
    to_40 = c * (MID_TOP ** 2 - top ** 2) / 2 / pulse
    to_50 = c * (CAP_TOP ** 2 - top ** 2) / 2 / pulse
    shortest = min(windows.values())
    figures = (", ".join(f"{w} {t * 1e3:.1f} ms" for w, t in windows.items()) + f"; {pulse * 1e3:.3f} mJ a pulse, "
               f"MID {c * 1e6:.0f} µF: {to_40:.0f} pulses to 40 V ({to_40 / F_SW * 1e3:.2f} ms at 200 kHz, or "
               f"any rate above {math.ceil(to_40) / shortest / 1e3:.1f} kHz), {to_50:.0f} to 50 V")
    for way, recorded in WINDOW_RECORDED.items():
        keep(windows[way], recorded, 1e-5, figures)
    keep(to_40, WINDOW_TO_40, 0.05, figures)
    keep(to_50, WINDOW_TO_50, 0.05, figures)
    if math.ceil(to_40) / F_SW < shortest:
        raise KnownOpen(figures)


# Known open (Ruling BH): with the saturation-test jumper fitted, a TEST_PULSE that repeats
TEST_TRIP = (11.5, 14.5)        # A: the 13 A trip at its earliest and latest (trips_input sheet, TRIP_13A)
TEST_ON = (9.2e-6, 10.8e-6)     # s: the test mode's on-time limit, 10 µs ± 8% (trips_input sheet, TEST_ON_TIME)
# (least and most energy a pulse, J; fewest and most pulses from empty past 50 V): sums, so exact
JUMPER_RECORDED = (1.2101e-3, 2.3020e-3, 171.70, 591.40)
JUMPER_OPEN = ("known open (Ruling BH): with the test jumper fitted, each TEST_PULSE stores up to 2.3 mJ in T1 and "
               "nothing on the input side stops a train of them: about 170 pulses take MID from empty past its "
               "capacitors' 50 V. Bench rule: single pulses only, with MID watched; the cure, sensing MID from the "
               "input side, is shared with Ruling BD")


def jumper_pulse_energy(l: float, t_on: float, trip: float) -> float:
    """J stored in T1's primary by one test pulse from zero current at VIN's highest: it ends at the on-time limit or
    the 13 A trip, whichever comes first. T1 is taken as linear, which overstates it past its 11.4 A point."""
    return l * min(VIN_MAX * t_on / l, trip) ** 2 / 2


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=JUMPER_OPEN)
def test_a_repeated_test_pulse_keeps_mid_inside_its_ratings(nl):
    """With the jumper fitted, TEST_FITTED selects TEST_PULSE for the gate (U308) and the 13 A trip and 10 µs limit
    for each pulse; OUTPUT_ENABLE_P trips the isolated side, whose trips cannot reach the input side. The primary
    firmware may repeat TEST_PULSE, and the only limits are per pulse and the least period's 9.2 µs between pulses:
    no count, and nothing on the input side
    reads MID. The figures: the energy a pulse, least and most over T1's 18.3-22 µH, the trip's window and the
    on-time's; the pulses that take MID from empty past 50 V, at its least capacitance with the most energy and at
    its most with the least. A cure (input-side MID sensing) fails mid_hazard_premises() and so this test."""
    mid_hazard_premises(nl)
    knee = VIN_MAX * TEST_ON[1] / TEST_TRIP[1]
    most = max(jumper_pulse_energy(l, TEST_ON[1], TEST_TRIP[1]) for l in (L_T1_MIN, L_T1_MAX, knee)
               if L_T1_MIN <= l <= L_T1_MAX)
    least = min(jumper_pulse_energy(l, TEST_ON[0], TEST_TRIP[0]) for l in (L_T1_MIN, L_T1_MAX))
    c_least, c_most = mid_least(nl), mid_energy(nl)[0]
    fewest, most_n = c_least * CAP_TOP ** 2 / 2 / most, c_most * CAP_TOP ** 2 / 2 / least
    to_40 = c_least * MID_TOP ** 2 / 2 / most
    figures = (f"{least * 1e3:.2f}-{most * 1e3:.2f} mJ a pulse; MID {c_least * 1e6:.0f}-{c_most * 1e6:.0f} µF from "
               f"empty: {fewest:.0f}-{most_n:.0f} pulses past {CAP_TOP:.0f} V, {to_40:.0f} at the least past the "
               f"LT3081's {MID_TOP:.0f} V")
    for figure, recorded in zip((least, most, fewest, most_n), JUMPER_RECORDED):
        keep(figure, recorded, abs(recorded) * 1e-4, figures)
    raise KnownOpen(figures)


# Known open (task 16 ruling 1): not guaranteed, and could do harm
RECT_OPEN = ("known open: with 3V3 lost and held at 1.43 V, U713 (on 3V3) is not specified and RECT_DRV may sit at "
             "up to 1.43 V, above the UCC27517A's VIN_L (1.0 V at least); VIN_H has no minimum. Held on with the "
             "primary off, Q402 puts MID (573 µF, 0.36 J at 35.5 V) across T1's secondary, its current rising at "
             "0.64 A/µs; T1's saturation and Q402's pulse rating are not checked for it (task 16 fix report)")


# V: 3V3 held, backfeed()'s solution, within 1 mV. Near-nominal, not a worst case, as KILL_RECORDED: 1.462 V with each
# resistor at its own spread() the way that raises 3V3
RECT_RECORDED = 1.4302


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=RECT_OPEN)
def test_a_lost_3v3_leaves_the_rectifier_off(nl):
    """RECT_DRV, from an IC on 3V3, may sit anywhere up to the held 3V3: the rectifier's driver must read that as
    low, under VIN_L's least."""
    levels, _ = backfeed(nl, "3V3")
    held = levels[nl.name("3V3")]
    (drv,) = [p for p in fitted(nl) if p.mpn.startswith("UCC27517A") and nl.on(p, "VDD") == nl.name("+9V3")]
    assert nl.on(drv, "IN+") == nl.name("RECT_DRV")
    sources = [r for r, pin in nl.net("RECT_DRV") if r.startswith("U") and r != drv.ref
               and nl.types.get((r, pin), "").startswith("output")]
    assert sources and all(nl.name("3V3") in nl.parts[r].pins.values() for r in sources)
    keep(held, RECT_RECORDED, 0.001, f"RECT_DRV up to {held:.4f} V")
    if held > UCC_VIN_L_MIN:
        c, energy = mid_energy(nl)
        raise KnownOpen(f"RECT_DRV up to {held:.2f} V against VIN_L {UCC_VIN_L_MIN} V; MID {c * 1e6:.0f} µF, "
                        f"{energy:.2f} J, {RAILS['MID'][1] / T1_SECONDARY / 1e6:.2f} A/µs")


# ------------------------------------------------------------------------------------------------------------ fit

TALLEST_ON_TOP, TALLEST_BELOW = 15.0, 2.5      # mm (module design section 6)
# mm: the module's length by each way of counting copper, sums, within 0.01 mm; and whether the first meets the goal
LENGTH_RECORDED = {"inner": 132.00, "outer": 168.97}
GOAL_MET = False
LENGTH_OPEN = ("known open: with the heat copper on the outer layers the module is 168.97 mm long against the 150 mm "
               "accepted. It keeps to 150 mm only if inner layers carry the heat copper of Q401, Q402 and Q803 "
               "(600 mm² each) and the LT3081's 2,500 mm² of backside copper; the layout must provide that (task 9)")


@pytest.fixture(scope="module")
def plans(nl):
    return {way: fit.report(nl, way) for way in fit.WAYS}


def test_fit_counts_every_part_once(nl, plans):
    """Fitted or not: an unfitted part's pads take room too. Test points are copper only."""
    expected = [p.ref for p in nl.parts.values() if p.symbol != "Connector:TestPoint"]
    for plan in plans.values():
        placed = [r for reg in plan.by_region.values() for r in reg.on_top + reg.below]
        assert sorted(set(placed)) == sorted(expected)
        assert len(placed) == len(expected) + len(fit.BOTH_SIDES)
        for ref in fit.BOTH_SIDES:
            assert [(ref in reg.on_top, ref in reg.below) for reg in plan.by_region.values()
                    if ref in reg.on_top + reg.below] == [(True, True)], ref


def test_fit_names_only_parts_and_sheets_of_the_module(nl):
    """A part that has left the module must leave the tool's lists with it, and every sheet has a region."""
    named = {*fit.MIDDLE, *fit.BOTH_SIDES, *fit.COPPER, *fit.COPPER_BELOW, *fit.LOOPS, *fit.BARRIER}
    assert named - set(nl.parts) == set()
    assert {*fit.SHEET_REGION, *fit.SPLIT_SHEETS} == set(SHEETS)


def test_through_hole_parts_take_both_faces(nl):
    """Read from the footprints' pads, so that one added later cannot be counted on one face only."""
    through = {p.ref for p in nl.parts.values() if p.symbol != "Connector:TestPoint"
               and re.search(r'\(pad\s+"[^"]*"\s+thru_hole\b', fit._footprint_path(p.footprint).read_text())}
    assert through == fit.BOTH_SIDES


def lengths(got) -> str:
    return (f"back {got.back:.2f} + middle {got.middle:.2f} + front {got.front:.2f} = {got.total:.2f} mm; the goal is "
            f"{fit.GOAL:.0f}, the limit {fit.LIMIT:.0f}")


def test_module_fits_its_length(nl):
    """The back, the middle and the front, each as long as its fuller side needs at the module's width
    (hardware/tools/fit.py), with the heat copper of the MOSFETs and the LT3081 on inner layers. The length reached
    and whether it meets the goal are held as recorded: a change that moves either is recorded again on purpose."""
    got = fit.length(nl, "inner")
    assert got.total == pytest.approx(got.back + got.middle + got.front)
    assert got.middle >= fit.T1_LENGTH
    assert got.total <= fit.LIMIT, lengths(got)
    assert (got.total <= fit.GOAL) == GOAL_MET, f"{lengths(got)}: the goal was recorded as met: {GOAL_MET}"
    keep(got.total, LENGTH_RECORDED["inner"], 0.01, lengths(got))


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=LENGTH_OPEN)
def test_module_fits_its_length_with_the_heat_copper_outside(nl):
    got = fit.length(nl, "outer")
    keep(got.total, LENGTH_RECORDED["outer"], 0.01, lengths(got))
    if got.total > fit.LIMIT:
        raise KnownOpen(lengths(got))


def test_strip_fits_the_width(nl):
    """The barrier passes T1, T2 and the isolator in one straight line across the module (module design section 6),
    between each one's input pads and its isolated pads: each takes its courtyard along that line, the axis read
    from its pads (hardware/tools/fit.py along_barrier)."""
    sides = side(nl)
    lengths = {r: fit.along_barrier(nl.parts[r], sides) for r in ("T401", "T601", "U501")}
    figures = " + ".join(f"{r} {v:.2f}" for r, v in lengths.items()) \
        + f" = {sum(lengths.values()):.2f} mm across the {fit.WIDTH:.0f} mm module"
    assert sum(lengths.values()) <= fit.WIDTH, figures


def test_no_part_is_too_tall(nl, plans):
    """On the side the fit puts it, by either way of counting copper. Below the board only T1's core and the two
    mating headers, which are the boards' spacing, may stand taller; a through-hole part fitted on top counts what
    comes through the board. A part with no height on record fails."""
    heights = {p.ref: fit.height(p) for p in nl.parts.values() if p.symbol != "Connector:TestPoint"}
    assert [r for r, h in heights.items() if h is None] == []
    under = {**heights, **fit.TAILS}
    for way, plan in plans.items():
        for name, reg in plan.by_region.items():
            assert {r: heights[r] for r in reg.on_top if heights[r] > TALLEST_ON_TOP} == {}, (way, name)
            assert {r: under[r] for r in reg.below
                    if under[r] > TALLEST_BELOW and r not in ("T401", "J101", "J1001")} == {}, (way, name)


# ------------------------------------------------------------------------------------------------------ parts list


def test_parts_list_is_the_schematics(nl):
    """hardware/channel/bom.csv as hardware/tools/bom.py writes it from the module's netlist."""
    assert bom.path("channel").read_text() == bom.text(nl), "run .venv/bin/python hardware/tools/bom.py channel"


def test_parts_list_notes_the_stock_of_every_scarce_part(nl):
    rows = {r["mpn"]: r for r in csv.DictReader(bom.path("channel").open(newline="")) if r["fitted"] != "no"}
    for mpn in bom.STOCK:
        assert rows[mpn]["stock"].startswith(bom.STOCK_DATE), mpn


def test_parts_list_has_one_row_per_order_code():
    """Fitted and unfitted apart, each order code (or each part number fitted by hand) is one row, however the
    schematic spells its value."""
    rows = list(csv.DictReader(bom.path("channel").open(newline="")))
    keys = [(r["lcsc"] if r["lcsc"] != "by hand" else r["mpn"], r["fitted"] == "no") for r in rows]
    assert sorted(k for k, n in collections.Counter(keys).items() if n > 1) == []

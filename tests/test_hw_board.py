# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole board: board.kicad_sch, with the channel and its seven sheets under it, read as one netlist.

Checked here: KiCad's ERC on the whole board; every port joins the sheets that share it; only the barrier's parts join
the input side to the isolated side; every fitted part can be ordered or is fitted by hand; no part runs above 80% of
its voltage rating or 60% of its power rating; the shared supplies carry no more than their sources can give; no
supply can be lifted by another through a signal; the parts fit the floor plan (hardware/tools/fit.py); and bom.csv
is the schematic's parts list. The sheets' own tests hold the detailed sums; this file adds what only the whole
board shows, and cites those tests where it takes a figure from them. Known open cases are marked xfail, strictly.
"""
import collections
import csv
import itertools
import pathlib
import re

import numpy as np
import pytest

import bom
import fit
import kicad
import netlist
from netlist import kind, si

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = ROOT / "hardware" / "channel"
BOARD = HERE / "board.kicad_sch"
with open(ROOT / "hardware" / "lib" / "parts.csv", newline="") as f:
    PARTS = {row["mpn"]: row for row in csv.DictReader(f)}

# A part's sheet is its reference's hundreds: R101 is on input, U1001 on bench (common.md)
SHEETS = {1: "input", 2: "primary", 3: "trips_input", 4: "flyback", 5: "link", 6: "housekeeping", 7: "trips_output",
          8: "linear", 9: "control", 10: "bench"}


@pytest.fixture(scope="module")
def nl():
    return netlist.read(BOARD)


def sheet_of(ref: str) -> str:
    return SHEETS[int(re.sub(r"\D", "", ref)) // 100]


def fitted(nl) -> list:
    return [p for p in nl.parts.values() if not p.dnp]


# ------------------------------------------------------------------------------------------------------------ ERC

# What KiCad still reports on the whole board, each with its reason
WARNINGS = {
    ("ground_pin_not_ground", "/channel/link/: Symbol U501 Pin 9 [GND2, Power input, Line]"):
        "the isolator's GND2 is on COM, the isolated side's ground: a hierarchical net, not a ground symbol, because "
        "the isolated side has no global power symbols (common.md)",
}


def test_erc_reports_no_error_and_only_the_listed_warnings():
    found = kicad.erc(BOARD)
    assert [(v.type, v.description, v.where) for v in found if v.severity == "error"] == []
    assert sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v in found) == sorted(WARNINGS)


# ---------------------------------------------------------------------------------------------------- the net table

# Each net between sheets and the sheets it joins: the sheets' ports (hierarchical labels) and the input side's four
# global nets. Where common.md's table differs, the sheets and design section 12 rule (task 16 notes).
NET_TABLE = {
    "GNDP": {"input", "primary", "trips_input", "flyback", "link", "housekeeping"},
    "VIN": {"input", "flyback"},
    "10V": {"input", "primary", "flyback", "housekeeping"},
    "3V3P": {"input", "primary", "trips_input", "link"},
    "SCL": {"input", "primary"},
    "SDA": {"input", "primary"},
    "RUN_SET": {"primary", "trips_input"},
    "RUN_OFF": {"primary", "trips_input"},
    "RUN": {"primary", "trips_input"},
    "BUTTON_N": {"primary", "trips_input"},
    "TEST_PULSE": {"primary", "trips_input"},
    "TEST_FITTED": {"primary", "trips_input"},
    "HK_OFF": {"primary", "housekeeping"},
    "BOOT0_P": {"primary", "link"},
    "RX_P": {"primary", "link"},
    "TX_P": {"primary", "link"},
    "TRIP_PWM_P": {"primary", "link"},
    "GATE_DRV": {"trips_input", "flyback"},
    "ISENSE": {"trips_input", "flyback"},
    "ISENSE_RTN": {"trips_input", "flyback"},
    "GATE_P": {"trips_input", "link"},
    "OUTPUT_ENABLE_P": {"trips_input", "link"},
    "COM": {"flyback", "link", "housekeeping", "trips_output", "linear", "control", "bench"},
    "+9V3": {"flyback", "housekeeping", "trips_output", "linear", "control"},
    "-9V3": {"housekeeping", "control"},
    "+5V": {"flyback", "housekeeping", "trips_output", "linear", "control", "bench"},
    "-5V": {"housekeeping", "trips_output", "linear", "control"},
    "3V3": {"flyback", "link", "housekeeping", "trips_output", "control", "bench"},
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
    "OUT": {"trips_output", "linear", "control", "bench"},
    "DAC_V": {"linear", "control"},
    "DAC_I": {"linear", "control"},
    "IMON": {"linear", "control"},
    "REG_TEMP": {"linear", "control"},
    "SENSE_SEL": {"linear", "control"},
    "OUT_SENSE": {"linear", "control", "bench"},
    "OUT_RTN": {"linear", "bench"},
    "LOAD_STEP": {"control", "bench"},
    "NRST": {"control", "bench"},
    "SWCLK": {"control", "bench"},
    "SWDIO": {"control", "bench"},
}
GLOBALS = ("GNDP", "VIN", "10V", "3V3P")


def labels(kind_: str) -> dict[str, set]:
    """Each label of the kind on the ten sheets, and the sheets that have it."""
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

# The only parts that may join the input side to the isolated side (design section 2)
BARRIER = {"T401": "T1, the flyback transformer", "T601": "T2, the housekeeping transformer",
           "U501": "ISO7762F, the isolator", "C504": "the barrier capacitor, not fitted"}


def groups(nl, leave_out=()) -> dict[str, int]:
    """Each net's group: nets joined through any part, fitted or not, except those left out."""
    parent = {net: net for p in nl.parts.values() for net in p.pins.values()}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for p in nl.parts.values():
        if p.ref in leave_out:
            continue
        nets = list(p.pins.values())
        for a, b in zip(nets, nets[1:]):
            parent[root(a)] = root(b)
    return {net: root(net) for net in parent}


def side(nl) -> dict[str, str]:
    """"input" or "isolated" for every net that reaches GNDP or COM without crossing the barrier."""
    g = groups(nl, BARRIER)
    names = {g[nl.name("GNDP")]: "input", g[nl.name("COM")]: "isolated"}
    return {net: names[r] for net, r in g.items() if r in names}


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
    "VIN": (0.0, 29.4),                 # design section 2: 4.5-29.4 V at the sockets
    "10V": (0.0, 10.3),                 # tests/test_hw_input.py: 10 V ±3%
    "3V3P": (0.0, 3.4), "VCLK": (0.0, 3.4),         # TPS70933, ±1% (tests/test_hw_housekeeping.py)
    "NUC_VIN": (0.0, 10.3), "NUC_3V3": (0.0, 3.6),  # through D201; the Nucleo's 3V3 (UM2397 Table 6, p. 13)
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
    # LM51581 SEPIC (tests/test_hw_input.py): switch node up to VIN + 10V + a diode; the coupled winding swings to
    # -VIN while the switch is on and to 10V + a diode while D103 conducts
    "C110.2": (0.0, 29.4 + 10.3 + 0.5), "D103.A": (-29.4, 10.8),
    # T2's secondary, rectified to +9V3 by D601-D604; the pumps for -9V3 swing the other way
    "SEC_A": (-0.6, 10.8), "SEC_B": (-0.6, 10.8), "D605.A": (-10.8, 0.6), "D607.A": (-10.8, 0.6),
    # T2's primary: the bridge driver's outputs and the blocking capacitor's far end
    "U603.OUTA": (0.0, 10.3), "U603.OUTB": (0.0, 10.3), "T601.1": (-10.3, 10.3),
    # TPS560430X: switch node and the bootstrap above it
    "U605.SW": (-0.7, 10.2), "U605.CB": (-0.7, 15.2),
    # the red socket, which reversed leads take below GNDP (design section 4.1)
    "J101.1": (-29.4, 29.4),
}
# ICs whose signal pins stay inside other levels than their supplies': the Nucleo runs its pins from its own 3.3 V
IC_LEVELS = {"NUCLEO-G431KB": RAILS["NUC_3V3"]}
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
                elif p.ref.startswith("U") and p.mpn in IC_LEVELS:
                    found.append(IC_LEVELS[p.mpn])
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
                own = IC_LEVELS.get(p.mpn) or (min(span[n][0] for n in p.pins.values() if n in rails),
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

    def across(self, a: str, b: str) -> float:
        """The most that can stand between two nets, either way round."""
        wa, wb = self.weights.get(self.node[a]), self.weights.get(self.node[b])
        if wa is None or wb is None:
            (lo_a, hi_a), (lo_b, hi_b) = self.level(a), self.level(b)
            return max(hi_a - lo_b, hi_b - lo_a)
        lo, hi = self.bounds(wa - wb)
        return max(-lo, hi)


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


# Pairs of pins an IC's rating is for, where it is not simply across its supplies: (pin, pin, volts, source)
IC_PAIRS = {
    "LT3032": [("INP", "GND", 20.0, "LT3032 p. 2: IN+ to GND 20 V"), ("GND", "INN", 20.0, "IN- to GND -20 V")],
    "LT3081": [("IN", "OUT", 40.0, "3081fc p. 2: IN to OUT 40 V"), ("IN", "SET", 40.0, "IN to SET 40 V")],
    "INA237": [("Vin+", "GND", 85.0, "SBOSA20 p. 3: IN+, IN- and VBUS -0.3 to 85 V"),
               ("Vbus", "GND", 85.0, "VBUS"), ("Vin+", "Vin-", 40.0, "±40 V across IN+ and IN-"),
               ("VS", "GND", 6.0, "VS 6 V")],
}
# ICs on a logic or analogue supply held inside the supply's recommended range: that range is their limit, not
# 80% of the absolute rating (the absolute rating is no working figure for a supply pin)
IC_OPERATING = {
    "STM32G474": (3.6, "DS12288: VDD and VDDA 1.71-3.6 V"),
    "AD7124-4": (3.6, "Rev. D p. 9: AVDD 2.9-3.6 V at full power, IOVDD 1.65-3.6 V"),
    "DAC80502": (5.5, "SLASEL1 p. 5: VDD 2.7-5.5 V"),
}
# Suppressors and clamps work at their breakdown by design; their power is checked below
CLAMPS = {
    "D101": "SMCJ30CA across the sockets; tests/test_hw_input.py and test_hw_input_surge.py check its clamp",
    "D402": "SMCJ20A in the primary clamp; design section 4.3",
    "D403": "SMCJ20A in the primary clamp; design section 4.3",
    "D702": "BZT52C10, KILL's 10 V clamp (trips_output); its current is limited by the 39k from MID",
}
# Parts with no voltage rating in parts.csv, and why none is needed
NO_VOLTAGE_RATING = {
    "FB901": "ferrite bead between 3V3 and VDDA: 3.4 V at most, and next to none across it",
    "J101": "binding post; the sockets' insulation is the enclosure's (design section 6)",
    "J102": "binding post", "J1001": "binding post", "J1002": "binding post",
    "JP401": "solder jumper, open as fitted",
    "L101": "input filter inductor: its DCR drop only",
    "L102": "SEPIC coupled inductor: TI's calculator and tests/test_hw_input.py size it; winding-to-winding is "
            "the coupling capacitor's voltage, 29.6 V, well inside a wound part's insulation",
    "L401": "ripple filter inductor: its DCR drop and the MID ripple, 50 mV at most",
    "L601": "buck inductor: 10.2 V at most across it",
    "NT901": "net tie", "NT1001": "net tie",
    "R101": "current plate resistor: no working voltage limit is given; its drop is I x 0.1 Ohm",
    "R102": "current resistor: 2.6 A x 10 mOhm = 26 mV", "R401": "current resistor: 10.3 A x 10 mOhm = 0.10 V",
    "R801": "ballast: 2 A x 50 mOhm = 0.10 V",
    "T401": "T1, the planar transformer: its insulation is the footprint's (tests/test_hw_t1.py, test_planar.py)",
    "U201": "the Nucleo: VIN 7-12 V (UM2397), NUC_VIN 10.3 V at most",
}
# A worst-case figure where the sum over the nets' bounds is too blunt: (volts, why)
VOLTAGE_FIGURES = {
    "C108": (5.5, "COMP's network: COMP is the LM51581's error amplifier output, inside its own VCC; assumed 5.5 V, "
                  "the datasheet's COMP range is not in the repository's notes"),
    "C110": (29.6, "the SEPIC's coupling capacitor holds VIN, 29.4 V at most, and a ripple of 0.3 A x D / (f C) = "
                   "0.3 x 0.27 / (388 kHz x 1.9 µF) = 0.11 V (tests/test_hw_input.py)"),
    "C116": (13.9, "the LM74700's pump: VCAP to ANODE stops at 13.9 V at most (tests/test_hw_input.py)"),
    "C805": (35.6, "U802's compensation: VO to V_CV, which sits at V_FB at DC: VAMP 35.5 V to V_FB, 0 V or a "
                   "diode's 0.1 V below with OUT reversed"),
    "C807": (35.6, "U804's compensation: IO to I_CI, which sits at I_FB at DC; I_FB is IA's 0 V or more"),
    "Q101": (29.4, "reversed leads: the source at -29.4 V, the drain held near 0 V; forwards it conducts. The "
                   "surge's ringing is the sheet's own business (tests/test_hw_input_surge.py)"),
    "Q805": (35.6, "PNP clamp, emitter on VO (35.5 V at most), collector through D802 to V_FB (0 V or a little "
                   "under): VCE 35.6 V at most"),
    "Q806": (35.5, "PNP clamp, emitter on OUT_B (MID_F, 35.5 V, at most), collector through 22k and D803 to VSET "
                   "(DAC_V through 10k, 0 V or more)"),
    "Q807": (35.6, "PNP clamp, emitter on IO, collector through D805 to I_FB (IA's 0 V or more)"),
}
# Known open: limits a physical figure misses; each is reported (task 16 report) with its options
VOLTAGE_OPEN = {
    "C818": (40.65, "SD and SDCOM of U802 float with 10 nF between (2057f p. 22); with nothing known of their "
                    "internal bias the bound is the whole supply, VAMP 35.5 V to -5V's -5.15 V: 81% of 50 V"),
    "C819": (40.65, "as C818, for U803"),
    "C820": (40.65, "as C818, for U804"),
    "U801": (35.5, "the LT3081's IN to OUT with the output shorted while MID is at its 35.5 V highest: 89% of "
                   "40 V. Inside its absolute rating; firmware lowers MID after a short"),
}


def stress(nl, dc, sides, p) -> tuple[float, float | None, str]:
    """(the most voltage the part must stand, what it is allowed, between which pins): drain to source, collector
    to emitter, an IC's own pairs or its supplies, or any two pins of any other part on one side of the barrier.
    Allowed is 80% of the rating, or an IC supply's recommended top (IC_OPERATING); None with no rating."""
    names = nl.names(p)
    by = {names.get(n, n): net for n, net in p.pins.items()}
    max_v = rating(p, "max_v")
    allowed = VOLTAGE_SHARE * max_v if max_v else None
    if p.ref.startswith("Q"):
        a, b = ("D", "S") if "D" in by else ("C", "E")
        return dc.across(by[a], by[b]), allowed, f"{a}-{b}"
    pairs = next((v for k, v in IC_PAIRS.items() if p.mpn.startswith(k)), None)
    if pairs:
        return max(((dc.across(by[a], by[b]), VOLTAGE_SHARE * v, f"{a}-{b}") for a, b, v, _ in pairs),
                   key=lambda f: f[0] / f[1])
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
    blunt. A figure stands only while the bounds alone would fail, so none outlives its reason."""
    sides, found = side(nl), []
    for p in rated(nl):
        if p.ref in CLAMPS or p.ref in NO_VOLTAGE_RATING or p.ref in VOLTAGE_OPEN:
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
            found.append(f"{p.ref} ({p.mpn}): {volts:.1f} V {pins} against {allowed:.1f} V")
    assert found == []


def test_voltage_lists_name_fitted_parts_and_the_unrated_have_no_rating(nl):
    parts = {p.ref: p for p in rated(nl)}
    for ref in {**CLAMPS, **NO_VOLTAGE_RATING, **VOLTAGE_FIGURES, **VOLTAGE_OPEN}:
        assert ref in parts, ref
    for ref in NO_VOLTAGE_RATING:
        assert rating(parts[ref], "max_v") is None, f"{ref} has a max_v: check it instead"


@pytest.mark.parametrize("ref", [pytest.param(r, marks=pytest.mark.xfail(strict=True, reason=VOLTAGE_OPEN[r][1]))
                                 for r in VOLTAGE_OPEN])
def test_known_open_voltage(nl, dc, ref):
    """Known open (task 16 report): the figure misses 80% of the rating."""
    p = nl.parts[ref]
    volts, allowed, pins = stress(nl, dc, side(nl), p)
    assert VOLTAGE_OPEN[ref][0] <= volts + 0.05, "the bounds no longer reach the figure"
    assert VOLTAGE_OPEN[ref][0] <= allowed, f"{ref} {pins}: {VOLTAGE_OPEN[ref][0]} V against {allowed:.1f} V"


# Power where the nets' DC bounds cannot tell it: transistors, suppressors, resistors in series with a capacitor
# (whose current is AC), and resistors the bounds overstate. (watts, rating if not parts.csv's, why)
POWER_FIGURES = {
    "D402": (0.86, None, "half the clamp's 1.65 W at T1's 0.40 µH leakage (design section 4.3), 0.86 W at the drawn "
                         "footprint's worst 0.415 µH (task 16 report)"),
    "D403": (0.86, None, "as D402"),
    "Q401": (1.1, None, "design section 6.1: MOSFETs, gate drive and core 0.5-1.1 W in all, taken whole for each"),
    "Q402": (1.1, None, "as Q401"),
    "Q802": (0.006, None, "holds SET with -5V lost: the SET clamp's 17 mA at most, 20 Ohm"),
    "Q803": (0.94, (150 - 25) / 70.0, "the fail-safe load with 33 V held on OUT and -5V lost: 0.94 W "
                                      "(tests/test_hw_linear.py); rated (150 - 25) °C / 70 K/W on its 6 cm² of copper"),
    "Q804": (0.29, None, "the 8 mA sink: 33.75 V x 8.6 mA (linear sheet)"),
    "Q901": (4e-5, None, "shorts DAC_V while the rails are down: 1.02 mA x 36 mV (control sheet)"),
    "R101": (0.72, None, "damping: the flyback's 2.68 A RMS ripple, 2.68² x 0.1 Ohm (tests/test_hw_input.py)"),
    "R102": (0.069, None, "2.6 A² x 10.15 mOhm, hot (tests/test_hw_input.py)"),
    "R109": (1e-4, None, "COMP's network: ½ C V² = 7 µJ per full swing of 470 nF to 5.5 V"),
    "R215": (1e-6, None, "BUTTON_N's 200 Ohm: U203's Ioff, 10 µA, in use. A fault, firmware making PA1 an output "
                         "against U203, would put 3.6 V / 197 Ohm through it: 67 mW, inside its 0.1 W (primary sheet)"),
    "R301": (1.1e-3, None, "carries the share of R401's drop round ISENSE_RTN: 0.103 V at the 10.3 A trip"),
    "R401": (1.07, None, "10.3 A, the trip, taken as RMS: 10.3² x 10.1 mOhm"),
    "R402": (0.044, None, "gate drive: 38 nC x 10.3 V x 200 kHz, R402's share against ROH 5 Ohm and ROL 0.5 Ohm "
                          "(typical, p. 6) (flyback sheet)"),
    "R405": (0.9, None, "the snubber: 0.9 W at 29.4 V in (tests/test_power_stage.py, flyback sheet)"),
    "R406": (0.047, None, "gate drive: 40.7 nC x 10.2 V x 200 kHz, its share as R402's"),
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
    "R811": (5.1e-5, None, "REG_TEMP: 160 µA at 150 °C into 2k"),
    "R814": (2.9e-3, None, "the divider's lower leg: 35.5 V / 6.6 across 10k"),
    "R818": (2.9e-3, None, "as R814"),
    "R822": (0.044, None, "U802's compensation: the most a full 40.65 V swing could put across 36k"),
    "R830": (5e-3, None, "IA's feedback: 11.5 x IMON, 0.66 V at 3 A, across 11.5k"),
    "R836": (8e-3, None, "U804's compensation: ½ x 10 nF x 40.65² = 8 µJ per full swing, a thousand a second"),
    "R917": (1.5e-6, None, "VREF to the DAC: 0.38 mA at most (control sheet) in 10 Ohm"),
    "R925": (1e-5, None, "REG_TEMP to the ADC: 0.32 V at most across 10k"),
    "R1001": (1e-3, None, "the load step's gate: 3600 pF x 5.17² per cycle; under 1 mW at 10 kHz"),
}
# Parts whose power is not a single figure here, and where it is checked
POWER_ELSEWHERE = {
    "U801": "the LT3081: no power rating; 3.0 W at full load (design section 6.1) against its Tj 125 °C, with its "
            "thermal limit behind that. No thermal sum on the sheet yet: open for layout (task 16 report)",
}


def series_rc(nl) -> set[str]:
    """Resistors with an end that meets only capacitors: their current is AC, which DC bounds cannot see."""
    found = set()
    for p in fitted(nl):
        if kind(p) != "R":
            continue
        for net in set(p.pins.values()):
            others = [r for r, _ in nl.net(net) if r != p.ref and not nl.parts[r].dnp
                      and nl.parts[r].symbol != "Connector:TestPoint"]
            if others and all(kind(nl.parts[r]) == "C" for r in others):
                found.add(p.ref)
    return found


def test_no_part_takes_more_than_60_percent_of_its_power_rating(nl, dc):
    """Every resistor: its worst voltage squared over its least value, unless POWER_FIGURES gives the figure.
    Every other part with a power rating needs a figure. A resistor's figure stands only while the bounds alone
    would fail, or while its current is AC."""
    found, ac = [], series_rc(nl)
    for p in rated(nl):
        max_w = rating(p, "max_w")
        if p.ref in POWER_FIGURES:
            watts, own, _ = POWER_FIGURES[p.ref]
            limit = own or max_w
            if watts > POWER_SHARE * limit:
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


# ------------------------------------------------------------------------------------------------- supply budgets

# Each rail's loads by sheet, at most, in A, from each sheet's notes ("Loads") unless said otherwise
LOADS = {
    "3V3P": {"input": (1e-3, "INA237 IQ, assumed 1 mA (the input sheet gives none)"),
             "primary": (55e-6 + 0.31e-3 + 3.4e-3 + 0.33e-3 + 10e-6,
                         "TMP709, R209, the test jumper's LED and R212, U203"),
             "trips_input": (3.0e-3, "REF3425 and its load, comparators, switches, logic, R317"),
             "link": (9.5e-3, "ISO7762F VCC1 9.4 mA, U502, U503, R505")},
    "3V3": {"control": (56e-3 + 1.1e-3 + 15e-6 + 3.4e-3 + 4 * 0.34e-3 + 34e-6,
                        "STM32G474 56 mA (DS12288 Table 21, p. 89, as tests/test_hw_housekeeping_rails.py takes it), "
                        "AD7124 1.1 mA, MCP9700A, R913 3.4 mA, four pull-ups 0.34 mA, R940"),
            "trips_output": (10e-3, "TLV3501 5 mA, comparators, logic, the timers while held"),
            "flyback": (0.49e-3, "U403, the bleed's limiter and request"),
            "link": (7.6e-3, "ISO7762F VCC2 7.5 mA, R502-R504"),
            "bench": (34e-6, "R1002 while LOAD_STEP is high")},
    "+5V": {"flyback": (0.12e-3, "U404 and its resistors"), "trips_output": (0.45e-3, "R734-R735"),
            "control": (0.17e-3, "AIN4's divider"), "bench": (1.52e-3, "U1001 with its input at 3.4 V, R1003")},
    "-5V": {"linear": (14.5e-3, "the amplifiers 5.8 mA, the sink 8.6 mA"), "control": (0.20e-3, "AIN5's divider"),
            "trips_output": (1.1e-6, "R732")},
    # straight from the raw rail, not through a regulator
    "+9V3": {"flyback": (8.4e-3, "the rectifier's gate drive at 200 kHz"),
             "trips_output": (3.4e-3, "REF3425, LM2901AV, R714-R715"),
             "control": (3.6e-3, "VDAC: DAC, REF5025, divider, TLV767"),
             "linear": (5.8e-3, "VAMP, while MID_F is under about 9 V")},
    "-9V3": {"control": (0.0, "Q901's gate only")},
}
# What tests/test_hw_housekeeping_rails.py simulates T2's rails at (its low corner), in A
SIMULATED = {"3V3": 100e-3, "+5V": 15e-3, "-5V": 15e-3, "+9V3": 8.3e-3, "LT3032_GND": 1e-3}
BUCK_EFFICIENCY = 0.75          # the TPS560430X at its highest load, as tests/test_hw_housekeeping_rails.py assumes
V3V3_MAX, V9V3_MIN = 3.377, 7.5
LDO_3V3P = 50e-3                # TPS70933 from 10V: (125 - 50) °C / 212.1 °C/W / (10.3 - 3.3) V = 51 mA (input sheet)
# 10V, 0.3 A from the LM51581 (tests/test_hw_input.py I_10V)
I_10V = 0.3
HOUSEKEEPING_10V = (99e-3 + 3.8e-3, "the bridge's simulated mean at the low corner, 0.962 W at 9.7 V, and the "
                                    "driver's own IDD (task 10 report)")
VCLK_LOAD = 6.5e-3              # tests/test_hw_housekeeping.py vclk_load: the TPS70933's most
NUCLEO = 60e-3                  # assumed: UM2397 gives none; the board feeds only the STM32G431 and LD39050
FLYBACK_10V = 8.4e-3            # the primary's gate drive (flyback sheet)


def total(rail: str) -> float:
    return sum(i for i, _ in LOADS[rail].values())


def test_3v3p_is_inside_its_regulators_heat_limit():
    assert total("3V3P") <= LDO_3V3P, f"{total('3V3P') * 1e3:.1f} mA"


@pytest.mark.parametrize("rail", ["3V3", "+5V", "-5V"])
def test_isolated_rails_are_inside_what_housekeeping_was_simulated_at(rail):
    assert total(rail) <= SIMULATED[rail], f"{rail}: {total(rail) * 1e3:.1f} mA"


def raw_rails(loads) -> tuple[float, float]:
    """The current T2's rectified rails give, from +9V3 at its least: straight, the LT3032's positive side and its
    ground current, and the buck's input; from -9V3: the LT3032's negative side and ground current."""
    buck = V3V3_MAX * loads["3V3"] / BUCK_EFFICIENCY / V9V3_MIN
    plus = loads["+9V3"] + loads["+5V"] + SIMULATED["LT3032_GND"] + buck
    minus = loads["-9V3"] + loads["-5V"] + SIMULATED["LT3032_GND"]
    return plus, minus


def test_raw_rails_carry_no_more_than_housekeeping_was_simulated_at():
    """The board puts more straight on +9V3 than the simulation's 8.3 mA (VDAC, trips_output, VAMP), but less
    through the buck: what T2 and its rectifiers see is the sum."""
    board = raw_rails({r: total(r) for r in LOADS})
    simulated = raw_rails({**SIMULATED, "-9V3": 0.0})
    assert board[0] <= simulated[0], f"+9V3: {board[0] * 1e3:.1f} mA against {simulated[0] * 1e3:.1f} mA"
    assert board[1] <= simulated[1], f"-9V3: {board[1] * 1e3:.1f} mA against {simulated[1] * 1e3:.1f} mA"


def left_for_the_fan() -> float:
    """10V's 0.3 A less the flyback's gate drive, housekeeping (bridge, driver, VCLK), 3V3P through its LDO and
    the Nucleo (assumed): what the fan may take."""
    return I_10V - FLYBACK_10V - HOUSEKEEPING_10V[0] - VCLK_LOAD - total("3V3P") - NUCLEO


def test_10v_leaves_room_for_the_fan():
    """105 mA is left with the Nucleo at 60 mA: the fan header (J201) takes a fan of up to 1 W at 10 V."""
    assert left_for_the_fan() >= 0.1, f"{left_for_the_fan() * 1e3:.0f} mA"


# -5V lost: what flows out of its loads goes through D809 (BAT46WJ, 0.35 V at most at 10 mA, p. 4)
MINUS_5V_LOST = {"linear": (5.8e-3, "the amplifiers' supply current, out of V-"),
                 "control": (54e-6, "AIN5's divider from VREF"),
                 "trips_output": (1.1e-6, "R732")}


def test_minus_5v_lost_puts_at_most_10_ma_through_d809(nl):
    assert nl.between("-5V", "COM") and any(p.mpn.startswith("BAT46WJ") for p in nl.between("-5V", "COM"))
    assert sum(i for i, _ in MINUS_5V_LOST.values()) <= 10e-3


def capacitance(nl, rail: str, ground: str) -> float:
    return sum(si(p.value, "F") for p in nl.between(rail, ground) if kind(p) == "C")


def test_3v3p_charging_does_not_reset_housekeeping(nl):
    """When the 3V3P regulator starts, its capacitors (+10%, at most 3.4 V) take their charge from 10V's. Counting
    only the hybrid capacitor at -20%, 10V still stays far above what keeps VCLK over its supervisor's threshold:
    TPS3809 2.99 V at most plus the TPS70933's 0.65 V dropout (tests/test_hw_housekeeping.py)."""
    charge = capacitance(nl, "3V3P", "GNDP") * 1.1 * 3.4
    hybrid = [p for p in nl.between("10V", "GNDP") if p.mpn.startswith("EEHZ")]
    assert len(hybrid) == 1
    dip = charge / (si(hybrid[0].value, "F") * 0.8)
    assert 9.7 - dip >= 2.99 + 0.65, f"{charge * 1e6:.0f} µC, {dip:.2f} V"



# ----------------------------------------------------------------------------------------------- back-powering

# Supplies that are one for this purpose: VDDA is 3V3 through FB901, VREF comes from VDAC, the Nucleo's pins run
# from its own 3.3 V
SAME_SUPPLY = {"VDDA": "3V3", "VREF": "VDAC", "NUC_VIN": "NUC_3V3"}
DRIVING_PINS = ("output", "bidirectional", "tri_state", "power_out")
# Every signal from a part on one supply into an IC on another, on one side of the barrier, and why it cannot lift
# the second supply beyond what its sheet allows. (from, to, net)
CROSSINGS = {
    ("+5V", "3V3", "BLEED_DRV"): "into U405's SEL: the TMUX1101's logic takes 5.5 V whatever VDD (flyback sheet)",
    ("+9V3", "3V3", "ZC_REF"): "-5V through R732, 4.7 MOhm: 1.1 µA (trips_output sheet)",
    ("3V3", "+5V", "BLEED_REF"): "known open: see test_nothing_lifts_a_lost_plus_5v",
    ("3V3", "+5V", "LOAD_STEP"): "U1001's input takes -0.5 to 7 V whatever VCC and leaks 1 µA (bench sheet)",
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
for net in ("BUTTON_N", "RUN", "RUN_OFF", "RX_P", "SDA", "TX_P"):
    CROSSINGS[("3V3P", "NUC_3V3", net)] = ("into the Nucleo: a fitted Nucleo runs whenever 10V is up, from its VIN "
                                          "(primary sheet)")
for net in ("BOOT0_P", "BUTTON_N", "RUN", "RUN_OFF", "RUN_SET", "RX_P", "TEST_FITTED", "TEST_PULSE", "TRIP_PWM_P"):
    CROSSINGS[("NUC_3V3", "3V3P", net)] = ("the Nucleo on its USB with the board unpowered: 243 µA at most into 3V3P, "
                                          "0.54 V (tests/test_hw_primary.py)")
for net in ("SCL", "SDA"):
    CROSSINGS[("NUC_3V3", "3V3P", net)] = "the INA237's bus pins take 6 V whatever VS (Ruling AW, input sheet)"
CROSSINGS[("NUC_3V3", "VCLK", "HK_OFF")] = ("into U607's D: an LVC input, 6.5 V whatever VCC and no current with VCC "
                                           "at 0 (Ioff; housekeeping sheet)")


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
    rb = control.val(p["R913"]) * (1 + control.tol(p["R913"]))

    def source(tops, bottom, volts):
        top = sum(control.val(p[r]) * (1 - control.tol(p[r])) for r in tops)
        bot = control.val(p[bottom]) * (1 + control.tol(p[bottom]))
        return volts * bot / (top + bot), top * bot / (top + bot)

    def lift(cases):
        g = sum(1 / rth for _, rth in cases)
        return rb * sum((v - control.CLAMP_VF_HOT_LOW) / rth for v, rth in cases) / (1 + rb * g)

    assert nl.between("VREF", "VREF_ADC") == [p["R936"]] and nl.on(nl.one("STM32G474"), "PB2") == nl.name("VREF_ADC")
    vref = (2.50125, control.val(p["R936"]) * (1 - control.tol(p["R936"])))
    battery = [source(["R906"], "R907", control.OUT_CASE), vref]
    held = battery + [source(["R904"], "R905", control.MID_CASE), source(["R901", "R902"], "R903", control.MID_CASE)]
    assert lift(battery) <= 0.7, f"{lift(battery):.3f} V"
    assert lift(held) <= control.BOR0_LOW, f"{lift(held):.3f} V"


ESD_VF = 0.3            # V, an IC input's clamp to its supply, hot, at tens of µA: assumed


@pytest.mark.xfail(strict=True, reason="known open: with +5V lost, 3V3 lifts it through R422 and U404's input clamp "
                                       "(task 16 report)")
def test_nothing_lifts_a_lost_plus_5v(nl):
    """KILL rises with +5V lost only if nothing holds +5V up (tests/test_hw_linear.py, trips_output's KILL_5V: Q703's
    gate from +5V through 10k over 100k). On the flyback sheet BLEED_REF is 3V3 through R422 (100k) over R423
    (191k), and U404 (TLV3201) on +5V has it on IN-: its clamp to V+ feeds a lost +5V, whose loads are trips_output's
    110k and control's 30k (R927, R928). Figures: 22 µA, +5V at 0.52 V, Q703's gate at 0.47 V against
    the BSS138LT1G's 0.5 V least threshold. Allowed: nothing (the linear sheet chose D808 so that 44 µA could not
    hold it up)."""
    p = nl.parts
    top, bottom = si(p["R422"].value, "Ω") * 0.99, si(p["R423"].value, "Ω") * 1.01
    thevenin, rth = V3V3_MAX * bottom / (top + bottom), top * bottom / (top + bottom)
    loads = [si(p["R734"].value, "Ω") + si(p["R735"].value, "Ω"), si(p["R927"].value, "Ω") + si(p["R928"].value, "Ω")]
    rl = 1 / sum(1 / (r * 1.01) for r in loads)
    lifted = (thevenin - ESD_VF) * rl / (rl + rth)
    current = (thevenin - ESD_VF - lifted) / rth
    assert current <= 0, f"{current * 1e6:.0f} µA into +5V: {lifted:.2f} V, Q703's gate {lifted * 100 / 110:.2f} V"


# ------------------------------------------------------------------------------------------------------------ fit

CHANNEL_WIDTH = 50.0        # mm across the channel area (design section 6)
FIT_OPEN = {
    "back": "known open: the back needs 2,747 mm² of its 2 x 1,100 (125%): the input side's flyback parts 1,272, "
            "the 10 V rail 613, trips_input 528, the bridge driver 333 (task 16 report)",
    "front": "known open: the front needs 6,754 mm² of its 2 x 2,100 (161%): flyback's isolated side 2,221, linear "
             "2,070, trips_output 1,115, control 1,011, housekeeping's rails 338 (task 16 report)",
}


@pytest.fixture(scope="module")
def fitted_plan(nl):
    return fit.report(nl, side(nl))


def test_fit_counts_every_fitted_part_once(nl, fitted_plan):
    placed = [r for reg in fitted_plan.by_region.values() for r in reg.on_top + reg.below]
    expected = [p.ref for p in fitted(nl) if p.symbol != "Connector:TestPoint"]
    assert sorted(set(placed)) == sorted(expected)
    assert len(placed) == len(expected) + len(fit.BOTH_SIDES)


@pytest.mark.parametrize("name", [pytest.param(r, marks=pytest.mark.xfail(strict=True, reason=FIT_OPEN[r]))
                                  if r in FIT_OPEN else r for r in fit.CAPACITY])
def test_each_region_fits_on_each_side(fitted_plan, name):
    """Tall and high-current parts on top, the rest below until the bottom is full (hardware/tools/fit.py)."""
    r = fitted_plan.by_region[name]
    assert r.top <= r.capacity and r.bottom <= r.capacity, \
        f"{name}: top {r.top:.0f} and bottom {r.bottom:.0f} mm² of {r.capacity:.0f}"


def test_t2_and_the_isolator_fit_beside_t1(nl):
    """The barrier crosses T1 where its core is widest, and T2 and the isolator straddle it beside T1, their two
    rows of pads either side of it, so each takes its short side across the channel. T1 sits off-centre to share
    the 50 mm (notes: the isolator's side has room to spare)."""
    t1, t2, iso = (fit.courtyard(nl.parts[r].footprint) for r in ("T401", "T601", "U501"))
    for part, (w, h) in (("T601", t2), ("U501", iso)):
        assert w > h, f"{part}: its rows of pads are not along x"
    assert t1[1] + t2[1] + iso[1] <= CHANNEL_WIDTH, f"{t1[1]:.2f} + {t2[1]:.2f} + {iso[1]:.2f} mm"


# ------------------------------------------------------------------------------------------------------ parts list


def test_parts_list_is_the_schematics(nl):
    """hardware/channel/bom.csv as hardware/tools/bom.py writes it from the board's netlist."""
    assert bom.BOM.read_text() == bom.text(nl), "run .venv/bin/python hardware/tools/bom.py"


def test_parts_list_notes_the_stock_of_every_scarce_part(nl):
    rows = {r["mpn"]: r for r in csv.DictReader(bom.BOM.open(newline="")) if r["fitted"] != "no"}
    for mpn in bom.STOCK:
        assert rows[mpn]["stock"].startswith(bom.STOCK_DATE), mpn

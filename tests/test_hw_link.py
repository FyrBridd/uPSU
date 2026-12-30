# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The link sheet: the ISO7762F that carries every signal across the barrier (design section 4.2).

The netlist checks find each signal's channel by its wiring. The simulations run the drawn sheet through
spice.subckt with one side or the other unpowered.
"""
import re

import pytest

import erc
import kicad
import netlist
import sim
import spice
from netlist import kind, si
from hw_common import PARTS, ROOT

SHEET = ROOT / "hardware" / "channel" / "link.kicad_sch"
PORTS = ["3V3P", "GNDP", "RX_P", "TRIP_PWM_P", "BOOT0_P", "OUTPUT_ENABLE_P", "GATE_P", "TX_P",
         "MID_OVER_N", "3V3", "COM", "MID", "RX", "TRIP_PWM", "BOOT0", "OUTPUT_ENABLE", "GATE_OUT", "TX"]
HIER = [p for p in PORTS if p not in ("3V3P", "GNDP")]
# Section 4.2's table: (input-side net, isolated-side net, from the input side)
SIGNALS = [("GATE_P", "GATE_OUT", False), ("TX_P", "TX", False), ("RX_P", "RX", True),
           ("TRIP_PWM_P", "TRIP_PWM", True), ("OUTPUT_ENABLE_P", "OUTPUT_ENABLE", True), ("BOOT0_P", "BOOT0", True)]
FROM_NUCLEO = ["RX_P", "TRIP_PWM_P", "BOOT0_P"]     # driven by the primary controller (pins.csv)
FORWARD, REVERSE = "ABCD", "EF"                    # ISO7762F, SLLSER1H p. 5
DECOUPLING = 100e-9                                # SLLSER1H p. 31: 0.1 µF at each supply
PULL_MAX = 100e3                                   # pins.md: a resistor of at most 100 kΩ to the safe level
# Where each output must rest while no side drives it: (net, rail it is pulled to)
PULLS = {"GATE_P": "GNDP", "OUTPUT_ENABLE": "COM", "TRIP_PWM": "COM", "BOOT0": "COM",
         "TRIP_PWM_P": "GNDP", "BOOT0_P": "GNDP", "RX_P": "3V3P"}
LOW = 0.1           # V: "low" in the simulations, well below the 0.8 V any receiver needs
NUCLEO_OHMS = 50    # the Nucleo's output: VOH at least VDD - 0.4 V at 8 mA (DS12589 Table 55)


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def iso(nl):
    return nl.one("ISO7762F")


def buffered(nl, net: str) -> str:
    """The net a signal reaches through a buffer: a unit of the SN74LVC3G17, or an SN74LVC1G11 with its three inputs
    joined (Y = A.B.C, SCES487J p. 3: 1 A, 3 B, 4 Y, 6 C); or the net itself."""
    for p in nl.parts.values():
        if p.mpn.startswith("SN74LVC3G17"):
            for a, y in (("1", "7"), ("3", "5"), ("6", "2")):        # 1A-1Y, 2A-2Y, 3A-3Y (SCES470F p. 3)
                if p.pins.get(a) == nl.name(net):
                    return p.pins[y]
        if p.mpn.startswith("SN74LVC1G11") and {p.pins[n] for n in "136"} == {nl.name(net)}:
            return p.pins["4"]
    return nl.name(net)


def behind(nl, net: str) -> str:
    """The net on the module's side of the one resistor in series with a connector pin's net (TX_P's), or the net itself
    if there is none. A resistor to 3V3P or GNDP is a pull, not in series."""
    rails = {nl.name("3V3P"), nl.name("GNDP")}
    found = [n for p in (nl.parts[ref] for ref, _ in nl.net(net)) if kind(p) == "R"
             for n in p.pins.values() if n != nl.name(net) and n not in rails]
    assert len(found) <= 1, (net, found)
    return found[0] if found else nl.name(net)


def test_references_are_5xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+5\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. Besides those, KiCad reports only what follows from that: the
    isolator inputs fed from a port alone are not driven, a port that meets a single pin here is isolated, and GND2
    is on COM, which is a port rather than a ground symbol (no global grounds on the isolated side). KiCad does not
    report every unconnected port (it leaves out BOOT0's, though not when R504 is removed), so the ports it names
    are checked to be ports, not to be all of them.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(HIER)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    expected = sorted([("pin_not_driven", "/: Symbol U501 Pin 4 [INC, Input, Line]"),
                       ("pin_not_driven", "/: Symbol U501 Pin 10 [INF, Input, Line]"),
                       ("pin_not_driven", "/: Symbol U501 Pin 11 [INE, Input, Line]"),
                       ("ground_pin_not_ground", "/: Symbol U501 Pin 9 [GND2, Power input, Line]")]
                      + [("isolated_pin_label", f"/: Hierarchical Label '{n}'")
                         for n in ("OUTPUT_ENABLE_P", "TX_P", "RX", "GATE_OUT", "TX", "MID_OVER_N")])
    assert known == expected


def test_each_signal_crosses_on_one_channel_of_its_direction(nl):
    u = iso(nl)
    used = []
    for p_net, i_net, forward in SIGNALS:
        src = buffered(nl, p_net) if forward else nl.name(i_net)
        ins = [x for x in FORWARD + REVERSE if nl.on(u, f"IN{x}") == src]
        assert len(ins) == 1, f"{p_net}: reaches IN{ins}"
        letter = ins[0]
        assert letter in (FORWARD if forward else REVERSE), f"{p_net} is on channel {letter}"
        out = nl.on(u, f"OUT{letter}")
        assert (out if forward else buffered(nl, out)) == (nl.name(i_net) if forward else behind(nl, p_net)), \
            f"{p_net}: channel {letter}'s output"
        used.append(letter)
    assert sorted(used) == list("ABCDEF")


def test_supplies_are_the_two_sides_and_decoupled(nl):
    u = iso(nl)
    # pins 1 VCC1, 8 GND1, 16 VCC2, 9 GND2 (SLLSER1H p. 5)
    assert (u.pins["1"], u.pins["8"]) == (nl.name("3V3P"), nl.name("GNDP"))
    assert (u.pins["16"], u.pins["9"]) == (nl.name("3V3"), nl.name("COM"))
    for vcc, gnd in (("3V3P", "GNDP"), ("3V3", "COM")):
        caps = [p for p in nl.between(vcc, gnd) if kind(p) == "C"]
        assert sum(si(p.value, "F") for p in caps) >= DECOUPLING, f"{vcc}: {[p.ref for p in caps]}"
    buf = nl.one("SN74LVC3G17")
    assert (buf.pins["8"], buf.pins["4"]) == (nl.name("3V3P"), nl.name("GNDP"))
    tx = nl.one("SN74LVC1G11")         # SCES487J p. 3: 2 GND, 5 VCC
    assert (tx.pins["5"], tx.pins["2"]) == (nl.name("3V3P"), nl.name("GNDP"))
    caps = [p for p in nl.between("3V3P", "GNDP") if kind(p) == "C" and si(p.value, "F") >= DECOUPLING]
    assert len(caps) >= 4, [p.ref for p in caps]       # one at each of U501's VCC1, U502, U503 and the optocoupler


def test_barrier_capacitor_is_drawn_and_not_fitted(nl):
    """Across the barrier only the isolator, the MID watcher's optocoupler and the barrier capacitor, which is not
    fitted, and rated for the 500 V test with margin."""
    found = [p for p in nl.parts.values() if sorted(p.pins.values()) == sorted([nl.name("GNDP"), nl.name("COM")])]
    assert len(found) == 1 and found[0].dnp and kind(found[0]) == "C", [p.ref for p in found]
    assert float(PARTS[found[0].mpn]["max_v"]) >= 1000
    side1 = {nl.name(n) for n in ("3V3P", "GNDP", "RX_P", "TRIP_PWM_P", "BOOT0_P", "OUTPUT_ENABLE_P", "GATE_P",
                                  "TX_P", "MID_OVER_N")} | {buffered(nl, n) for n in FROM_NUCLEO} \
        | {nl.on(iso(nl), f"OUT{x}") for x in REVERSE} | {behind(nl, "TX_P")}
    for p in nl.parts.values():
        if p not in (iso(nl), nl.one("TLP2361"), found[0]):
            nets = set(p.pins.values())
            assert nets <= side1 or not nets & side1, f"{p.ref} joins the two sides"


def test_each_output_rests_at_its_safe_level(nl):
    for net, rail in PULLS.items():
        found = [p for p in nl.between(net, rail) if kind(p) == "R"]
        assert len(found) == 1 and si(found[0].value, "Ω") <= PULL_MAX, f"{net}: {[p.ref for p in found]}"


def test_controller_pins_reach_only_parts_that_take_them_unpowered(nl):
    """The ISO7762F's pins would power an unpowered VCC1 through their clamps (SLLSER1H p. 29, note 2; p. 6: at most
    VCC1 + 0.5 V), so the primary controller's pins, the three it drives and TX_P, on which its loader holds a
    pull-up (pins.csv), reach it only through LVC parts on 3V3P, whose pins take 6.5 V with VCC at 0 and pass at
    most 10 µA (Ioff: SCES470F pp. 4-5, SCES487J pp. 4-5), and resistors. TX_P meets its series resistor only, and the
    net behind that is checked too."""
    assert {kind(nl.parts[ref]) for ref, _ in nl.net("TX_P")} == {"R"}
    for net in FROM_NUCLEO + ["TX_P", behind(nl, "TX_P")]:
        for ref, pin in nl.net(net):
            part = nl.parts[ref]
            assert kind(part) == "R" or part.mpn.startswith("SN74LVC"), f"{net}: {ref} pin {pin}"


# ----------------------------------------------------------------------------------------------- simulations


NODES = {"3V3P": "v3p", "GNDP": "0", "3V3": "v3", "COM": "0"}


def run(nl, supplies: dict, drives: dict, measures: str, stop: str = "2u") -> dict:
    """supplies: 3V3P and 3V3 in volts. drives: a net to a source's wave, through NUCLEO_OHMS."""
    text = spice.subckt(nl, "link", PORTS)
    lines = [f"X1 {' '.join(NODES.get(p, p.lower()) for p in PORTS)} link",
             f"V3p v3p 0 {supplies['3V3P']}", f"V3 v3 0 {supplies['3V3']}"]
    for net, wave in drives.items():
        lines += [f"Vd_{net} d_{net.lower()} 0 {wave}", f"Rd_{net} d_{net.lower()} {net.lower()} {NUCLEO_OHMS}"]
    for net in HIER:
        if net not in drives and net not in ("3V3", "COM"):
            lines.append(f"Rload_{net} {net.lower()} 0 1e9")
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "1n",
                                   "stop": f"{stop} 0 1n", "measures": measures}).meas


def test_each_signal_crosses_within_30_ns(nl):
    """Both sides powered: an edge on each input reaches its output within 30 ns (buffer 5.4 ns, isolator 17 ns
    at most; SCES470F p. 6, SLLSER1H p. 20)."""
    drives = {src: "PULSE(0 3.3 0.5u 1n 1n 0.5u 2u)" for src in ("RX_P", "TRIP_PWM_P", "BOOT0_P", "OUTPUT_ENABLE_P",
                                                                  "GATE_OUT", "TX")}
    measures = []
    for p_net, i_net, forward in SIGNALS:
        out = (i_net if forward else p_net).lower()
        measures.append(f"meas tran t_{out} when v({out})=1.65 rise=1")
    m = run(nl, {"3V3P": 3.3, "3V3": 3.3}, drives, "\n".join(measures))
    for p_net, i_net, forward in SIGNALS:
        out = (i_net if forward else p_net).lower()
        assert 0 < m[f"t_{out}"] - 0.5e-6 < 30e-9, f"{out}: {m[f't_{out}']}"


@pytest.mark.parametrize("level", [0.0, 3.3])
def test_gate_p_is_low_with_the_isolated_side_unpowered(nl, level):
    """3V3 at 0; GATE_OUT and TX held at 0 or at 3.3 V (as if a part of the isolated side were stuck)."""
    m = run(nl, {"3V3P": 3.3, "3V3": 0}, {"GATE_OUT": str(level), "TX": str(level)},
            "meas tran gate max v(gate_p) from=0.5u to=2u")
    assert m["gate"] < LOW


@pytest.mark.parametrize("level", [0.0, 3.3])
def test_isolated_outputs_are_low_with_the_input_side_unpowered(nl, level):
    """3V3P at 0; the Nucleo, on its own USB supply, drives its pins at 0 or 3.3 V."""
    m = run(nl, {"3V3P": 0, "3V3": 3.3}, {net: str(level) for net in FROM_NUCLEO + ["OUTPUT_ENABLE_P"]},
            "\n".join(f"meas tran {n} max v({n}) from=0.5u to=2u" for n in ("output_enable", "trip_pwm", "boot0")))
    for n in ("output_enable", "trip_pwm", "boot0"):
        assert m[n] < LOW, f"{n}: {m[n]:.3f} V"

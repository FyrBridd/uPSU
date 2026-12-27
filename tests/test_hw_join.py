# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module on its test carrier: what neither netlist shows alone. hardware/tools/join.py joins the two at
J101-J1101 and J1001-J1201.

Checked here: the Nucleo, powered alone, cannot power the module's 3V3P through any of its pins; every signal between
supplies ends at a part that blocks; each Nucleo pin meets what pins.csv says it does, and which of them meet a module
output with no resistor between (known open); the isolated rails carry the carrier's loads too; and the load step
stays off without its signal or its supply, and with the outlet's one COM pin open, with a debug probe plugged in or
not. Datasheets: TI SN74AHCT125 SCLS264R; the others as in the two boards' own tests.
"""
import copy
import heapq
import math
import re

import pytest

import connectors
import join
import netlist
import test_hw_board as board
from hw_common import PARTS, ROOT, check_rail
from known_open import KnownOpen
from netlist import kind
from test_hw_carrier import (CLAMP_VTH, DRV_II, DRV_VIL, LEAK, P5V, Q_IGSS, SHEET as CARRIER, THROUGH, TMUX_SEL, V3V3,
                             load_step, primary_rows)
from test_hw_control import IMON_ERROR_MAX, TT_A_MAX, TT_LEAK
from test_hw_inlet import NUC_3V3, PULL_MAX, PULL_OPPOSED, RF, one, val

MODULE = ROOT / "hardware" / "channel" / "board.kicad_sch"
MATES = {"J101": "J1101", "J1001": "J1201"}


@pytest.fixture(scope="module")
def carrier() -> netlist.Netlist:
    return netlist.read(CARRIER)


@pytest.fixture(scope="module")
def nl(carrier) -> netlist.Netlist:
    return join.join(netlist.read(MODULE), carrier, MATES)


def series(nl, start: str, ends: set[str]) -> dict[str, float]:
    """Each net that start reaches through resistors, and the least resistance in between, every resistor at its
    lowest. Any other two-pin part but a capacitor counts as a short: a diode either way round, the switch pressed, the
    test jumper fitted. A path stops at the nets in ends, which are among those returned if reached."""
    found, todo = {}, [(0.0, nl.name(start))]
    while todo:
        ohms, net = heapq.heappop(todo)
        if net in found:
            continue
        found[net] = ohms
        if net in ends:
            continue
        for p in (nl.parts[ref] for ref, _ in nl.net(net)):
            if not p.dnp and len(p.pins) == 2 and kind(p) != "C":
                step = val(p) * (1 - RF) if kind(p) == "R" else 0.0
                for far in p.pins.values():
                    heapq.heappush(todo, (ohms + step, far))
    return found


# ------------------------------------------------------------------------------------------------- back-powering

LIFT_I_MAX, LIFT_V_MAX = 243e-6, 0.54   # into an unpowered 3V3P, and what R317 may then hold it at


def test_a_powered_nucleo_cannot_power_3v3p(nl):
    """3V3P at 0 V, the Nucleo on its own USB, and every pin of pins.csv set as an output, high, at its supply's most,
    3.6 V. From each pin every path is followed through the parts that pass DC (series()), over both boards. What
    reaches 3V3P: through a resistor, 3.6 V over the path's resistance; at an LVC pin on 3V3P its Ioff, 10 µA, and
    at a TMUX1102's SEL 0.05 µA, all of it taken as reaching the rail. Any other part on 3V3P that a path meets
    fails the test, and so does a path into another of the module's supplies. R317, 3V3P's bleed, takes the sum."""
    rail, nucleo = nl.name("3V3P"), nl.one("NUCLEO-G431KB")
    others = {nl.name(n) for n in ("10V", "VIN", "VCLK", "NUC_VIN", "NUC_3V3")}
    paths = {}
    for row in primary_rows():
        reached = series(nl, nl.on(nucleo, row["pin"]), {rail, nl.name("GNDP")} | others)
        assert not others & set(reached), f"{row['signal']} reaches {others & set(reached)}"
        for net, ohms in reached.items():
            if net in (rail, nl.name("GNDP")):
                continue
            for ref, pin in nl.net(net):
                p = nl.parts[ref]
                if p.dnp or ref == nucleo.ref or kind(p) == "C" or p.symbol == "Connector:TestPoint":
                    continue
                key = (row["signal"], ref, pin)
                if len(p.pins) == 2:
                    if rail in p.pins.values():
                        ohms_in = ohms + (val(p) * (1 - RF) if kind(p) == "R" else 0.0)
                        assert ohms_in > 0, f"{key} joins the pin to 3V3P"
                        paths[key] = NUC_3V3[1] / ohms_in
                elif p.mpn.startswith("TMUX1102") and pin == "4":
                    paths[key] = TMUX_SEL
                elif p.mpn.startswith(tuple(LEAK)):
                    paths[key] = LEAK["SN74LVC"] if rail in p.pins.values() else 0.0
                else:
                    raise AssertionError(f"{key}: {p.mpn} is not known to block")
    pull = one(nl, "BUTTON", "3V3P")
    assert ("BUTTON_READ", pull.ref, "1") in paths, "the button's line"
    current = sum(paths.values())
    lift = current * val(one(nl, "3V3P", "GNDP")) * (1 + RF)
    figures = ", ".join(f"{s} {r}.{n} {a * 1e6:.2f}" for (s, r, n), a in sorted(paths.items())) \
        + f" µA: {current * 1e6:.1f} µA, {lift:.3f} V"
    assert current <= LIFT_I_MAX and lift <= LIFT_V_MAX, figures


# The controller's own supplies, as board.RAILS and board.SAME_SUPPLY: through D1103; the Nucleo's 3V3 (UM2397 Table 6,
# p. 13), from which its pins run
RAILS = {"NUC_VIN": (0.0, 10.3), "NUC_3V3": (0.0, 3.6)}
SAME_SUPPLY = {"NUC_VIN": "NUC_3V3"}
# The signals between supplies that cross a connector, as board.CROSSINGS: (from, to, net)
CROSSINGS = {
    ("3V3", "+5V", "LOAD_STEP"): "U1201's input takes -0.5 to 7 V whatever VCC and leaks 1 µA (SCLS264R pp. 5, 6)",
    ("NUC_3V3", "VCLK", "HK_OFF"): "into U607's D: an LVC input, 6.5 V whatever VCC and no current with VCC at 0 "
                                   "(Ioff; housekeeping sheet)",
}
for net in ("RUN", "RUN_OFF", "RX_P", "TX_P"):
    CROSSINGS[("3V3P", "NUC_3V3", net)] = "into the Nucleo: a fitted Nucleo runs whenever 10V is up, from its VIN"
for net in ("BOOT0_P", "BUTTON", "RUN", "RUN_OFF", "RUN_SET", "RX_P", "TEST_FITTED", "TEST_PULSE", "TRIP_PWM_P"):
    CROSSINGS[("NUC_3V3", "3V3P", net)] = "the Nucleo on its USB: test_a_powered_nucleo_cannot_power_3v3p"
# The parts that may be at the receiving end: their pins take the signal with their own supply at 0. The Nucleo's
# STM32G431 takes 4 V with VDD at 0 (DS12589 Table 14, p. 69)
BLOCKS = ("SN74LVC", "TMUX1102", "SN74AHCT125", "NUCLEO")


def test_every_signal_between_supplies_passes_a_part_that_blocks(nl, monkeypatch):
    """tests/test_hw_board.py's CROSSINGS check on both boards, with the carrier's supplies; each signal that crosses a
    connector ends only at parts that BLOCKS names."""
    for name, span in RAILS.items():
        monkeypatch.setitem(board.RAILS, name, span)
    for name, supply in SAME_SUPPLY.items():
        monkeypatch.setitem(board.SAME_SUPPLY, name, supply)
    found, listed = board.crossings(nl), {**board.CROSSINGS, **CROSSINGS}
    assert sorted(set(found) - set(listed)) == []
    assert sorted(set(listed) - set(found)) == [], "listed but no longer drawn"
    for key in CROSSINGS:
        for how in found[key]:
            into = nl.parts[how.rsplit(" ", 1)[1]]
            assert into.mpn.startswith(BLOCKS), f"{key}: {into.ref} ({into.mpn})"


# The parts past the outlet whose pins take a voltage above their unpowered supply, as board.FAIL_SAFE
FAIL_SAFE = {"SN74AHCT125N": (("input",), DRV_II, "inputs -0.5 to 7 V whatever VCC, ±1 µA at VCC 0 to 5.5 V "
                                                  "(SCLS264R pp. 5, 6)")}


@pytest.fixture
def fail_safe(monkeypatch):
    for name, rule in FAIL_SAFE.items():
        monkeypatch.setitem(board.FAIL_SAFE, name, rule)


def test_kill_rises_with_5v_lost(nl, fail_safe):
    """tests/test_hw_board.py's test_kill_rises_with_a_rail_lost for +5V, which the load step's gate driver runs
    from: with it lost, LOAD_STEP may feed it through the driver."""
    board.test_kill_rises_with_a_rail_lost(nl, "+5V")


# ------------------------------------------------------------------------------------------------ the controller's pins


def test_each_controller_pin_meets_what_pins_csv_says(nl):
    """Each primary row of pins.csv, from the Nucleo's pin to the module. The pin is on the row's net. A signal that the
    module drives (connectors.csv) has one output on it, or for TEST_FITTED, behind its resistor, none; one that it
    receives has no output but the Nucleo's, and an IC's input. A row whose safe level is low or high has a resistor
    to that level, of at most 100 kOhm, or 4.7 kOhm against the loader's pull, on the net or, for BUTTON_READ, on
    BUTTON."""
    nucleo = nl.one("NUCLEO-G431KB")
    way = {p.signal: p.direction for p in connectors.read() if p.connector == "inlet"}
    crossing = set()
    for row in primary_rows():
        signal = THROUGH.get(row["signal"], row["signal"])
        assert nl.on(nucleo, row["pin"]) == nl.name(signal), row
        line = "BUTTON" if signal == "BUTTON_READ" else signal
        if line != signal:
            assert one(nl, signal, line)
        types = [nl.types[r, pin].split("+")[0] for r, pin in nl.net(line) if r.startswith("U") and r != nucleo.ref]
        if line in way:
            crossing.add(line)
            expected = 1 if way[line] == "out" and line != "TEST_FITTED_IN" else 0
            assert types.count("output") == expected, (line, types)
            assert set(types) <= {"input", "output"}, (line, types)
            assert way[line] == "out" or "input" in types, (line, types)
        else:
            assert types == [], (line, types)
        if row["safe"] != "any":
            level = "GNDP" if row["safe"] == "low" else "3V3P"
            opposed = ("pull-up" if level == "GNDP" else "pull-down") in row["loader"]
            at = "TEST_FITTED" if line == "TEST_FITTED_IN" else line
            assert val(one(nl, at, level)) <= (PULL_OPPOSED if opposed else PULL_MAX), row
    assert crossing == {s for s, d in way.items() if d in ("in", "out")}


# KiCad's types of a pin that can drive a net
DRIVES = {"output", "tri_state", "bidirectional", "open_collector", "open_emitter", "power_out"}
DIRECT_RECORDED = {"RUN": {"U311"}, "TX_P": {"U503"}}   # the signal, and what drives it
DIRECT_OPEN = ("known open: RUN and TX_P leave the module straight from a logic output, U311's Q and U503. If firmware "
               "sets the primary controller's pin there as an output by mistake, the two outputs oppose each other "
               "with nothing in between to limit the current. RUN is also U310's input, the gate's AND, and no sum "
               "here shows that the level between the two stays under U310's threshold with the latch cleared. A "
               "resistor in series on the module's side of each connector pin, about 1 kOhm, with U310 staying on "
               "U311's side of RUN's, would close it (channel design, section 12)")


def direct_outputs(nl, module_parts) -> dict[str, set[str]]:
    """The primary rows of pins.csv whose pin meets an output of a module's part with no resistor on the way, and those
    parts. The paths are series()'s: a 0 Ohm link counts as no resistor, and so does any other two-pin part that it
    follows."""
    nucleo, found = nl.one("NUCLEO-G431KB"), {}
    rails = {nl.name(n) for n in ("GNDP", "3V3P", "10V", "VIN", "VCLK", "NUC_VIN", "NUC_3V3")}
    for row in primary_rows():
        for net, ohms in series(nl, nl.on(nucleo, row["pin"]), rails).items():
            if ohms == 0 and net not in rails:
                drivers = {r for r, pin in nl.net(net) if r in module_parts and not nl.parts[r].dnp
                           and nl.types[r, pin].split("+")[0] in DRIVES}
                if drivers:
                    found.setdefault(row["signal"], set()).update(drivers)
    return found


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=DIRECT_OPEN)
def test_no_module_output_meets_a_controller_pin_directly(nl, carrier):
    """Firmware may set any pin of the primary controller as an output, by mistake. An output of the module that the
    pin meets must then be behind a resistor. Only that there is a resistor is checked, not its value or its place. The
    set of pins without one is held exactly, so one more fails, and so does a cure of either."""
    found = direct_outputs(nl, nl.parts.keys() - carrier.parts.keys())
    figures = ", ".join(f"{signal} from {' and '.join(sorted(refs))}" for signal, refs in sorted(found.items()))
    assert found == DIRECT_RECORDED, f"no resistor: {figures or 'none'}; not the recorded set"
    if found:
        raise KnownOpen(f"no resistor: {figures}")


# ------------------------------------------------------------------------------------------------- supply budgets

# SN74AHCT125N, SCLS264R p. 6, at VCC 5.5 V and to 85 °C: ICC, and what each input at 3.4 V adds
DRV_ICC, DRV_DICC = 20e-6, 1.5e-3
# The ST-LINK/V2-ISOL on J1206 pins 1 and 2. UM1075 gives no figure for VAPP: 0.5 mA was measured on two probes (ST
# community, "ST-Link/V2 ISOL consumes current from the target", 21 June 2019); twice that is taken
PROBE_I = 1e-3


def carrier_loads(nl) -> dict[str, float]:
    """A, at most, that the carrier takes from each isolated rail: the driver with every input that is not on a ground
    or its supply at 3.4 V, its gate's pull-down, LOAD_STEP's pull-down while the controller holds it high, the
    probe."""
    q, drv = load_step(nl)
    held = {nl.name("COM"), nl.name("+5V")}
    high = sum(1 for pin, net in drv.pins.items() if nl.types[drv.ref, pin] == "input" and net not in held)
    return {"+5V": DRV_ICC + high * DRV_DICC + P5V[1] / (val(one(nl, q.pins["1"], "COM")) * (1 - RF)),
            "3V3": V3V3[1] / (val(one(nl, "LOAD_STEP", "COM")) * (1 - RF)) + PROBE_I}


@pytest.mark.parametrize("rail", ("3V3", "+5V", "+9V3"))
def test_rails_carry_the_carriers_loads_too(nl, carrier, rail):
    """The module's loads (board.LOADS) with the carrier's, against the regulators' limits there. +9V3 feeds both
    regulators. Nothing else on the carrier meets +5V or 3V3, and nothing there meets a raw rail or -5V.

    The debug probe's 1 mA on 3V3 (PROBE_I) is an assumption: twice a forum measurement, with no datasheet figure. With
    it 3V3 carries 101.4 mA of 105 mA, so 3.6 mA remains: the probe may take 4.6 mA before the limit."""
    _, drv = load_step(nl)
    probe = nl.one("DC3-2.54-20PAS")
    for supply, allowed in (("+5V", {drv.ref}), ("3V3", {probe.ref})):
        assert {r for r, _ in nl.net(supply) if r in carrier.parts and kind(carrier.parts[r]) != "C"
                and carrier.parts[r].symbol != "Connector:TestPoint"} == allowed, supply
    for raw in ("+9V3", "-9V3", "-5V"):
        assert not {r for r, _ in nl.net(raw)} & set(carrier.parts), raw
    more = carrier_loads(nl)
    loads = {r: board.total(r) + more.get(r, 0.0) for r in board.LOADS}
    check_rail(rail, loads, board.SIMULATED, board.BUCK_EFFICIENCY)


# ------------------------------------------------------------------------------------------------- the load step

RIMON_V_PER_A = 0.2     # IMON: 1 kOhm at 1/5000 of the output current (linear sheet)
L801_OHMS = 34e-3       # DLW5BTM102TQ2L, a winding (linear sheet)
GATE_OFF = CLAMP_VTH[0] / 2     # V: Q1201 is off, as in tests/test_hw_carrier.py: half the IRLZ44N's least threshold


def test_load_step_is_off_without_its_signal_or_supply(nl, fail_safe):
    """No signal (the controller in reset, or the pin between the boards open): LOAD_STEP meets the controller's pin,
    the driver's input and R1202 only, and rests under VIL against both leakages. No supply: with the outlet's +5V pin
    open, all that can reach the gate is what LOAD_STEP's leakage feeds into the driver, 1 µA, and the gate's own
    100 nA, both in R1203; with +5V itself lost, the driver's output is no higher than the lifted rail (VO is at most
    VCC), which backfeed() finds."""
    q, drv = load_step(nl)
    pull, down = one(nl, "LOAD_STEP", "COM"), one(nl, q.pins["1"], "COM")
    stm32 = nl.one("STM32G474")
    assert {r for r, _ in nl.net("LOAD_STEP") if nl.parts[r].symbol != "Connector:TestPoint"} \
        == {stm32.ref, drv.ref, pull.ref}
    rest = (DRV_II + TT_LEAK) * val(pull) * (1 + RF)
    assert rest < DRV_VIL, f"LOAD_STEP open rests at {rest:.3f} V"
    assert nl.on(drv, "14") == nl.name("+5V")
    fed = (DRV_II + Q_IGSS) * val(down) * (1 + RF)
    assert fed < GATE_OFF, f"+5V's pin open: the gate at {fed:.3f} V"
    levels, _ = board.backfeed(nl, "+5V")
    lifted = levels[nl.name("+5V")] + Q_IGSS * val(down) * (1 + RF)
    assert lifted < GATE_OFF, f"+5V lost: the gate at {lifted:.3f} V"


def with_pin_open(nl, carrier, signal: str) -> tuple[netlist.Netlist, str]:
    """The joined netlist with the outlet's pin for the signal open, and the net the carrier's side is then on: a
    new one if that was the signal's only pin, and otherwise the same, as the other pins still join it."""
    if len(connectors.signals("outlet")[signal]) > 1:
        return nl, nl.name(signal)
    whole, cut = nl.name(signal), f"{signal}_CUT"
    out = copy.copy(nl)
    out.parts = {ref: p._replace(pins={n: cut if net == whole and ref in carrier.parts else net
                                       for n, net in p.pins.items()}) for ref, p in nl.parts.items()}
    moved = {(ref, pin) for ref, pin in nl.net(signal) if ref in carrier.parts}
    out._nets = {**nl._nets, whole: nl._nets[whole] - moved, cut: moved}
    out._names = {**nl._names, cut: cut}
    return out, cut


def lifted_ground(cut, ends: tuple[str, ...], probe: bool = False) -> float:
    """What the carrier's own ground can rise to, in V, once it has lost the module's COM and returns only through
    resistors, each at its highest, to the nets in ends, which stay at the module's ground. All that U1201 takes
    from +5V is its ICC, and it must leave by that ground. A probe on the debug header adds its own current, from
    3V3 and so only up to 3V3. With no way back the ground follows the supply."""
    _, drv = load_step(cut)
    ends = {cut.name(n) for n in ends}
    reached = series(cut, cut.on(drv, "7"), ends | {cut.name(n) for n in ("+5V", "3V3", "OUT")})
    ohms = min((reached[n] for n in ends if n in reached), default=math.inf) * (1 + RF) / (1 - RF)
    volts = min(P5V[1], DRV_ICC * ohms)
    return max(volts, min(V3V3[1], (DRV_ICC + PROBE_I) * ohms)) if probe else volts


def check_com_open(cut, ground: str, probe: bool) -> str:
    """Empty if the load step is off and LOAD_STEP within its pin's rating, with the controller in reset and with it
    holding LOAD_STEP low; otherwise the figures."""
    q, _ = load_step(cut)
    returns = ("COM", "OUT_RTN", "QGND")
    reset, low = lifted_ground(cut, returns, probe), lifted_ground(cut, (*returns, "LOAD_STEP"), probe)
    leak = Q_IGSS * val(one(cut, q.pins["1"], ground)) * (1 + RF)
    figures = (f"the carrier's ground up to {reset:.3f} V with the controller in reset, {low:.3f} V with "
               f"LOAD_STEP held low, and Q1201's gate {leak:.3f} V more, against {GATE_OFF} V; LOAD_STEP up to {reset:.3f} V against "
               f"{TT_A_MAX} V")
    return "" if max(reset, low) + leak < GATE_OFF and reset <= TT_A_MAX else figures


@pytest.mark.parametrize("probe", (False, True), ids=("no_probe", "probe"))
def test_load_step_is_off_with_the_com_pin_open(nl, carrier, probe):
    """J1001's COM pin open, without and with a debug probe on the header. The carrier's COM is then a net of its own:
    U1201's ground and enable, the pull-downs of LOAD_STEP and the gate, the spare inputs, the header's grounds. R1204
    ties it to OUT_RTN, which has three pins and is the module's COM through R805. U1201's output is no lower than its
    own ground (VO is at least 0 V to it), and R1203 ties the gate to it too, so the gate stands at the lifted ground
    and its leakage's 0.022 V more. In 220 Ohm, 1.65% high, U1201's 20 µA make 4 mV, and with the probe's 1 mA
    (PROBE_I, an assumption) 0.228 V: the probe may take 2.1 mA before the gate reaches GATE_OFF. U1201's input clamp is
    not counted: the datasheet gives its current only. SWDIO, SWCLK and NRST meet only the header."""
    cut, ground = with_pin_open(nl, carrier, "COM")
    header = cut.one("DC3-2.54-20PAS")
    for net in ("SWDIO", "SWCLK", "NRST"):
        assert {r for r, _ in cut.net(net) if r in carrier.parts
                and carrier.parts[r].symbol != "Connector:TestPoint"} == {header.ref}, net
    figures = check_com_open(cut, ground, probe)
    assert not figures, figures


def test_an_open_3v3_pin_reaches_no_part_of_the_load_step(nl, carrier):
    """J1001's 3V3 pin open: on the carrier 3V3 goes to the debug header and nowhere else, so only the probe loses its
    supply. The load step runs from +5V, and no path through a two-pin part leads from there to it."""
    cut, supply = with_pin_open(nl, carrier, "3V3")
    header = cut.one("DC3-2.54-20PAS")
    assert {r for r, _ in cut.net(supply) if cut.parts[r].symbol != "Connector:TestPoint"} == {header.ref}
    assert set(series(cut, supply, set())) == {supply}


def test_the_resistor_from_com_to_out_rtn_carries_next_to_nothing(nl):
    """With every pin joined R1204 is across what carries the output's return from OUT_RTN to COM on the module: R805, a
    0 Ohm link of 50 mOhm at most, at 1.5 A; or the choke L801's winding if ever fitted in its place, 34 mOhm, taken at
    the 9 A that the outlet's three OUT_RTN pins are rated for. 75 mV or 306 mV across 216 Ohm divert 0.35 or 1.41 mA by
    R1204 and the COM pin. No current is sensed in the return (IMON is the LT3081's); the limit is IMON_ERROR_MAX's,
    0.4 mV on 0.2 V/A, 2 mA of output current. OUT_SENSE is read against COM, which moves against OUT_RTN by the
    diverted current in the same resistance: 17 or 48 µV, under the same 0.4 mV. R1204 loses 0.43 mW at most here, and
    less with the COM pin open."""
    between = {p.ref: p for p in nl.between("COM", "OUT_RTN")}
    link = between.pop("R805")
    (r,) = between.values()
    ohms = float(re.search(r"at most (\d+) mOhm", PARTS[link.mpn]["description"])[1]) * 1e-3
    pins = connectors.PIN_RATING * len(connectors.signals("outlet")["OUT_RTN"])
    rating = board.POWER_SHARE * float(PARTS[r.mpn]["max_w"])
    for way, amps in ((ohms, board.OUT_CURRENT), (L801_OHMS, pins)):
        volts = amps * way
        diverted = volts / (val(r) * (1 - RF))
        assert diverted <= IMON_ERROR_MAX / RIMON_V_PER_A, f"{diverted * 1e3:.2f} mA"
        assert diverted * way <= IMON_ERROR_MAX, f"{diverted * way * 1e6:.1f} µV"
        assert volts * diverted <= rating, f"{volts * diverted * 1e3:.2f} mW"
    assert (DRV_ICC + PROBE_I) ** 2 * val(r) * (1 + RF) <= rating

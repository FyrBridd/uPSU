# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The inlet sheet: the module's input-side connector and the few circuits beside it (module design, sections 4 and
5): the 3V3P regulator, the 10 V reservoir, the button's buffer and the saturation test jumper.

The netlist checks find each block by its wiring and do every sum from the drawn values at its worst. Those that need
the other end of a net read the trips_input, link and housekeeping sheets too. Datasheets: SN74LVC3G17 SCES470F;
TPS709 SBVS186H; SN74LVC1G11 SCES487J; KT-0603R (KENTO).
"""
import csv
import re

import pytest

import connectors
import erc
import kicad
import netlist
from hw_common import OVP, PARTS, ROOT, SCHMITT_GATES, Network, ceramic, mid_filter, only, refs, span
from netlist import kind, si
from test_hw_link import SHEET as LINK_SHEET
from test_hw_pins import PINS
from test_hw_trips_input import SHEET as TRIPS_SHEET

CHANNEL = ROOT / "hardware" / "channel"
SHEET = CHANNEL / "inlet.kicad_sch"
# The nets that go on to the channel sheet; BUTTON and TEST_FITTED_IN end at parts on this sheet
PORTS = ["TX_P", "RX_P", "TRIP_PWM_P", "BOOT0_P", "RUN_SET", "RUN_OFF", "TEST_PULSE", "RUN", "HK_OFF", "BUTTON_N",
         "TEST_FITTED", "MID_OVER_N", "MID_OK", "V10_OK"]
GLOBAL = {"VIN", "3V3P", "GNDP", "10V"}
DT = 65.0                                   # K: 25 to 90 °C on the board
RF = 0.01 + 100e-6 * DT                     # 0603WAF: 1%, 100 ppm/K
PULL_MAX, PULL_OPPOSED = 100e3, 4.7e3       # pins.md
DECOUPLING = 100e-9

V10 = (9.7, 10.3)                           # at the module's pins (module design, section 5)
V3V3P = (3.3 * 0.98, 3.3 * 1.02)            # TPS70933 (SBVS186H p. 5): ±2% over load, line and temperature
NUC_3V3 = (3.0, 3.6)                        # UM2397 Rev 2 Table 6, p. 13: the Nucleo's 3V3, CN3-14
# TPS70933, TI SBVS186G: EN must stay below 6.5 V (p. 4); on above 0.9 V (p. 6).
EN_MAX, EN_ON = 6.5, 0.9
LED_I = (1e-3, 8e-3)                        # an indicator's current, at least visible and inside 8 mA a pin
LVC_VIH = 2.0                               # SN74LVC1G at VCC 3.0-3.6 V (SCES487J p. 5 and the like)
LVC_EDGE = 10e-9                            # s/V: the slowest input edge an LVC gate takes at 3.3 V (SCES487J p. 5)
# SN74LVC3G17 (SCES470F p. 5): VT+ 1.5-1.87 V at VCC 3 V and 2.16-2.74 V at 4.5 V, its most taken on the line
# between; VT- at least 0.84 V at 3 V; VOH at least 2.3 V at -24 mA, VCC 3 V, so at most 29 Ohm out; II ±5 µA.
VT_PLUS = (1.5, 1.87 + (2.74 - 1.87) * (V3V3P[1] - 3.0) / 1.5)
VT_MINUS_MIN = 0.84
SCHMITT_ROUT = (3.0 - 2.3) / 24e-3
SCHMITT_II = 5e-6
BUTTON_N_LOAD = 50e-12                      # F: U313's 5 pF, a controller's pin, a test point and the tracks
# A pin set as an output against the buffer: at most 20 mA, the STM32G431's IIO (DS12589 Rev 6, Table 15, p. 69),
# and inside the SN74LVC3G17's ±50 mA continuous output current (SCES470F p. 4)
NUC_IIO, LVC_IO = 20e-3, 50e-3


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


@pytest.fixture(scope="module")
def sheets(nl):
    """The module's input side as it stands: this sheet and the channel's sheets that its nets reach."""
    return {"inlet": nl, "trips_input": netlist.read(TRIPS_SHEET), "link": netlist.read(LINK_SHEET),
            "housekeeping": netlist.read(CHANNEL / "housekeeping.kicad_sch")}


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def one(nl, a, b, which="R"):
    found = [p for p in nl.between(a, b) if kind(p) == which]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def caps(nl, a, b) -> list[float]:
    return [val(p) for p in nl.between(a, b) if kind(p) == "C"]


def led(nl, net: str):
    """The LED driven from net through one resistor, cathode (pin 1, K) on GNDP: (resistor, LED)."""
    found = []
    for p in nl.parts.values():
        if p.symbol == "Device:LED" and p.pins["1"] == nl.name("GNDP"):
            rs = [r for r in nl.between(net, p.pins["2"]) if kind(r) == "R"]
            found += [(r, p) for r in rs]
    assert len(found) == 1, f"{net}: {found}"
    return found[0]


def on_the_sheets(sheets, net: str) -> dict:
    """The sheets that have the net, by name."""
    found = {}
    for name, sheet in sheets.items():
        try:
            sheet.net(net)
        except KeyError:
            continue
        found[name] = sheet
    return found


def check_connector(nl, ref: str, connector: str) -> None:
    """Each pin of the connector is on its row's net in connectors.csv, a spare on none, and the fitted header has
    those pins and at least the current rating the table assumes."""
    j = nl.parts[ref]
    rows = [p for p in connectors.read() if p.connector == connector]
    assert set(j.pins) == {str(p.pin) for p in rows}
    for p in rows:
        got = j.pins[str(p.pin)]
        if p.direction == "spare":
            assert got.startswith("unconnected-") and len(nl.net(got)) == 1, (p, got)
        else:
            assert got == nl.name(p.signal), (p, got)
    amps = re.search(r"([\d.]+) A a pin", PARTS[j.mpn]["description"])
    assert amps and float(amps[1]) >= connectors.PIN_RATING, f"{ref}: {j.mpn}"


def check_erc(sheet, nl, ports: list, own: tuple = ()) -> None:
    """Alone, a sheet has no parent for its ports. KiCad reports nothing else, beyond a port that meets a single pin
    here, which it calls isolated. Power pins on a supply that another sheet drives are not driven here
    (tests/erc.py); own: the supplies this sheet drives, whose messages are kept."""
    found = erc.alone(kicad.erc(sheet), nl, own)
    named = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in named if m} <= set(ports)
    rest = {(v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, named) if not m}
    assert rest <= {("isolated_pin_label", f"/: Hierarchical Label '{n}'") for n in ports}


# ----------------------------------------------------------------------------------------------- the sheet


def test_references_are_1xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+1\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    check_erc(SHEET, nl, PORTS, own=("GNDP", "10V", "3V3P"))


def test_ports_and_global_labels(nl):
    """The input side's rails are global labels and only they are; the other nets that go on to the channel sheet are
    ports. Nothing of the isolated side is here."""
    text = SHEET.read_text()
    assert set(re.findall(r'\(global_label "([^"]+)"', text)) == GLOBAL
    assert set(re.findall(r'\(hierarchical_label "([^"]+)"', text)) == set(PORTS)
    assert set(re.findall(r'\(lib_id "power:([^"]+)"', text)) <= {"PWR_FLAG"}
    for net in ("COM", "3V3", "+9V3", "-9V3", "+5V", "-5V"):
        with pytest.raises(KeyError):
            nl.net(net)


# Module design, section 4: what the module does not have, by part number and by symbol
SHARED_PARTS = ("LM74700", "INA237", "LM51581", "SMCJ30CA", "AO3416", "TMP709", "NTMFS5C628NL", "NUCLEO", "FCR7350",
                "B2B-XH", "TS665CJ", "0154005")
SHARED_SYMBOLS = ("Device:Fuse", "Device:L", "Switch:", "Connector_Generic:Conn_01x01", "Connector:Conn_Coaxial",
                  "Connector:Screw_Terminal")


@pytest.mark.parametrize("name", ["inlet", "outlet"])
def test_no_shared_part_is_here(name):
    """No reverse protection, input monitor, 10 V converter, suppressor, fuse, socket, inductor, fan switch,
    thermostat, button or controller."""
    parts = netlist.read(CHANNEL / f"{name}.kicad_sch").parts.values()
    assert parts
    for p in parts:
        assert not p.mpn.startswith(SHARED_PARTS), (p.ref, p.mpn)
        assert p.symbol == "Device:LED" or not p.symbol.startswith(SHARED_SYMBOLS), (p.ref, p.symbol)


# ----------------------------------------------------------------------------------------------- the connector


def test_every_pin_goes_where_the_table_says(nl):
    check_connector(nl, "J101", "inlet")


# The connector's name for a signal and its pins.csv row, where the two differ: pins.md, local names
PIN_ROW = {"BUTTON": "BUTTON_READ"}


def test_received_signals_rest_at_their_safe_level(sheets):
    """One pin of the connector open, or no base fitted: every signal the module receives whose safe level is low or
    high has a resistor to that level on the module, of at most 100 kOhm, or 4.7 kOhm where the pull of the
    controller's loader opposes it (pins.md). Only RX_P may rest at any level."""
    with open(PINS, newline="") as f:
        rows = {r["signal"]: r for r in csv.DictReader(f) if r["board"] == "primary"}
    held, free = set(), set()
    for pin in (p for p in connectors.read() if p.connector == "inlet" and p.direction == "in"):
        row = rows[PIN_ROW.get(pin.signal, pin.signal)]
        if row["safe"] not in ("low", "high"):
            free.add(pin.signal)
            continue
        level = "GNDP" if row["safe"] == "low" else "3V3P"
        opposed = ("pull-up" if level == "GNDP" else "pull-down") in row["loader"]
        limit = PULL_OPPOSED if opposed else PULL_MAX
        found = [p for name, sheet in on_the_sheets(sheets, pin.signal).items() if level in sheet_rails(sheet)
                 for p in sheet.between(pin.signal, level) if kind(p) == "R" and val(p) <= limit]
        assert found, f"{pin.signal} open does not rest at {level}"
        held.add(pin.signal)
    assert held == {"RUN_SET", "RUN_OFF", "HK_OFF", "BOOT0_P", "TRIP_PWM_P", "TEST_PULSE", "BUTTON"}
    assert free == {"RX_P"}


def sheet_rails(sheet) -> set[str]:
    return {n for n in ("GNDP", "3V3P") if on_the_sheets({"": sheet}, n)}


# ----------------------------------------------------------------------------------------------- 10 V and 3V3P


def test_3v3p_regulator_runs_from_10v_alone(nl):
    """From tests/test_hw_input.py. 10V is now what the module's pins may see, 9.7-10.3 V; its overshoot is still the
    LM51581's, 1.13 times (SNVSBZ7 p. 8)."""
    ldo = nl.one("TPS70933")
    assert nl.on(ldo, "IN") == nl.name("10V")
    assert nl.on(ldo, "OUT") == nl.name("3V3P")
    assert nl.on(ldo, "GND") == nl.name("GNDP")
    en = nl.on(ldo, "EN")
    assert en.startswith("Net-("), f"EN is on a labelled net, {en}, which could reach another sheet"
    top, bottom = only(nl.between("10V", en), "R"), only(nl.between(en, "GNDP"), "R")
    assert refs(nl, en) == {ldo.ref, top.ref, bottom.ref}
    lo, hi = V10
    (t0, t1), (b0, b1) = span(top), span(bottom)
    assert hi * OVP * b1 / (b1 + t0) <= EN_MAX
    assert lo * b0 / (b0 + t1) >= EN_ON


def test_reservoir_holds_10v_through_3v3ps_start(sheets):
    """tests/test_hw_board.py's test_3v3p_charging_does_not_reset_housekeeping on this sheet's parts: when the 3V3P
    regulator and VCLK's start, both at once, the capacitors on 3V3P and VCLK, on every sheet of the module (each at
    its most, charged to 3.4 V), take their charge from the reservoir. Counting only the hybrid capacitor at -20%, 10V
    still stays far above what keeps VCLK over its supervisor's threshold: TPS3809 2.99 V at most plus the TPS70933's
    0.65 V dropout (tests/test_hw_housekeeping.py). Nothing is taken from the base."""
    nl = sheets["inlet"]
    on_3v3p = on_the_sheets(sheets, "3V3P")
    assert set(on_3v3p) == {"inlet", "trips_input", "link"}
    on_vclk = on_the_sheets(sheets, "VCLK")
    assert set(on_vclk) == {"housekeeping"}
    charge = 3.4 * sum(val(p) * ceramic(p, 0)[1] for found, rail in ((on_3v3p, "3V3P"), (on_vclk, "VCLK"))
                       for s in found.values() for p in s.between(rail, "GNDP") if kind(p) == "C")
    hybrid = [p for p in nl.between("10V", "GNDP") if p.mpn.startswith("EEHZ")]
    assert len(hybrid) == 1
    dip = charge / (si(hybrid[0].value, "F") * 0.8)
    assert 9.7 - dip >= 2.99 + 0.65, f"{charge * 1e6:.0f} µC, {dip:.2f} V"
    assert 10e-6 in caps(nl, "10V", "GNDP"), "the reservoir's ceramic (module design, section 4)"


# ----------------------------------------------------------------------------------------------- the button


def button_gate(nl):
    """The Schmitt buffer, the input that BUTTON drives and the output it makes."""
    buf = nl.one("SN74LVC3G17")
    used = [a for a in SCHMITT_GATES if buf.pins[a] == nl.name("BUTTON")]
    assert len(used) == 1
    return buf, used[0], SCHMITT_GATES[used[0]]


def test_button_is_buffered_to_button_n(nl, sheets):
    """From the old primary sheet's test_button_is_debounced_to_button_n, the part that is on the module: a
    Schmitt buffer, an SN74LVC3G17 on 3V3P, makes BUTTON_N from the base's slow edge, so that U313 (an SN74LVC1G11 on
    the trips_input sheet) sees a fast one (test_button_edge_needs_no_help_from_the_base). It reaches BUTTON_N through
    two resistors in series: a controller's pin set as an output against it then drives at most 20 mA. BUTTON_N carries
    no capacitor on any sheet. With the base missing the buffer, on 3V3P, still drives BUTTON_N high, and U313's own
    pull-up holds it without the buffer."""
    buf, used, out = button_gate(nl)
    assert nl.on(buf, "VCC") == nl.name("3V3P") and nl.on(buf, "GND") == nl.name("GNDP")
    assert DECOUPLING in caps(nl, "3V3P", "GNDP"), "the buffer's own; the regulator's 4.7 µF does not count"
    rs = Network(nl, buf.pins[out], "BUTTON_N")
    watch = mid_filter(nl)[3]                   # the MID watcher's gate: test_mid_over_n_rests_high_and_is_buffered
    assert watch != used
    for a in SCHMITT_GATES:
        if a not in (used, watch):
            assert buf.pins[a] in (nl.name("GNDP"), nl.name("3V3P")), f"unused input {a} held"
    for sheet in on_the_sheets(sheets, "BUTTON_N").values():
        assert not [p for ref, _ in sheet.net("BUTTON_N") for p in [sheet.parts[ref]] if kind(p) == "C"]
    assert max(NUC_3V3[1], V3V3P[1]) / rs.least <= min(NUC_IIO, LVC_IO)
    assert one(sheets["trips_input"], "BUTTON_N", "3V3P")


def test_button_line_open_reads_released(nl):
    """BUTTON meets only the connector, the pull-up and the buffer. With its pin open the pull-up, against the
    buffer's largest input current, holds the input above its highest rising threshold, so the buffer's output is
    high whatever it was before."""
    buf, used, _ = button_gate(nl)
    pull = one(nl, "BUTTON", "3V3P")
    assert refs(nl, "BUTTON") == {"J101", pull.ref, buf.ref}
    level = V3V3P[0] - SCHMITT_II * val(pull) * (1 + RF)
    assert level > VT_PLUS[1], f"BUTTON open rests at {level:.2f} V against VT+ {VT_PLUS[1]:.2f} V"


def test_button_edge_needs_no_help_from_the_base(nl):
    """The buffer's 29 Ohm and its two resistors into 50 pF move BUTTON_N within the 10 ns/V that U313 takes, however
    slow BUTTON is. BUTTON_N does not leave the module."""
    _, _, out = button_gate(nl)
    buf = nl.one("SN74LVC3G17")
    rs = Network(nl, buf.pins[out], "BUTTON_N")
    assert 2.2 * (SCHMITT_ROUT + rs.most) * BUTTON_N_LOAD / (0.8 * V3V3P[0]) <= LVC_EDGE
    assert "J101" not in refs(nl, "BUTTON_N")


# ------------------------------------------------------------------------------------------------ the MID watcher


def test_mid_over_n_rests_high_and_is_buffered(nl):
    """The watcher's optocoupler (link sheet) pulls MID_OVER_N low while MID is over its level. If its output is open, a
    pull-up of at most 100 kOhm holds the buffer's input above its highest rising threshold through the filter, against
    its largest input current, so MID_OK is high: an open output does not stop the module, and does not watch MID. The
    path is a filter into one of U105's gates, which was spare, and its output, MID_OK, reaches nothing else here."""
    r, c, buf, a, y = mid_filter(nl)
    pull = one(nl, "MID_OVER_N", "3V3P")
    assert val(pull) <= PULL_MAX
    assert r.parts and c.parts and buf.ref == button_gate(nl)[0].ref and a != button_gate(nl)[1]
    points = {p.ref for p in nl.parts.values() if p.symbol == "Connector:TestPoint"}
    first = {p.ref for p in r.parts if nl.name("MID_OVER_N") in p.pins.values()}
    assert refs(nl, "MID_OVER_N") - points == {pull.ref, *first}
    assert refs(nl, "MID_OK") - points == {buf.ref}
    level = V3V3P[0] - SCHMITT_II * (val(pull) * (1 + RF) + r.most)
    assert level > VT_PLUS[1], f"rests at {level:.2f} V against VT+ {VT_PLUS[1]:.2f} V"


# ----------------------------------------------------------------------------------------------- the test jumper


def test_test_jumper_sets_test_fitted_and_lights_a_warning(nl, sheets):
    """The jumper joins 3V3P to TEST_J; TEST_J drives TEST_FITTED through a resistor, against R314 (22 kOhm to
    GNDP, trips_input sheet) and its readers' leakage, above the LVC inputs' 2.0 V, and lights a red LED."""
    j = [p for p in nl.parts.values() if p.symbol == "Connector_Generic:Conn_01x02"]
    assert len(j) == 1 and set(j[0].pins.values()) == {nl.name("3V3P"), nl.name("TEST_J")}
    r = one(nl, "TEST_J", "TEST_FITTED")
    pull = one(sheets["trips_input"], "TEST_FITTED", "GNDP")
    low_r, high_r = val(pull) * (1 - RF), val(r) * (1 + RF)
    leak = sum(reader(TEST_READERS_LEAK, p) for p in fitted_readers(sheets["trips_input"]))
    assert (V3V3P[0] / high_r - leak) / (1 / high_r + 1 / low_r) >= LVC_VIH
    _, d = led(nl, "TEST_J")
    assert d.mpn == "KT-0603R"


# What reads TEST_FITTED (trips_input sheet), by part number: the most a low may be, V, at 3V3P's lowest and highest
# (3.234-3.366 V). SN74LVC1G0832 (U308, U315): SCES606E p. 5 leaves VIL's maximum at VCC 3-3.6 V blank; the same LVC
# input, 0.8 V, is taken. TMUX1102 SEL (U306, U307, U318): VIL 0.8 V at VDD 3.3 V ±10%, -40 to 125 °C (SCDS410D p. 7).
TEST_READERS_VIL = {"SN74LVC1G": 0.8, "TMUX110": 0.8}
# and what each may leak into it or out of it, A: an LVC input 5 µA (II, SCES606E p. 6), a TMUX1102's SEL 0.05 µA
# (SCDS410D p. 7), both to 125 °C
TEST_READERS_LEAK = {"SN74LVC1G": 5e-6, "TMUX110": 0.05e-6}
# The primary controller's PA4, an STM32G431 TT_a pin: VIH 0.7 VDD, at VDD's highest 3.6 V; input leakage 150 nA at
# most (pins.md, DS12288 p. 128)
NUC_VIH_SHARE, NUC_LEAK = 0.7, 150e-9


def fitted_readers(trips) -> list:
    return [trips.parts[r] for r, _ in trips.net("TEST_FITTED") if r.startswith("U")]


def reader(table: dict, part) -> float:
    return next(v for k, v in table.items() if part.mpn.startswith(k))


def test_test_mode_cannot_be_selected_from_a_pin(nl, sheets):
    """Ruling BH, from the old primary sheet's test_nucleo_cannot_select_the_test_mode: the controller reads the
    jumper on the connector's TEST_FITTED_IN, through a resistor of about 1 MOhm into TEST_FITTED. Driven high, to
    3.6 V at most, the pin lifts TEST_FITTED against R314 (22 kOhm to GNDP, 1.65% high), with every reader's
    leakage flowing into it, only to under their VIL, so firmware cannot select the 13 A trip, the 10 µs limit and
    TEST_PULSE. With the jumper fitted and the controller's pin an input, its 150 nA of leakage through the resistor
    and the readers' leave the pin above 0.7 VDD. No pin of the connector reaches TEST_J, TEST_FITTED or 3V3P."""
    pin = nl.name("TEST_FITTED_IN")
    assert {ref for ref, _ in nl.net(pin)} == {"J101", one(nl, pin, "TEST_FITTED").ref}
    for net in ("TEST_J", "TEST_FITTED", "3V3P"):
        assert "J101" not in refs(nl, net), net
    j = next(p for p in nl.parts.values() if p.symbol == "Connector_Generic:Conn_01x02")
    assert refs(nl, "TEST_J") == {j.ref, one(nl, "TEST_J", "TEST_FITTED").ref, led(nl, "TEST_J")[0].ref}
    series = val(one(nl, pin, "TEST_FITTED"))
    trips = sheets["trips_input"]
    pull = val(one(trips, "TEST_FITTED", "GNDP"))
    readers = fitted_readers(trips)
    assert len(readers) == 5
    vil = min(reader(TEST_READERS_VIL, p) for p in readers)
    leak = sum(reader(TEST_READERS_LEAK, p) for p in readers)
    lifted = (NUC_3V3[1] / (series * (1 - RF)) + leak) / (1 / (series * (1 - RF)) + 1 / (pull * (1 + RF)))
    assert lifted < vil, f"TEST_FITTED at {lifted:.2f} V with its pin high, against VIL {vil} V"
    # the jumper fitted: 3V3P at its lowest through its resistor at its highest, against R314 at its lowest, the
    # readers' leakage and the controller's, drawn out through the series resistor
    feed = val(one(nl, "TEST_J", "TEST_FITTED")) * (1 + RF)
    low = pull * (1 - RF)
    fitted = (V3V3P[0] / feed - NUC_LEAK - leak) / (1 / feed + 1 / low)
    read = fitted - NUC_LEAK * series * (1 + RF)
    assert read >= NUC_VIH_SHARE * NUC_3V3[1], f"the controller reads {read:.2f} V with the jumper fitted"


def test_warning_light_load(nl):
    """From the old primary sheet's test_supply_loads: 3V3P feeds the warning light while the jumper is fitted."""
    r, _ = led(nl, "TEST_J")
    assert V3V3P[1] / (val(r) * (1 - RF)) <= LED_I[1]


def test_nets_that_stay_on_the_module_have_test_points(nl):
    """Module design, section 7: what the test order probes inside the module keeps a test pad. The connector's
    signals have theirs on the carrier."""
    for net in ("3V3P", "BUTTON_N", "TEST_FITTED", "MID_OVER_N", "MID_OK", "V10_OK"):
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net

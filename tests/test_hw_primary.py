# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The primary sheet: the Nucleo-G431KB that is the primary controller, on the input side (design section 4.7),
and what it drives and reads: the I²C pull-ups (Ruling AW), the button, the three indicators, the fan, the
thermostat, and the saturation test jumper with its warning light.

The netlist checks find each block by its wiring and do every sum from the drawn values at its worst. The
back-powering checks read the input, trips_input, link, housekeeping and primary sheets together. Datasheets:
UM2397 Rev 2 (Nucleo-32); BAS116 (Nexperia, 5 August 2020); AO3400A (AOS Rev 3); TMP709 SBOS583B; KT-0603R, Y, YG
(KENTO); TS665CJ; INA237 SBOSA20A; TPS3809 SLVS228D.
"""
import csv
import math
import re

import pytest

import kicad
import netlist
from netlist import kind, si
from test_hw_input import PARTS, ROOT
from test_hw_input import SHEET as INPUT_SHEET
from test_hw_link import SHEET as LINK_SHEET
from test_hw_pins import PINS
from test_hw_trips_input import SHEET as TRIPS_SHEET

SHEET = ROOT / "hardware" / "channel" / "primary.kicad_sch"
HOUSEKEEPING_SHEET = ROOT / "hardware" / "channel" / "housekeeping.kicad_sch"
PORTS = ["TX_P", "RX_P", "SDA", "SCL", "TRIP_PWM_P", "BOOT0_P", "RUN_SET", "RUN_OFF", "TEST_PULSE", "RUN",
         "BUTTON_N", "TEST_FITTED", "HK_OFF"]
GLOBAL = {"3V3P", "GNDP", "10V"}
DT = 65.0                                   # K: 25 to 90 °C on the board
RF = 0.01 + 100e-6 * DT                     # 0603WAF: 1%, 100 ppm/K
RT = 0.001 + 25e-6 * DT                     # RT0603BRD: 0.1%, 25 ppm/K
PULL_MAX, PULL_OPPOSED = 100e3, 4.7e3       # pins.md
DECOUPLING = 100e-9

V3V3P = (3.3 * 0.98, 3.3 * 1.02)            # TPS70933 (SBVS186H p. 5): ±2% over load, line and temperature
V10 = (9.72, 10.28)                         # input.py: LM51581 with 1% resistors
NUC_3V3 = (3.0, 3.6)                        # UM2397 Table 4: the Nucleo's 3V3, CN3-14
NUC_VIN_MIN = 7.0                           # UM2397 Table 5 (p. 13): VIN 7-12 V
# BAS116 (Nexperia, 5 August 2020): pins 1 A, 2 n.c., 3 K (p. 1); IF 215 mA (p. 2); VF at most 0.9 V at 1 mA and
# 1.25 V at 150 mA, 25 °C (p. 3; it falls when hot); IR at most 80 nA at 75 V, 150 °C (p. 3), so at most that here
BAS116_VF_1MA, BAS116_VF_150MA, BAS116_IR = 0.9, 1.25, 80e-9
# AO3400A (AOS Rev 3): VGS(th) 0.65-1.45 V; RDS(on) at most 48 mOhm at VGS 2.5 V (p. 2); VDS 30 V (p. 1)
AO3400A_VTH_MAX, AO3400A_VDS = 1.45, 30.0
# LEDs (KENTO KT-0603R/Y/YG p. 3): VF 1.8-2.4 V at 10-20 mA, 25 mA continuous
LED_VF_MAX, LED_IF_MAX = 2.4, 25e-3
LED_I = (1e-3, 8e-3)                        # the indicators' current, at least visible and inside 8 mA a pin
LVC_VIH = 2.0                               # SN74LVC1G at VCC 3.0-3.6 V (SCES487J p. 5 and the like)
# TMP709 SBOS583B: RSET(kOhm) = 0.0012 T^2 - 0.9308 T + 96.147 (p. 9); ±3 °C from 60 to 100 °C (p. 5);
# HYST to VCC gives 10 °C (p. 9); OT leaks at most 1 µA (p. 5); ICC at most 55 µA (p. 5)
TMP709_ACCURACY = 3.0
AMBIENT_MAX = 55.0                          # °C, the brief
# Leakage into an unpowered 3V3P from a pin held at 3.3 V: LVC parts' Ioff 10 µA (SCES794G p. 5 and the like);
# TMUX1102 SEL 0.05 µA (SCDS410D p. 6); INA237 SDA, SCL 1 µA (SBOSA20A p. 6); TMP709 OT 1 µA (p. 5)
LEAK = {"SN74LVC": 10e-6, "INA237": 1e-6, "TMP709": 1e-6}
TMUX_SEL = 0.05e-6
LIFT_MAX = 1.1 * 0.5                        # V on 3V3P: half the 1.1 V where the TPS3809 stops driving RESET


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


@pytest.fixture(scope="module")
def sheets(nl):
    return {"input": netlist.read(INPUT_SHEET), "trips_input": netlist.read(TRIPS_SHEET),
            "link": netlist.read(LINK_SHEET), "housekeeping": netlist.read(HOUSEKEEPING_SHEET), "primary": nl}


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def one(nl, a, b, which="R"):
    found = [p for p in nl.between(a, b) if kind(p) == which]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def caps(nl, a, b) -> list[float]:
    return [val(p) for p in nl.between(a, b) if kind(p) == "C"]


def primary_rows() -> list[dict]:
    with open(PINS, newline="") as f:
        return [r for r in csv.DictReader(f) if r["board"] == "primary"]


def nucleo(nl):
    return nl.one("NUCLEO-G431KB")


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


def test_erc_reports_only_the_ports():
    """Alone, the sheet has no parent for its ports. KiCad reports nothing else, beyond a port that meets a single
    pin here, which it calls isolated, and an input pin that only a port drives."""
    found = kicad.erc(SHEET)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(PORTS)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert [k for k in known if k[0] not in ("isolated_pin_label", "pin_not_driven")] == []
    assert {k[1] for k in known if k[0] == "isolated_pin_label"} <= {f"/: Hierarchical Label '{n}'" for n in PORTS}


def test_input_side_only(nl):
    """The input side's rails are global labels, as on the other input-side sheets, and only they are; nothing of
    the isolated side is here."""
    text = SHEET.read_text()
    assert set(re.findall(r'\(global_label "([^"]+)"', text)) == GLOBAL
    assert set(re.findall(r'\(lib_id "power:([^"]+)"', text)) <= {"PWR_FLAG"}
    for net in ("COM", "3V3", "+9V3", "-9V3", "+5V", "-5V"):
        with pytest.raises(KeyError):
            nl.net(net)


# ----------------------------------------------------------------------------------------------- the Nucleo


def test_every_nucleo_pin_is_on_its_pins_csv_net(nl):
    """Each primary row of pins.csv; the grounds on GNDP, the Nucleo's own 3V3 named NUC_3V3, VIN as below, and
    every other header pin unconnected (Ruling Q: the hand changes and the three indicator pins stay)."""
    u = nucleo(nl)
    used = set()
    for row in primary_rows():
        assert nl.on(u, row["pin"]) == nl.name(row["signal"]), row
        used.add(row["pin"])
    assert nl.on(u, "CN3-2") == nl.on(u, "CN4-4") == nl.name("GNDP")
    assert nl.on(u, "CN3-14") == nl.name("NUC_3V3")
    assert nl.on(u, "CN3-1") == nl.name("NUC_VIN")
    used |= {"CN3-1", "CN3-2", "CN4-4", "CN3-14"}
    for pin in u.pins:
        if pin not in used:
            assert nl.on(u, pin).startswith("unconnected-"), pin


def test_nucleo_runs_from_10v_through_a_low_leakage_diode(nl):
    """VIN from 10V through a BAS116: 9.72 - 1.25 = 8.47 V at 150 mA, inside UM2397's 7-12 V. Its ST-LINK runs from
    USB only (UM2397 Fig. 8), so the board itself takes far less than 150 mA. Reversed, with the Nucleo on its USB
    and the board unpowered, it leaks at most 80 nA into 10V: see the back-powering test."""
    diode(nl, "BAS116", "10V", "NUC_VIN")
    assert V10[0] - BAS116_VF_150MA >= NUC_VIN_MIN


def test_i2c_is_pulled_up_to_the_nucleos_own_3v3(nl):
    """Ruling AW: SDA and SCL are pulled up to the Nucleo's own 3.3 V, CN3-14, and to nothing on the board. The
    loader's pulls on PA5 and PA6 oppose them (pins.md), so at most 4.7 kOhm. The INA237 takes 5 mA a pin whatever
    its supply (SBOSA20A p. 3)."""
    for net in ("SDA", "SCL"):
        r = one(nl, net, "NUC_3V3")
        assert val(r) <= PULL_OPPOSED, net
        assert NUC_3V3[1] / (val(r) * (1 - RF)) <= 5e-3
        assert not [p for p in nl.between(net, "3V3P") if kind(p) == "R"], net


# ----------------------------------------------------------------------------------------------- what it drives


def test_safe_levels_hold_without_the_nucleo(sheets):
    """Back-powering, case (b): the board powered and the Nucleo missing. Every primary row whose safe level is low
    or high has a resistor to that level on some sheet (pins.md: 100 kOhm at most, 4.7 kOhm where the loader's pull
    opposes it). FAN reaches 3V3P through a BAS116, so a missing Nucleo runs the fan. SDA and SCL are pulled to the
    Nucleo's own 3.3 V (Ruling AW): with it missing the bus floats, and nothing is on it to talk."""
    for row in primary_rows():
        if row["safe"] not in ("low", "high") or row["signal"] in ("SDA", "SCL"):
            continue
        level = "GNDP" if row["safe"] == "low" else "3V3P"
        opposed = ("pull-up" if level == "GNDP" else "pull-down") in row["loader"]
        limit = PULL_OPPOSED if opposed else PULL_MAX
        found = []
        for name, sheet in sheets.items():
            try:
                sheet.net(row["signal"])
            except KeyError:
                continue
            found += [p for p in sheet.between(row["signal"], level) if kind(p) == "R" and val(p) <= limit]
            if row["signal"] == "FAN":
                fed = [n for p in sheet.parts.values() if p.mpn.startswith("BAS116")
                       and p.pins.get("1") == sheet.name("3V3P") for n in [p.pins.get("3")]]
                found += [p for n in fed for p in sheet.between(row["signal"], n) if kind(p) == "R" and val(p) <= limit]
        assert found, row["signal"]


def test_button_is_debounced_to_button_n(nl, sheets):
    """The button pulls BUTTON_N to GNDP through 1 kOhm with 100 nF on BUTTON_N: it falls in 0.1 ms and, against
    R316 (100 kOhm to 3V3P, trips_input sheet), rises in 10 ms, longer than the contacts bounce (5 ms)."""
    sw = [p for p in nl.parts.values() if p.symbol == "Switch:SW_Push"]
    assert len(sw) == 1
    nets = set(sw[0].pins.values())
    assert nl.name("GNDP") in nets
    contact = next(n for n in nets if n != nl.name("GNDP"))
    r = one(nl, contact, "BUTTON_N")
    c = caps(nl, "BUTTON_N", "GNDP")
    assert len(c) == 1
    pull = one(sheets["trips_input"], "BUTTON_N", "3V3P")
    assert val(r) * c[0] * 1.1 <= 1e-3
    assert val(pull) * (1 - RF) * c[0] * 0.9 >= 5e-3
    assert V3V3P[1] * val(r) * (1 + RF) / (val(pull) * (1 - RF)) <= 0.1, "BUTTON_N low while pressed"


INDICATORS = {"LED_GREEN": "KT-0603YG", "LED_AMBER": "KT-0603Y", "LED_RED": "KT-0603R"}


def led(nl, net: str):
    """The LED driven from net through one resistor, cathode (pin 1, K) on GNDP: (resistor, LED)."""
    found = []
    for p in nl.parts.values():
        if p.symbol == "Device:LED" and p.pins["1"] == nl.name("GNDP"):
            rs = [r for r in nl.between(net, p.pins["2"]) if kind(r) == "R"]
            found += [(r, p) for r in rs]
    assert len(found) == 1, f"{net}: {found}"
    return found[0]


def test_three_indicators(nl):
    """Green, amber and red, each from its pin through a resistor: 1.3 mA at least (3.0 V, VF 2.4 V) and 8 mA at
    most (3.6 V, VF taken as 0) a pin, inside the LEDs' 25 mA."""
    for net, mpn in INDICATORS.items():
        r, d = led(nl, net)
        assert d.mpn == mpn, net
        assert (NUC_3V3[0] - LED_VF_MAX) / (val(r) * (1 + RF)) >= LED_I[0]
        assert NUC_3V3[1] / (val(r) * (1 - RF)) <= min(LED_I[1], LED_IF_MAX)


def test_fan_runs_unless_the_nucleo_turns_it_off(nl):
    """J: pin 1 on 10V, pin 2 on the AO3400A's drain, with a PMEG6020ER across the fan. FAN drives the gate through
    a resistor, and is pulled up through a resistor and a BAS116 from 3V3P: with the Nucleo missing the gate sits
    at 3.234 - 0.9 = 2.33 V at least (the BAS116 carries only the gate's leakage), past VGS(th)'s 1.45 V."""
    q = nl.one("AO3400A")
    assert nl.on(q, "S") == nl.name("GNDP")
    gate, drain = nl.on(q, "G"), nl.on(q, "D")
    one(nl, "FAN", gate)
    fan = [p for p in nl.parts.values() if p.mpn.startswith("B2B-XH")]
    assert len(fan) == 1 and (fan[0].pins["1"], fan[0].pins["2"]) == (nl.name("10V"), drain)
    diode(nl, "PMEG6020ER", drain, "10V")
    feed = diode(nl, "BAS116", "3V3P", nl.name("FAN_PU"))
    assert val(one(nl, feed.pins["3"], "FAN")) <= PULL_MAX
    assert V3V3P[0] - BAS116_VF_1MA >= AO3400A_VTH_MAX + 0.8
    assert V10[1] <= AO3400A_VDS * 0.8


def tmp709_trip(rset_ohms: float) -> float:
    k = rset_ohms / 1e3
    return (0.9308 - math.sqrt(0.9308 ** 2 - 4 * 0.0012 * (96.147 - k))) / (2 * 0.0012)


def test_thermostat_is_read_by_the_nucleo(nl):
    """U2xx, a TMP709 on 3V3P: SET to GNDP through 44.2 kOhm 0.1% trips at 60.5 °C (57.5-63.5 °C), above the 55 °C
    ambient; HYST to VCC: 10 °C. OT is FAN_TEMP, pulled up to the Nucleo's own 3.3 V so that it cannot feed an
    unpowered 3V3P. The Nucleo reads it; it does not switch the fan itself (design section 12)."""
    u = nl.one("TMP709")
    assert nl.on(u, "VCC") == nl.name("3V3P") == nl.on(u, "HYST")
    assert nl.on(u, "GND") == nl.name("GNDP")
    assert DECOUPLING in caps(nl, "3V3P", "GNDP")
    rset = one(nl, nl.on(u, "SET"), "GNDP")
    lo, hi = sorted(tmp709_trip(val(rset) * (1 + s * RT)) for s in (-1, 1))
    assert lo - TMP709_ACCURACY > AMBIENT_MAX and hi + TMP709_ACCURACY <= 70.0, f"{lo:.1f}-{hi:.1f} °C"
    assert nl.on(u, "~{OT}") == nl.name("FAN_TEMP")
    assert val(one(nl, "FAN_TEMP", "NUC_3V3")) <= PULL_MAX
    assert not [p for p in nl.between("FAN_TEMP", "3V3P") if kind(p) == "R"]


def test_test_jumper_sets_test_fitted_and_lights_a_warning(nl, sheets):
    """The jumper joins 3V3P to TEST_J; TEST_J drives TEST_FITTED through a resistor, against R314 (100 kOhm to
    GNDP, trips_input sheet), above the LVC inputs' 2.0 V, and lights a red LED."""
    j = [p for p in nl.parts.values() if p.symbol == "Connector_Generic:Conn_01x02" and not p.mpn.startswith("B2B")]
    assert len(j) == 1 and set(j[0].pins.values()) == {nl.name("3V3P"), nl.name("TEST_J")}
    r = one(nl, "TEST_J", "TEST_FITTED")
    pull = one(sheets["trips_input"], "TEST_FITTED", "GNDP")
    low_r, high_r = val(pull) * (1 - RF), val(r) * (1 + RF)
    assert V3V3P[0] * low_r / (low_r + high_r) >= LVC_VIH
    _, d = led(nl, "TEST_J")
    assert d.mpn == "KT-0603R"


# ----------------------------------------------------------------------------------------------- back-powering


def lift_current(sheets, high: set[str]) -> float:
    """Current into an unpowered 3V3P from the primary controller's pins in high, each at 3.3 V. Each pin may meet
    only parts that take it unpowered: a resistor (to 3V3P it adds 3.3 V / R; to a net a BAS116 feeds from 3V3P, the
    diode's leakage; to anything else, nothing), a capacitor, an LVC pin, a TMUX1102 SEL, the INA237's bus pins or
    the TMP709's OT, each with its leakage when it is supplied from 3V3P."""
    current = 0.0
    for name, sheet in sheets.items():
        try:
            rail = sheet.name("3V3P")
        except KeyError:
            rail = None
        fed = {p.pins.get("3") for p in sheet.parts.values() if p.mpn.startswith("BAS116") and p.pins.get("1") == rail}
        for net in sorted(high):
            try:
                on_net = sheet.net(net)
            except KeyError:
                continue
            for ref, pin in on_net:
                part = sheet.parts[ref]
                if part.symbol == "Connector:TestPoint" or part.mpn == "NUCLEO-G431KB":
                    continue
                if kind(part) == "R":
                    other = next(v for k, v in part.pins.items() if k != pin)
                    current += 3.3 / (val(part) * (1 - RF)) if other == rail else BAS116_IR if other in fed else 0
                elif kind(part) == "C":
                    continue
                elif part.mpn.startswith("TMUX1102") and pin == "4":
                    current += TMUX_SEL
                elif any(part.mpn.startswith(m) for m in LEAK):
                    supplied = rail in part.pins.values()
                    current += next(v for m, v in LEAK.items() if part.mpn.startswith(m)) if supplied else 0
                else:
                    raise AssertionError(f"{name}: {net} meets {ref} pin {pin} ({part.mpn})")
    return current


def test_3v3p_and_10v_are_not_lifted_by_a_nucleo_on_its_usb(sheets):
    """Back-powering, case (a): the board unpowered and the Nucleo on its own USB. First the loader's states
    (pins.csv: every pin it drives, or holds with a pull-up, taken high), then every pin high, which firmware could
    do. R317 (2.2 kOhm, the 3V3P bleed on the trips_input sheet) at its high end keeps 3V3P below 0.55 V, half of
    the 1.1 V where the TPS3809 stops driving RESET (SLVS228D p. 5): the RUN latch stays cleared, and its power-on
    reset starts from there when the board is powered. 10V meets the Nucleo only through the BAS116 on VIN, which
    leaks at most 80 nA into the 30 kOhm of the LM51581's divider (R110, R111): 2.4 mV."""
    rows = primary_rows()
    loader = {r["signal"] for r in rows if "pull-up" in r["loader"] or r["loader"].startswith("drives")}
    every = {r["signal"] for r in rows}
    bleed = one(sheets["trips_input"], "3V3P", "GNDP")
    for high in (loader, every):
        current = lift_current(sheets, high)
        assert current * val(bleed) * (1 + RF) <= LIFT_MAX, f"{current * 1e6:.1f} µA"
    inp = sheets["input"]
    divider = sum(val(p) for p in inp.parts.values() if p.ref in ("R110", "R111"))
    assert BAS116_IR * divider <= 0.01


def test_supply_loads(nl):
    """For the report: 3V3P feeds the TMP709 (55 µA), the fan's pull-up while FAN is low ((3.3 - 0.3) / 10 kOhm),
    and the test jumper's LED and TEST_FITTED while it is fitted; 10V feeds the Nucleo and the fan."""
    pu = one(nl, "FAN_PU", "FAN")
    assert V3V3P[1] / (val(pu) * (1 - RF)) <= 0.5e-3
    r, _ = led(nl, "TEST_J")
    assert V3V3P[1] / (val(r) * (1 - RF)) <= LED_I[1]


TEST_POINTS = ["3V3P", "GNDP", "10V", "NUC_3V3", "RUN_SET", "RUN_OFF", "RUN", "TEST_PULSE", "TRIP_PWM_P", "HK_OFF",
               "BOOT0_P", "BUTTON_N", "TEST_FITTED", "FAN", "FAN_TEMP", "SDA", "SCL"]


def test_every_command_has_a_test_point(nl):
    """Design 7.1: steps 1-3 need no firmware; each command the Nucleo gives has a test point, in a row that starts
    at 3V3P, so that it can be jumpered high with the Nucleo out."""
    for net in TEST_POINTS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net

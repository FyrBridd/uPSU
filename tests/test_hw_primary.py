# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The primary sheet: the Nucleo-G431KB that is the primary controller, on the input side (design section 4.7),
and what it drives and reads: the I²C pull-ups (Ruling AW), the button, the three indicators, the fan, the
thermostat, and the saturation test jumper with its warning light.

The netlist checks find each block by its wiring and do every sum from the drawn values at its worst. The
back-powering checks read the input, trips_input, link, housekeeping and primary sheets together. Datasheets:
UM2397 Rev 2 (Nucleo-32); BAS116 (Nexperia, 5 August 2020); AO3416 (AOS Rev 5); TMP709 SBOS583B; KT-0603R, Y, YG
(KENTO); TS665CJ; INA237 SBOSA20A; TPS3809 SLVS228D; SN74LVC3G17 SCES470F; SN74LVC1G11 SCES487J.
"""
import csv
import math
import re

import pytest

import erc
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
BAS116_VF_COLD = BAS116_VF_1MA + 0.05       # at 0 °C: about 2 mV/K more than at 25 °C (Fig. 2, p. 3)
# The fan's MOSFET by MPN: (the least VGS its on-resistance is specified at, VGS(th) at most, VDS, gate leakage).
# AO3416 (AOS Rev 5): RDS(on) at most 34 mOhm at VGS 1.8 V, VGS(th) 0.4-1.1 V, IGSS ±10 µA at ±8 V (p. 2);
# VDS 20 V (p. 1). AO3400A (AOS Rev 3): 48 mOhm at VGS 2.5 V, VGS(th) at most 1.45 V, 100 nA (p. 2); 30 V (p. 1).
FAN_FETS = {"AO3416": (1.8, 1.1, 20.0, 10e-6), "AO3400A": (2.5, 1.45, 30.0, 100e-9)}
D205_VF = 0.53                              # PMEG6020ER at 2 A (primary.py), the fan's turn-off kick above 10V
# LEDs (KENTO KT-0603R/Y/YG p. 3): VF 1.8-2.4 V at 10-20 mA, 25 mA continuous
LED_VF_MAX, LED_IF_MAX = 2.4, 25e-3
LED_I = (1e-3, 8e-3)                        # the indicators' current, at least visible and inside 8 mA a pin
LVC_VIH = 2.0                               # SN74LVC1G at VCC 3.0-3.6 V (SCES487J p. 5 and the like)
LVC_EDGE = 10e-9                            # s/V: the slowest input edge an LVC gate takes at 3.3 V (SCES487J p. 5)
# SN74LVC3G17 (SCES470F p. 5): VT+ 1.5-1.87 V at VCC 3 V and 2.16-2.74 V at 4.5 V, its most taken on the line
# between; VT- at least 0.84 V at 3 V; VOH at least 2.3 V at -24 mA, VCC 3 V, so at most 29 Ohm out.
VT_PLUS = (1.5, 1.87 + (2.74 - 1.87) * (V3V3P[1] - 3.0) / 1.5)
VT_MINUS_MIN = 0.84
SCHMITT_ROUT = (3.0 - 2.3) / 24e-3
BUTTON_N_LOAD = 50e-12                      # F: U313's 5 pF, the Nucleo's pin, a test point and the tracks
BOUNCE, BUTTON_SLOW = 5e-3, 20e-3           # s: the contacts settle within 5 ms; a press is seen within 20 ms
# A pin set as an output against the buffer: at most 20 mA, the STM32G431's IIO (DS12589 Rev 6, Table 15, p. 69),
# and inside the SN74LVC3G17's ±50 mA continuous output current (SCES470F p. 4)
NUC_IIO, LVC_IO = 20e-3, 50e-3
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


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. KiCad reports nothing else, beyond a port that meets a single
    pin here, which it calls isolated, and an input pin that only a port drives.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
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


# Signals the Nucleo reaches through a resistor (Ruling BH): the net at its pin
THROUGH = {"TEST_FITTED": "TEST_FITTED_IN"}


@pytest.mark.skip(reason="old primary sheet; its check is ported in Task 4 and the sheet removed in Task 6")
def test_every_nucleo_pin_is_on_its_pins_csv_net(nl):
    """Each primary row of pins.csv; the grounds on GNDP, the Nucleo's own 3V3 named NUC_3V3, VIN as below, and
    every other header pin unconnected (Ruling Q: the hand changes and the three indicator pins stay). TEST_FITTED
    reaches PA4 through R216 (test_nucleo_cannot_select_the_test_mode)."""
    u = nucleo(nl)
    used = set()
    for row in primary_rows():
        assert nl.on(u, row["pin"]) == nl.name(THROUGH.get(row["signal"], row["signal"])), row
        used.add(row["pin"])
    for signal, pin_net in THROUGH.items():
        one(nl, signal, pin_net)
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


@pytest.mark.skip(reason="old primary sheet; its check is ported in Task 4 and the sheet removed in Task 6")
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
    """The button pulls an RC node to GNDP through 1 kOhm with 100 nF on the node, and a 100 kOhm pull-up to 3V3P
    raises it when released. A Schmitt buffer, an SN74LVC3G17 on 3V3P, makes BUTTON_N from that slow edge, so that
    U313 (an SN74LVC1G11 on the trips_input sheet, 10 ns/V at most) and the Nucleo's PA1 see a fast one.
    Pressed: the node falls in 0.1 ms to 34 mV, under VT-. Released: it crosses VT+ 5.1-11.5 ms later, after the
    contacts have settled. The buffer reaches BUTTON_N through a resistor: the Nucleo's PA1, set as an output against
    it, then drives at most 20 mA, and the buffer's 29 Ohm with the resistor into 50 pF still moves BUTTON_N, at U313
    and at PA1 alike, within 10 ns/V. BUTTON_N carries no capacitor on any sheet. With the Nucleo missing the
    buffer, on 3V3P, still drives BUTTON_N high."""
    sw = [p for p in nl.parts.values() if p.symbol == "Switch:SW_Push"]
    assert len(sw) == 1
    nets = set(sw[0].pins.values())
    assert nl.name("GNDP") in nets
    contact = next(n for n in nets if n != nl.name("GNDP"))
    r = [p for p in nl.parts.values() if kind(p) == "R" and contact in p.pins.values()]
    assert len(r) == 1
    node = next(n for n in r[0].pins.values() if n != contact)
    buf = nl.one("SN74LVC3G17")
    assert nl.on(buf, "VCC") == nl.name("3V3P") and nl.on(buf, "GND") == nl.name("GNDP")
    gates = {"1": "7", "3": "5", "6": "2"}             # 1A-1Y, 2A-2Y, 3A-3Y (SCES470F p. 3)
    used = [a for a in gates if buf.pins[a] == node]
    assert len(used) == 1
    rs = one(nl, buf.pins[gates[used[0]]], "BUTTON_N")
    for a in gates:
        if a != used[0]:
            assert buf.pins[a] in (nl.name("GNDP"), nl.name("3V3P")), f"unused input {a} held"
    c = caps(nl, node, "GNDP")
    assert len(c) == 1
    pull = one(nl, node, "3V3P")
    rr, rc, rp = val(r[0]), c[0], val(pull)
    assert rr * (1 + RF) * rc * 1.1 <= 1e-3
    pressed = V3V3P[1] * rr * (1 + RF) / (rp * (1 - RF))
    assert pressed <= VT_MINUS_MIN / 4, "the node well under VT- while pressed"
    first = rp * (1 - RF) * rc * 0.9 * math.log((V3V3P[1] - pressed) / (V3V3P[1] - VT_PLUS[0]))
    last = rp * (1 + RF) * rc * 1.1 * math.log(V3V3P[0] / (V3V3P[0] - VT_PLUS[1]))
    assert BOUNCE <= first and last <= BUTTON_SLOW, f"{first * 1e3:.2f}-{last * 1e3:.2f} ms"
    for sheet in sheets.values():
        try:
            sheet.net("BUTTON_N")
        except KeyError:
            continue
        assert not [p for ref, _ in sheet.net("BUTTON_N") for p in [sheet.parts[ref]] if kind(p) == "C"]
    assert 2.2 * (SCHMITT_ROUT + val(rs) * (1 + RF)) * BUTTON_N_LOAD / (0.8 * V3V3P[0]) <= LVC_EDGE
    assert max(NUC_3V3[1], V3V3P[1]) / (val(rs) * (1 - RF)) <= min(NUC_IIO, LVC_IO)
    assert one(sheets["trips_input"], "BUTTON_N", "3V3P")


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
    """J: pin 1 on 10V, pin 2 on the MOSFET's drain, with a PMEG6020ER across the fan. FAN drives the gate through
    a resistor, and is pulled up through a resistor and a BAS116 from 3V3P. With the Nucleo missing the gate sits at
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
    feed = diode(nl, "BAS116", "3V3P", nl.name("FAN_PU"))
    up, series = one(nl, feed.pins["3"], "FAN"), one(nl, "FAN", gate)
    assert val(up) <= PULL_MAX
    alone = V3V3P[0] - BAS116_VF_COLD - igss * (val(up) + val(series)) * (1 + RF)
    driven = NUC_3V3[0] - igss * val(series) * (1 + RF)
    assert min(alone, driven) >= vgs, f"gate {alone:.2f} V without the Nucleo, {driven:.2f} V with it; RDS at {vgs} V"
    assert vth < vgs
    assert V10[1] + D205_VF <= vds * 0.8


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


# What reads TEST_FITTED (trips_input sheet), by part number: the most a low may be, V, at 3V3P's lowest and highest
# (3.234-3.366 V). SN74LVC1G02 (U315): VIL 0.8 V at VCC 3-3.6 V (SCES213Y p. 4). SN74LVC1G0832 (U308): SCES606E
# p. 5 leaves VIL's maximum at VCC 3-3.6 V blank; the same LVC input, 0.8 V, is taken. TMUX1101 and TMUX1102 SEL
# (U306, U307): VIL 0.8 V at VDD 3.3 V ±10%, -40 to 125 °C (SCDS410D p. 7).
TEST_READERS_VIL = {"SN74LVC1G": 0.8, "TMUX110": 0.8}
# The Nucleo's PA4 (CN3-9, A3: UM2397 Table 11, with no solder bridge to another pin), an STM32G431 TT_a pin: VIH
# 0.7 VDD, at VDD's highest 3.6 V; input leakage 150 nA at most (pins.md, DS12288 p. 128)
NUC_VIH_SHARE, NUC_LEAK = 0.7, 150e-9


def test_nucleo_cannot_select_the_test_mode(nl, sheets):
    """Ruling BH: PA4 reads the jumper through a resistor of about 1 MOhm into TEST_FITTED. Driven high, to the
    Nucleo's 3.6 V at most, it lifts TEST_FITTED against R314 (100 kOhm to GNDP, 1.65% high) only to under every
    reader's VIL, so firmware cannot select the 13 A trip, the 10 µs limit and TEST_PULSE. With the jumper fitted and
    PA4 an input, its 150 nA of leakage through the resistor leaves the pin above 0.7 VDD."""
    u = nucleo(nl)
    pin = nl.on(u, "CN3-9")
    assert pin != nl.name("TEST_FITTED")
    assert {ref for ref, _ in nl.net(pin)} == {u.ref, one(nl, pin, "TEST_FITTED").ref}
    series = val(one(nl, pin, "TEST_FITTED"))
    trips = sheets["trips_input"]
    pull = val(one(trips, "TEST_FITTED", "GNDP"))
    readers = [trips.parts[r] for r, _ in trips.net("TEST_FITTED") if r.startswith("U")]
    assert len(readers) == 4
    vil = min(next(v for k, v in TEST_READERS_VIL.items() if p.mpn.startswith(k)) for p in readers)
    lifted = NUC_3V3[1] * pull * (1 + RF) / (pull * (1 + RF) + series * (1 - RF))
    assert lifted < vil, f"TEST_FITTED at {lifted:.2f} V with PA4 high, against VIL {vil} V"
    # the jumper fitted: 3V3P at its lowest through R212 at its highest, against R314 at its lowest and the pin's
    # leakage drawn out through the series resistor
    feed = val(one(nl, "TEST_J", "TEST_FITTED")) * (1 + RF)
    low = pull * (1 - RF)
    fitted = (V3V3P[0] / feed - NUC_LEAK) / (1 / feed + 1 / low)
    read = fitted - NUC_LEAK * series * (1 + RF)
    assert read >= NUC_VIH_SHARE * NUC_3V3[1], f"PA4 reads {read:.2f} V with the jumper fitted"


# ----------------------------------------------------------------------------------------------- back-powering


def lift_current(sheets, high: set[str]) -> float:
    """Current into an unpowered 3V3P from the primary controller's pins in high, each at 3.6 V. Each pin may meet
    only parts that take it unpowered: a resistor (to 3V3P it adds 3.6 V / R; to a net a BAS116 feeds from 3V3P, the
    diode's leakage; to a logic pin supplied from 3V3P, its leakage; to anything else, nothing), a capacitor, an LVC
    pin, a TMUX1102 SEL, the INA237's bus pins or the TMP709's OT, each with its leakage when it is supplied from
    3V3P."""
    current = 0.0
    for name, sheet in sheets.items():
        try:
            rail = sheet.name("3V3P")
        except KeyError:
            rail = None
        fed = {p.pins.get("3") for p in sheet.parts.values() if p.mpn.startswith("BAS116") and p.pins.get("1") == rail}
        ground = sheet.name("GNDP")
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
                    to_rail = NUC_3V3[1] / (val(part) * (1 - RF))
                    beyond = [sheet.parts[r] for r, _ in sheet.net(other)] if other not in (rail, ground) else []
                    logic = sum(v for q in beyond for m, v in LEAK.items() if q.mpn.startswith(m)
                                and rail in q.pins.values())
                    current += to_rail if other == rail else BAS116_IR if other in fed else logic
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

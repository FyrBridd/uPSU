# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bench sheet: what the user and the bench reach on the isolated side (design sections 4.6 and 6): the output
sockets, the coaxial output for noise, the load-step MOSFET with terminals for its external resistor, and the
channel controller's debug header.

Datasheets: UM1075 Rev 10 (ST-LINK/V2-ISOL, Table 5, p. 13); NTMFS5C628NL/D Rev. 3; SN74LV1T34 SCLS743E;
PMEG6020ER (Nexperia, 1 January 2023); BWSMA-KE-Z001; KF301-5.0-2P; DC3-2.54-20PAS.
"""
import re

import pytest

import erc
import kicad
import netlist
from netlist import kind, si
from test_hw_input import PARTS, ROOT

SHEET = ROOT / "hardware" / "channel" / "bench.kicad_sch"
PORTS = ["COM", "3V3", "+5V", "OUT", "OUT_RTN", "OUT_SENSE", "LOAD_STEP", "SWDIO", "SWCLK", "NRST"]
DT = 65.0
RF = 0.01 + 100e-6 * DT
PULL_MAX = 100e3                            # pins.md
V3V3 = (3.248, 3.377)                       # housekeeping.py
P5V = (4.83, 5.17)                          # housekeeping.py: LT3032-5
OUT_MAX = 35.0                              # V: the highest MID the trips allow, and so the highest OUT
# NTMFS5C628NL/D Rev. 3: 60 V (p. 1); RDS(on) 3.3 mOhm at most at VGS 4.5 V, the lowest gate voltage it is
# specified at (p. 2)
Q_VDS, Q_VGS_SPEC = 60.0, 4.5
GATE_R_MAX = 220.0                          # Ohm: a fast edge for the load step
# SN74LV1T34 (TI SCLS743E), the gate driver on +5V. p. 6: VIH at most 2.03 V at VCC 4.5-5.0 V and 2.11 V at 5.5 V,
# -40 to 125 °C; VOH at least VCC - 0.1 V at IOH -20 µA, VCC 1.65-5.5 V. p. 5: the input takes -0.5 to 7 V
# whatever VCC is. p. 4: DBV pins 1 NC, 2 A, 3 GND, 4 Y, 5 VCC. p. 5: continuous output current ±25 mA at
# most, which the gate's charging current, +5V at its highest across the gate resistor alone, stays inside.
DRV_VIH_MAX, DRV_VOH_DROP, DRV_IOH, DRV_IO_MAX = 2.11, 0.1, 20e-6, 25e-3
# UM1075 Rev 10, Table 5 (p. 13), the ST-LINK/V2-ISOL's 20-pin connector in SWD: 1 and 2 the target's VDD (VAPP,
# which it senses and powers its target-side buffers from), 7 SWDIO, 9 SWCLK, 15 NRST, GND on 3, 5, 12, 18 and 20
# ("at least one ... recommended to connect all of them", note 3). Not connected on the target: 4, 6, 8, 11, 16,
# 17, 19; 10 and 14 carry the ISOL probe's SWIM; 13 is SWO, optional, not used. Table 4 (p. 12), the plain V2,
# grounds the even pins, but that probe would join COM to the PC's ground.
DEBUG = {"1": "3V3", "2": "3V3", "7": "SWDIO", "9": "SWCLK", "15": "NRST",
         **{n: "COM" for n in ("3", "5", "12", "18", "20")}}
DEBUG_FREE = ["4", "6", "8", "10", "11", "13", "14", "16", "17", "19"]


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def one(nl, a, b, which="R"):
    found = [p for p in nl.between(a, b) if kind(p) == which]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def test_references_are_10xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+10\d\d", part.ref), part.ref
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


def test_only_ports_and_no_global_labels(nl):
    text = SHEET.read_text()
    assert "(global_label" not in text
    assert set(re.findall(r'\(lib_id "power:(\w+)"', text)) <= {"PWR_FLAG"}
    for net in ("GNDP", "3V3P", "10V"):
        with pytest.raises(KeyError):
            nl.net(net)


def test_sockets_and_sense_join_at_the_socket_only(nl):
    """The red socket is OUT, the black OUT_RTN, the return the linear sheet asks for. OUT_SENSE meets OUT only at
    a net tie, which the layout puts on the red socket's pad, so the voltage loop senses at the socket."""
    red = [p for p in nl.parts.values() if p.mpn == "FCR7350R"]
    black = [p for p in nl.parts.values() if p.mpn == "FCR7350B"]
    assert len(red) == 1 and set(red[0].pins.values()) == {nl.name("OUT")}
    assert len(black) == 1 and set(black[0].pins.values()) == {nl.name("OUT_RTN")}
    between = nl.between("OUT_SENSE", "OUT")
    assert len(between) == 1 and between[0].symbol == "Device:NetTie_2"
    assert len(nl.net("OUT_SENSE")) == 1 + len([1 for ref, _ in nl.net("OUT_SENSE")
                                                 if nl.parts[ref].symbol == "Connector:TestPoint"])


def test_coax_carries_out_against_out_rtn(nl):
    coax = [p for p in nl.parts.values() if p.symbol == "Connector:Conn_Coaxial"]
    assert len(coax) == 1
    assert coax[0].pins["1"] == nl.name("OUT") and coax[0].pins["2"] == nl.name("OUT_RTN")


def test_load_step_is_off_by_default(nl):
    """Q10xx (NTMFS5C628NL) switches an external resistor, on the terminals J10xx, between OUT and OUT_RTN. Its on-
    resistance is specified at VGS 4.5 V at the least, more than 3V3 gives, so its gate comes from an SN74LV1T34 on +5V,
    through at most 220 Ohm: VOH is +5V's 4.83 V less 0.1 V, past 4.5 V, while the gate's pull-down to COM draws no more
    than the 20 µA that VOH is specified at. The gate's charging current, 5.17 V across the resistor 1.65% low (the
    driver's own resistance taken as none), stays inside the driver's 25 mA continuous output. The driver's input is
    LOAD_STEP, which 3V3 drives to 3.248 V at least, against VIH's 2.11 V; LOAD_STEP rests low through at most 100 kOhm
    to COM (pins.csv, received here), so a blank controller, or one in reset or unpowered, leaves the MOSFET off; with
    +5V gone the gate's pull-down holds it off. A diode across the terminals takes the external resistor's inductance at
    turn-off. VDS 60 V against OUT's 35 V."""
    q = nl.one("NTMFS5C628NL")
    assert nl.on(q, "S") == nl.name("OUT_RTN")
    drain, gate = nl.on(q, "D"), nl.on(q, "G")
    drv = nl.one("SN74LV1T34")
    assert nl.on(drv, "VCC") == nl.name("+5V") and nl.on(drv, "GND") == nl.name("COM")
    assert any(si(p.value, "F") >= 100e-9 for p in nl.between("+5V", "COM") if kind(p) == "C")
    assert nl.on(drv, "2") == nl.name("LOAD_STEP")
    gate_r = val(one(nl, nl.on(drv, "4"), gate))
    assert gate_r <= GATE_R_MAX
    peak = P5V[1] / (gate_r * (1 - RF))
    assert peak <= DRV_IO_MAX, f"the gate charges at up to {peak * 1e3:.1f} mA"
    down = one(nl, gate, "COM")
    assert P5V[1] / (val(down) * (1 - RF)) <= DRV_IOH
    assert P5V[0] - DRV_VOH_DROP >= Q_VGS_SPEC
    assert DRV_VIH_MAX <= V3V3[0]
    assert val(one(nl, "LOAD_STEP", "COM")) <= PULL_MAX
    terminals = [p for p in nl.parts.values() if p.mpn.startswith("KF301")]
    assert len(terminals) == 1 and set(terminals[0].pins.values()) == {nl.name("OUT"), drain}
    d = [p for p in nl.parts.values() if p.mpn.startswith("PMEG6020ER")]
    assert len(d) == 1 and (d[0].pins["1"], d[0].pins["2"]) == (nl.name("OUT"), drain)
    assert OUT_MAX <= 0.8 * Q_VDS


def test_debug_header_fits_an_st_link(nl):
    """UM1075 Table 5: the ST-LINK/V2-ISOL's 20-pin connector, wired for SWD. Its SWIM pins (10, 14) and the pins
    it leaves unconnected are open here; pin 19 so that the ST-LINK's own 3.3 V cannot meet 3V3."""
    j = [p for p in nl.parts.values() if p.symbol == "Connector_Generic:Conn_02x10_Odd_Even"]
    assert len(j) == 1
    for pin, net in DEBUG.items():
        assert nl.on(j[0], pin) == nl.name(net), pin
    for pin in DEBUG_FREE:
        assert nl.on(j[0], pin).startswith("unconnected-"), pin


TEST_POINTS = ["3V3", "LOAD_STEP", "LS_G", "LS_D", "OUT", "OUT_RTN", "OUT_SENSE", "COM"]


def test_every_command_has_a_test_point(nl):
    for net in TEST_POINTS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net

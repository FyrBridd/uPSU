# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bench sheet: what the user and the bench reach on the isolated side (design sections 4.6 and 6): the output
sockets, the coaxial output for noise, the load-step MOSFET with terminals for its external resistor, and the
channel controller's debug header.

Datasheets: UM1075 Rev 10 (ST-LINK/V2, Table 4, p. 12); NTMFS5C628NL/D Rev. 3; PMEG6020ER (Nexperia, 1 January
2023); BWSMA-KE-Z001; KF301-5.0-2P; DC3-2.54-20PAS.
"""
import re

import pytest

import kicad
import netlist
from netlist import kind, si
from test_hw_input import PARTS, ROOT

SHEET = ROOT / "hardware" / "channel" / "bench.kicad_sch"
PORTS = ["COM", "3V3", "OUT", "OUT_RTN", "OUT_SENSE", "LOAD_STEP", "SWDIO", "SWCLK", "NRST"]
DT = 65.0
RF = 0.01 + 100e-6 * DT
PULL_MAX = 100e3                            # pins.md
V3V3 = (3.248, 3.377)                       # housekeeping.py
OUT_MAX = 35.0                              # V: the highest MID the trips allow, and so the highest OUT
# NTMFS5C628NL/D Rev. 3: 60 V (p. 1); VGS(th) 1.2-2.0 V (p. 2); RDS(on) 3.3 mOhm at most at VGS 4.5 V (p. 2)
Q_VDS, Q_VTH_MAX = 60.0, 2.0
GATE_R_MAX = 220.0                          # Ohm: a fast edge for the load step
# UM1075 Rev 10, Table 4 (p. 12), the ST-LINK/V2's 20-pin connector in SWD: 1 and 2 VAPP (the target's VDD, which
# it senses and powers its level shifters from), 7 SWDIO, 9 SWCLK, 15 NRST, 3, 5 and the even pins GND; 11, 13
# (SWO), 17 not used here; 19 is the ST-LINK's own 3.3 V output, which must not meet 3V3.
DEBUG = {"1": "3V3", "2": "3V3", "7": "SWDIO", "9": "SWCLK", "15": "NRST", "3": "COM", "5": "COM",
         **{str(n): "COM" for n in range(4, 21, 2)}}
DEBUG_FREE = ["11", "13", "17", "19"]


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
    """Q10xx (NTMFS5C628NL) switches an external resistor, on the terminals J10xx, between OUT and OUT_RTN. Its gate
    comes from LOAD_STEP through at most 220 Ohm; LOAD_STEP rests low through at most 100 kOhm to COM (pins.csv,
    received here). 3V3 at 3.248 V is 1.2 V past VGS(th)'s 2.0 V. A diode across the terminals takes the external
    resistor's inductance at turn-off. VDS 60 V against OUT's 35 V."""
    q = nl.one("NTMFS5C628NL")
    assert nl.on(q, "S") == nl.name("OUT_RTN")
    drain, gate = nl.on(q, "D"), nl.on(q, "G")
    assert val(one(nl, "LOAD_STEP", gate)) <= GATE_R_MAX
    assert val(one(nl, "LOAD_STEP", "COM")) <= PULL_MAX
    terminals = [p for p in nl.parts.values() if p.mpn.startswith("KF301")]
    assert len(terminals) == 1 and set(terminals[0].pins.values()) == {nl.name("OUT"), drain}
    d = [p for p in nl.parts.values() if p.mpn.startswith("PMEG6020ER")]
    assert len(d) == 1 and (d[0].pins["1"], d[0].pins["2"]) == (nl.name("OUT"), drain)
    assert V3V3[0] - Q_VTH_MAX >= 1.2
    assert OUT_MAX <= 0.8 * Q_VDS


def test_debug_header_fits_an_st_link(nl):
    """UM1075 Table 4: the 20-pin JTAG/SWD connector, wired for SWD. Pin 19 is left open so the ST-LINK's own
    3.3 V cannot meet 3V3."""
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

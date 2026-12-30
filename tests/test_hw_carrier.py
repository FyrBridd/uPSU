# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The test carrier: the hand-soldered, through-hole board that the module plugs into on the bench (module design,
section 7): both supply inputs with their protection, the Nucleo-G431KB, the button, the indicators, the output
sockets, the load step and the debug header.

The netlist checks find each block by its wiring and do every sum from the drawn values at its worst. Where the
other end of a net is on the module they read the module's sheets too. Much of this file is ported, limits unchanged,
from the tests of the old bench and primary sheets. Datasheets: Littelfuse 235 (12/19/13); Vishay 1.5KE 88301
(09-Aug-2022), BZX55 85604 Rev 2.0, 1N5401 88516, AC 28730; Nichicon UHE CAT.8100M; Infineon IRLZ44NPbF Rev. 2.1; onsemi
1N3595 Rev. A; TI SN74AHCT125 SCLS264R; Kingbright WP710A10; UM2397 Rev 2; UM1075 Rev 10; the module's as in its tests.
"""
import csv
import itertools
import math
import re

import pytest

import bom
import connectors
import kicad
import netlist
import sim
import spice
import test_hw_parts as library
from hw_common import FLYBACK_CERAMIC_V, FLYBACK_RIPPLE_RMS, PARTS, ROOT, other, refs, span
from netlist import kind
from test_hw_inlet import (CHANNEL, DT, LED_I, NUC_3V3, NUC_LEAK, NUC_VIH_SHARE, PULL_MAX, PULL_OPPOSED, RF, SCHMITT_II,
                           V10, V3V3P, VT_MINUS_MIN, VT_PLUS, caps, check_connector, led, one, on_the_sheets, val)
from test_hw_input import I_SURGE
from test_hw_input_surge import CERAMIC_DERATE, CERAMIC_ESR, HYBRID_TOL, LEAD_L, LEAD_R, STOP, TVS_C
from test_hw_link import SHEET as LINK_SHEET
from test_hw_pins import PINS
from test_hw_trips_input import SHEET as TRIPS_SHEET

SHEET = ROOT / "hardware" / "carrier" / "carrier.kicad_sch"
VIN_MAX = 29.4                              # V, at the module's pins (module design, section 5)
AMBIENT_MAX = 55.0                          # °C, the brief

# Fuses, Littelfuse 235 (12/19/13) p. 1: 200% of the rating opens within 5 s. p. 2: (rating A, cold Ohm, melting A²s)
FUSES = {"0235005.": (5.0, 0.0184, 27.41), "0235.500": (0.5, 0.4265, 0.06915)}
FUSE_OPENS, FUSE_OPEN_TIME = 2.0, 5.0
FUSE_PULSE_SHARE = 0.2                      # of the melting I²t, so that switching on does not age the fuse
# 1.5KE36A, Vishay 88301: p. 1 IFSM 200 A for 8.3 ms; p. 3: stand-off
# 30.8 V, breakdown 34.2-37.8 V at 1 mA, 49.9 V at most at 30.1 A, 0.099%/K at most. p. 4 Fig. 6: 60 A peak half waves
# for 100 cycles at 60 Hz.
TVS_VWM, TVS_VBR, TVS_VC, TVS_IPP, TVS_TC = 30.8, (34.2, 37.8), 49.9, 30.1, 0.99e-3
TVS_RS = (TVS_VC - TVS_VBR[1]) / TVS_IPP
# The suppressor's two corners in the surge case, (breakdown V, slope Ohm). For VIN's peak: the largest breakdown and
# the slope to the clamp figure. For the suppressor's own current: the lowest breakdown, at 0 °C, and a low slope, from
# the 1.5KE33's curve in Fig. 7 (p. 4, 8/20 µs), about 1.0 V over the breakdown at 24 A. The curve is typical, so what
# this corner gives is an estimate, not a bound.
TVS_HIGH, TVS_LOW = (TVS_VBR[1], TVS_RS), (TVS_VBR[0] * (1 - 25 * TVS_TC), 1.0 / 24)
TVS_JOULES = TVS_VC * TVS_IPP * 1e-3        # its 10/1000 µs pulse (p. 1), counted for the first 1 ms and no more
TVS_IFSM = 200.0
TVS_I2T_LONG = (60.0 / 2) ** 2 * 100 / 60   # A²s in 1.7 s: a half wave each cycle has half its peak as its RMS value
# UHE1J221MPD, Nichicon CAT.8100M p. 5: impedance 0.20 Ohm at most (20 °C, 100 kHz), 595 mA RMS at 105 °C
BULK_Z_MAX, BULK_RIPPLE = 0.20, 0.595
CERAMIC_LEFT = 0.428                        # of a CL32A106KBJNNNE at 29.4 V (parts.csv)
F_FLYBACK = 200e3
# AC03, Vishay 28730: 3 W at 40 °C falling to 2.5 W at 70 °C; the lower is parts.csv's max_w
# 10 V clamp. BZX55B10, Vishay 85604 Rev 2.0 p. 2: 9.8-10.2 V at 5 mA, 70 Ohm at most at 1 mA, 0.03-0.1%/K; p. 1:
# 300 K/W. IRLZ44NPbF, Infineon Rev. 2.1 p. 2: VGS(th) 1.0-2.0 V at 250 µA, gfs at least 21 S at 25 A. Its current is
# taken as K (VGS - VGS(th))², with K from gfs: gfs² / (4 x 25 A) = 4.4 A/V². (RDS(on)'s test point, 21 A at 4.0 V,
# gives 5.25; Fig. 3 shows 1 A at about 2.25 V, typical.) The threshold is taken to fall 6 mV/K, assumed.
ZENER_V, ZENER_I, ZENER_ZK, ZENER_TC, ZENER_RTH = (9.8, 10.2), 5e-3, 70.0, (0.3e-3, 1.0e-3), 300.0
CLAMP_VTH, CLAMP_ITH, CLAMP_K, CLAMP_VTH_TC = (1.0, 2.0), 250e-6, 21.0 ** 2 / (4 * 25.0), -6e-3
CLAMP_LEAK_MAX = 1.5e-3                     # A from 10V at 10.3 V
# TPS70933 (SBVS186G p. 4): EN's absolute maximum
TPS709_EN_ABS = 7.0
# Nucleo's supply: UM2397 Table 5 (p. 13), VIN 7-12 V. 1N3595, onsemi Rev. A p. 2: VF 1.00 V at most at 200 mA; IR at
# 125 V 1 nA at most at 25 °C, 0.5 µA at 125 °C; 200 mA average
NUC_VIN, NUC_I = (7.0, 12.0), 0.150
D3595_VF, D3595_IR = 1.00, (1e-9, 0.5e-6)
D3595_VF_MIN = 0.52                         # V, at 1 mA, 25 °C (p. 2)
# Indicators, Kingbright, VF at most and the continuous current: WP710A10ID DSAL0505 V.12A, 2.3 V at 10 mA, 30 mA;
# WP710A10YD DSAL0564 V.11B, 2.4 V at 10 mA, 30 mA; WP710A10SGD DSAL0544 V.7B, 2.5 V at 20 mA, 25 mA
INDICATORS = {"LED_GREEN": ("WP710A10SGD", 2.5, 25e-3), "LED_AMBER": ("WP710A10YD", 2.4, 30e-3),
              "LED_RED": ("WP710A10ID", 2.3, 30e-3)}
BOUNCE, BUTTON_SLOW = 5e-3, 20e-3           # s, from the old primary sheet's tests
# Load step. IRLZ44NPbF p. 1-2: 55 V, 35 mOhm at most at VGS 4.0 V, VGS ±16 V, IGSS 100 nA. SN74AHCT125N, SCLS264R p. 5:
# VIH 2 V, VIL 0.8 V, inputs -0.5 to 7 V whatever VCC is, output ±25 mA continuous; p. 6: VOH at least 4.4 V at -50 µA
# and VCC 4.5 V; II ±1 µA at VCC 0-5.5 V. 1N5401, Vishay 88516 p. 2: 100 V, 3 A, 1.2 V at 3 A.
Q_VDS, Q_VGS_SPEC, Q_VGS_MAX, Q_IGSS = 55.0, 4.0, 16.0, 100e-9
DRV_VIH, DRV_VIL, DRV_VOH_DROP, DRV_IOH, DRV_II = 2.0, 0.8, 0.1, 50e-6, 1e-6
KICK_V, KICK_VF = 100.0, 1.2
# From the old bench sheet's tests: the driver's continuous output current, the gate's resistor, the highest OUT the
# trips allow, and the module's +5V and 3V3 (housekeeping.py)
DRV_IO_MAX, GATE_R_MAX, OUT_MAX = 25e-3, 220.0, 35.0
P5V, V3V3 = (4.83, 5.17), (3.248, 3.377)
# UM1075 Rev 10, Table 5 (p. 13), the ST-LINK/V2-ISOL's 20-pin connector in SWD: 1 and 2 the target's VDD, 7 SWDIO,
# 9 SWCLK, 15 NRST, GND on 3, 5, 12, 18 and 20. Not connected on the target: 4, 6, 8, 11, 16, 17, 19 (its own 3.3 V);
# 10 and 14 carry the ISOL probe's SWIM; 13 is SWO, not used.
DEBUG = {"1": "3V3", "2": "3V3", "7": "SWDIO", "9": "SWCLK", "15": "NRST",
         **{n: "COM" for n in ("3", "5", "12", "18", "20")}}
DEBUG_FREE = ["4", "6", "8", "10", "11", "13", "14", "16", "17", "19"]
# Back-powering, from the old primary sheet's tests: leakage into an unpowered 3V3P from a pin held high, LVC parts'
# Ioff 10 µA (SCES794G p. 5 and the like), TMUX1102 SEL 0.05 µA (SCDS410D p. 6)
LEAK = {"SN74LVC": 10e-6}
TMUX_SEL = 0.05e-6
LIFT_MAX = 1.1 * 0.5                        # V on 3V3P: half the 1.1 V where the TPS3809 stops driving RESET
LIFT_10V_MAX = 0.01                         # V on 10V
# The pins between the boards: 20 mOhm at most each (HCTL drawings of both halves). Two facing 0.64 mm square pins
# 2.54 mm apart and 11 mm long, a VIN and a GNDP, make a loop of about 8.6 nH (two-wire line); four pairs share it.
PIN_R, PAIR_L = 0.020, 8.6e-9
# V/s: a round figure over the fastest rise of VIN at the module's ceramics when a supply is switched on, 5.1 V/µs in
# test_bench_leads_do_not_overstress_vin; not a limit of any part, but the rate the gate checks take (Task 8)
VIN_RISE_MAX = 5.5e6
SIGNALS = {c: connectors.signals(c) for c in ("inlet", "outlet")}
SOCKETS = {"inlet": ("J1101", "J101"), "outlet": ("J1201", "J1001")}


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


@pytest.fixture(scope="module")
def module():
    """The module's sheets that the carrier's input-side nets reach."""
    return {"inlet": netlist.read(CHANNEL / "inlet.kicad_sch"), "trips_input": netlist.read(TRIPS_SHEET),
            "link": netlist.read(LINK_SHEET), "housekeeping": netlist.read(CHANNEL / "housekeeping.kicad_sch"),
            "flyback": netlist.read(CHANNEL / "flyback.kicad_sch")}


def primary_rows() -> list[dict]:
    with open(PINS, newline="") as f:
        return [r for r in csv.DictReader(f) if r["board"] == "primary"]


def diode(nl, mpn: str, anode: str, cathode: str):
    """The one diode of that mpn from anode (pin 2) to cathode (pin 1)."""
    found = [p for p in nl.parts.values() if p.mpn.startswith(mpn)
             and (p.pins["2"], p.pins["1"]) == (nl.name(anode), nl.name(cathode))]
    assert len(found) == 1, f"{mpn} {anode} to {cathode}: {[p.ref for p in found]}"
    return found[0]


def fuse(nl, a: str, b: str):
    """The fuse between two nets and its figures."""
    found = [p for p in nl.between(a, b) if p.symbol == "Device:Fuse"]
    assert len(found) == 1, f"{a}-{b}"
    return found[0], next(v for k, v in FUSES.items() if found[0].mpn.startswith(k))


def nets(nl) -> set[str]:
    return {net for p in nl.parts.values() for net in p.pins.values()}


def not_test_points(nl, net: str) -> set[str]:
    return {r for r in refs(nl, net) if nl.parts[r].symbol != "Connector:TestPoint"}


# ----------------------------------------------------------------------------------------------- the sheet


def test_references_are_11xx_or_12xx_and_parts_are_listed(nl):
    """Ported: 11xx on the input side, 12xx on the isolated side."""
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+1[12]\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"
        assert not part.dnp, part.ref


# ERC warnings that are right as they are, (type, where) to the reason. There are none: a new one fails the test until
# it is mended or listed here.
ERC_WARNINGS: dict[tuple[str, str], str] = {}


def test_erc_reports_nothing():
    """The carrier is a whole board, so nothing is left out: no error, and no warning that is not listed. The
    supplies that come in through a connector, +5V and COM from the module among them, each have a PWR_FLAG."""
    found = kicad.erc(SHEET)
    assert [v for v in found if v.severity == "error"] == []
    assert {(v.type, v.where) for v in found} == set(ERC_WARNINGS)


def test_every_part_is_through_hole(nl):
    for part in nl.parts.values():
        node = library._parse(library._footprint_path(part.footprint).read_text())
        pads = [x[2] for x in node if library._is(x, "pad")]
        assert pads and set(pads) <= {"thru_hole", "np_thru_hole"}, (part.ref, part.footprint, set(pads))


def test_nothing_joins_the_two_sides(nl):
    """No net has parts of both sides, so no part bridges GNDP and COM; each side's signals are only on its own."""
    for net in nets(nl):
        sides = {re.sub(r"\D", "", r)[:2] for r, _ in nl.net(net)}
        assert len(sides) == 1, (net, sides)
    for connector, side in (("inlet", "11"), ("outlet", "12")):
        for signal in SIGNALS[connector]:
            assert {re.sub(r"\D", "", r)[:2] for r, _ in nl.net(signal)} == {side}, signal


def test_no_name_or_reference_is_the_modules(nl):
    """Task 7 joins the two netlists on the connectors' signals: any other net name or reference that both boards had
    would join, or hide, by accident."""
    theirs = [netlist.read(CHANNEL / f"{s}.kicad_sch") for s in ("inlet", "channel", "outlet")]
    shared = set(SIGNALS["inlet"]) | set(SIGNALS["outlet"])

    def short(names) -> set[str]:
        return {n.rsplit("/", 1)[-1] for n in names if not n.startswith(("Net-(", "unconnected-"))}

    ours = short(nets(nl))
    assert shared <= ours
    for m in theirs:
        assert not (ours - shared) & short(nets(m))
        assert not set(nl.parts) & set(m.parts)


# ----------------------------------------------------------------------------------------------- the sockets


@pytest.mark.parametrize("connector", SOCKETS)
def test_sockets_mate_the_table(nl, connector):
    check_connector(nl, SOCKETS[connector][0], connector)


@pytest.mark.parametrize("connector", SOCKETS)
def test_sockets_and_headers_have_the_same_holes_seen_from_above(nl, connector):
    """The module plugs in from above, neither board turned over: pin n of the header stands over hole n of the
    socket only if both land patterns, each seen from above, put it in the same place. KiCad's own PinSocket_2x..
    footprints run the other way."""
    socket, header = SOCKETS[connector]
    inner = netlist.read(CHANNEL / f"{connector}.kicad_sch").parts[header]
    places = [{p["number"]: (p["x"], p["y"]) for p in library._pads(f)}
              for f in (nl.parts[socket].footprint, inner.footprint)]
    assert places[0] == places[1] and len(places[0]) == len(inner.pins)
    assert "PM254-2-" in nl.parts[socket].mpn and nl.parts[socket].mpn.startswith("PM254-2-" + inner.mpn.split("-")[2])


# ----------------------------------------------------------------------------------------------- the main input


def test_input_goes_through_the_fuse_first(nl):
    """Red socket, fuse, then everything else."""
    red = [p for p in nl.parts.values() if p.mpn == "FCR7350R" and p.ref.startswith("J11")]
    black = [p for p in nl.parts.values() if p.mpn == "FCR7350B" and p.ref.startswith("J11")]
    assert len(red) == 1 and len(black) == 1
    assert set(black[0].pins.values()) == {nl.name("GNDP")}
    raw = red[0].pins["1"]
    f, (amps, _, _) = fuse(nl, raw, "VIN")
    assert not_test_points(nl, raw) == {red[0].ref, f.ref}
    assert amps == 5.0


def test_input_suppressor(nl):
    """One-way, after the fuse. It stands off 29.4 V, its breakdown when cold (0 °C) too. At I_SURGE, hot at 90 °C, its
    largest breakdown and slope stay under the 50 V that test_hw_input_surge.py allows on VIN. A part with that breakdown
    hardly conducts on this board; one with a low breakdown takes more current, at a lower voltage: both corners are in
    test_bench_leads_do_not_overstress_vin.

    Reversed leads: it conducts forward, and the fuse opens. A stiff supply: the fuse's melting I²t against the
    suppressor's in one 8.3 ms half wave. A supply limited to 10 A, 200%, at which the fuse takes 5 s at most, against
    the suppressor's 100-cycle figure. (A supply limited to about 5 A never opens the fuse: carrier.py.)"""
    d = diode(nl, "1.5KE36A", "GNDP", "VIN")
    assert TVS_VWM >= VIN_MAX and TVS_VBR[0] * (1 - 25 * TVS_TC) > VIN_MAX
    clamp = TVS_VBR[1] * (1 + DT * TVS_TC) + I_SURGE * TVS_RS
    assert clamp <= FLYBACK_CERAMIC_V, f"{clamp:.1f} V"
    assert I_SURGE <= TVS_IPP
    amps, _, melts = next(v for k, v in FUSES.items() if nl.one("0235005").mpn.startswith(k))
    assert melts <= TVS_IFSM ** 2 * 8.3e-3 / 2
    assert (FUSE_OPENS * amps) ** 2 * FUSE_OPEN_TIME <= TVS_I2T_LONG
    assert d.ref.startswith("D11")


def bulk(nl):
    """The input's bulk capacitor and its series resistor."""
    c = nl.one("UHE1J")
    assert c.symbol == "Device:C_Polarized" and c.pins["1"] == nl.name("VIN")
    far = c.pins["2"]
    r = one(nl, far, "GNDP")
    assert refs(nl, far) == {c.ref, r.ref}
    return c, r


def test_bulk_capacitor_and_its_damping_resistor(nl, module):
    """50 V at least. The resistor takes the flyback's whole ripple, an upper bound, inside 60% of its rating (ported
    from tests/test_hw_input.py). The capacitor's real share is the current divider between the module's ceramics, at
    their DC-biased value, and this branch. The capacitor's own resistance is ASSUMED to be a tenth of its largest
    impedance, 0.02 Ohm: the datasheet gives no least. The pass rests on it: 0.57 A of its 0.595 A, but 0.63 A with no
    resistance at all."""
    c, r = bulk(nl)
    assert float(PARTS[c.mpn]["max_v"]) >= 50.0
    assert FLYBACK_RIPPLE_RMS ** 2 * span(r)[1] <= 0.6 * float(PARTS[r.mpn]["max_w"])
    ceramics = sum(span(p)[0] for p in flyback_ceramics(module)) * CERAMIC_LEFT
    x = 1 / (2 * math.pi * F_FLYBACK * ceramics)
    share = x / math.hypot(span(r)[0] + 0.1 * BULK_Z_MAX, x)
    assert FLYBACK_RIPPLE_RMS * share <= BULK_RIPPLE, f"{FLYBACK_RIPPLE_RMS * share:.2f} A"


def flyback_ceramics(module) -> list:
    found = [p for p in module["flyback"].between("VIN", "GNDP") if kind(p) == "C"]
    assert found and all(p.mpn.startswith("CL32A106") for p in found)
    assert min(float(PARTS[p.mpn]["max_v"]) for p in found) == FLYBACK_CERAMIC_V
    return found


MEASURES = """
meas tran vin_max max v(vin)
meas tran node_max max v(node)
meas tran tvs_i_max max i(vtvs)
let ptvs = v(tvs) * i(vtvs)
meas tran tvs_e integ ptvs
let i2 = i(vs) * i(vs)
meas tran lead_i2t integ i2
meas tran pins_i_max max i(lpins)
"""


def surge(nl, module, lead_l, lead_r, bulk_tol, bulk_esr, derate, tvs) -> dict:
    """The circuit of tests/test_hw_input_surge.py with this board's parts: the supply switched on in 0.1 µs, the
    lead, the fuse at its cold resistance, the suppressor, the bulk capacitor and its resistor, the connector's pins and the
    module's ceramics."""
    vbr, slope = tvs
    c, r = bulk(nl)
    _, (_, cold, _) = fuse(nl, "VIN_RAW", "VIN")
    ceramics = flyback_ceramics(module)
    farads = sum(val(p) for p in ceramics) * derate
    power, ground = len(SIGNALS["inlet"]["VIN"]), len(SIGNALS["inlet"]["GNDP"])
    circuit = "\n".join([
        f"Vs src 0 PWL(0 0 1u 0 1.1u {VIN_MAX})", f"Rlead src a1 {lead_r}", f"Llead a1 raw {lead_l}",
        f"Rfuse raw node {cold}", f"Ctvs node 0 {TVS_C}", "Vtvs node tvs 0",
        f"Btvs tvs 0 I = {0.05 / slope} * (uramp((v(tvs) - {vbr}) / 0.05)"
        f" + ln(1 + exp(-abs((v(tvs) - {vbr}) / 0.05))))",
        f"Cbulk node b1 {val(c) * (1 + bulk_tol)}", f"Rbulk b1 0 {span(r)[0] + bulk_esr}",
        f"Rpins node p1 {PIN_R / power + PIN_R / ground}", f"Lpins p1 vin {PAIR_L / power}",
        f"Cflyback vin fb_e {farads}", f"Rflyback fb_e 0 {CERAMIC_ESR / len(ceramics)}"])
    m = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "", "circuit": circuit, "step": "10n",
                                "stop": f"{STOP} 0 20n", "measures": MEASURES}).meas
    m["vin_rise"] = m["pins_i_max"] / farads
    print({"vbr": f"{vbr:.4g}"} | {k: f"{v:.4g}" for k, v in m.items()})
    return m


@pytest.mark.parametrize("lead_r", LEAD_R)
@pytest.mark.parametrize("lead_l", LEAD_L)
def test_bench_leads_do_not_overstress_vin(nl, module, lead_l, lead_r):
    """29.4 V switched on through the leads of tests/test_hw_input_surge.py. The bulk capacitor at ±20%, with no
    resistance of its own and with its largest impedance; the ceramics at half their value and at all of it.

    The suppressor at two corners. Its largest breakdown gives VIN's peak, 37.6 V, against that file's limits: 50 V on the
    ceramics and I_SURGE. Its lowest breakdown, at 0 °C, with a slope from a typical curve gives an estimate of
    its own largest current, 28.6 A, not a bound. It is held to the part's rating, 30.1 A for a 10/1000 µs pulse, and to
    that pulse's energy; the real margin is that these pulses last microseconds. (I_SURGE is the current at which
    test_input_suppressor works out the largest clamp level. VIN is simulated here, so it is not needed for this corner,
    where VIN stays under 35 V.)

    The fuse sees at most a fifth of its melting I²t. VIN's fastest rise, the current into the module's ceramics over their
    capacitance, is Task 8's figure."""
    melts = FUSES["0235005."][2]
    for tvs, tol, esr, derate in itertools.product((TVS_HIGH, TVS_LOW), (-HYBRID_TOL, HYBRID_TOL), (0.0, BULK_Z_MAX),
                                                   (CERAMIC_DERATE, 1.0)):
        m = surge(nl, module, lead_l, lead_r, tol, esr, derate, tvs)
        assert max(m["vin_max"], m["node_max"]) <= FLYBACK_CERAMIC_V
        assert m["tvs_i_max"] <= (I_SURGE if tvs is TVS_HIGH else TVS_IPP), f"{m['tvs_i_max']:.1f} A"
        assert m["tvs_e"] <= TVS_JOULES, f"{m['tvs_e']:.3f} J"
        assert m["lead_i2t"] <= FUSE_PULSE_SHARE * melts
        assert m["vin_rise"] <= VIN_RISE_MAX, f"{m['vin_rise']:.3g} V/s"


# ----------------------------------------------------------------------------------------------- the 10 V input


def rating(part) -> float:
    """The part's absolute maximum voltage in parts.csv."""
    assert PARTS[part.mpn]["max_v"], part.ref
    return float(PARTS[part.mpn]["max_v"])


def limit_on_10v(module) -> tuple[float, str]:
    """The lowest level of 10V at which some module part passes an absolute maximum, and that part. Each part
    with a pin on 10V by its rating in parts.csv; a resistor from 10V must feed, through a divider, a TPS70933's EN or
    the supply of the 10 V supervisor, rated in parts.csv (6.5 V, SLVS228D p. 5; its own current, which lowers its
    supply, is left out)."""
    found = []
    for sheet in on_the_sheets(module, "10V").values():
        for ref in refs(sheet, "10V"):
            p = sheet.parts[ref]
            if p.symbol.startswith("Connector"):
                continue
            if kind(p) == "R":
                en = other(sheet, p, "10V")
                (u,) = [sheet.parts[r] for r in refs(sheet, en) if r.startswith("U")]
                pin, volts = ("EN", TPS709_EN_ABS) if u.mpn.startswith("TPS70933") else ("VCC", rating(u))
                assert u.mpn.startswith(("TPS70933", "TPS3809K33")) and sheet.on(u, pin) == en
                low, high = val(p) * (1 - RF), val(one(sheet, en, "GNDP")) * (1 + RF)
                found.append((volts * (low + high) / high, f"{u.ref} {pin}"))
            else:
                found.append((rating(p), p.ref))
    return min(found)


def clamp_level(amps: float, bleed: float) -> float:
    """10V at the clamp, at its highest: the zener at its largest, hot by the board and by its own loss; the MOSFET at
    its largest threshold. Both hottest at once, though the MOSFET's threshold falls when it is hot."""
    vgs = CLAMP_VTH[1] + math.sqrt(amps / CLAMP_K)
    zener_i = vgs / bleed
    assert zener_i <= ZENER_I, "the zener's 10.2 V is at 5 mA"
    hot = AMBIENT_MAX - 25 + ZENER_V[1] * zener_i * ZENER_RTH
    return ZENER_V[1] * (1 + ZENER_TC[1] * hot) + vgs


def clamp(nl):
    """The 10 V clamp's zener, MOSFET and gate resistor: 10V to the gate, drain on 10V, source on GNDP."""
    q = [p for p in nl.parts.values() if p.mpn.startswith("IRLZ44N") and p.pins["2"] == nl.name("10V")]
    assert len(q) == 1 and q[0].pins["3"] == nl.name("GNDP")
    gate = q[0].pins["1"]
    z = diode(nl, "BZX55B10", gate, "10V")
    r = one(nl, gate, "GNDP")
    assert not_test_points(nl, gate) == {q[0].ref, z.ref, r.ref}
    return q[0], z, r


def test_10v_input_is_fused_and_clamped(nl, module):
    """A 0.5 A fuse, then a clamp made of a zener and a MOSFET. No single suppressor is both off at 10.3 V and hot
    under the limit: U103's (inlet) and U606's (housekeeping) EN reach their 7 V absolute maximum with 10V at 13.8 V,
    through 100k and 100k at the wrong ends of their tolerance. At 1 A, which opens the fuse within 5 s, and at the
    3 A of a bench supply, the clamp holds 10V under that. Reversed, the MOSFET's body diode conducts."""
    j = [p for p in nl.parts.values() if p.mpn.startswith("KF301") and p.ref.startswith("J11")]
    assert len(j) == 1 and j[0].pins["2"] == nl.name("GNDP")
    f, (amps, _, _) = fuse(nl, j[0].pins["1"], "10V")
    assert not_test_points(nl, j[0].pins["1"]) == {j[0].ref, f.ref}
    assert amps == 0.5
    limit, part = limit_on_10v(module)
    assert part in ("U103 EN", "U606 EN") and 13.5 < limit < 14.0, (limit, part)
    _, _, r = clamp(nl)
    for current in (FUSE_OPENS * amps, 3.0):
        level = clamp_level(current, val(r) * (1 - RF))
        assert level < limit, f"{level:.2f} V at {current} A against {limit:.2f} V, {part}"


@pytest.mark.parametrize("ambient", (0.0, 25.0, AMBIENT_MAX))
def test_10v_clamp_is_off_at_10v3(nl, ambient):
    """The stand-off: with 10.3 V across the clamp the MOSFET passes under the 250 µA of its threshold. For the gate to
    reach the lowest threshold, the zener would have to pass that voltage over 1 kOhm, and at that current it drops,
    at its least, more than what is left. Its drop is taken from its lowest 9.8 V at 5 mA down the 70 Ohm it has at
    1 mA. What the clamp takes from 10V, the zener's current and 250 µA, is inside 1.5 mA."""
    _, _, r = clamp(nl)
    vth = CLAMP_VTH[0] + CLAMP_VTH_TC * (ambient - 25)
    needed = vth / (val(r) * (1 + RF))
    assert needed >= 0.7e-3, "the 70 Ohm hold near 1 mA only"
    tc = ZENER_TC[1] if ambient < 25 else ZENER_TC[0]
    zener = (ZENER_V[0] - (ZENER_I - needed) * ZENER_ZK) * (1 + tc * (ambient - 25))
    assert zener + vth > V10[1], f"{zener + vth:.2f} V"
    assert vth / (val(r) * (1 - RF)) + CLAMP_ITH <= CLAMP_LEAK_MAX


# ----------------------------------------------------------------------------------------------- the Nucleo


# A pins.csv row whose net on this board has another name
THROUGH = {"TEST_FITTED": "TEST_FITTED_IN"}


def test_nucleo_pins_follow_pins_csv(nl):
    """Ported from test_every_nucleo_pin_is_on_its_pins_csv_net: every row of pins.csv; both grounds on GNDP; its own
    3V3 is NUC_3V3 and feeds nothing; VIN is NUC_VIN; every other header pin is not connected."""
    u = nl.one("NUCLEO-G431KB")
    used = {"CN3-1", "CN3-2", "CN4-4", "CN3-14"}
    for row in primary_rows():
        assert nl.on(u, row["pin"]) == nl.name(THROUGH.get(row["signal"], row["signal"])), row
        used.add(row["pin"])
    assert nl.on(u, "CN3-2") == nl.on(u, "CN4-4") == nl.name("GNDP")
    assert nl.on(u, "CN3-14") == nl.name("NUC_3V3") and nl.on(u, "CN3-1") == nl.name("NUC_VIN")
    assert not_test_points(nl, "NUC_3V3") == {u.ref}
    for pin in set(u.pins) - used:
        assert nl.on(u, pin).startswith("unconnected-"), pin


def test_nucleo_runs_from_10v_through_a_low_leakage_diode(nl):
    """Ported. 9.7 V less 1.00 V, the diode's most at 200 mA, is 8.7 V; 10.3 V less its least drop is 9.8 V: inside VIN's
    7-12 V. The clamp's highest level at 1 A, less that drop, is 12.5 V, for the seconds until
    the fuse opens."""
    diode(nl, "1N3595", "10V", "NUC_VIN")
    assert V10[0] - D3595_VF >= NUC_VIN[0] and V10[1] - D3595_VF_MIN <= NUC_VIN[1]


def test_safe_levels_hold_without_the_nucleo(nl):
    """Ported, the carrier's part. Every primary row whose safe level is low or high either is a signal of the connector,
    which rests on the module (tests/test_hw_inlet.py: test_received_signals_rest_at_their_safe_level), or is
    BUTTON_READ, which rests with BUTTON through its series resistor, or has a resistor to that level here."""
    here = set()
    for row in primary_rows():
        signal = THROUGH.get(row["signal"], row["signal"])
        if row["safe"] not in ("low", "high") or signal in SIGNALS["inlet"]:
            continue
        if signal == "BUTTON_READ":
            assert one(nl, signal, "BUTTON")
            assert not [p for r in refs(nl, signal) for p in [nl.parts[r]] if nl.name("GNDP") in p.pins.values()
                        and kind(p) == "R"]
        else:
            assert row["safe"] == "low", signal
            limit = PULL_OPPOSED if "pull-up" in row["loader"] else PULL_MAX
            assert val(one(nl, signal, "GNDP")) <= limit, signal
        here.add(signal)
    assert here == {"BUTTON_READ", "LED_GREEN"}


# ----------------------------------------------------------------------------------------------- the button


def button(nl, module):
    """(contact's resistor, capacitor, series resistor to the controller's pin, the module's pull-up)."""
    sw = nl.one("TS665CJ")
    contact = other(nl, sw, "GNDP")
    r = one(nl, contact, "BUTTON")
    assert refs(nl, contact) == {sw.ref, r.ref}
    c = [p for p in nl.between("BUTTON", "GNDP") if kind(p) == "C"]
    assert len(c) == 1
    series = one(nl, "BUTTON", "BUTTON_READ")
    assert not_test_points(nl, "BUTTON") == {"J1101", r.ref, c[0].ref, series.ref}
    pull = one(module["inlet"], "BUTTON", "3V3P")
    assert module["inlet"].one("SN74LVC3G17").ref in refs(module["inlet"], "BUTTON")
    return r, c[0], series, pull


def level(*sources: tuple[float, float]) -> float:
    """The voltage of a node fed from each (volts, ohms)."""
    return sum(v / r for v, r in sources) / sum(1 / r for _, r in sources)


def test_button_is_debounced(nl, module):
    """Ported from test_button_is_debounced_to_button_n: the switch, 1 kOhm and 100 nF are here, the 100 kOhm pull-up
    (R114) and the Schmitt buffer on the module. Pressed: the line falls in 0.1 ms to well under VT-. Released: it
    crosses VT+ after the contacts have settled, 5 ms, and within 20 ms."""
    r, c, _, pull = button(nl, module)
    rr, rc, rp = val(r), val(c), val(pull)
    assert rr * (1 + RF) * rc * 1.1 <= 1e-3
    pressed = V3V3P[1] * rr * (1 + RF) / (rp * (1 - RF))
    assert pressed <= VT_MINUS_MIN / 4, "the line well under VT- while pressed"
    first = rp * (1 - RF) * rc * 0.9 * math.log((V3V3P[1] - pressed) / (V3V3P[1] - VT_PLUS[0]))
    last = rp * (1 + RF) * rc * 1.1 * math.log(V3V3P[0] / (V3V3P[0] - VT_PLUS[1]))
    assert BOUNCE <= first and last <= BUTTON_SLOW, f"{first * 1e3:.2f}-{last * 1e3:.2f} ms"


def test_a_wrong_output_cannot_hold_the_button_high(nl, module):
    """The controller's pin set as an output by mistake. High, 3.6 V, with the button pressed: BUTTON stays under the
    buffer's lowest falling threshold, so the press still stops the channel. Low, with the button released: the line
    reads pressed, the safe direction."""
    r, _, series, pull = button(nl, module)
    pressed = level((NUC_3V3[1], val(series) * (1 - RF)), (V3V3P[1], val(pull) * (1 - RF)), (0, val(r) * (1 + RF)))
    assert pressed < VT_MINUS_MIN, f"{pressed:.2f} V"
    released = level((0, val(series) * (1 + RF)), (V3V3P[1], val(pull) * (1 - RF)))
    assert released < VT_MINUS_MIN, f"{released:.2f} V"


def test_controller_reads_the_released_button_high(nl, module):
    """The pull-up, against the buffer's largest input current and the pin's leakage, both drawn through it, leaves
    the pin above 0.7 VDD at the Nucleo's highest supply."""
    _, _, series, pull = button(nl, module)
    read = V3V3P[0] - (SCHMITT_II + NUC_LEAK) * val(pull) * (1 + RF) - NUC_LEAK * val(series) * (1 + RF)
    assert read >= NUC_VIH_SHARE * NUC_3V3[1], f"{read:.2f} V"


# ----------------------------------------------------------------------------------------------- indicators and fan


def test_three_indicators(nl):
    """Ported: green, amber and red, each from its pin through a resistor: 1 mA at least (3.0 V, the largest VF) and
    8 mA at most (3.6 V, VF taken as 0) a pin, inside the LED's own rating."""
    for net, (mpn, vf, amps) in INDICATORS.items():
        r, d = led(nl, net)
        assert d.mpn == mpn, net
        assert (NUC_3V3[0] - vf) / (val(r) * (1 + RF)) >= LED_I[0], net
        assert NUC_3V3[1] / (val(r) * (1 - RF)) <= min(LED_I[1], amps), net


def test_fan_header_is_always_on(nl):
    """Module design, section 7: the fan runs whenever 10 V is there. Nothing switches it."""
    fan = nl.one("B2B-XH")
    assert (fan.pins["1"], fan.pins["2"]) == (nl.name("10V"), nl.name("GNDP"))


# ----------------------------------------------------------------------------------------------- back-powering


def lift_current(sheets, high: set[str]) -> float:
    """Ported from the old primary sheet's tests: the current into an unpowered 3V3P from the nets in high,
    each at 3.6 V. Each may meet only parts that take it unpowered: a resistor (to 3V3P it adds 3.6 V / R; to a net with a logic pin supplied
    from 3V3P, that pin's leakage; to anything else, nothing), a capacitor, an LVC pin or a TMUX1102 SEL."""
    current = 0.0
    for name, sheet in sheets.items():
        rail = sheet.name("3V3P") if on_the_sheets({name: sheet}, "3V3P") else None
        for net in sorted(high):
            for ref, pin in sheet.net(net) if on_the_sheets({name: sheet}, net) else []:
                part = sheet.parts[ref]
                if part.symbol == "Connector:TestPoint" or part.mpn.startswith(("NUCLEO", "PM254", "PZ254")):
                    continue
                if kind(part) == "R":
                    far = next(v for k, v in part.pins.items() if k != pin)
                    if rail and far == rail:
                        current += NUC_3V3[1] / (val(part) * (1 - RF))
                    elif far != sheet.name("GNDP"):
                        current += sum(v for r, _ in sheet.net(far) for m, v in LEAK.items()
                                       if sheet.parts[r].mpn.startswith(m) and rail in sheet.parts[r].pins.values())
                elif kind(part) == "C":
                    continue
                elif part.mpn.startswith("TMUX1102") and pin == "4":
                    current += TMUX_SEL
                elif any(part.mpn.startswith(m) for m in LEAK):
                    current += LEAK["SN74LVC"] if rail in part.pins.values() else 0
                else:
                    raise AssertionError(f"{name}: {net} meets {ref} pin {pin} ({part.mpn})")
    return current


def test_3v3p_and_10v_are_not_lifted_by_a_nucleo_on_its_usb(nl, module):
    """Ported. The board unpowered and the Nucleo on its own USB: first the loader's states, then every pin high.
    BUTTON is taken at the pin's full level, as if its series resistor were none. R317 (the 3V3P bleed) keeps 3V3P
    under half of the 1.1 V where the TPS3809 stops driving RESET. 10V meets the Nucleo only through the diode, whose
    leakage at 90 °C, on the line between its figures at 25 and 125 °C, runs into the dividers of the two
    regulators' EN and of the 10 V supervisor."""
    rows = primary_rows()
    loader = {r["signal"] for r in rows if "pull-up" in r["loader"] or r["loader"].startswith("drives")}
    names = THROUGH | {"BUTTON_READ": "BUTTON"}
    bleed = one(module["trips_input"], "3V3P", "GNDP")
    for high in (loader, {r["signal"] for r in rows}):
        current = lift_current(module | {"carrier": nl}, {names.get(s, s) for s in high})
        assert current > 0
        assert current * val(bleed) * (1 + RF) <= LIFT_MAX, f"{current * 1e6:.1f} µA"
    leak = D3595_IR[0] * (D3595_IR[1] / D3595_IR[0]) ** (DT / 100)
    siemens = 0.0
    for sheet in on_the_sheets(module, "10V").values():
        for p in (sheet.parts[r] for r in refs(sheet, "10V") if kind(sheet.parts[r]) == "R"):
            siemens += 1 / ((val(p) + val(one(sheet, other(sheet, p, "10V"), "GNDP"))) * (1 + RF))
    assert leak / siemens <= LIFT_10V_MAX, f"{leak / siemens * 1e3:.1f} mV"


# ----------------------------------------------------------------------------------------------- the output side


def test_sockets_and_sense_join_at_the_socket_only(nl):
    """Ported. The red socket is OUT, the black OUT_RTN. OUT_SENSE meets OUT only at a net tie, which the layout puts
    on the red socket's pad, so the voltage loop senses at the socket."""
    red = [p for p in nl.parts.values() if p.mpn == "FCR7350R" and p.ref.startswith("J12")]
    black = [p for p in nl.parts.values() if p.mpn == "FCR7350B" and p.ref.startswith("J12")]
    assert len(red) == 1 and set(red[0].pins.values()) == {nl.name("OUT")}
    assert len(black) == 1 and set(black[0].pins.values()) == {nl.name("OUT_RTN")}
    tie, = nl.between("OUT_SENSE", "OUT")
    assert tie.symbol == "Device:NetTie_2"
    assert not_test_points(nl, "OUT_SENSE") == {"J1201", tie.ref}


def test_coax_carries_out_against_out_rtn(nl):
    """Ported."""
    coax = [p for p in nl.parts.values() if p.symbol == "Connector:Conn_Coaxial"]
    assert len(coax) == 1
    assert coax[0].pins["1"] == nl.name("OUT") and coax[0].pins["2"] == nl.name("OUT_RTN")


def load_step(nl):
    q = [p for p in nl.parts.values() if p.mpn.startswith("IRLZ44N") and p.pins["3"] == nl.name("OUT_RTN")]
    assert len(q) == 1
    drv = nl.one("SN74AHCT125N")
    return q[0], drv


def test_load_step_is_off_by_default(nl):
    """Ported to the through-hole parts. An IRLZ44N switches an external resistor, on the terminals, between OUT and
    OUT_RTN. Its on-resistance is specified at VGS 4.0 V; its gate comes from an SN74AHCT125N on +5V through at most
    220 Ohm: 4.73 V at least, while the gate's pull-down draws no more than the 50 µA that VOH is specified at. The gate's
    charging current stays inside the driver's 25 mA.

    LOAD_STEP open rests under VIL, its input current through the pull-down; low is low; with +5V gone the gate's
    pull-down holds the gate under the lowest threshold against its leakage, and the driver's inputs take LOAD_STEP
    whatever VCC is. The driver's enable is on COM and its three spare gates' inputs are held."""
    q, drv = load_step(nl)
    drain, gate = q.pins["2"], q.pins["1"]
    assert nl.on(drv, "14") == nl.name("+5V") and nl.on(drv, "7") == nl.name("COM")
    assert any(c >= 100e-9 for c in caps(nl, "+5V", "COM"))
    assert drv.pins["2"] == nl.name("LOAD_STEP") and drv.pins["1"] == nl.name("COM")
    for pin in ("4", "5", "9", "10", "12", "13"):
        assert drv.pins[pin] in (nl.name("COM"), nl.name("+5V")), pin
    for pin in ("6", "8", "11"):
        assert drv.pins[pin].startswith("unconnected-"), pin
    gate_r = val(one(nl, drv.pins["3"], gate))
    assert gate_r <= GATE_R_MAX
    assert P5V[1] / (gate_r * (1 - RF)) <= DRV_IO_MAX
    down = val(one(nl, gate, "COM"))
    assert P5V[1] / (down * (1 - RF)) <= DRV_IOH
    assert P5V[0] - DRV_VOH_DROP >= Q_VGS_SPEC and P5V[1] <= Q_VGS_MAX
    assert DRV_VIH <= V3V3[0]
    pull = val(one(nl, "LOAD_STEP", "COM"))
    assert pull <= PULL_MAX and DRV_II * pull * (1 + RF) < DRV_VIL
    assert Q_IGSS * down * (1 + RF) < CLAMP_VTH[0] / 2
    terminals = [p for p in nl.parts.values() if p.mpn.startswith("KF301") and p.ref.startswith("J12")]
    assert len(terminals) == 1 and set(terminals[0].pins.values()) == {nl.name("OUT"), drain}
    diode(nl, "1N5401", drain, "OUT")
    assert OUT_MAX + KICK_VF <= 0.8 * Q_VDS and OUT_MAX <= 0.8 * KICK_V


def test_nothing_on_the_carrier_joins_com_to_out_rtn(nl):
    """The module has two COM pins, so the isolated side's ground needs no other way back with one of them open
    (tests/test_hw_join.py), and none is drawn: OUT_RTN's own current cannot take it. COM and OUT_RTN meet on the
    module only."""
    assert nl.between("COM", "OUT_RTN") == []
    assert {n for n, net in nl.parts["J1201"].pins.items() if net == nl.name("COM")} == {"9", "10"}


def test_debug_header_fits_an_st_link(nl):
    """Ported. UM1075 Table 5, wired for SWD; the pins the probe leaves open are open here."""
    j = [p for p in nl.parts.values() if p.symbol == "Connector_Generic:Conn_02x10_Odd_Even"]
    assert len(j) == 1
    for pin, net in DEBUG.items():
        assert nl.on(j[0], pin) == nl.name(net), pin
    for pin in DEBUG_FREE:
        assert nl.on(j[0], pin).startswith("unconnected-"), pin


@pytest.mark.parametrize("net", [*SIGNALS["inlet"], *SIGNALS["outlet"], "NUC_3V3", "LS_G", "LS_D"])
def test_every_signal_has_a_test_point(nl, net):
    """Ported, and every signal of both connectors."""
    assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


# ----------------------------------------------------------------------------------------------- parts list


def carrier_rows() -> dict[str, dict]:
    with bom.path("carrier").open(newline="") as f:
        return {r["mpn"]: r for r in csv.DictReader(f)}


def test_parts_list_is_the_schematics(nl):
    """hardware/carrier/bom.csv as hardware/tools/bom.py writes it from the carrier's netlist."""
    assert bom.path("carrier").read_text() == bom.text(nl), "run .venv/bin/python hardware/tools/bom.py carrier"


def test_parts_list_has_what_the_drawing_has_no_symbol_for(nl):
    """A holder for each fuse and the Nucleo's two socket strips, as those parts' descriptions in parts.csv say."""
    rows = carrier_rows()
    fuses = [p for p in nl.parts.values() if p.symbol == "Device:Fuse"]
    assert rows["0031.8201"]["references"].split() == sorted(p.ref for p in fuses)
    assert rows["0031.8201"]["quantity"] == str(len(fuses)) == "2"
    for p in fuses:
        assert "Schurter OGN 0031.8201 holder" in PARTS[p.mpn]["description"], p.ref
    u, strips = nl.one("NUCLEO-G431KB"), rows["PM254-1-15-Z-8.5"]
    assert (strips["references"], strips["quantity"]) == (u.ref, "2")
    assert f"{strips['mpn']} ({strips['lcsc']})" in PARTS[u.mpn]["description"]
    assert all(r["fitted"] != "no" for r in rows.values())

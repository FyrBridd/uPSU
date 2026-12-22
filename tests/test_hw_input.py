# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The input sheet: sockets, fuse, reverse protection, input current, the 10 V rail and 3V3P.

Every check reads the fitted parts from the sheet's netlist and takes the worst case of all their tolerances
together. Datasheet figures carry their source and page.
"""
import cmath
import csv
import itertools
import math
import pathlib
import re

import pytest

import kicad
import netlist
from netlist import kind, si

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "input.kicad_sch"
with open(ROOT / "hardware" / "lib" / "parts.csv", newline="") as f:
    PARTS = {row["mpn"]: row for row in csv.DictReader(f)}

VIN_MIN, VIN_MAX = 4.5, 29.4    # V at the sockets (design section 2)
I_BOARD = 2.6                   # A, the board's input current at full load (brief)
I_10V = 0.3                     # A, what the 10 V rail must supply (brief)
FUSE_RATING = 5.0               # A, design section 4.1

# Fuse: Littelfuse 453 series, revised 06/15/17, p. 2: 5 A is 0.0125 Ohm, nominal, cold, at 10% of rated current.
# The datasheet gives no maximum. Assumed: 1.5 times that covers spread, the holder's contacts and heating at 2.6 A.
FUSE_R = 0.0125 * 1.5
# Reverse protection is an ideal diode: an N-channel MOSFET driven by an LM74700-Q1 (design section 12: no P-channel
# part of 40 V or more in stock gives its on-resistance at 4 V or less).
# MOSFET: onsemi NTMFS5C628NL/D Rev. 1. p. 1: VDS 60 V, VGS ±20 V. p. 2: RDS(on) at most 3.3 mOhm at VGS = 4.5 V,
# 25 °C; Ciss 3600 pF. p. 3, Fig. 5: 1.4 times at 100 °C.
FET_RDS_ON, FET_HOT, FET_VGS_RATED, FET_VGS_MAX, FET_CISS = 3.3e-3, 1.4, 4.5, 20.0, 3600e-12
# Controller: TI LM74700-Q1, ZHCSHV4G (Chinese edition of SNOSD17G). p. 5: GATE to ANODE 15 V at most; ANODE
# ±65 V; CATHODE to ANODE -5 to 75 V. p. 6: operating input 4 V at least; ANODE power-on at 3.9 V at most; it
# regulates ANODE to CATHODE to 13-29 mV and drives the gate fully only above that. p. 7: VCAP to ANODE at least 8 V
# with ANODE at 3.2 V and 30 µA drawn; the pump stops at 13.9 V at most. p. 17: C(VCAP) at least 0.1 µF and 10 times
# Ciss; at least 22 nF on ANODE and 100 nF on CATHODE.
VAK_REG_MAX, ANODE_MIN, POR_RISE_MAX, PUMP_ANODE, PUMP_MIN, PUMP_MAX = 0.029, 4.0, 3.9, 3.2, 8.0, 13.9
GATE_ANODE_MAX, ANODE_ABS, CATHODE_ANODE = 15.0, 65.0, (-5.0, 75.0)
C_VCAP_MIN, C_ANODE_MIN, C_CATHODE_MIN = 0.1e-6, 22e-9, 100e-9
# Suppressor: Brightking SMCJ30CA, revision 21-Jul-14, p. 3: stand-off 30 V with at most 1 µA, breakdown
# 33.3-36.8 V at 1 mA, at most 48.4 V at 31 A. Changed from 33 V (design section 12): at its 40.6 V largest
# breakdown a 33 V part already passed the INA226's 40 V before any current flowed.
TVS_VR, TVS_IR, TVS_VBR, TVS_VC, TVS_IPP = 30.0, 1e-6, (33.3, 36.8), 48.4, 31.0
TVS_RS = (TVS_VC - TVS_VBR[1]) / TVS_IPP       # 0.374 Ohm, the slope from largest breakdown to the clamp figure
# A credible surge through it, from the lead sweep in test_hw_input_surge.py (0.5-5 µH, 20 and 50 mOhm, C101
# at ±20%). Forwards the most is 10.3 A, at 5 µH and 20 mOhm with C101 at -20%. Reversed the MOSFET blocks, nothing
# but C115 holds ANODE, and the leads ring it towards twice the supply: the most is 10.1 A, at 0.5 µH. Both are
# taken as 15 A, half as much again.
I_SURGE, I_SURGE_REVERSED = 15.0, 15.0
# Input filter: TDK SPM6530T-R47M170, 20230214, p. 1: 3.63 mOhm at most.
FILTER_DCR = 3.63e-3
COPPER_HOT = 1 + 0.00393 * 75   # copper from 25 to 100 °C
# Current resistor: Panasonic ERJ-8BW, 29-Jan-20, p. 2: 10 mOhm has TCR 0 to +200 ppm/K.
SHUNT_TCR, HOT_RISE = 200e-6, 75
# Input monitor: TI INA237, ZHCSNF5A (Chinese edition of SBOSA20), May 2022; changed from the INA226, whose 40 V
# the leads' ringing reached (design section 12). p. 3: IN+, IN- and VBUS -0.3 to 85 V, at most ±40 V across IN+ and
# IN-, VS at most 6 V. p. 4: VS 2.7-5.5 V. p. 5: shunt ±163.84 mV with ADCRANGE = 0, its default; bus 0-85 V.
# p. 6: SDA and SCL high from 1.2 V. p. 17: A0 and A1 at GND give address 1000000.
INA_SHUNT_MAX, INA_BUS_MAX, INA_ABS, INA_DIFF = 163.84e-3, 85.0, (-0.3, 85.0), 40.0
INA_VS, INA_VIH = (2.7, 5.5), 1.2
# Ruling AW: SDA and SCL are pulled up on the primary sheet, to the Nucleo's own 3.3 V, so that the Nucleo on its USB
# cannot lift an unpowered 3V3P through them. TI INA237 SBOSA20A (English), May 2022, p. 3: SDA and SCL take -0.3 to
# 6 V whatever VS is (ALERT is VS + 0.3 V at most, and is left open here); at most 5 mA into any pin.
INA_DIGITAL_MAX, INA_PIN_CURRENT = 6.0, 5e-3
NUCLEO_3V3_MAX = 3.6                 # V: the Nucleo's 3V3 at most (UM2397 Rev 2 Table 6, p. 13)
V3V3P = (3.3 * 0.99, 3.3 * 1.01)     # TPS70933 output, ±1% (TI SBVS186G p. 6)

# LM51581, TI SNVSBZ7 (October 2021).
VREF = (0.99, 1.01)                     # p. 8
ILIM_MIN = 1.63                         # A, p. 8
RDS_SW = 0.300                          # Ohm at most, VBIAS = 3.5 V, p. 8
I_BIAS = 850e-6                         # A at most, p. 7
F_SPREAD = 0.118                        # fsw2 at RT = 49.3 kOhm is 388-492 kHz, ±11.8%, p. 8
T_OFF_MAX = (1 - 0.80) / 2.2e6          # DMAX1 is at least 80% at 2.2 MHz, p. 8
D_MAX_LOW_F = 0.90                      # DMAX2 is at least 90% at 220 kOhm, p. 8
T_ON_MIN = 80e-9                        # typical, p. 8
SW_MAX = 83.0                           # V, boost output, p. 6
OVP = 1.13                              # FB rising, at most, p. 8
UVLO_RISE, UVLO_FALL, I_UVLO = (1.425, 1.575), (1.370, 1.520), (4e-6, 6e-6)   # p. 7
BIAS_MIN = 3.2                          # V, recommended, p. 6
GM, ACS = 2e-3, 0.19                    # p. 8, typical only: taken as ±20%
TYP_ONLY = 0.20
# From TI's quick-start calculator for the LM5157/58 SEPIC (SNVR512, which the datasheet points to on p. 27):
# rise plus fall time 2 x 15 ns, gate charge 7 nC, slope compensation 10 µA into 50 kOhm each cycle.
T_SWITCH, Q_GATE, SLOPE = 30e-9, 7e-9, 10e-6 * 50e3
# Coupled inductor: Bourns SRF1280-470M, REV. 04/21, p. 1: 47 µH ±20% and 0.0898 Ohm at most with the windings in
# parallel, so each winding is 47 µH and 0.1796 Ohm.
WINDING_DCR, L_TOL = 2 * 0.0898, 0.20
# Rectifier: Nexperia PMEG6020ER, 1 January 2023, p. 4: 530 mV at most at 2 A, 25 °C.
VF = 0.53
# Output capacitors: Panasonic ZC series, 2022-04-01, p. 2: ±20%, ESR at most 30 mOhm at 100 kHz.
# Ceramics anywhere from nothing (DC bias) to 10% over.
HYBRID_TOL, HYBRID_ESR, CERAMIC = 0.20, 0.030, (0.0, 1.1)

# TPS70933, TI SBVS186G: EN must stay below 6.5 V (p. 4); on above 0.9 V (p. 6).
EN_MAX, EN_ON = 6.5, 0.9


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def tol(part) -> float:
    """The tolerance in parts.csv's description, such as "1%"."""
    m = re.search(r"(\d+(?:\.\d+)?) ?%", PARTS[part.mpn]["description"])
    assert m, f"{part.ref} ({part.mpn}): no tolerance in parts.csv"
    return float(m[1]) / 100


def span(part) -> tuple[float, float]:
    """Smallest and largest value of a resistor or capacitor."""
    value, t = si(part.value, netlist.UNITS[kind(part)]), tol(part)
    return value * (1 - t), value * (1 + t)


def one(parts: list, letter: str):
    found = [p for p in parts if kind(p) == letter]
    assert len(found) == 1, f"{len(found)} of kind {letter}: {[p.ref for p in parts]}"
    return found[0]


def other(nl, part, net: str) -> str:
    """The net on a two-pin part's other pin."""
    nets = list(part.pins.values())
    assert len(nets) == 2 and nl.name(net) in nets, f"{part.ref} is not on {net}"
    nets.remove(nl.name(net))
    return nets[0]


def refs(nl, net: str) -> set[str]:
    return {ref for ref, _ in nl.net(net)}


def path_resistance(nl) -> float:
    """Fuse, current resistor and filter, hot and at their largest. The MOSFET is fet_drop."""
    nl.one("0154005"), nl.one("SPM6530T-R47M170")
    shunt = nl.one("ERJ-8BWFR010V")
    shunt_max = span(shunt)[1] * (1 + SHUNT_TCR * HOT_RISE)
    return FUSE_R + shunt_max + FILTER_DCR * COPPER_HOT


def fet_drop(nl, current) -> float:
    """The ideal diode's drop: the controller holds 13-29 mV until the fully driven MOSFET, hot, drops more."""
    nl.one("NTMFS5C628NL"), nl.one("LM74700")
    return max(VAK_REG_MAX, current * FET_RDS_ON * FET_HOT)


def path_drop(nl, current=I_BOARD) -> float:
    return current * path_resistance(nl) + fet_drop(nl, current)


def protection(nl):
    """The ideal diode's parts and its nets: (MOSFET, controller, source net, drain net)."""
    fet, ideal = nl.one("NTMFS5C628NL"), nl.one("LM74700")
    return fet, ideal, nl.on(fet, "S"), nl.on(fet, "D")


# ---------------------------------------------------------------------------------------------------------- input


def test_socket_fuse_mosfet_filter_in_order(nl):
    red, black = nl.one("FCR7350R"), nl.one("FCR7350B")
    fuse, tvs = nl.one("0154005"), nl.one("SMCJ30CA")
    fet, ideal, source, drain = protection(nl)
    shunt, filt = nl.one("ERJ-8BWFR010V"), nl.one("SPM6530T-R47M170")
    assert nl.on(black, "1") == nl.name("GNDP")
    plus = nl.on(red, "1")
    assert refs(nl, plus) == {red.ref, fuse.ref}, "nothing may bypass the fuse"
    fused = other(nl, fuse, plus)
    assert source == fused
    # the suppressor sits after the fuse, so the fuse opens if it shorts
    assert sorted(tvs.pins.values()) == sorted([fused, nl.name("GNDP")])
    c_in = one(nl.between(fused, "GNDP"), "C")
    c_pump = one(nl.between(nl.on(ideal, "VCAP"), fused), "C")
    assert refs(nl, fused) == {fuse.ref, fet.ref, tvs.ref, ideal.ref, c_in.ref, c_pump.ref}
    measured = other(nl, shunt, drain)
    assert other(nl, filt, measured) == nl.name("VIN")


def suppressor(nl) -> dict:
    """The fitted suppressor's figures, read from its parts.csv description."""
    d = PARTS[nl.one("SMCJ").mpn]["description"]
    vr, ir = re.search(r"([\d.]+) V stand-off \(([\d.]+) uA\)", d).groups()
    lo, hi = re.search(r"([\d.]+)-([\d.]+) V breakdown", d).groups()
    vc, ipp = re.search(r"([\d.]+) V at ([\d.]+) A", d).groups()
    return {"vr": float(vr), "ir": float(ir) * 1e-6, "vbr": (float(lo), float(hi)), "vc": float(vc), "ipp": float(ipp)}


def test_suppressor_stands_off_the_highest_input(nl):
    tvs = suppressor(nl)
    assert tvs == {"vr": TVS_VR, "ir": TVS_IR, "vbr": TVS_VBR, "vc": TVS_VC, "ipp": TVS_IPP}, "the figures used here"
    assert tvs["vr"] >= VIN_MAX, "at 29.4 V it leaks at most 1 µA, its figure at 30 V"
    assert tvs["vbr"][0] > VIN_MAX


# Pins of chips on the input nodes, by number, and the range each may see, V (sources above).
# INA237 8 VBUS, 9 IN-, 10 IN+. LM74700 6 ANODE, 3 EN, 4 CATHODE (to GND at most 60 V, p. 5). LM51581 3 BIAS,
# TI SNVSBZ7 p. 6.
CHIP_PINS = {"INA237": {"8": INA_ABS, "9": INA_ABS, "10": INA_ABS},
             "LM74700": {"6": (-ANODE_ABS, ANODE_ABS), "3": (-ANODE_ABS, ANODE_ABS), "4": (-5.0, 60.0)},
             "LM51581": {"3": (-0.3, 65.0)}}
LM51581_SW_MAX = 85.0           # V, SW to AGND, DC, p. 6: with the converter off SW sits at VIN through L102
FLYBACK_CERAMIC_V = 50.0        # the 10 µF ceramics on VIN on the flyback sheet (design section 4.1)
VIN_LEFT = 3.89                 # V, the most VIN can hold once the 10 V rail has stopped: its UVLO falling edge


def input_nodes(nl) -> set[str]:
    """Every net the suppressor's clamp reaches with the ideal diode on: source, drain, after R102, VIN."""
    _, _, source, drain = protection(nl)
    return {source, drain, other(nl, nl.one("ERJ-8BWFR010V"), drain), nl.name("VIN")}


def rated(nl, nets: set[str]):
    """Each part with a pin on nets: (ref, pin, the range it may take), and the pins with no rating known. A two-pin
    part with its other end off the nets is taken to have the whole node voltage across it, except the pump
    capacitor, which test_ideal_diode_wiring_rating_and_gate_clamp checks against the pump's own voltage."""
    _, ideal, source, _ = protection(nl)
    pump = one(nl.between(nl.on(ideal, "VCAP"), source), "C")
    found, unknown = [], []
    for part in nl.parts.values():
        if part.ref == pump.ref:
            continue
        pins = [pin for pin, net in part.pins.items() if net in nets]
        if not pins or part.symbol in ("Device:D_TVS", "Device:L", "Device:L_Coupled_1324"):
            continue
        if len(part.pins) == 2 and len(pins) == 2:
            continue    # both ends at the same clamp: nothing across it
        chip = next((CHIP_PINS[k] for k in CHIP_PINS if part.mpn.startswith(k)), None)
        for pin in pins:
            if chip is not None:
                limit = chip.get(pin)
            elif PARTS[part.mpn]["max_v"]:
                limit = (-float(PARTS[part.mpn]["max_v"]), float(PARTS[part.mpn]["max_v"]))
            else:
                limit = None
            if limit is None:
                unknown.append((part.ref, pin))
            else:
                found.append((part.ref, pin, limit))
    return found, unknown


def test_suppressor_clamp_at_a_credible_surge_stays_inside_every_rating(nl):
    """Its largest breakdown plus the surge current through the slope to its clamp figure: 36.8 + 0.374 x 15 = 42.4 V.
    Forwards the ideal diode is on, so every input node sees it; the 50 V capacitors are then the tightest. Reversed
    it is below GNDP and the ideal diode is off, so only ANODE's node sees it, and the MOSFET that plus what VIN has
    left: 3.9 + 42.4 = 46.3 V against 60 V."""
    clamp = TVS_VBR[1] + TVS_RS * I_SURGE
    found, unknown = rated(nl, input_nodes(nl))
    assert unknown == []
    for ref, pin, (lo, hi) in found:
        assert clamp <= hi, (ref, pin, clamp, hi)
    assert clamp <= min(LM51581_SW_MAX, FLYBACK_CERAMIC_V)
    # reversed leads: ANODE's node at -clamp, the drain held by what VIN has left
    clamp = TVS_VBR[1] + TVS_RS * I_SURGE_REVERSED
    fet, ideal, source, drain = protection(nl)
    found, unknown = rated(nl, {source})
    assert unknown == []
    for ref, pin, (lo, hi) in found:
        assert -clamp >= lo, (ref, pin, -clamp, lo)
    assert VIN_LEFT + clamp <= float(PARTS[fet.mpn]["max_v"])
    assert CATHODE_ANODE[0] <= VIN_LEFT + clamp <= CATHODE_ANODE[1]


def test_ideal_diode_wiring_rating_and_gate_clamp(nl):
    fet, ideal, source, drain = protection(nl)
    assert float(PARTS[fet.mpn]["max_v"]) >= 40
    assert (nl.on(ideal, "ANODE"), nl.on(ideal, "CATHODE"), nl.on(ideal, "GATE")) == (source, drain, nl.on(fet, "G"))
    assert refs(nl, nl.on(fet, "G")) == {fet.ref, ideal.ref}
    assert nl.on(ideal, "EN") == source, "always on: EN on ANODE (p. 3)"
    assert nl.on(ideal, "GND") == nl.name("GNDP")
    pump = one(nl.between(nl.on(ideal, "VCAP"), source), "C")
    assert span(pump)[0] >= max(C_VCAP_MIN, 10 * FET_CISS)
    assert float(PARTS[pump.mpn]["max_v"]) >= PUMP_MAX
    assert span(one(nl.between(source, "GNDP"), "C"))[0] >= C_ANODE_MIN
    assert span(one(nl.between(drain, "GNDP"), "C"))[0] >= C_CATHODE_MIN
    # The gate is never further above the source than the pump goes, whatever the input, 29.4 V included.
    assert PUMP_MAX <= min(FET_VGS_MAX, GATE_ANODE_MAX)


def test_mosfet_gate_drive_at_4v5(nl):
    """With 4.5 V at the sockets, ANODE is below them by the fuse's drop only, and stays inside the controller's
    operating range at 2.6 A and at the fuse's 5 A. Its pump then gives at least 8 V above ANODE, more than the
    voltage the fitted MOSFET's on-resistance is given at. (At ANODE above 3.2 V the pump has at least the headroom it
    has at 3.2 V.)"""
    fet, _, _, _ = protection(nl)
    rated_at = float(re.search(r"at VGS ([\d.]+) V", PARTS[fet.mpn]["description"])[1])
    assert rated_at == FET_VGS_RATED, "the figure used for the on-resistance"
    for current in (I_BOARD, FUSE_RATING):
        anode = VIN_MIN - current * FUSE_R
        assert anode >= max(ANODE_MIN, POR_RISE_MAX, PUMP_ANODE), (current, anode)
    assert PUMP_MIN >= rated_at


# R101 damps the bench leads against C101 (design section 12). The flyback's ripple in C101's branch at full load.
# Worst input is 20 V at 1.5 A (tests/test_power_stage.py, open loop): the primary's current is 3.76 A RMS on 2.63 A
# mean, so its ripple is sqrt(3.76² - 2.63²) = 2.68 A RMS. All of it is taken through R101, an upper bound:
# simulated, the branch carries 0.44 A (power.inc, fed straight from the source) or 0.96 A (fed through L101).
FLYBACK_RIPPLE_RMS = 2.68


def test_damping_resistor_runs_below_60_percent_of_its_rating(nl):
    bulk = nl.one("EEHZA1H101P")
    damping = one(nl.between(other(nl, bulk, "VIN"), "GNDP"), "R")
    assert PARTS[damping.mpn]["max_w"], f"{damping.ref}: no power rating in parts.csv"
    assert FLYBACK_RIPPLE_RMS ** 2 * span(damping)[1] <= 0.6 * float(PARTS[damping.mpn]["max_w"])


def test_input_path_loses_at_most_0w35(nl):
    assert I_BOARD ** 2 * path_resistance(nl) + I_BOARD * fet_drop(nl, I_BOARD) <= 0.35


def test_monitor_measures_after_fuse_and_mosfet(nl):
    ina, shunt = nl.one("INA237"), nl.one("ERJ-8BWFR010V")
    _, _, _, drain = protection(nl)
    # pins by number, ZHCSNF5A p. 3: 8 VBUS, 9 IN-, 10 IN+ (KiCad names them Vbus, Vin- and Vin+)
    assert nl.on(ina, "10") == drain
    assert nl.on(ina, "9") == other(nl, shunt, drain)
    assert nl.on(ina, "8") in (nl.on(ina, "9"), nl.on(ina, "10"))
    for pin in ("A0", "A1", "GND"):
        assert nl.on(ina, pin) == nl.name("GNDP")
    assert nl.on(ina, "VS") == nl.name("3V3P")
    assert INA_VS[0] <= V3V3P[0] and V3V3P[1] <= INA_VS[1]
    assert any(kind(p) == "C" for p in nl.between("3V3P", "GNDP")), "VS needs its 0.1 µF (ZHCSNF5A p. 34)"
    for bus in ("SDA", "SCL"):
        assert nl.on(ina, bus) == nl.name(bus)
    assert nl.on(ina, "3") not in (nl.name("SDA"), nl.name("SCL"), nl.name("3V3P"))     # ALERT, open
    assert VIN_MAX <= INA_BUS_MAX
    assert FUSE_RATING * span(shunt)[1] * (1 + SHUNT_TCR * HOT_RISE) <= INA_SHUNT_MAX


def test_i2c_is_pulled_up_on_the_primary_sheet_only(nl):
    """Ruling AW: SDA and SCL meet only the INA237 here; their pull-ups are on the primary sheet, to the Nucleo's
    3.3 V (tests/test_hw_primary.py). The INA237's SDA and SCL take that 3.3 V with VS at 0 (SBOSA20A p. 3)."""
    ina = nl.one("INA237")
    for bus in ("SDA", "SCL"):
        assert {ref for ref, _ in nl.net(bus)} == {ina.ref}, f"{bus} meets {sorted(nl.net(bus))}"
        assert not nl.between(bus, "3V3P")
    assert NUCLEO_3V3_MAX <= INA_DIGITAL_MAX
    assert INA_VIH <= 0.7 * 3.0, "high from the Nucleo's 3.3 V at its least (3.0 V, UM2397 Table 6)"


# --------------------------------------------------------------------------------------------------- 10 V rail


class Rail:
    """The SEPIC's fitted values, read from the netlist."""

    def __init__(self, nl):
        u = self.u = nl.one("LM51581")
        gnd = nl.name("GNDP")
        assert nl.on(u, "BIAS") == nl.name("VIN")
        for pin in ("AGND", "PGND", "MODE"):     # MODE at 0 V: no hiccup, no spread spectrum (p. 4)
            assert nl.on(u, pin) == gnd
        fb = nl.on(u, "FB")
        self.top, self.bottom = one(nl.between("10V", fb), "R"), one(nl.between(fb, gnd), "R")
        self.rt = one(nl.between(nl.on(u, "RT"), gnd), "R")
        comp = nl.on(u, "COMP")
        self.chf = one(nl.between(comp, gnd), "C")
        series = [p for p in nl.parts.values() if kind(p) == "R" and comp in p.pins.values()]
        assert len(series) == 1
        self.rcomp = series[0]
        self.ccomp = one(nl.between(other(nl, self.rcomp, comp), gnd), "C")
        uvlo = nl.on(u, "EN/UVLO/SYNC")
        self.ruvlot, self.ruvlob = one(nl.between("VIN", uvlo), "R"), one(nl.between(uvlo, gnd), "R")
        assert one(nl.between(uvlo, gnd), "C")
        # SEPIC: winding 1-3 from VIN to SW, winding 2-4 from GNDP to the rectifier, dots at 1 and 2
        lc = self.lc = nl.one("SRF1280-470M")
        assert (lc.pins["1"], lc.pins["3"], lc.pins["2"]) == (nl.name("VIN"), nl.on(u, "SW"), gnd)
        diode = nl.one("PMEG6020ER")
        assert (nl.on(diode, "A"), nl.on(diode, "K")) == (lc.pins["4"], nl.name("10V"))
        assert one(nl.between(nl.on(u, "SW"), lc.pins["4"]), "C")
        out = nl.between("10V", gnd)
        self.hybrid = [p for p in out if p.symbol == "Device:C_Polarized"]
        self.ceramic = [p for p in out if p.symbol == "Device:C"]
        assert self.hybrid and all(p.mpn.startswith("EEHZC") for p in self.hybrid)
        self.l = si(lc.value, "H")

    def vout(self) -> tuple[float, float]:
        """Equation 9, p. 24."""
        (t0, t1), (b0, b1) = span(self.top), span(self.bottom)
        return VREF[0] * (1 + t0 / b1), VREF[1] * (1 + t1 / b0)

    def fsw(self) -> tuple[float, float]:
        """Equation 5, p. 18: RT = 2.21e10 / f - 955."""
        lo, hi = span(self.rt)
        return 2.21e10 / (hi + 955) * (1 - F_SPREAD), 2.21e10 / (lo + 955) * (1 + F_SPREAD)

    def c_out(self) -> list[tuple[float, float]]:
        """(capacitance, ESR) at the corners: hybrids ±20% with 0 or 30 mOhm, ceramics from nothing to 10% over."""
        hybrid = sum(si(p.value, "F") for p in self.hybrid)
        ceramic = sum(si(p.value, "F") for p in self.ceramic)
        return [(hybrid * (1 + h) + ceramic * c, esr / len(self.hybrid))
                for h in (-HYBRID_TOL, HYBRID_TOL) for c in CERAMIC for esr in (0.0, HYBRID_ESR)]


def operating_point(vin, vout, iout, l, dcr, f):
    """Steady state in continuous conduction, with the losses that raise the input current.
    Duty from the volt-seconds on the windings (equation 10, p. 25, with the drops added); switch current is input
    plus output current, and its ripple is that of two separate windings, which covers any coupling (SNVR512)."""
    iin = iout * vout / vin
    for _ in range(60):
        isw = iin + iout
        d = (vout + VF + iout * dcr) / (vin - isw * RDS_SW - iin * dcr + vout + VF + iout * dcr)
        ripple = vin * d / (l * f)
        loss = (d * (isw ** 2 + ripple ** 2 / 12) * RDS_SW + 0.5 * (vin + vout + VF) * isw * T_SWITCH * f
                + iout * VF + (iin ** 2 + iout ** 2) * dcr + vin * (I_BIAS + Q_GATE * f))
        iin = (vout * iout + loss) / vin
    return {"d": d, "iin": iin, "peak": iin + iout + ripple, "ripple": ripple}


def test_10v_within_3_percent(nl):
    lo, hi = Rail(nl).vout()
    assert 9.7 <= lo and hi <= 10.3, (lo, hi)


def test_10v_peak_switch_current_and_duty(nl):
    rail = Rail(nl)
    drop = path_drop(nl)
    vout = rail.vout()[1]
    d_max = min(D_MAX_LOW_F, 1 - T_OFF_MAX * rail.fsw()[1])       # equations 12 and 13, p. 25
    worst = 0.0
    for vin, kl, f in itertools.product((VIN_MIN - drop, VIN_MIN), (1 - L_TOL, 1 + L_TOL), rail.fsw()):
        op = operating_point(vin, vout, I_10V, rail.l * kl, WINDING_DCR * COPPER_HOT, f)
        assert op["d"] <= d_max, (vin, op)
        worst = max(worst, op["peak"])
    assert worst <= 0.85 * ILIM_MIN, worst


def test_10v_switch_voltage_and_on_time(nl):
    rail = Rail(nl)
    _, vout = rail.vout()
    assert VIN_MAX + vout * OVP + VF <= 0.8 * SW_MAX
    fhi = rail.fsw()[1]
    op = operating_point(VIN_MAX, rail.vout()[0], I_10V, rail.l * (1 + L_TOL), WINDING_DCR, fhi)
    assert op["d"] / fhi >= T_ON_MIN


def loop(vin, vout, iout, l, f, c, esr, h, rcomp, ccomp, chf, gm, acs, d):
    """Crossover and phase margin by the current-mode SEPIC model of TI's calculator (SNVR512, sheet Loop_Modeling),
    in continuous conduction: plant with load pole, ESR zero, right-half-plane zero and the sampling double pole
    at half the switching frequency; transconductance amplifier with RCOMP, CCOMP and CHF."""
    r = vout / iout
    adc = r * (1 - d) / (acs * (1 + d))
    wp = (1 + d) / (c * r)
    wz = 1 / (c * esr) if esr else math.inf
    wr = r * (1 - d) ** 2 / (l * d)
    se, sn = SLOPE * f, acs * vin / l
    q = 1 / (math.pi * ((1 - d) * (1 + se / sn) - 0.5))
    wn = math.pi * f
    wp1 = (ccomp + chf) / (rcomp * chf * ccomp)

    def gain(freq):
        s = 2j * math.pi * freq
        plant = adc * (1 + s / wz) * (1 - s / wr) / ((1 + s / wp) * (1 + s / (q * wn) + (s / wn) ** 2))
        return plant * h * gm * (1 + s * rcomp * ccomp) / (s * ccomp * (1 + s / wp1))

    lo, hi = 1.0, f / 2
    assert abs(gain(hi)) < 1, "no crossover below half the switching frequency"
    for _ in range(60):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if abs(gain(mid)) > 1 else (lo, mid)
    return mid, 180 + math.degrees(cmath.phase(gain(mid)))


def test_10v_phase_margin_at_4v5_and_29v4(nl):
    rail = Rail(nl)
    drop = path_drop(nl)
    vout = 1.0 * (1 + si(rail.top.value, "Ω") / si(rail.bottom.value, "Ω"))
    h = (span(rail.bottom), span(rail.top))
    typ = (1 - TYP_ONLY, 1 + TYP_ONLY)
    worst = (180.0, None)
    for vin, kl, f in itertools.product((VIN_MIN - drop, VIN_MIN, VIN_MAX - drop, VIN_MAX), (1 - L_TOL, 1 + L_TOL),
                                        rail.fsw()):
        l = rail.l * kl
        op = operating_point(vin, vout, I_10V, l, WINDING_DCR, f)
        assert op["iin"] + I_10V > op["ripple"], "the model holds in continuous conduction only"
        for (c, esr), bottom, top, rcomp, ccomp, chf, kg, ka in itertools.product(
                rail.c_out(), h[0], h[1], span(rail.rcomp), span(rail.ccomp), span(rail.chf), typ, typ):
            fc, pm = loop(vin, vout, I_10V, l, f, c, esr, bottom / (bottom + top), rcomp, ccomp, chf,
                          GM * kg, ACS * ka, op["d"])
            if pm < worst[0]:
                worst = (pm, (vin, kl, f, c, esr, fc))
    assert worst[0] >= 45, worst


def test_10v_starts_below_the_lowest_input(nl):
    """Equations 1 and 2, p. 15: on at VUVLO(rising) on the divider; off at VUVLO(falling), less the 5 µA the pin
    sources while running."""
    rail = Rail(nl)
    (t0, t1), (b0, b1) = span(rail.ruvlot), span(rail.ruvlob)
    on_max = UVLO_RISE[1] * (1 + t1 / b0)
    off_min = UVLO_FALL[0] * (1 + t0 / b1) - I_UVLO[1] * t1
    assert on_max <= VIN_MIN - path_drop(nl)
    assert off_min >= BIAS_MIN


# ------------------------------------------------------------------------------------------------------- 3V3P


def test_3v3p_regulator_runs_from_10v_alone(nl):
    ldo = nl.one("TPS70933")
    assert nl.on(ldo, "IN") == nl.name("10V")
    assert nl.on(ldo, "OUT") == nl.name("3V3P")
    assert nl.on(ldo, "GND") == nl.name("GNDP")
    en = nl.on(ldo, "EN")
    assert en.startswith("Net-("), f"EN is on a labelled net, {en}, which could reach another sheet"
    top, bottom = one(nl.between("10V", en), "R"), one(nl.between(en, "GNDP"), "R")
    assert refs(nl, en) == {ldo.ref, top.ref, bottom.ref}
    rail = Rail(nl)
    lo, hi = rail.vout()
    (t0, t1), (b0, b1) = span(top), span(bottom)
    assert hi * OVP * b1 / (b1 + t0) <= EN_MAX
    assert lo * b0 / (b0 + t1) >= EN_ON


# ------------------------------------------------------------------------------------------------------ sheet


def test_references_are_1xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+1\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports():
    """Alone, the sheet has no parent for its ports SDA and SCL. Since Ruling AW took their pull-ups to the primary
    sheet, each port meets only the INA237's pin, which KiCad calls isolated, and nothing drives SCL, an input pin,
    until the Nucleo's sheet joins it. KiCad reports nothing else."""
    found = kicad.erc(SHEET)
    ports = [re.fullmatch(r"Hierarchical label '(\w+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == ["SCL", "SDA"]
    rest = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert rest == [("isolated_pin_label", "/: Hierarchical Label 'SCL'"), ("isolated_pin_label", "/: Hierarchical Label 'SDA'"),
                    ("pin_not_driven", "/: Symbol U101 Pin 5 [SCL, Input, Line]")]

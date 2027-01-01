# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The linear sheet: the LT3081 with its voltage and current loops (simulation/models/linear.inc, design section
4.6), the sensing, the 8 mA sink, the fail-safe load (section 4.4) and the output parts.

The netlist checks find each part by its wiring. The drawn sheet also runs every linear-stage case of
tests/test_linear.py through that file's circuit fixture (drawn_circuit below), and the cases here: the output
capacitors at the ends of their ranges, and one isolated rail lost at a time.
"""
import functools
import os
import pathlib
import re

import pytest

import erc
import kicad
import netlist
import sim
import spice
from netlist import kind, si
from hw_common import PARTS, ROOT, Network
from known_open import KnownOpen, keep

SHEET = ROOT / "hardware" / "channel" / "linear.kicad_sch"
LINEAR_INC = ROOT / "simulation" / "models" / "linear.inc"
PORTS = ["COM", "MID_F", "+9V3", "+5V", "-5V", "OUT", "OUT_SENSE", "OUT_RTN", "DAC_V", "DAC_I", "SENSE_SEL", "KILL", "IMON",
         "REG_TEMP"]
# inner nets the simulations measure
PROBES = ["SET", "SET_PIN", "FS_S", "VAMP", "VO", "IO", "V_FB", "VSET"]
# linear.inc's nodes and the drawn nets they are. linear.inc's out is OUT_B, the output after the ballast: the
# 0 Ohm links across the unfitted common-mode choke join it to the OUT port.
NODES = {"com": "COM", "fin": "MID_F", "ro": "REG_OUT", "spin": "SET_PIN", "set": "SET", "out": "OUT_B",
         "imon": "IMON", "fs": "FS_S", "vfb": "V_FB", "vref": "VSET", "dac_v": "DAC_V", "vo": "VO", "cv": "V_CV",
         "kv": "QV_C", "bv": "QV_B", "kvl": "QVL_C", "kvr": "QVL_R", "bvl": "QVL_B", "ig": "IA", "gfb": "IA_FB",
         "ifb": "I_FB", "io": "IO", "ci": "I_CI", "ki": "QI_C", "bi": "QI_B"}
# linear.inc's resistors and capacitors that are not one drawn part between the same nets, and why
NOT_ONE_PART = {
    "Rlf": "the ripple filter is on the flyback sheet", "Cf1": "the ripple filter", "Rf1": "the ripple filter",
    "Cf2": "the ripple filter", "Rf2": "the ripple filter",
    "Co1": "2.5 µF is the 4.7 µF ceramic at 30 V; checked in test_output_parts",
    "Co2": "the polymer, with its ESR; checked in test_output_parts",
    "Ro1": "the ceramic's ESR, in the drawn simulations", "Ro2": "the polymer's ESR, in the drawn simulations",
    "Rball": "a four-pad Kelvin resistor; checked in test_ballast_and_its_sensing",
    "Rv1": "two dividers, before and after the ballast; checked in test_sense_dividers_and_switch",
    "Rv2": "two dividers; checked in test_sense_dividers_and_switch",
}
TEST_POINTS = ["SET", "SET_PIN", "VSET", "V_FB", "VFB_OUT", "VFB_REG", "VO", "IA", "ISET", "IO", "VAMP", "REG_OUT",
               "OUT_B", "IMON", "REG_TEMP", "KILL", "FS_S", "SINK_E", "IBALL", "COM"]
DECOUPLING = 100e-9

# The brief's ratings
CERAMIC_V = POLYMER_V = 50          # V
BALLAST = (50e-3, 3.0)              # Ohm, W
REVERSE_A = 1.5                     # A: the diode across OUT
PMEG6020ER_A = 2.0                  # A: PMEG6020ER average forward current, Nexperia 1 January 2023 p. 1
KILL_HIGH = 2.5                     # V: KILL at its lowest when high (trips_output: 2.80 V at MID 3 V, less margin)
KILL_MAX = 20.0                     # V: and at its highest
DAC_FULL = 5.0                      # V: the DAC at full scale (simulation/models/dac.inc)
# BSS138BK, Nexperia Rev 1: VGS +-20 V (p. 2); VGS(th) 0.48-1.6 V at 25 °C, lower when hot (p. 5); rDS(on) at most
# 6.5 Ohm at VGS 2.5 V and 25 °C (p. 6) and 2x that at 150 °C (fig. 11, p. 8)
BSS138BK_VGS_MAX, BSS138BK_VTH_MAX, BSS138BK_RDS_2V5 = 20.0, 1.6, 6.5 * 2
BSS138BK_RDS_AT = 2.5               # V: the gate voltage of that rDS(on), at the worst threshold
SIZES = {"0402": 0, "0603": 1, "0805": 2, "1206": 3, "1210": 4, "2512": 5}

# The fail-safe load, Q803 (BSP129, Infineon Rev 1.42) with R808 in its source. VGS(th) -2.1 to -1.0 V at 25 °C
# (p. 2), moving -3.6 mV/K with Tj (fig. 10, p. 6: the 2% line runs from -1.8 V at -60 °C to -2.56 V at 150 °C).
# IDSS at least 50 mA, with no maximum (p. 2), so a strong part's current is bounded only by its threshold and R808.
# RDS(on) at VGS 0 and 25 mA at most 20 Ω at 25 °C (p. 2), and on fig. 9's 98% line 14 Ω at -60 °C and 35 Ω at
# 150 °C (p. 6). Tj at most 150 °C (p. 1); RthJA 70 K/W with 6 cm² of copper on the drain (p. 2, note 2).
BSP129_VTH = (-2.1, -1.0)             # V at 25 °C: strongest, weakest
BSP129_VTH_TC = -3.6e-3               # V/K
BSP129_RDS = ((-60, 14.0), (25, 20.0), (150, 35.0))   # (°C, Ω), at most
BSP129_TJ_MAX = 150.0
Q803_RTH = 70.0                       # K/W: the 6 cm² of copper on Q803's tab, a layout requirement (on the sheet)
TJ_MARGIN = 25.0                      # K under Tj max
# The case: -5V lost and a battery or source holding OUT at the OUT trip's 33 V, for as long as it is connected (a
# steady state). D809 lifts the gate to 0.35 V at most (BAT46WJ, 10 mA, 25 °C, p. 4); with every rail lost the
# gate is at 0 V. The LT3081 passes up to 5 mA to OUT (linear.inc's worst). Ambient 0-55 °C: the upsu design takes
# the case's inside as 30 K over a 25 °C room (2026-12-15 spec, voltage accuracy); 0 °C is the coldest taken.
OUT_HELD = 33.0
GATE_LIFT = 0.35
LT3081_IQ = 5e-3
AMBIENT = (0.0, 55.0)
R_TOL = 0.01

# Capacitor ranges for the drawn simulations.
# Polymer MA50V22M6X6 (JIERR MA series Rev 2.0 p. 4): 22 µF ±20%, ESR at most 40 mΩ at 100 kHz; the datasheet
# gives no least ESR, so 1 mΩ is taken. Ceramic 1206B475K500NT: 4.7 µF ±10%, under bias as Samsung's
# CL31B475KBHNNN (parts.csv): 1.97 µF at 29.4 V; at low voltage up to 4.7 µF + 10%. Its ESR is taken as 5 mΩ,
# as in linear.inc.
POLYMER = (22e-6 * 0.8, 22e-6 * 1.2)
POLYMER_ESR = (1e-3, 40e-3)
CERAMIC = (1.97e-6 * 0.9, 4.7e-6 * 1.1)
NOMINAL = {"ceramic": 1.97e-6, "polymer": 22e-6, "esr": 40e-3}


@functools.cache
def read(sheet: pathlib.Path = SHEET) -> netlist.Netlist:
    return netlist.read(sheet)


@pytest.fixture(scope="module")
def nl():
    return read()


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def fitted(nl, a, b, which=None) -> list:
    return [p for p in nl.between(a, b) if not p.dnp and (which is None or kind(p) == which)]


def one(nl, a, b, which=None):
    found = fitted(nl, a, b, which)
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def ohms(nl, a, b) -> Network:
    """The fitted resistor between two nets, whether one part or several (hw_common.py)."""
    found = Network(nl, a, b)
    assert found.parts, f"no resistor from {a} to {b}"
    return found


def by_mpn(nl, mpn: str, **pins) -> list:
    """The parts of that MPN whose named pins are on the named nets."""
    return [p for p in nl.parts.values() if p.mpn.startswith(mpn)
            and all(nl.on(p, pin) == nl.name(net) for pin, net in pins.items())]


def the(nl, mpn: str, **pins):
    found = by_mpn(nl, mpn, **pins)
    assert len(found) == 1, f"{mpn} {pins}: {[p.ref for p in found]}"
    return found[0]


def size(part) -> int:
    m = re.search(r"_(0402|0603|0805|1206|1210|2512)_", part.footprint) or re.search(r"(2512)", part.footprint)
    assert m, f"{part.ref}: {part.footprint}"
    return SIZES[m[1]]


def model_elements() -> list[tuple[str, str, str, str]]:
    """(name, node, node, value) of each resistor and capacitor in linear.inc's linear subcircuit."""
    text = LINEAR_INC.read_text()
    body = text[text.index(".subckt linear"):text.index(".ends")]
    return re.findall(r"^([RC]\w+) (\w+) (\w+) (\S+)$", body, re.M)


def row(mpn: str) -> dict:
    return PARTS[mpn]


# ------------------------------------------------------------------ what linear.inc has, between the same nets


@pytest.mark.parametrize("name,a,b,value", [pytest.param(*e, id=e[0]) for e in model_elements()])
def test_every_value_of_linear_inc_is_drawn_between_the_same_nets(nl, name, a, b, value):
    if name in NOT_ONE_PART:
        return
    if name[0] == "R":      # linear.inc's resistors between the two nodes, in parallel, against the drawn ones
        model = 1 / sum(1 / si(v) for n, x, y, v in model_elements() if n[0] == "R" and {x, y} == {a, b})
        drawn = ohms(nl, NODES[a], NODES[b])
        assert drawn.ohms() == pytest.approx(model, rel=1e-9), f"{name}: {drawn.refs} make {drawn.ohms():.1f} Ω"
        return
    part = one(nl, NODES[a], NODES[b], name[0])
    assert val(part) == pytest.approx(si(value), rel=1e-9), f"{name}: {part.ref} is {part.value}"


def test_regulator_is_wired_as_linear_inc(nl):
    """LT3081 (3081fc p. 10): IN from MID_F, OUT to REG_OUT, SET on SET_PIN, IMON to IMON. ILIM is open (the
    internal limit stays active); TEMP goes to REG_TEMP; NC is free."""
    u = nl.one("LT3081ER#PBF")
    assert [nl.on(u, n) for n in ("IN", "OUT", "SET", "IMON", "TEMP")] == \
        [nl.name(n) for n in ("MID_F", "REG_OUT", "SET_PIN", "IMON", "REG_TEMP")]
    assert nl.on(u, "ILIM").startswith("unconnected-")


def test_amplifiers_are_wired_as_linear_inc(nl):
    """Xv, Xa and Xi of linear.inc, each on VAMP and -5V. Xi's +IN takes DAC_I through 10 kΩ (ISET), which keeps the
    input's current small if -5V is lost and V- rises above DAC_I."""
    for plus, minus, out in (("VSET", "V_FB", "VO"), ("IMON", "IA_FB", "IA"), ("ISET", "I_FB", "IO")):
        u = the(nl, "LTC2057HV", **{"+IN": plus, "-IN": minus, "OUT": out})
        assert nl.on(u, "V+") == nl.name("VAMP") and nl.on(u, "V-") == nl.name("-5V"), u.ref
        sd, sdcom = nl.on(u, "~{SD}"), nl.on(u, "SDCOM")
        # floating, with a capacitor between them against noise (2057f p. 22)
        assert [p for p in nl.parts.values() if sorted(p.pins.values()) == sorted([sd, sdcom])], u.ref
        assert len(nl.net(sd)) == 2 and len(nl.net(sdcom)) == 2, u.ref
    assert val(one(nl, "DAC_I", "ISET", "R")) == 10e3


def test_clamps_are_wired_as_linear_inc(nl):
    """Dv (Schottky), Di, Dqv, Dqvl, Dqi and the three PNP clamps."""
    assert the(nl, "BAT46WJ", A="SET", K="VO")
    for a, k in (("SET", "IO"), ("QV_C", "V_FB"), ("QVL_R", "VSET"), ("QI_C", "I_FB")):
        assert the(nl, "1N4148WS", A=a, K=k)
    for c, b, e in (("QV_C", "QV_B", "VO"), ("QVL_C", "QVL_B", "OUT_B"), ("QI_C", "QI_B", "IO")):
        assert the(nl, "BC857B", C=c, B=b, E=e)


def test_kill_pulls_set_down_after_the_1k5(nl):
    """KILL's MOSFET is on the loop side of the 1.5 kΩ, so the resistor limits SET's current when OUT is held up.
    It must be fully on with 2.5 V on its gate at the worst threshold, and stand 20 V on its gate."""
    q = the(nl, "BSS138BK", G="KILL", D="SET", S="COM")
    r = one(nl, "SET_PIN", "SET", "R")
    assert val(r) == 1.5e3 and nl.on(nl.one("LT3081ER#PBF"), "SET") == nl.name("SET_PIN")
    assert not [p for p in nl.parts.values() if p is not q and nl.name("KILL") in p.pins.values()
                and p.symbol != "Connector:TestPoint"]
    assert BSS138BK_VGS_MAX >= KILL_MAX
    assert KILL_HIGH >= BSS138BK_RDS_AT > BSS138BK_VTH_MAX     # fully on: its rDS(on) holds from 2.5 V


def test_set_pin_resistor_takes_a_battery_on_the_output(nl):
    """30 V held on OUT with KILL on: about (30 - 0.6) / (1.5k + 400) through the 1.5 kΩ (the LT3081's SET clamp,
    3081fc p. 4 note 6), so a 2512 rated 1 W."""
    r = one(nl, "SET_PIN", "SET", "R")
    watts = ((30 - 0.6) / (1.5e3 + 400)) ** 2 * 1.5e3
    assert size(r) == SIZES["2512"] and float(PARTS[r.mpn]["max_w"]) >= 2 * watts


def test_set_is_held_down_by_a_depletion_mosfet_while_minus_5v_is_missing(nl):
    """KILL rises only with 3V3 or +5V missing. A BSP129 from SET to COM, gate on -5V, holds SET down once -5V is
    lost (VGS(th) -2.1 to -1.0 V, BSP129 Rev 1.42 p. 2), and is off with -5V there."""
    assert the(nl, "BSP129", G="-5V", D="SET", S="COM")


def test_sink_and_fail_safe_load(nl):
    """8 mA sink: BCP56 in SOT-223, base on COM, its emitter resistor to -5V. Fail-safe load: BSP129, gate on -5V,
    a resistor in its source (its value: the two tests below)."""
    q = the(nl, "BCP56", C="OUT_B", B="COM", E="SINK_E")
    assert "SOT-223" in q.footprint
    r = ohms(nl, "SINK_E", "-5V")
    # 4.85-5.15 V, VBE 0.6-0.75 V: 7.5-8.6 mA
    assert 7e-3 <= (4.85 - 0.75) / r.most and (5.15 - 0.6) / r.least <= 9e-3
    assert the(nl, "BSP129", G="-5V", D="OUT_B", S="FS_S")
    assert one(nl, "FS_S", "COM", "R")


def bsp129_vth(edge: float, tj: float) -> float:
    return edge + BSP129_VTH_TC * (tj - 25)


def bsp129_rds(tj: float) -> float:
    """RDS(on) at VGS 0, at most, between fig. 9's points."""
    for (a, ra), (b, rb) in zip(BSP129_RDS, BSP129_RDS[1:]):
        if tj <= b:
            return ra + (rb - ra) * (tj - a) / (b - a)
    return BSP129_RDS[-1][1]


def fail_safe_strongest(r: float) -> tuple[float, float, float]:
    """(Tj, current, Q803's power) with OUT held at 33 V, the gate lifted and the strongest threshold, which moves
    further from zero as Tj rises: the current is at most (gate - VGS(th)) / R, whatever IDSS."""
    tj = AMBIENT[1]
    for _ in range(200):
        i = (GATE_LIFT - bsp129_vth(BSP129_VTH[0], tj)) / r
        watts = i * (OUT_HELD - i * r)
        tj = AMBIENT[1] + watts * Q803_RTH
    return tj, i, watts


def fail_safe_weakest(r: float, ambient: float) -> float:
    """OUT while the weakest Q803 takes the LT3081's 5 mA with its gate at 0 V. Square law, with K from the
    largest RDS(on) at VGS 0 (RDS = 1 / (2 K |VGS(th)|)); that K gives less than IDSS's 50 mA, so it is the
    pessimistic one. Tj is the ambient: the part then takes milliwatts."""
    vth = bsp129_vth(BSP129_VTH[1], ambient)
    k = 1 / (2 * bsp129_rds(ambient) * -vth)
    vov = -LT3081_IQ * r - vth
    assert vov > 0 and k * vov ** 2 > LT3081_IQ, f"Q803 cannot take {LT3081_IQ} A at {ambient} °C"
    vds = vov - (vov ** 2 - LT3081_IQ / k) ** 0.5
    return LT3081_IQ * r + vds


def test_fail_safe_load_at_its_strongest_stays_inside_q803s_ratings(nl):
    """-5V lost with a battery holding 33 V on OUT is a steady state. Q803 at its strongest and hottest, R808 at
    its least: Tj stays 25 K under its 150 °C with 6 cm² of copper at 55 °C ambient, and R808 within half its
    rating."""
    r = one(nl, "FS_S", "COM", "R")
    tj, i, watts = fail_safe_strongest(val(r) * (1 - R_TOL))
    assert tj <= BSP129_TJ_MAX - TJ_MARGIN, f"Tj {tj:.0f} °C, {i * 1e3:.1f} mA, {watts:.2f} W"
    assert i ** 2 * val(r) <= 0.5 * float(PARTS[r.mpn]["max_w"])


@pytest.mark.parametrize("ambient", AMBIENT)
def test_fail_safe_load_at_its_weakest_holds_out_under_1v(nl, ambient):
    """Every rail lost, nothing on the output: Q803 at its weakest, R808 at its most, still takes the LT3081's
    5 mA with OUT under 1 V."""
    assert fail_safe_weakest(val(one(nl, "FS_S", "COM", "R")) * (1 + R_TOL), ambient) < 1.0


def test_q803s_copper_is_on_the_sheet():
    """The copper the strongest case needs is a layout requirement, so the sheet says it beside Q803."""
    assert re.search(r"Q803[^\"]*6 cm² of copper", SHEET.read_text())


def test_output_parts(nl):
    """4.7 µF ceramic at the LT3081 and 22 µF polymer after the ballast, both 50 V; the reverse diode across the
    output terminals, rated over 1.5 A."""
    cer = one(nl, "REG_OUT", "COM", "C")
    assert val(cer) == 4.7e-6 and float(PARTS[cer.mpn]["max_v"]) >= CERAMIC_V
    poly = one(nl, "OUT_B", "COM", "C")
    assert poly.mpn == "MA50V22M6X6" and val(poly) == 22e-6 and float(PARTS[poly.mpn]["max_v"]) >= POLYMER_V
    assert poly.pins["1"] == nl.name("OUT_B")     # pin 1 is + (pinouts.csv)
    d = the(nl, "PMEG6020ER", K="OUT", A="OUT_RTN")
    assert d.mpn.startswith("PMEG6020ER") and PMEG6020ER_A >= REVERSE_A


def test_ballast_and_its_sensing(nl):
    """50 mΩ, 3 W on its four-pad land: 1 and 4 carry the current, 2 and 3 sense. The unfitted current amplifier
    (INA240A1, inputs -4 to 80 V whatever its supply) reads pads 2 and 3."""
    r = the(nl, "RLP25FEGR050")
    assert [r.pins[n] for n in "1234"] == [nl.name(n) for n in ("REG_OUT", "BALL_A", "BALL_B", "OUT_B")]
    assert si(r.value, "Ω") == BALLAST[0] and float(PARTS[r.mpn]["max_w"]) >= BALLAST[1]
    u = the(nl, "INA240A1", **{"IN+": "BALL_A", "IN-": "BALL_B", "VS": "+5V", "GND": "COM", "REF1": "COM",
                               "REF2": "COM", "OUT": "IBALL"})
    assert u.dnp
    ends = sorted([nl.name("+5V"), nl.name("COM")])
    caps = [p for p in nl.parts.values() if kind(p) == "C" and sorted(p.pins.values()) == ends]
    assert caps and all(p.dnp for p in caps)    # its decoupling goes with it


def test_sense_dividers_and_switch(nl):
    """Two matched dividers, 56k over 10k, 0.1%, 10 ppm/K: from OUT_SENSE (after the ballast, at the socket) and
    from the ballast's REG_OUT sense pad. The TMUX7219 joins S1 (SEL low, SENSE_SEL's rest) to V_FB."""
    for top, tap in (("OUT_SENSE", "VFB_OUT"), ("BALL_A", "VFB_REG")):
        hi, lo = one(nl, top, tap, "R"), one(nl, tap, "COM", "R")
        assert (val(hi), val(lo)) == (56e3, 10e3)
        for p in (hi, lo):
            assert re.search(r"0\.1%.*10 ppm", PARTS[p.mpn]["description"]), p.ref
    u = the(nl, "TMUX7219", D="V_FB", S1="VFB_OUT", S2="VFB_REG", SEL="SENSE_SEL", VDD="VAMP", EN="VAMP",
            VSS="COM", GND="COM")
    assert u


def test_out_sense_falls_back_to_the_board_if_its_track_opens(nl):
    """100 Ω from OUT_B to OUT_SENSE: an open sense track leaves the loop closed, 0.45 mA x 100 Ω = 45 mV high at
    30 V, instead of driving the output to MID."""
    assert val(one(nl, "OUT_B", "OUT_SENSE", "R")) == 100


def test_amplifier_supply(nl):
    """VAMP: MID_F or +9V3, whichever is higher, each through a BAT46WJ (100 V). +9V3 (7.5-10.2 V) rather than
    +5V: VAMP stays at 7.2 V or more, over the TMUX7219's 4.5 V (SCDS407F p. 5), and the diode's reverse leakage
    from VAMP (up to 44 µA at 60 °C, Nexperia BAT46WJ p. 4) cannot hold up a lost +5V, which KILL watches.
    -5V has a Schottky to COM, so that with -5V lost the amplifiers' current cannot lift it above 0.35 V."""
    assert the(nl, "BAT46WJ", A="MID_F", K="VAMP")
    assert the(nl, "BAT46WJ", A="+9V3", K="VAMP")
    assert the(nl, "BAT46WJ", A="-5V", K="COM")
    assert float(row("BAT46WJ,115")["max_v"]) >= 35 + 0.3


def test_imon_temp_and_sense_sel(nl):
    """IMON: 1 kΩ 0.1% to COM (0.2 V/A); the control sheet adds the 10 kΩ to PB15 (pins.md). REG_TEMP: 2 kΩ, 0.25 V at
    125 °C, inside TEMP's OUT + 0.4 V with the output at 0 V (3081fc p. 10). SENSE_SEL: at most 100 kΩ to COM."""
    assert val(one(nl, "IMON", "COM", "R")) == 1e3
    assert ohms(nl, "REG_TEMP", "COM").most * 135e-6 <= 0.4
    assert val(one(nl, "SENSE_SEL", "COM", "R")) <= 100e3


def test_common_mode_choke_place_is_bypassed(nl):
    """DLW5BTM102 unfitted, windings 1-2 (OUT_B to OUT) and 4-3 (COM to OUT_RTN), each bridged by a fitted 0 Ω
    rated 2 A."""
    l = the(nl, "DLW5BTM102", **{"1": "OUT_B", "2": "OUT", "4": "COM", "3": "OUT_RTN"})
    assert l.dnp
    for a, b in (("OUT_B", "OUT"), ("COM", "OUT_RTN")):
        r = one(nl, a, b, "R")
        assert val(r) == 0 and "2 A rated" in PARTS[r.mpn]["description"]


def loop_parts(nl) -> list[list]:
    """For each value of the loops, the fitted resistors or capacitors that make it: linear.inc's (not the fail-safe
    load's 91 Ω), the dividers, ISET's."""
    pairs = [(NODES[a], NODES[b]) for name, a, b, _ in model_elements() if name not in {*NOT_ONE_PART, "Rfs"}]
    pairs += [("OUT_SENSE", "VFB_OUT"), ("VFB_OUT", "COM"), ("BALL_A", "VFB_REG"), ("VFB_REG", "COM"),
              ("DAC_I", "ISET")]
    return [fitted(nl, a, b) for a, b in dict.fromkeys(pairs)]


def test_loop_parts_are_0603_or_larger_with_an_empty_pad_pair_beside(nl):
    """One spare pad pair for each value, whether one part makes it or two in parallel."""
    for made in loop_parts(nl):
        assert made and len({kind(p) for p in made}) == 1, [p.ref for p in made]
        for p in made:
            assert size(p) >= SIZES["0603"], p.ref
            twins = [q for q in nl.parts.values() if q.dnp and kind(q) == kind(p)
                     and sorted(q.pins.values()) == sorted(p.pins.values())]
            assert len(twins) == 1 and size(twins[0]) >= size(p), p.ref


def test_loop_capacitors_are_c0g(nl):
    for a, b in (("SET", "COM"), ("VO", "V_CV"), ("IO", "I_CI")):
        assert "NP0" in PARTS[one(nl, a, b, "C").mpn]["description"]


# ------------------------------------------------------------------ the sheet's rules


def test_references_are_8xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+8\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports; KiCad reports nothing else, beyond a port that meets a single
    pin here, which it calls isolated.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(PORTS)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert [k for k in known if k[0] != "isolated_pin_label"] == []
    assert {k[1] for k in known if k[0] == "isolated_pin_label"} <= {f"/: Hierarchical Label '{n}'" for n in PORTS}


def test_every_bench_signal_has_a_test_point(nl):
    for net in TEST_POINTS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


def test_only_ports_and_no_global_labels(nl):
    """The isolated side has no global nets and no power symbols: every supply and signal leaves through a port."""
    text = SHEET.read_text()
    assert "(global_label" not in text
    assert set(re.findall(r'\(lib_id "power:(\w+)"', text)) <= {"PWR_FLAG"}
    for net in ("GNDP", "VIN", "10V", "3V3P", "3V3", "VREF"):
        with pytest.raises(KeyError):
            nl.net(net)


def test_every_ic_is_decoupled(nl):
    """100 nF on each supply pin: LTC2057 V+ and V- (2057f p. 22), TMUX7219 VDD (SCDS407F p. 30), LT3081 IN
    (3081fc p. 13), the INA240's VS (unfitted with it). VAMP has 1 µF more, as its diodes feed it."""
    supplies = {"LTC2057HV": ("V+", "V-"), "TMUX7219": ("VDD",), "LT3081": ("IN",), "INA240": ("VS",)}
    for u in (p for p in nl.parts.values() if p.ref.startswith("U") and not p.dnp):
        for pin in next(v for k, v in supplies.items() if u.mpn.startswith(k)):
            rail = nl.on(u, pin)
            caps = [p for p in nl.between(rail, "COM") if kind(p) == "C" and val(p) >= DECOUPLING]
            assert caps, f"{u.ref} {pin}"
    for rail, n in (("VAMP", 4), ("-5V", 3)):
        assert len([p for p in fitted(nl, rail, "COM", "C") if val(p) >= DECOUPLING]) >= n, rail
    assert any(val(p) >= 1e-6 for p in fitted(nl, "VAMP", "COM", "C"))


def test_plus_5v_meets_nothing_that_could_hold_it_up(nl):
    """With +5V lost, KILL rises only if nothing lifts +5V (trips_output's KILL_5V). Here +5V meets only the unfitted
    INA240 and its capacitor."""
    on = {(p.ref, n) for p in nl.parts.values() for n, net in p.pins.items() if net == nl.name("+5V")
          and not p.dnp and p.symbol != "Connector:TestPoint"}
    assert on == set()


# ------------------------------------------------------------------ simulations of the drawn sheet


def subckt(corner: dict) -> str:
    """The drawn sheet as linear_sheet, with params vt (the SET-holding BSP129), vtf (the fail-safe one) and iq (the
    LT3081's), and the output capacitors as corner gives: ceramic and polymer in F, esr the polymer's."""
    nl = read()
    params = {the(nl, "BSP129", D="SET").ref: "vt={vt}", the(nl, "BSP129", D="OUT_B").ref: "vt={vtf}",
              nl.one("LT3081ER#PBF").ref: "iq={iq}",
              the(nl, "BSS138BK").ref: f"vth={BSS138BK_VTH_MAX} rds={BSS138BK_RDS_2V5}"}
    text = spice.subckt(nl, "linear_sheet", PORTS + PROBES, params)
    head = text.splitlines()[0]
    text = text.replace(head, head + " vt=-1.4 vtf=-1.4 iq=1.1m", 1)
    for ref, value, esr in ((one(nl, "REG_OUT", "COM", "C").ref, corner["ceramic"], 5e-3),
                            (one(nl, "OUT_B", "COM", "C").ref, corner["polymer"], corner["esr"])):
        m = re.search(rf"^C_{ref} (\S+) (\S+) \S+$", text, re.M)
        text = text.replace(m[0], f"C_{ref} {m[1]} esr_{ref} {value!r}\nR_esr_{ref} esr_{ref} {m[2]} {esr!r}")
    return text


WRAPPER = """
* linear.inc's ports and params, around the drawn sheet. lost_p9, lost_p5 and lost_m5 say which of +9V3, +5V and
* -5V go at t_lost; rload is the rest of each rail's load once it has gone.
.subckt linear mid out com dac_v dac_i sense_sel kill imon t_lost=1e9 iq=1.1m failsafe=1 vt=-1.4 lost_p9=1 lost_p5=1
+ lost_m5=1 rload=1k
* the ripple filter, as linear.inc: it is drawn on the flyback sheet
Lf mid fin 1u
Rlf mid fin 100
Cf1 fin cf1 22u
Rf1 cf1 com 3m
Cf2 fin cf2 47u
Rf2 cf2 com 0.2
Vlost lost com PWL(0 1 {t_lost} 1 {t_lost+1u} 0)
* each rail opens at t_lost if it is lost, and then falls through rload and its capacitors on the housekeeping
* sheet: +9V3 C609, C611, C617, C618 (15.8 µF), +5V C613, C615, -5V C614, C616 (10 µF)
Vp9 p9s com 9.3
Bp9 p9c com V=1-{lost_p9}*(1-V(lost,com))
Sp9 p9s p9v p9c com swrail
Rp9 p9v com {rload}
Cp9 p9v com 15.8u
Vp5 p5s com 5
Bp5 p5c com V=1-{lost_p5}*(1-V(lost,com))
Sp5 p5s p5v p5c com swrail
Rp5 p5v com {rload}
Cp5 p5v com 10u
Vm5 m5s com -5
Bm5 m5c com V=1-{lost_m5}*(1-V(lost,com))
Sm5 m5s m5v m5c com swrail
Rm5 m5v com {rload}
Cm5 m5v com 10u
* the DACs: as set while the rails are there, then at full scale (5 V, simulation/models/dac.inc), the worst for
* SET, once +9V3 or +5V is lost. -5V feeds only the amplifiers here, so with only -5V lost the DACs keep their
* setting
Bdl dl com V={min(lost_p9+lost_p5,1)}*(1-V(lost,com))
Bdv dv com V=V(dl,com)<0.5 ? V(dac_v,com) : @dac_full@
Bdi di com V=V(dl,com)<0.5 ? V(dac_i,com) : @dac_full@
* SENSE_SEL from the controller at 3.3 V; KILL at its lowest high level, from MID through trips_output's 39.2 kOhm
Bsel sel_d com V=V(sense_sel,com)>0.5 ? 3.3 : 0
Rsel sel_d ssel 50
Bkl kl_d com V=V(kill,com)>0.5 ? @kill_high@ : 0
Rkl kl_d kl 39.2k
Xs com fin p9v p5v m5v out out rtn dv di ssel kl imon rtemp set spin fs vamp vo io vfb vset linear_sheet vt={vt}
+ vtf={vt*failsafe+100*(1-failsafe)} iq={iq}
.model swrail sw vt=0.5 vh=0.1 ron=1m roff=1e12
.ends
"""


def models_dir(corner: dict | None = None) -> pathlib.Path:
    """A folder to use as the circuits' @models@: lt3081.inc and ltc2057.inc as in simulation/models, and a
    linear.inc that is the drawn sheet in linear.inc's ports; all.inc includes the three."""
    corner = {**NOMINAL, **(corner or {})}
    name = "_".join(f"{k}{corner[k]:.3g}" for k in sorted(corner))
    folder = ROOT / "build" / "linear_drawn" / name
    folder.mkdir(parents=True, exist_ok=True)
    text = "\n".join(["* the drawn linear sheet (tests/test_hw_linear.py)", f".include {spice.MODELS}",
                      subckt(corner), WRAPPER.replace("@kill_high@", repr(KILL_HIGH))
                      .replace("@dac_full@", repr(DAC_FULL))])
    files = {"linear.inc": text,
             "all.inc": "\n".join(f".include {folder / n}" for n in ("lt3081.inc", "ltc2057.inc", "linear.inc"))}
    for n in ("lt3081.inc", "ltc2057.inc"):
        files[n] = (ROOT / "simulation" / "models" / n).read_text()
    for n, body in files.items():
        part = folder / f"{n}.{os.getpid()}"
        part.write_text(body + "\n")
        part.replace(folder / n)       # whole or not at all, even with several test workers
    return folder


class Drawn:
    """tests/test_linear.py's circuit fixture for the drawn sheet: its circuits take @models@ from here."""
    name = "drawn"

    def __init__(self, corner: dict | None = None):
        self.params = {"models": models_dir(corner)}


@functools.cache
def drawn_circuit(**corner) -> Drawn:
    return Drawn(corner)


def linear_case(corner, measures, **kw):
    import test_linear
    return test_linear.linear(drawn_circuit(**corner), measures, **kw)


CORNERS = [dict(ceramic=c, polymer=p, esr=e) for c in CERAMIC for p in POLYMER for e in POLYMER_ESR]


def corner_id(c) -> str:
    return f"cer{c['ceramic'] * 1e6:.2f}u-poly{c['polymer'] * 1e6:.1f}u-esr{c['esr'] * 1e3:g}m"


@pytest.mark.parametrize("corner", [pytest.param(c, id=corner_id(c)) for c in CORNERS])
def test_load_step_at_the_capacitor_corners(corner):
    import test_linear
    m = test_linear.load_step(drawn_circuit(**corner))
    assert m["ls_dev"] <= .100 and m["ls_settle"] <= 100e-6


@pytest.mark.parametrize("ohms", [.01, 11])
@pytest.mark.parametrize("corner", [pytest.param(c, id=corner_id(c)) for c in CORNERS])
def test_current_limit_is_stable_at_the_capacitor_corners(corner, ohms):
    m = linear_case(corner, """
meas tran i_settled avg i(Vl) from=35m to=40m
meas tran i_pp pp i(Vl) from=35m to=40m""", v_set="12", i_set="1.008",
                    load=f"Vl out lo 0\nRl lo 0 {ohms}\nIkick out 0 PULSE(0 0.1 30m 1u 1u 10u)",
                    mid=f"{max(ohms, .05) + 2.5}", stop="40m")
    assert m["i_settled"] == pytest.approx(1.0, rel=.02) and m["i_pp"] <= .02


@pytest.mark.parametrize("corner", [pytest.param(c, id=corner_id(c)) for c in CORNERS])
def test_light_load_does_not_hunt_at_the_capacitor_corners(corner):
    m = linear_case(corner, """
meas tran peak max vout from=1m to=12m
meas tran high max vout from=3.5m to=12m
meas tran low min vout from=3.5m to=12m""", v_set="5", i_set="1.508", stop="12m", load="""Rl out 0 1meg
Vg g 0 PULSE(0 1 0.5m 1u 1u 0.5m)
Sh out 0 g 0 short
.model short sw vt=0.5 vh=0.1 ron=0.1 roff=1e9""")
    assert m["peak"] <= 5.25 and m["low"] >= 4.99 and m["high"] <= 5.01


RAILS = {"+5V": "lost_p9=0 lost_p5=1 lost_m5=0", "-5V": "lost_p9=0 lost_p5=0 lost_m5=1",
         "all": "lost_p9=1 lost_p5=1 lost_m5=1"}
# each lost rail's load once it has gone: fast, and slow, where -5V outlasts the sink's need for it
RAIL_LOADS = {"fast": 1e3, "slow": 100e3}


def rails_lost(rail: str, vt: float, kill: bool, rload: float) -> dict:
    """rails_lost.cir's case with +5V, -5V or every rail lost at 1 ms: MID 32 V in 300 µF, nothing on the output,
    the LT3081's worst 5 mA, the DACs at full scale from then on if +5V or +9V3 is lost (they hold their zero if
    only -5V is), each lost rail falling through rload and its own capacitors, and KILL raised 10 µs later only if
    kill. Run for eight of the slowest rail's time constants, or 0.2 s."""
    stop = max(0.2, 8 * rload * 15.8e-6)
    circuit = "\n".join([
        "Cmid mid 0 300u", ".ic v(mid)=32", "Vdacv dac_v 0 0", "Vdaci dac_i 0 4", "Vsel sense_sel 0 0",
        f"Vkill kill 0 PWL(0 0 1.01m 0 1.0101m {5 if kill else 0})",
        f"Xlin mid out 0 dac_v dac_i sense_sel kill imon linear t_lost=1m iq=5m failsafe=1 vt={vt} {RAILS[rail]} "
        f"rload={rload!r}"])
    measures = f"""let vout=v(out)
meas tran vout_pk max vout from=1m to={stop!r}
meas tran set_pk max v(xlin.set) from=1m to={stop!r}
meas tran vamp_min min v(xlin.vamp) from=1m to={stop!r}"""
    step = "50u" if rload < 10e3 else "1m"
    return sim.run("drawn", None, {"lib": models_dir() / "all.inc", "subckt": "", "circuit": circuit,
                                   "step": "1u", "stop": f"{stop!r} 0 {step}", "measures": measures}).meas


@pytest.mark.parametrize("load", RAIL_LOADS)
@pytest.mark.parametrize("vt", [-2.1, -1.0])
@pytest.mark.parametrize("rail,kill", [("+5V", True), ("-5V", False), ("all", True)])
def test_output_stays_below_1v_with_rails_lost(rail, kill, vt, load):
    """+5V or every rail lost: trips_output raises KILL. -5V lost: KILL stays low, and the depletion MOSFET on SET
    holds it once -5V has fallen.
    ASSUMED with every rail lost: KILL is up 10 µs after the rails go and stays up. After a housekeeping stop that is not
    guaranteed while +5V is between 0.160 and 3.10 V with 3V3 bad, a band that +5V may come to rest in if U604 goes on
    conducting (tests/test_hw_board.py::test_kill_while_both_rails_fall_together). Once -5V has gone SET is held without
    KILL; that it has gone by then is not shown here."""
    m = rails_lost(rail, vt, kill, RAIL_LOADS[load])
    assert m["vout_pk"] < 1.0 and m["set_pk"] < .3


# (Q802's and Q803's threshold, the lost rails' load): OUT's peak, V, and s from the loss until it is under 1 V again.
# Simulated at rails_lost()'s own steps; other steps moved a peak by up to 0.65 V in trial runs
KILL_LOST_RECORDED = {(-2.1, "fast"): (26.15, 34.8e-3), (-2.1, "slow"): (28.86, 38.0e-3),
                      (-1.0, "fast"): (28.98, 63.2e-3), (-1.0, "slow"): (29.04, 64.2e-3)}
KILL_LOST_OPEN = ("known open, for the owner: with every rail lost, KILL low throughout and both DACs taken as stepping to "
                  "full scale on the loss, OUT goes from 0 V to 26-29 V and is under 1 V again after 35-64 ms, once -5V has "
                  "gone. KILL is not guaranteed after a housekeeping stop; that the DACs do this is assumed")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=KILL_LOST_OPEN)
@pytest.mark.parametrize("load", RAIL_LOADS)
@pytest.mark.parametrize("vt", [-2.1, -1.0])
def test_output_with_every_rail_lost_and_kill_not_held(monkeypatch, vt, load):
    """test_output_stays_below_1v_with_rails_lost's case "all", but KILL never rises. Same limit, 1 V.

    Before the loss: MID 32 V, no load, the output set to 0 V and OUT at 0 V. So OUT does jump, from 0 V to the
    recorded peak. What drives it is an ASSUMPTION of the harness: as the rails go, both DACs step from their setting
    to full scale, 5 V, and stay there, the worst for SET. The drawn board should do the opposite: the DAC80502's
    reference alarm turns its outputs to 0 V as its supply falls (SBAS793A p. 21), and Q901 shorts DAC_V to COM once
    -9V3 has gone (control sheet). Neither is in this harness. In trial runs that no test holds, with the DACs kept at
    their setting, OUT stayed under 0.5 V from 0 V, and from 3.63 V it rose by 0.06-0.34 V without a load and not at
    all into 33 Ohm.

    KILL is at 0 V throughout: the worst case, not a likely one. KILL is not sure after a housekeeping stop, because
    with 3V3 bad nothing guarantees it while +5V is between 0.160 and 3.10 V, and +5V may rest there
    (tests/test_hw_board.py: test_kill_with_3v3_bad_and_5v_resting_part_way,
    test_kill_while_both_rails_fall_together).

    What ends it: -5V goes, and Q802 (gate on -5V) then holds SET; OUT falls through Q803 and the sense dividers. No
    test shows that -5V has gone before KILL may be lost.

    Not simulated: KILL up at first and lost 10 or 30 ms into the run; those trial runs did not converge. In trial runs
    that no test holds, with KILL up as the rails go and low again 1 ms later, for good, OUT still peaked at 15.2-29.0
    V. A low set-point that the DACs keep is not held by any test either: the trial runs above are all there is (bench
    check, channel design section 7.1)."""
    run = sim.run
    more = """
meas tran vout_before find vout at=0.99m
meas tran t_under when vout=1 fall=last"""
    monkeypatch.setattr(sim, "run", lambda name, out, params: run(name, out, {**params,
                                                                              "measures": params["measures"] + more}))
    m = rails_lost("all", vt, False, RAIL_LOADS[load])
    after = m["t_under"] - 1e-3
    figures = (f"OUT from {m['vout_before']:.3f} V to {m['vout_pk']:.2f} V, under 1 V again {after * 1e3:.1f} ms after "
               f"the rails go")
    assert abs(m["vout_before"]) < 0.05, figures
    sim.note("vout_pk", m["vout_pk"])
    sim.note("t_under", after)
    peak, back = KILL_LOST_RECORDED[vt, load]
    keep(m["vout_pk"], peak, 0.1, figures)
    keep(after, back, 1e-3, figures)
    if m["vout_pk"] >= 1.0:
        raise KnownOpen(figures)

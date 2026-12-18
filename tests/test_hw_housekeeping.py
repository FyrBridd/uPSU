# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping sheet: the oscillator and bridge driver on the input side, T2, and the isolated ±9.3 V, ±5 V and
3.3 V supplies (design section 4.5).

Every check reads the fitted parts from the sheet's netlist and takes the worst case of all their tolerances
together. Datasheet figures carry their source and page. tests/test_hw_housekeeping_rails.py simulates the rails.
"""
import math
import pathlib
import re

import pytest

import kicad
import netlist
from netlist import kind, si
from test_hw_input import PARTS, one, other, refs, span

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "housekeeping.kicad_sch"

V10 = (9.7, 10.3)                       # the 10 V rail, ±3% (tests/test_hw_input.py)
V3V3P = (3.3 * 0.99, 3.3 * 1.01)        # TPS70933, ±1% (TI SBVS186G p. 6)
F_OSC, F_TOL = 850e3, 0.10              # the oscillator, 850 kHz ±10% (brief)

# Oscillator: LTC6900 (Linear Technology 6900fa). p. 1: f = 10 MHz x 20k / (N x RSET); DIV open gives N = 10.
# p. 2: at V+ = 3 V and 5 V the error is at most ±2.5% for the I grade over -40 to 85 °C; supply drift at most
# 0.1 %/V. p. 3, Note 2: near 1 MHz the error holds for 20k < RSET <= 200k. p. 5: V+ bypassed with 0.1 µF; DIV,
# when open, bypassed with 1 nF to ground.
LTC6900_K, LTC6900_N_OPEN, LTC6900_ERR, LTC6900_DRIFT, LTC6900_RSET = 10e6 * 20e3, 10, 0.025, 0.001, (20e3, 200e3)
LTC6900_VOH, LTC6900_VOL = 2.7, 0.3     # at V+ = 3 V and ±1 mA (p. 3)
# Resistors drift by their temperature coefficient over 65 K from 25 °C: the one in parts.csv, or ±200 ppm/K for
# thick film, which has none there (assumed: the UniOhm datasheet was not read).
THICK_TCR, T_SPAN = 200e-6, 65
# Flip-flop: SN74LVC1G74, TI SCES794G. p. 6: VIH 2 V and VIL 0.8 V at VCC 3-3.6 V. p. 7: VOH at least 2.4 V at
# -16 mA and VCC = 3 V; VOL at most 0.1 V at 100 µA; ICC 10 µA, and 500 µA more for one input at VCC - 0.6 V; with
# VCC at 0 V an output leaks at most 10 µA (Ioff).
LVC_VIH, LVC_VIL, LVC_VOH, LVC_IOH, LVC_VOL = 2.0, 0.8, 2.4, 16e-3, 0.1
LVC_ICC, LVC_DICC, LVC_IOFF = 10e-6, 500e-6, 10e-6
# Driver: UCC27524A, TI SLUSBP4C. p. 4: INx and ENx -5 to 20 V; VDD 4.5-18 V recommended. p. 6, D package:
# VIN_H at most 2.3 V, VIN_L at least 1.0 V, VEN_L at least 0.95 V, VEN_H at most 2.3 V; INx pull-down 120 kOhm typ.
# p. 20: a 0.1 µF ceramic at VDD, and a larger one such as 1 µF beside it.
UCC_VIN_H, UCC_VIN_L, UCC_VEN_L, UCC_VEN_H, UCC_PIN_MAX, UCC_VDD = 2.3, 1.0, 0.95, 2.3, 20.0, (4.5, 18.0)
# HK_OFF comes from the primary controller's PB0, a 3.3 V push-pull output: at least 2.4 V at 8 mA (STM32G4 family,
# DS12288 Rev 6, Table 55, p. 129; the Nucleo's G431 is taken to match). pins.md: at most 100 kOhm to its safe level.
HK_OFF_HIGH, SAFE_PULL_MAX = 2.4, 100e3
# MMBT3904LT1G, onsemi MMBT3904LT1/D Rev. 15, p. 2: VCE(sat) at most 0.2 V at IC = 10 mA, IB = 1 mA; VBE(sat) at
# most 0.85 V there; VCEO 40 V (p. 1).
NPN_VCE_SAT, NPN_VBE_SAT, NPN_FORCED_BETA, NPN_VCEO = 0.2, 0.85, 10, 40.0
# T2: Würth 760301105 drawing rev 1.5, p. 1: 260 µH at least; 25.2 µVs (280 mT); 1:1:1.
T2_L, T2_ET, ET_SHARE = 260e-6, 25.2e-6, 0.6
# LT3032-5, Linear Technology 3032ff rev F. p. 3: ±5 V within ±3% for 6 V <= |VIN| <= 20 V; the adjustable part's
# ADJ pins 1.184-1.256 V. p. 4: ADJ bias current at most 100 nA, which adds to the top resistor's current. p. 15: the
# fixed parts' pins 2 and 8 may be tied to ground, floated or tied to any other point; BYP at most 0.01 µF. p. 16:
# VOUT = 1.22 V x (1 + R2 / R1) + IADJ x R2, R1 the bottom resistor, under 250 kOhm. p. 17: with a BYP capacitor
# of 330 pF or more, 4.7 µF on each output. The 50 V X5R ceramics are taken to keep 60% at 5 V (assumed).
LT3032_ADJ, LT3032_IADJ, LT3032_R1_MAX, LT3032_BYP_MAX, LT3032_COUT_MIN = (1.184, 1.256), 100e-9, 250e3, 10e-9, 4.7e-6
BIAS_5V = 0.6
# The adjustable part is the alternative only: it must give the -5's ±5 V within ±5%. The tightest limit on +5V is the
# TLV3501's 5.5 V supply (TI SBOS321, p. 4), and the amplifiers run from ±4.75 V.
ALT_5V = (4.75, 5.25)
# TPS560430X, TI SLVSE22B. p. 5: VREF 0.985-1.015 V, -40 to 125 °C; FB leakage at most 50 nA (taken into FB).
# p. 15, Table 1, 1.1 MHz and 3.3 V: 12 µH, 22 µF, RFBT 51k, RFBB 22.1k. p. 19: input at least 2.2 µF and 0.1 µF;
# CB 0.1 µF rated at least 16 V. Current limit at most 1.4 A (p. 6).
TPS_VREF, TPS_IFB, TPS_L, TPS_COUT, TPS_CIN, TPS_CB_V, TPS_ILIM = (0.985, 1.015), 50e-9, 12e-6, 22e-6, 2.2e-6, 16, 1.4
V3V3 = (3.3 * 0.97, 3.3 * 1.03)         # brief: ±3%. AD7124 AVDD 2.9-3.6 V (p. 4), STM32G474 1.71-3.6 V, ISO7762F
                                        # 2.25-5.5 V, DAC80502 2.7-5.5 V: none needs tighter.
RAIL_RATING = 14.0                      # V, every part on +9V3 or -9V3 (brief)

INPUT_SIDE = ("GNDP", "10V", "3V3P")
ISOLATED = ("COM", "+9V3", "-9V3", "+5V", "-5V", "3V3")
PORTS = {"HK_OFF": "input", "COM": "output", "+9V3": "output", "-9V3": "output", "+5V": "output", "-5V": "output",
         "3V3": "output"}


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def diodes(nl) -> list:
    return [p for p in nl.parts.values() if p.symbol == "Device:D" and not p.dnp]


def diode(nl, anode: str, cathode: str):
    found = [d for d in diodes(nl) if (nl.on(d, "A"), nl.on(d, "K")) == (nl.name(anode), nl.name(cathode))]
    assert len(found) == 1, f"{len(found)} diodes from {anode} to {cathode}"
    return found[0]


def caps(nl, a: str, b: str) -> list:
    return [p for p in nl.between(a, b) if kind(p) == "C"]


def drifted(part) -> tuple[float, float]:
    """A resistor's smallest and largest value, its tolerance and its drift over temperature together."""
    m = re.search(r"(\d+) ppm/K", PARTS[part.mpn]["description"])
    tcr = float(m[1]) * 1e-6 if m else THICK_TCR
    lo, hi = span(part)
    return lo * (1 - tcr * T_SPAN), hi * (1 + tcr * T_SPAN)


def at_least(nl, a: str, b: str) -> float:
    """The smallest total capacitance between two nets."""
    return sum(span(p)[0] for p in caps(nl, a, b))


# ---------------------------------------------------------------------------------------------------- oscillator


def oscillator(nl) -> tuple[float, float]:
    """The LTC6900's lowest and highest frequency: its error, the set resistor's tolerance and drift, and 3V3P's
    distance from the 3 V the error is given at."""
    u = nl.one("LTC6900")
    assert nl.on(u, "V+") == nl.name("3V3P") and nl.on(u, "GND") == nl.name("GNDP")
    rset = one(nl.between(nl.on(u, "SET"), "3V3P"), "R")
    assert refs(nl, nl.on(u, "SET")) == {u.ref, rset.ref}, "nothing else on SET (p. 5: under 10 pF)"
    div = nl.on(u, "DIV")
    c_div = one(nl.between(div, "GNDP"), "C")
    assert refs(nl, div) == {u.ref, c_div.ref}, "DIV open, bypassed: N = 10"
    assert si(c_div.value, "F") == 1e-9
    lo, hi = drifted(rset)
    assert LTC6900_RSET[0] < lo and hi <= LTC6900_RSET[1]
    drift = LTC6900_DRIFT * (V3V3P[1] - 3.0)
    f = lambda r: LTC6900_K / (LTC6900_N_OPEN * r)
    return f(hi) * (1 - LTC6900_ERR - drift), f(lo) * (1 + LTC6900_ERR + drift)


def test_oscillator_is_850_khz_within_10_percent(nl):
    lo, hi = oscillator(nl)
    assert F_OSC * (1 - F_TOL) <= lo and hi <= F_OSC * (1 + F_TOL), (lo, hi)
    u = nl.one("LTC6900")
    assert at_least(nl, nl.on(u, "V+"), "GNDP") >= 0.1e-6 * 0.9


def test_one_flip_flop_drives_both_inputs_so_the_bridge_runs_at_50_percent(nl):
    osc, ff, drv = nl.one("LTC6900"), nl.one("SN74LVC1G74"), nl.one("UCC27524A")
    assert nl.on(ff, "C") == nl.on(osc, "OUT")
    assert nl.on(ff, "D") == nl.on(ff, "~{Q}"), "toggles: each clock edge flips Q, so Q is half the clock at 50%"
    for pin in ("~{PRE}", "~{CLR}", "VCC"):
        assert nl.on(ff, pin) == nl.name("3V3P")
    assert nl.on(ff, "GND") == nl.name("GNDP")
    assert nl.on(drv, "INA") == nl.on(ff, "Q")
    assert nl.on(drv, "INB") == nl.on(ff, "~{Q}")
    assert caps(nl, nl.on(ff, "VCC"), "GNDP"), "VCC needs its 0.1 µF"


def test_logic_levels_clear_the_thresholds_over_temperature(nl):
    """Logic from 3V3P. Each driver input carries its pull-down and the internal 120 kOhm, taken at half (assumed):
    far under the 16 mA that VOH is given at."""
    drv = nl.one("UCC27524A")
    for pin in ("INA", "INB"):
        pull = one(nl.between(nl.on(drv, pin), "GNDP"), "R")
        assert V3V3P[1] / span(pull)[0] + V3V3P[1] / 60e3 <= LVC_IOH
    assert V3V3P[0] >= 3.0 and LVC_VOH >= UCC_VIN_H
    assert LVC_VOL <= UCC_VIN_L
    assert LTC6900_VOH >= LVC_VIH and LTC6900_VOL <= LVC_VIL


# ---------------------------------------------------------------------------------------------------- driver


def test_driver_runs_from_10v_with_its_decoupling(nl):
    drv = nl.one("UCC27524A")
    assert nl.on(drv, "V_{DD}") == nl.name("10V") and nl.on(drv, "GND") == nl.name("GNDP")
    assert UCC_VDD[0] <= V10[0] and V10[1] <= UCC_VDD[1]
    values = sorted(span(c)[0] for c in caps(nl, "10V", "GNDP"))
    assert values[0] >= 0.1e-6 * 0.9 and values[-1] >= 1e-6, "0.1 µF and a larger one (p. 20)"


def test_hk_off_high_holds_both_outputs_low_without_3v3p(nl):
    """HK_OFF high saturates Q601, which pulls both enables low: both outputs low, whatever the logic does and
    whether 3V3P is there or not. Open, R606 holds the base low and the pull-up enables the driver."""
    drv, npn = nl.one("UCC27524A"), nl.one("MMBT3904")
    en = nl.on(drv, "ENA")
    assert nl.on(drv, "ENB") == en
    assert (nl.on(npn, "C"), nl.on(npn, "E")) == (en, nl.name("GNDP"))
    pull_up = one(nl.between("10V", en), "R")
    base = one(nl.between("HK_OFF", nl.on(npn, "B")), "R")
    down = one(nl.between("HK_OFF", "GNDP"), "R")
    assert span(down)[1] <= SAFE_PULL_MAX
    assert refs(nl, "HK_OFF") == {base.ref, down.ref}
    assert refs(nl, en) == {drv.ref, npn.ref, pull_up.ref}
    # on: collector current from the pull-up (the internal one adds at most 10.3 V / 100 kOhm, assumed half of 200k)
    ic = V10[1] / span(pull_up)[0] + V10[1] / 100e3
    ib = (HK_OFF_HIGH - NPN_VBE_SAT) / span(base)[1]
    assert ic / ib <= NPN_FORCED_BETA and NPN_VCE_SAT <= UCC_VEN_L
    assert V10[1] <= min(UCC_PIN_MAX, NPN_VCEO)
    # off, no controller: the pull-up gives EN all of 10 V, far above VEN_H
    assert V10[0] >= UCC_VEN_H


def test_driver_inputs_never_float(nl):
    """Without 3V3P the flip-flop's outputs are off (Ioff, p. 1), so each input has its own resistor to GNDP, which
    holds it below VIN_L against the output's leakage."""
    drv = nl.one("UCC27524A")
    for pin in ("INA", "INB"):
        assert LVC_IOFF * span(one(nl.between(nl.on(drv, pin), "GNDP"), "R"))[1] <= UCC_VIN_L


def test_t2_primary_has_a_blocking_capacitor_and_stays_inside_its_volt_seconds(nl):
    drv, t2 = nl.one("UCC27524A"), nl.one("760301105")
    out_a, out_b = nl.on(drv, "OUTA"), nl.on(drv, "OUTB")
    block = one(nl.between(out_a, t2.pins["1"]), "C")
    assert refs(nl, out_a) == {drv.ref, block.ref}
    assert refs(nl, t2.pins["1"]) == {t2.ref, block.ref}
    assert t2.pins["6"] == out_b and refs(nl, out_b) == {drv.ref, t2.ref}
    assert float(PARTS[block.mpn]["max_v"]) >= 2 * V10[1], "a stopped oscillator leaves 10 V on it"
    # each half of the bridge's period puts the whole 10 V across the primary: one clock period at the lowest clock
    f_lo = oscillator(nl)[0]
    assert V10[1] / f_lo <= ET_SHARE * T2_ET
    # its resonance with T2 far below the bridge frequency, so it passes the drive and blocks only DC
    assert 1 / (2 * math.pi * math.sqrt(T2_L * span(block)[0])) <= f_lo / 2 / 20


def test_t2_windings(nl):
    """Design section 12: 1-6 is the primary, 3-4 the secondary, and 2-5 is not connected."""
    t2 = nl.one("760301105")
    for pin in ("2", "5"):
        assert t2.pins[pin].startswith("unconnected-"), (pin, t2.pins[pin])
    assert t2.pins["3"] != t2.pins["4"]


# ---------------------------------------------------------------------------------------------------- raw rails


def test_secondary_is_a_bridge_with_a_pump_on_each_end(nl):
    """+9V3 from a full-wave bridge to COM. -9V3 from a capacitor-coupled pump on each end of the winding, so that
    both ends carry the same and the winding no DC."""
    t2 = nl.one("760301105")
    pumps = set()
    for pin in ("3", "4"):
        end = t2.pins[pin]
        diode(nl, end, "+9V3")
        diode(nl, "COM", end)
        c = one([p for p in nl.parts.values() if not p.dnp and kind(p) == "C" and end in p.pins.values()], "C")
        pump = other(nl, c, end)
        diode(nl, pump, "COM")
        diode(nl, "-9V3", pump)
        assert refs(nl, pump) == {c.ref, diode(nl, pump, "COM").ref, diode(nl, "-9V3", pump).ref}
        pumps.add((si(c.value, "F"), c.mpn))
    assert len(pumps) == 1, "both pumps alike"
    assert len(diodes(nl)) == 8
    assert caps(nl, "+9V3", "COM") and caps(nl, "-9V3", "COM")


def test_parts_on_the_raw_rails_are_rated_for_14v(nl):
    """The input sheet's rule: max_v in parts.csv."""
    rails = {nl.name("+9V3"), nl.name("-9V3")}
    found = [p for p in nl.parts.values() if rails & set(p.pins.values())]
    assert len(found) > 10
    for part in found:
        assert PARTS[part.mpn]["max_v"], f"{part.ref}: no max_v"
        assert float(PARTS[part.mpn]["max_v"]) >= RAIL_RATING, part.ref


# ---------------------------------------------------------------------------------------------------- ±5 V


def test_lt3032_5_makes_both_5v_rails(nl):
    u = nl.one("LT3032EDE-5")
    assert (nl.on(u, "INP"), nl.on(u, "INN"), nl.on(u, "GND")) == (nl.name("+9V3"), nl.name("-9V3"), nl.name("COM"))
    assert (nl.on(u, "OUTP"), nl.on(u, "OUTN")) == (nl.name("+5V"), nl.name("-5V"))
    # an open SHDN pin turns its output off: each to its own input
    assert nl.on(u, "~{SHDNP}") == nl.name("+9V3") and nl.on(u, "~{SHDNN}") == nl.name("-9V3")
    for byp, out in (("BYPP", "+5V"), ("BYPN", "-5V")):
        c = one(nl.between(nl.on(u, byp), out), "C")
        assert refs(nl, nl.on(u, byp)) == {u.ref, c.ref}
        assert span(c)[1] <= LT3032_BYP_MAX * 1.1 and si(c.value, "F") == 10e-9, "10 nF for the lowest noise (p. 1)"
        assert at_least(nl, out, "COM") * BIAS_5V >= LT3032_COUT_MIN
    assert at_least(nl, "+9V3", "COM") >= 1e-6 and at_least(nl, "-9V3", "COM") >= 1e-6
    assert u.pins["13"].startswith("unconnected-")


def adjustable(nl, out: str):
    """The divider for the adjustable part at an output: (top, bottom), each from the output to pin 2 or 8 and from
    there to COM. Both must be DNP for the -5."""
    u = nl.one("LT3032EDE-5")
    pin = {"+5V": "2", "-5V": "8"}[out]
    adj = u.pins[pin]
    on = [p for p in nl.parts.values() if adj in p.pins.values() and p.ref != u.ref]
    top = [p for p in on if sorted(p.pins.values()) == sorted([adj, nl.name(out)])]
    bottom = [p for p in on if sorted(p.pins.values()) == sorted([adj, nl.name("COM")])]
    assert len(top) == len(bottom) == 1 and len(on) == 2, [p.ref for p in on]
    return top[0], bottom[0]


def test_lt3032_5_leaves_the_adjustable_divider_unfitted(nl):
    """The -5's pins 2 and 8 may be tied to any point (p. 15), so the divider's pads may stay empty: all four DNP.
    No link is needed for either part."""
    for out in ("+5V", "-5V"):
        for r in adjustable(nl, out):
            assert r.dnp and kind(r) == "R", r.ref


def test_adjustable_lt3032_with_the_divider_fitted_gives_5v(nl):
    """Both sides, with ADJ at 1.184-1.256 V, its bias current from 0 to 100 nA and the resistors at their worst."""
    for out in ("+5V", "-5V"):
        top, bottom = adjustable(nl, out)
        (t0, t1), (b0, b1) = drifted(top), drifted(bottom)
        assert b1 < LT3032_R1_MAX
        lo = LT3032_ADJ[0] * (1 + t0 / b1)
        hi = LT3032_ADJ[1] * (1 + t1 / b0) + LT3032_IADJ * t1
        assert ALT_5V[0] <= lo and hi <= ALT_5V[1], (out, lo, hi)


# ---------------------------------------------------------------------------------------------------- 3.3 V


def test_tps560430x_makes_3v3_within_3_percent(nl):
    u = nl.one("TPS560430X")
    assert (nl.on(u, "VIN"), nl.on(u, "EN"), nl.on(u, "GND")) == (nl.name("+9V3"), nl.name("+9V3"), nl.name("COM"))
    fb, sw = nl.on(u, "FB"), nl.on(u, "SW")
    top, bottom = one(nl.between("3V3", fb), "R"), one(nl.between(fb, "COM"), "R")
    assert refs(nl, fb) == {u.ref, top.ref, bottom.ref}
    (t0, t1), (b0, b1) = drifted(top), drifted(bottom)
    lo = TPS_VREF[0] * (1 + t0 / b1) - TPS_IFB * t0
    hi = TPS_VREF[1] * (1 + t1 / b0) + TPS_IFB * t1
    assert V3V3[0] <= lo and hi <= V3V3[1], (lo, hi)
    l = one(nl.between(sw, "3V3"), "L")
    assert si(l.value, "H") == TPS_L
    assert "Isat" in PARTS[l.mpn]["description"]
    isat = float(re.search(r"Isat ([\d.]+) A", PARTS[l.mpn]["description"])[1])
    assert isat >= TPS_ILIM, "the inductor holds the switch's current limit"
    cb = one(nl.between(nl.on(u, "CB"), sw), "C")
    assert si(cb.value, "F") == 0.1e-6 and float(PARTS[cb.mpn]["max_v"]) >= TPS_CB_V
    assert sum(si(c.value, "F") for c in caps(nl, "3V3", "COM")) >= TPS_COUT
    values = sorted(si(c.value, "F") for c in caps(nl, "+9V3", "COM"))
    assert 0.1e-6 in values and sum(values) - 0.1e-6 >= TPS_CIN


# ---------------------------------------------------------------------------------------------------- barrier


def sides(nl) -> list[set[str]]:
    """The groups of nets joined by any part but T2, fitted or not."""
    t2 = nl.one("760301105")
    groups: list[set[str]] = []
    for part in nl.parts.values():
        if part.ref == t2.ref:
            continue
        nets = set(part.pins.values()) - {n for n in part.pins.values() if n.startswith("unconnected-")}
        joined = [g for g in groups if g & nets]
        for g in joined:
            groups.remove(g)
            nets |= g
        groups.append(nets)
    return groups


def test_only_t2_crosses_the_barrier(nl):
    input_side = {nl.name(n) for n in (*INPUT_SIDE, "HK_OFF")}
    isolated = {nl.name(n) for n in ISOLATED}
    t2 = nl.one("760301105")
    for group in sides(nl):
        assert not (group & input_side and group & isolated), sorted(group)
    primary = next(g for g in sides(nl) if nl.name("GNDP") in g)
    secondary = next(g for g in sides(nl) if nl.name("COM") in g)
    assert {t2.pins["1"], t2.pins["6"]} <= primary and {t2.pins["3"], t2.pins["4"]} <= secondary
    assert input_side <= primary and isolated <= secondary


def test_ports_and_global_labels():
    """Global labels only for the input side's supplies; every isolated net leaves through a port; no power symbols
    but PWR_FLAG."""
    text = SHEET.read_text()
    globals_ = set(re.findall(r'\(global_label "([^"]+)"', text))
    assert globals_ == set(INPUT_SIDE)
    ports = dict(re.findall(r'\(hierarchical_label "([^"]+)"\s+\(shape (\w+)\)', text))
    assert ports == PORTS
    power = set(re.findall(r'\(lib_id "power:([^"]+)"\)', text))
    assert power <= {"PWR_FLAG"}


def test_3v3p_load_is_small(nl):
    """The logic's share of 3V3P, which has about 50 mA for the whole board: LTC6900 at most 0.86 mA at 3 V (p. 3,
    taken at 3.3 V), the flip-flop's 10 µA plus 500 µA for its clock input at 2.7 V, and the pull-downs."""
    drv = nl.one("UCC27524A")
    pulls = sum(V3V3P[1] / span(one(nl.between(nl.on(drv, pin), "GNDP"), "R"))[0] for pin in ("INA", "INB"))
    load = 0.86e-3 + LVC_ICC + LVC_DICC + pulls
    assert load <= 2e-3, load


# ---------------------------------------------------------------------------------------------------- sheet


def test_references_are_6xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+6\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports():
    """Alone, the sheet has no parent for its seven ports; KiCad reports nothing else."""
    found = kicad.erc(SHEET)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == sorted(PORTS)
    assert [v for v, m in zip(found, ports) if not m] == []

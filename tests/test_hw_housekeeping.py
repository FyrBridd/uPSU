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

import erc
import kicad
import netlist
from netlist import kind, si
from hw_common import PARTS, Network, ceramic, only as one, other, refs, span

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "housekeeping.kicad_sch"

V10 = (9.7, 10.3)                       # the 10 V rail, ±3% (tests/test_hw_input.py)
V_CLK = (3.3 * 0.99, 3.3 * 1.01)        # VCLK, the clock's own TPS70933 from 10V, ±1% (TI SBVS186G p. 6)
F_OSC, F_TOL = 850e3, 0.10              # the oscillator, 850 kHz ±10% (brief)

# Oscillator: LTC6900 (Linear Technology 6900fa). p. 1: f = 10 MHz x 20k / (N x RSET); DIV open gives N = 10.
# p. 2: at V+ = 3 V and 5 V the error is at most ±2.5% for the I grade over -40 to 85 °C; supply drift at most
# 0.1 %/V; duty cycle 49-51% with DIV open. p. 3, Note 2: near 1 MHz the error holds for 20k < RSET <= 200k; V+
# 2.7-5.5 V, at most 0.86 mA at 3 V. p. 5: V+ bypassed with 0.1 µF; DIV, when open, bypassed with 1 nF to ground.
# p. 1: start-up 50 µs to 1.5 ms.
LTC6900_K, LTC6900_N_OPEN, LTC6900_ERR, LTC6900_DRIFT, LTC6900_RSET = 10e6 * 20e3, 10, 0.025, 0.001, (20e3, 200e3)
LTC6900_VOH, LTC6900_VOL, LTC6900_V_MIN, LTC6900_I, LTC6900_START = 2.7, 0.3, 2.7, 0.86e-3, 1.5e-3
LTC6900_DUTY = 0.01                     # VOH and VOL above at V+ = 3 V and ±1 mA (p. 3)
# Resistors drift by their temperature coefficient over 65 K from 25 °C: the one in parts.csv, or ±200 ppm/K for
# thick film, which has none there (assumed: the UniOhm datasheet was not read).
THICK_TCR, T_SPAN = 200e-6, 65
# Flip-flops: SN74LVC1G74, TI SCES794G. p. 5: each output at most ±50 mA; inputs and outputs may go below -0.5 V if
# their clamp currents stay within -50 mA. p. 6: VIH 2 V and VIL 0.8 V at VCC 3-3.6 V; specified from VCC 1.65 V.
# p. 7: VOH at least 2.4 V at -16 mA and VCC = 3 V; VOL at most 0.1 V at 100 µA; ICC 10 µA, and 500 µA more for one
# input at VCC - 0.6 V; with VCC at 0 V an output leaks at most 10 µA (Ioff) and may see 6.5 V at most (p. 5).
LVC_VIH, LVC_VIL, LVC_VOH, LVC_IOH, LVC_VOL, LVC_VCC_MIN = 2.0, 0.8, 2.4, 16e-3, 0.1, 1.65
LVC_ICC, LVC_DICC, LVC_IOFF, LVC_IO_MAX, LVC_OFF_MAX = 10e-6, 500e-6, 10e-6, 50e-3, 6.5
# p. 7, -40 to 125 °C at 3.3 V: CLK to Q 2.2-7.9 ns, CLK to /Q 2.6-8.2 ns, PRE or CLR low to Q or /Q 1.7-7.9 ns.
LVC_CLK_Q, LVC_PRE_Q = (2.2e-9, 8.2e-9), 7.9e-9
# Inverter: SN74LVC1G04, TI SCES214AF. p. 5: VIH 2 V, VIL 0.8 V at VCC 3-3.6 V. p. 6: tpd 0.7-3.3 ns at 3.3 V.
# Monostable: SN74LVC1G123, TI SCES586E. p. 1: retriggerable; Q low at power-up. p. 3, DCU: 1 /A, 2 B, 3 /CLR,
# 4 GND, 5 Q, 6 Cext, 7 Rext/Cext, 8 VCC. p. 4: VIH 2 V, VIL 0.8 V at VCC 3-3.6 V. p. 5: Rext at least 1 kOhm at
# VCC >= 3 V; ICC while timing 280 µA at 3 V and 650 µA at 4.5 V, so 0.37 mA at 3.333 V on the straight line between
# them (assumed); no figure for an input between the rails, taken as the flip-flop's 500 µA (assumed). p. 7, -40 to
# 125 °C, VCC 3.3 ± 0.3 V: A or B to Q at most 13.2 ns; tw 170-200 ns at 28 pF and 2 kOhm, 100-110 µs at 0.01 µF and
# 10 kOhm. The datasheet does not guarantee tw at 1 nF, and it gives no minimum Cext and no note on accuracy. p. 9,
# Figure 5-6, shows tw / (Rext x Cext) near 1.12 there, typical at 3.3 V and 25 °C. Taken (assumed, review ruling,
# fix round 2) as tw = K x Rext x Cext + B, K 1.0-1.2 (the typical figure -10% and +7%) and B 0-144 ns, the most the
# 28 pF figure leaves above Rext x Cext. Measure tw on the bench; R602 is its trim.
MONO_K, MONO_B, MONO_TPD, MONO_R_MIN, MONO_ICC = (1.0, 1.2), (0.0, 144e-9), 13.2e-9, 1e3, 0.37e-3
NP0_DRIFT = 30e-6 * T_SPAN              # the timing capacitor, NP0: 0 ±30 ppm/K (Yageo CC0603 NP0, p. 1)
MONO_MARGIN = 1.2                       # the shortest window over the longest clock period, at least (chosen)
# Supervisor: TPS3809K33, TI SLVS228D. p. 4: RESET push-pull, active low. p. 5: VIT- 2.87-2.99 V, -40 to 85 °C;
# RESET low from VDD = 1.1 V up; VOH at least VDD - 0.2 V at -500 µA. p. 6: 120-280 ms delay after VDD rises above
# VIT-; 25 µA at most.
SUP_VIT, SUP_VALID, SUP_DELAY, SUP_I = (2.87, 2.99), 1.1, 120e-3, 25e-6
# The clock's regulator: TPS70933, TI SBVS186G. p. 6: VIN 2.7-30 V; ±1%; dropout at most 650 mV at 50 mA, which a
# PMOS pass transistor scales with current (assumed); enabled above 0.9 V, off below 0.4 V; start-up 200-600 µs.
# p. 4: EN at most 6.5 V. Tested at CIN = COUT = 2.2 µF (p. 6).
LDO_DROP, LDO_EN_ON, LDO_EN_MAX, LDO_START, LDO_C = (0.65, 50e-3), 0.9, 6.5, 600e-6, 2.2e-6
# Driver: UCC27524A, TI SLUSBP4C. p. 4: INx and ENx -5 to 20 V; OUTx at most VDD + 0.3 V; VDD 4.5-18 V
# recommended; each output 0.3 A DC and 5 A for 0.5 µs. p. 5: UVLO on at 3.7-4.65 V, off at 3.4-4.4 V. p. 6, D
# package: VIN_H at most 2.3 V, VIN_L at least 1.0 V; VEN_H 1.9-2.3 V, VEN_L 0.95-1.35 V; ROH 2.5-7.5 Ohm, ROL
# 0.15-1 Ohm at 10 mA. The ENx pull-ups to VDD are 200 kOhm typical in the DGN table and not given for D: each is
# taken as 100 kOhm at the least (assumed), both together 50 kOhm, the strongest pull against EN's pull-down. p. 7,
# D package: IN or EN to output 6-23 ns; the two channels' delays match within 4 ns. p. 20: a 0.1 µF ceramic at
# VDD, and a larger one such as 1 µF beside it.
UCC_VIN_H, UCC_VIN_L, UCC_VEN_H, UCC_VEN_L, UCC_PIN_MAX, UCC_VDD = 2.3, 1.0, (1.9, 2.3), (0.95, 1.35), 20.0, (4.5, 18.0)
UCC_VON, UCC_VOFF, UCC_EN_PULL, UCC_VIN_H_MIN = (3.7, 4.65), (3.4, 4.4), 100e3 / 2, 1.9
UCC_TD, UCC_TM = (6e-9, 23e-9), 4e-9
# HK_OFF comes from the primary controller's PB0, a 3.3 V push-pull output: at least 2.4 V at 8 mA (STM32G4 family,
# DS12288 Rev 6, Table 55, p. 129; the Nucleo's G431 is taken to match). pins.md: at most 100 kOhm to its safe level.
HK_OFF_HIGH, SAFE_PULL_MAX = 2.4, 100e3
# T2: Würth 760301105 drawing rev 1.5, p. 1: 260 µH at least; 25.2 µVs (280 mT); 1:1:1.
T2_L, T2_ET, ET_SHARE = 260e-6, 25.2e-6, 0.6
# LT3032-5, Linear Technology 3032ff rev F. p. 3: ±5 V within ±3% for 6 V <= |VIN| <= 20 V; the adjustable part's
# ADJ pins 1.184-1.256 V. p. 4: ADJ bias current at most 100 nA, which adds to the top resistor's current. p. 15: the
# fixed parts' pins 2 and 8 may be tied to ground, floated or tied to any other point; BYP at most 0.01 µF. p. 16:
# VOUT = 1.22 V x (1 + R2 / R1) + IADJ x R2, R1 the bottom resistor, under 250 kOhm. p. 17: with a BYP capacitor
# of 330 pF or more, 4.7 µF on each output.
LT3032_ADJ, LT3032_IADJ, LT3032_R1_MAX, LT3032_BYP_MAX, LT3032_COUT_MIN = (1.184, 1.256), 100e-9, 250e3, 10e-9, 4.7e-6
OUT_5V, RAW_MAX = 5.25, V10[1]     # V: for the ceramics' DC bias, ±5 V with the alternative part and the raw rails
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

INPUT_SIDE = ("GNDP", "10V")
ISOLATED = ("COM", "+9V3", "-9V3", "+5V", "-5V", "3V3")
PORTS = {"HK_OFF": "input", "COM": "output", "+9V3": "output", "-9V3": "output", "+5V": "output", "-5V": "output",
         "3V3": "output"}
# One half cycle may be longer than the next by the difference of its two edges' delays: the driver's channels match
# within 4 ns on each edge (p. 7), and the flip-flop's Q and /Q each move 2.2-8.2 ns after the clock.
T_SKEW = 2 * UCC_TM + 2 * (LVC_CLK_Q[1] - LVC_CLK_Q[0])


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
    """A resistor's smallest and largest value, its tolerance and its drift over temperature together. A Network's,
    with each of its parts at its own."""
    if isinstance(part, Network):
        return tuple(part.ohms(lambda p: drifted(p)[end] / si(p.value, "Ω")) for end in (0, 1))
    m = re.search(r"(\d+) ppm/K", PARTS[part.mpn]["description"])
    tcr = float(m[1]) * 1e-6 if m else THICK_TCR
    lo, hi = span(part)
    return lo * (1 - tcr * T_SPAN), hi * (1 + tcr * T_SPAN)


def least(part, volts: float) -> float:
    """A capacitor's smallest value with volts across it: an X5R or X7R part's as hw_common.ceramic gives it."""
    if re.search("X[57]R", PARTS[part.mpn]["description"]):
        return si(part.value, "F") * ceramic(part, volts)[0]
    return span(part)[0]


def at_least(nl, a: str, b: str, volts: float) -> float:
    """The smallest total capacitance between two nets with volts across it."""
    return sum(least(p, volts) for p in caps(nl, a, b))


def on_net(nl, net: str, letter: str) -> list:
    return [p for p in nl.parts.values() if not p.dnp and kind(p) == letter and net in p.pins.values()]


def flip_flops(nl):
    """(toggle, sync): the one clocked by the oscillator halves it; the other times EN."""
    osc = nl.one("LTC6900")
    ffs = [p for p in nl.parts.values() if not p.dnp and p.mpn.startswith("SN74LVC1G74")]
    assert len(ffs) == 2, [p.ref for p in ffs]
    toggle = [p for p in ffs if nl.on(p, "C") == nl.on(osc, "OUT")]
    assert len(toggle) == 1
    return toggle[0], next(p for p in ffs if p is not toggle[0])


def monostable(nl) -> dict:
    """The stopped-clock detector: the monostable, retriggered by each rise of the oscillator, its timing resistor
    from Rext/Cext to VCLK and its capacitor from Cext to Rext/Cext (SCES586E p. 12)."""
    mono = nl.one("SN74LVC1G123")
    rc = nl.on(mono, "RCext")
    r = one(nl.between(rc, "VCLK"), "R")
    c = one(nl.between(nl.on(mono, "Cext"), rc), "C")
    assert refs(nl, rc) == {mono.ref, r.ref, c.ref} and refs(nl, nl.on(mono, "Cext")) == {mono.ref, c.ref}
    return dict(mono=mono, r=r, c=c)


def window(nl) -> tuple[float, float]:
    """The monostable's shortest and longest output pulse after its last trigger: K, B, the resistor's tolerance and
    drift and the capacitor's."""
    x = monostable(nl)
    (r0, r1), (c0, c1) = drifted(x["r"]), span(x["c"])
    assert r0 >= MONO_R_MIN
    return (MONO_K[0] * r0 * c0 * (1 - NP0_DRIFT) + MONO_B[0],
            MONO_K[1] * r1 * c1 * (1 + NP0_DRIFT) + MONO_B[1])


def stop_delay() -> float:
    """From the monostable's end to the driver's outputs low, at most: its own delay, the sync flip-flop's from /PRE
    and the driver's from EN."""
    return MONO_TPD + LVC_PRE_Q + UCC_TD[1]


def fault_limit() -> float:
    """A clock that stops while the bridge runs, and starts again: T2's whole volt-seconds, less what the delays'
    spread could add to a pulse at the highest 10 V (rulings of the review, fix round 2)."""
    return T2_ET - V10[1] * T_SKEW


# ---------------------------------------------------------------------------------------------------- oscillator


def oscillator(nl) -> tuple[float, float]:
    """The LTC6900's lowest and highest frequency: its error, the set resistors' tolerance and drift, and VCLK's
    distance from the 3 V the error is given at."""
    u = nl.one("LTC6900")
    assert nl.on(u, "V+") == nl.name("VCLK") and nl.on(u, "GND") == nl.name("GNDP")
    rset = Network(nl, nl.on(u, "SET"), "VCLK")
    near = refs(nl, nl.on(u, "SET")) - {u.ref}
    assert len(near) == 1 and near <= set(rset.refs), "nothing else on SET (p. 5: under 10 pF)"
    div = nl.on(u, "DIV")
    c_div = one(nl.between(div, "GNDP"), "C")
    assert refs(nl, div) == {u.ref, c_div.ref}, "DIV open, bypassed: N = 10"
    assert si(c_div.value, "F") == 1e-9
    lo, hi = drifted(rset)
    assert LTC6900_RSET[0] < lo and hi <= LTC6900_RSET[1]
    drift = LTC6900_DRIFT * (V_CLK[1] - 3.0)
    f = lambda r: LTC6900_K / (LTC6900_N_OPEN * r)
    return f(hi) * (1 - LTC6900_ERR - drift), f(lo) * (1 + LTC6900_ERR + drift)


def test_oscillator_is_850_khz_within_10_percent(nl):
    lo, hi = oscillator(nl)
    assert F_OSC * (1 - F_TOL) <= lo and hi <= F_OSC * (1 + F_TOL), (lo, hi)
    u = nl.one("LTC6900")
    assert sum(span(p)[0] for p in caps(nl, nl.on(u, "V+"), "GNDP")) >= 0.1e-6 * 0.9


def test_one_flip_flop_drives_both_inputs_straight(nl):
    """Each clock rise flips Q, so Q and /Q are the clock halved: Q is INA and /Q is INB, with nothing else on
    either net. Each half cycle of the bridge is one clock period, whatever the logic's thresholds."""
    toggle, _ = flip_flops(nl)
    drv = nl.one("UCC27524A")
    assert nl.on(toggle, "D") == nl.on(toggle, "~{Q}")
    for pin in ("~{PRE}", "~{CLR}", "VCC"):
        assert nl.on(toggle, pin) == nl.name("VCLK")
    assert nl.on(toggle, "GND") == nl.name("GNDP")
    assert nl.on(drv, "INA") == nl.on(toggle, "Q") and nl.on(drv, "INB") == nl.on(toggle, "~{Q}")
    for pin in ("INA", "INB"):
        assert refs(nl, nl.on(drv, pin)) == {toggle.ref, drv.ref}, pin


def test_each_logic_part_has_its_own_bypass(nl):
    """One 0.1 µF from VCLK to GNDP for each part on VCLK: the oscillator (p. 5), the flip-flops, the inverter, the
    monostable and the supervisor (SLVS228D p. 4)."""
    on_vclk = [p for p in nl.parts.values() if not p.dnp and p.ref.startswith("U")
               and nl.name("VCLK") in p.pins.values() and p.mpn != "TPS70933DBVR"]
    assert len(on_vclk) == 6, sorted(p.ref for p in on_vclk)
    bypass = [c for c in caps(nl, "VCLK", "GNDP") if si(c.value, "F") == 0.1e-6]
    assert len(bypass) >= len(on_vclk), (sorted(p.ref for p in on_vclk), sorted(c.ref for c in bypass))


def test_logic_levels_clear_the_thresholds_over_temperature(nl):
    """All logic runs from VCLK, 3.267-3.333 V. The oscillator into the flip-flop, the inverter and the monostable;
    the inverter into the sync flip-flop; the monostable into its /PRE; the flip-flops into the driver, whose inputs
    draw almost nothing: each output's level against the next input."""
    assert V_CLK[0] >= 3.0 and V_CLK[0] - LVC_VOL >= UCC_VIN_H and LVC_VOL <= UCC_VIN_L
    assert LTC6900_VOH >= LVC_VIH and LTC6900_VOL <= LVC_VIL
    osc, inv, mono = nl.one("LTC6900"), nl.one("SN74LVC1G04"), nl.one("SN74LVC1G123")
    assert nl.on(inv, "2") == nl.on(osc, "OUT")
    for part in (inv, mono):
        assert nl.on(part, "VCC") == nl.name("VCLK") and nl.on(part, "GND") == nl.name("GNDP")


def test_detector_never_cuts_a_pulse_while_the_clock_runs(nl):
    """Only EN can end a pulse early, and EN falls between clock edges only when the monostable runs out. Each rise
    of the oscillator retriggers it (B rising with /A low). Its shortest window, every tolerance at its least, must
    outlast the longest clock period, at the slowest clock, with margin. tw at 1 nF is not guaranteed by the
    datasheet: the window comes from the assumed model above."""
    x = monostable(nl)
    mono, osc = x["mono"], nl.one("LTC6900")
    assert nl.on(mono, "B") == nl.on(osc, "OUT") and nl.on(mono, "~{A}") == nl.name("GNDP")
    shortest, _ = window(nl)
    longest = 1 / oscillator(nl)[0]
    assert shortest >= MONO_MARGIN * longest, (shortest, longest)


def test_a_stopped_clock_stops_the_bridge_inside_t2s_rating(nl):
    """The worst stop: the clock stops just after a rise on the fastest clock. That half cycle began with T2's flux
    at -V x T/2 and runs on until the monostable's longest window and the delays end it, then both outputs go low.
    The worst restart follows at once: EN rises at the next fall, a half pulse (at most 51% of a period) from where
    the flux was left, so the flux then swings that far either side of it. Each pulse may be widened by the delays'
    spread. Both against T2's whole 25.2 µVs less that spread."""
    _, longest = window(nl)
    for f in oscillator(nl):
        period = 1 / f
        stall = V10[1] * (longest + stop_delay() + T_SKEW - period / 2)
        restart = stall + V10[1] * (period * (0.5 + LTC6900_DUTY) + T_SKEW)
        assert stall <= restart <= fault_limit(), (f, stall, restart, fault_limit())


# ---------------------------------------------------------------------------------------------------- driver


def test_driver_runs_from_10v_with_its_decoupling(nl):
    drv = nl.one("UCC27524A")
    assert nl.on(drv, "V_{DD}") == nl.name("10V") and nl.on(drv, "GND") == nl.name("GNDP")
    assert UCC_VDD[0] <= V10[0] and V10[1] <= UCC_VDD[1]
    values = sorted(span(c)[0] for c in caps(nl, "10V", "GNDP"))
    assert values[0] >= 0.1e-6 * 0.9 and values[-1] >= 1e-6, "0.1 µF and a larger one (p. 20)"


def test_en_changes_only_halfway_through_a_half_cycle(nl):
    """EN is the sync flip-flop's /Q, clocked by the inverted oscillator: the toggle moves on the clock's rise, EN on
    its fall, halfway through a half cycle of the bridge, where T2's flux is near zero. So HK_OFF stops the bridge
    with no flux left, and starts it with a half pulse, which centres the flux at once. /PRE is the monostable's Q:
    low, and so EN low, while the clock is stopped or the supervisor holds the monostable's /CLR low, until VCLK has
    been good for 120 ms. EN rises only on a fall of the clock after that."""
    drv, osc, inv, sup = nl.one("UCC27524A"), nl.one("LTC6900"), nl.one("SN74LVC1G04"), nl.one("TPS3809K33")
    mono = nl.one("SN74LVC1G123")
    _, sync = flip_flops(nl)
    en = nl.on(drv, "ENA")
    assert nl.on(drv, "ENB") == en and nl.on(sync, "~{Q}") == en
    assert nl.on(sync, "C") == nl.on(inv, "4") and nl.on(inv, "2") == nl.on(osc, "OUT")
    assert nl.on(sync, "D") == nl.name("HK_OFF")
    assert nl.on(sync, "~{PRE}") == nl.on(mono, "Q") and refs(nl, nl.on(mono, "Q")) == {mono.ref, sync.ref}
    assert nl.on(mono, "~{CLR}") == nl.on(sup, "~{RESET}")
    assert refs(nl, nl.on(sup, "~{RESET}")) == {sup.ref, mono.ref}
    assert nl.on(sync, "~{CLR}") == nl.name("VCLK") and nl.on(sync, "VCC") == nl.name("VCLK")
    assert nl.on(sync, "Q").startswith("unconnected-")


def test_en_is_low_whenever_the_logic_is_off(nl):
    """Without VCLK the sync flip-flop's output is off: the pull-down holds EN below VEN_L against both enables'
    pull-ups to 10 V, so the outputs stay low whatever INA and INB do, and EN stays far below the 6.5 V an
    unpowered LVC output may see. With VCLK, /Q drives EN above VEN_H against the pull-down."""
    drv = nl.one("UCC27524A")
    _, sync = flip_flops(nl)
    en = nl.on(drv, "ENA")
    down = one(nl.between(en, "GNDP"), "R")
    assert refs(nl, en) == {drv.ref, sync.ref, down.ref}
    least, most = drifted(down)
    off = V10[1] * most / (most + UCC_EN_PULL)
    assert off <= UCC_VEN_L[0] and off <= LVC_OFF_MAX, off
    assert V_CLK[1] / least <= LVC_IOH and LVC_VOH >= UCC_VEN_H[1]
    assert V10[1] <= UCC_PIN_MAX


def test_hk_off_has_its_safe_pull_down(nl):
    """Open, R606 holds HK_OFF low: the bridge runs (pins.md: at most 100 kOhm to its safe level)."""
    down = one(nl.between("HK_OFF", "GNDP"), "R")
    assert drifted(down)[1] <= SAFE_PULL_MAX
    _, sync = flip_flops(nl)
    assert refs(nl, "HK_OFF") == {sync.ref, down.ref}
    assert HK_OFF_HIGH >= LVC_VIH


def test_supervisor_holds_en_low_until_vclk_is_good(nl):
    """RESET is low from VCLK = 1.1 V; below 1.65 V the flip-flops are not specified, but no logic output can then
    reach VEN_H or VIN_H. Released, VCLK is above 2.87 V: the oscillator inside its supply range and every logic
    output above 2.77 V (VCC - 0.1 V at 100 µA). It releases 120 ms after VCLK passes 2.99 V, long after the
    oscillator has started and settled. While RESET is low it clears the monostable, whose Q holds the sync
    flip-flop preset: EN low."""
    sup = nl.one("TPS3809K33")
    assert nl.on(sup, "VCC") == nl.name("VCLK") and nl.on(sup, "GND") == nl.name("GNDP")
    assert SUP_VALID <= LVC_VCC_MIN <= min(UCC_VEN_H[0], UCC_VIN_H_MIN)
    assert SUP_VIT[0] >= LTC6900_V_MIN and SUP_VIT[0] - 0.1 >= UCC_VIN_H and SUP_VIT[1] < V_CLK[0]
    assert SUP_DELAY >= 10 * (LTC6900_START + LDO_START)


def vclk_load(nl) -> float:
    """VCLK's current at most. The oscillator; each LVC part's ICC with 500 µA for an input between the rails (the
    clocks from the LTC6900); the monostable while timing, with the most its timing resistor can carry; the
    supervisor; and EN's pull-down while EN is high."""
    drv = nl.one("UCC27524A")
    down = one(nl.between(nl.on(drv, "ENA"), "GNDP"), "R")
    lvc = 3 * (LVC_ICC + LVC_DICC)
    mono = MONO_ICC + LVC_DICC + V_CLK[1] / drifted(monostable(nl)["r"])[0]
    return LTC6900_I + lvc + mono + SUP_I + V_CLK[1] / drifted(down)[0]


def test_vclk_comes_from_its_own_regulator_on_10v(nl):
    """VCLK holds its range down to 10V = 3.4 V, the lowest at which the driver can still be running (VOFF), so the
    logic is never weak while the bridge runs. Its EN from 10V by a divider: on before the driver can start, and
    below its 6.5 V."""
    ldo = nl.one("TPS70933")
    assert (nl.on(ldo, "IN"), nl.on(ldo, "OUT"), nl.on(ldo, "GND")) == (nl.name("10V"), nl.name("VCLK"), nl.name("GNDP"))
    en = nl.on(ldo, "EN")
    top, bottom = one(nl.between("10V", en), "R"), one(nl.between(en, "GNDP"), "R")
    assert refs(nl, en) == {ldo.ref, top.ref, bottom.ref}
    (t0, t1), (b0, b1) = span(top), span(bottom)
    assert V10[1] * b1 / (b1 + t0) <= LDO_EN_MAX
    assert UCC_VOFF[0] * b0 / (b0 + t1) >= LDO_EN_ON
    load = vclk_load(nl)
    drop = LDO_DROP[0] * load / LDO_DROP[1]
    assert UCC_VOFF[0] - drop >= V_CLK[0], (load, drop)
    assert at_least(nl, "10V", "GNDP", V10[1]) >= LDO_C and at_least(nl, "VCLK", "GNDP", V_CLK[1]) >= LDO_C


def test_t2_primary_has_a_blocking_capacitor_and_stays_inside_its_volt_seconds(nl):
    """OUTA, a series resistor that limits the start's current and damps the capacitor's ring with T2, the blocking
    capacitor, then T2 from 1 to 6 and back to OUTB."""
    drv, t2 = nl.one("UCC27524A"), nl.one("760301105")
    out_a, out_b = nl.on(drv, "OUTA"), nl.on(drv, "OUTB")
    leg = one(on_net(nl, out_a, "R"), "R")
    mid = other(nl, leg, out_a)
    block = one(nl.between(mid, t2.pins["1"]), "C")
    assert refs(nl, out_a) == {drv.ref, leg.ref} and refs(nl, mid) == {leg.ref, block.ref}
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
    assert len([d for d in diodes(nl) if d.mpn.startswith("PMEG")]) == 8
    assert caps(nl, "+9V3", "COM") and caps(nl, "-9V3", "COM")


def test_parts_on_the_raw_rails_are_rated_for_14v(nl):
    """The input sheet's rule: max_v in parts.csv."""
    rails = {nl.name("+9V3"), nl.name("-9V3")}
    found = [p for p in nl.parts.values() if rails & set(p.pins.values())]
    assert len(found) > 10
    for part in found:
        assert PARTS[part.mpn]["max_v"], f"{part.ref}: no max_v"
        assert float(PARTS[part.mpn]["max_v"]) >= RAIL_RATING, part.ref


def test_the_raw_rails_reservoirs_keep_the_half_the_simulation_takes(nl):
    """tests/test_hw_housekeeping_rails.py's low corner takes every ceramic at half of its smallest value. C609 and
    C610, the rails' 10 µF reservoirs, keep more than that with the highest rail across them."""
    for rail in ("+9V3", "-9V3"):
        (c,) = [p for p in caps(nl, rail, "COM") if si(p.value, "F") == 10e-6]
        assert least(c, RAW_MAX) >= span(c)[0] / 2, c.ref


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
        assert at_least(nl, out, "COM", OUT_5V) >= LT3032_COUT_MIN
    assert at_least(nl, "+9V3", "COM", RAW_MAX) >= 1e-6 and at_least(nl, "-9V3", "COM", RAW_MAX) >= 1e-6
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
    # Table 1's 22 µF is a nominal value; two 22 µF 25 V parts, the sheet's before, left 18.4 µF at their least
    assert sum(si(c.value, "F") for c in caps(nl, "3V3", "COM")) >= TPS_COUT
    assert at_least(nl, "3V3", "COM", V3V3[1]) >= 18.4e-6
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


def test_vclk_load_is_small(nl):
    load = vclk_load(nl)
    assert load <= 10e-3, load


# ---------------------------------------------------------------------------------------------------- sheet


def test_references_are_6xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+6\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its seven ports; KiCad reports nothing else.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl, own=("COM", "+9V3", "-9V3", "+5V", "-5V"))
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == sorted(PORTS)
    assert [v for v, m in zip(found, ports) if not m] == []

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The trips_input sheet: the input side's hardware trips (design section 4.4) and the RUN latch.

The netlist checks find each block by its wiring. The simulations run the drawn sheet through spice.subckt with
ideal sources: ISENSE is the primary current times R401 (10 mΩ, between its sense pads 2 and 3), each sense pad
reaches the sheet through a track of TRACK, R401's pad 3 meets its GNDP pad 4 through TERMINAL, and pad 4 is a
source `ground` away from this sheet's GNDP. GATE_P comes from the isolator through 50 Ω, and the primary
controller's pins drive through 50 Ω.

Worst cases (Ruling AM): every tolerance is taken the way that makes the result highest ("hi") or lowest ("lo").
The 9 A and 13 A trips take R401 (1% and 50 ppm/K over 65 K), the comparator's offset over temperature with the
common-mode term, its hysteresis (1.2 mV typical, which is no guarantee: none at the low end, all of it at the
high end), the 0.1% divider resistors with their drift, the
reference, the filter, and every delay from the comparator to the gate driver's output, at 1.61 A/µs (29.4 V
into 18.3 µH) and at 5 A/µs. The current at which the gate drive ends is the current when GATE_DRV falls, plus
the slope times the UCC27517A's delay, which is on the flyback sheet. The same sums are done by hand from the
drawn values in peak_sum(), and asserted too. R401's own inductance is not in either (Ruling AM's list); the
report gives its effect.
"""
import csv
import math
import re

import numpy as np
import pytest

import erc
import kicad
import netlist
import sim
import spice
from netlist import kind, si
import hw_common
from hw_common import PARTS, ROOT, Network, ceramic, mid_filter, spread
from test_hw_link import SHEET as LINK_SHEET
from known_open import KnownOpen
from test_hw_board import keep
from test_hw_housekeeping import SUP_DELAY
from test_hw_pins import PINS

SHEET = ROOT / "hardware" / "channel" / "trips_input.kicad_sch"
INLET_SHEET = ROOT / "hardware" / "channel" / "inlet.kicad_sch"
PORTS = ["3V3P", "GNDP", "ISENSE", "ISENSE_RTN", "GATE_P", "GATE_DRV", "RUN_SET", "RUN_OFF", "BUTTON_N", "MID_OK",
         "V10_OK", "TEST_PULSE", "TEST_FITTED", "RUN", "OUTPUT_ENABLE_P"]
HIER = [p for p in PORTS if p not in ("3V3P", "GNDP")]
# the signals inside the trips, each with a test point
TRIP_NETS = ["VREF_P", "V_PEAK", "ISENSE_F", "PEAK_OK", "RAMP", "TIMEOUT", "BLANK_DONE", "PULSE_OK", "GATE_SRC",
             "GATE_DRV", "RUN_Q", "CLR_N", "RUN_CLR_N", "PERIOD_DONE_N", "CYCLE", "EMPTYING_N", "GATE_ON", "GATE_OK",
             "ARMED", "RUN_I"]
PULL_MAX = 100e3        # pins.md: at most 100 kΩ to the safe level
PULLS = {"RUN_SET": "GNDP", "TEST_PULSE": "GNDP", "TEST_FITTED": "GNDP", "RUN_OFF": "3V3P", "BUTTON_N": "3V3P"}
DECOUPLING = 100e-9
# SN74LVC1G74's Q, SCES794G p. 7, at VCC 3 V: at (A) it is at most (V) when low and at least (V) when high. SN74LVC1G11's
# inputs, SCES487J p. 4, VCC 3-3.6 V: VIL at most and VIH at least, V
LVC_Q, LVC_IN = (16e-3, 0.4, 2.4), (0.8, 2.0)
# V: the most across RUN's resistor, the Nucleo's supply at its most (UM2397 Rev 2 Table 6, p. 13); 3V3P is less
PIN_MAX = 3.6
LOW = 0.1               # V: low in the simulations
DRIVE_OHMS = 50         # the isolator's and the Nucleo's outputs

# Ruling AM's limits, as Ruling AR amends them: (least, most) A; None, the low end is reported, not limited
SLOWEST, FASTEST = 1.61, 5.0        # A/µs: 29.4 V into 18.3 µH; the fastest it allows
TRIP_9A = {SLOWEST: (7.5, 10.3), FASTEST: (None, 10.3)}     # 5 A/µs comes only as the core saturates
TRIP_13A = {SLOWEST: (11.5, 14.04), FASTEST: (11.5, 14.5)}  # 11.5 A: past T1's 0.32 T point, 11.4 A
START_9A, START_13A = 7.0, 11.0     # A: the current 1 µs after the gate rises, in the trip simulations
L_SHUNT = 1e-9                      # H: R401's own inductance, at most (models.inc): low end 1 nH, high end 0
BLANK_MIN = 150e-9                  # s
ON_TIME = (4.3e-6, 4.9e-6)          # s; the firmware's longest pulse is 4.25 µs
TEST_ON_TIME = (9.2e-6, 10.8e-6)    # s: 10 µs ± 8%
# The least gate period (protection gaps design, section 5.1)
FLOOR = {False: 4.05e-6, True: 9.2e-6}      # s between accepted rises at the least, without and with the test jumper
CEILING = 4.90e-6                   # s: a train of this period or more is never cut
READY_BY = 4.85e-6                  # s: after an accepted rise the ramp is ready again within this
RATE_ALLOWANCE = 5 / 4.05           # the duty test's limit against the 200 kHz case (the owner's change, design 5.1)
# The channel controller's clock is its own 16 MHz RC oscillator, HSI16; it has no crystal (pins.md). ST DS12288
# Rev 6, Table 43, p. 120: 15.88-16.08 MHz at 3.0 V and 30 °C as it leaves the factory; its drift over temperature is
# -1 to +1% from 0 to 85 °C (-2 to +1.5% from -40 to 125 °C); over VDD, 1.62-3.6 V, -0.1 to +0.05%. The fitted
# STM32G474CBT6 is a suffix-6 part, rated for -40 to 85 °C ambient (p. 232), and the module's ambient is 0 to 55 °C, so
# the 0 to 85 °C row is the fitted part's. The three are multiplied, each at its fast end, as if the drift came on top
# of the factory's spread; Figure 23 (p. 121) draws the whole inside +-1% up to 85 °C, so this is the cautious reading.
HSI16_FAST = (16.08 / 16) * (1 + 0.01) * (1 + 0.0005) - 1      # 1.56% fast at the most
# The same sum with the table's other row, -40 to 125 °C, where the drift is +1.5% at the fast end: 2.06%. The 0 to
# 85 °C row above covers the module's ambient; this one covers the part's whole range, junction temperature
# included. The sheet passes firmware's 5.0 µs on either, so that nothing rests on which row is the right one.
HSI16_FAST_WIDE = (16.08 / 16) * (1 + 0.015) * (1 + 0.0005) - 1
PERIOD_WIDE = 5.0e-6 / (1 + HSI16_FAST_WIDE)        # s: firmware's 5.0 µs on that oscillator, about 4.899 µs
HSI16_LIMIT = 0.02                  # the design's ceiling allows for this much; more goes back to the owner

# Tolerances; temperatures 25 to 90 °C (65 K)
DT = 65
# The resistors of the sums take their own part's tolerance and coefficient (hw_common.py: spread)
RF = 0.01 + 100e-6 * DT             # 0603WAF: 1%, 100 ppm/K (UNI-ROYAL 0603WAF)
CT = 0.01 + 30e-6 * DT              # CC0603FRNPO: 1% C0G, 30 ppm/K
SHUNT = 0.01 + 50e-6 * DT           # R401, RLP25FEGR010: 1%, 50 ppm/K
REF = 0.0005 + 6e-6 * DT + 35e-6 + 30e-6    # REF3425, SBAS804G p. 6: 0.05%, 6 ppm/K, 35 ppm drift, 30 ppm hysteresis
VOS = 4e-3                          # TLV3201, SBOS561C p. 6: 4 mV over -40 to 125 °C at VCM = VCC/2
CMRR = 10 ** (-56 / 20)             # p. 6: 56 dB at least, VCC 2.7 V (60 dB at 5 V)
HYST = 1.2e-3                       # p. 6: typical only, so 0 at the low end and this at the high end
RON = (1e-3, 9.8)                   # TMUX1102 on-resistance, SCDS410D p. 6: at most 9.8 Ω at 3.3 V, 125 °C
# F: what the ramp's switch adds to the ramp's capacitor at its D. TYPICAL: SCDS410D p. 7 (the 3.3 V table) gives
# CDOFF as 10 pF typical at 25 °C and 1 MHz, with no least and no most (and CSON, CDON, the switch on, as 17 pF
# typical). The period's sum treats it as HYST is treated: nothing at the end where it would help, the typical
# figure at the other (period_sum). The on-time's and the blanking's sum (ramp_time) takes it at both ends, as it
# did before the least period.
SWITCH_D = 10e-12
# R401's return, modelled in every simulation: R401's own metal from its sense pad 3 to its GNDP pad 4 (about
# 1 mΩ, TRLP-250S008F p. 3), and each sense track from R401 to this sheet at most TRACK (the layout task's limit)
TERMINAL = 1e-3                     # Ω
TRACK = 0.05                        # Ω
GROUND = 50e-3                      # V: GNDP at R401 against GNDP at U302, either sign, the review's figure
VCM_MIN = -0.2                      # V: TLV3201's inputs, SBOS561C p. 6
TPD = {   # (least, most) delays, s
    "tlv3201": (3e-9, 55e-9),       # SBOS561C p. 6: 55 ns most over temperature; no least is given: 3 ns is ASSUMED
    "lvc74": (1.7e-9, 8.2e-9),      # SCES794G p. 7, 3.3 V, to 125 °C: PRE or CLR 1.7-7.9, CLK to Q-bar 2.6-8.2
    "lvc74_q": (2.2e-9, 7.9e-9),    # the same table: CLK to Q
    "lvc74_set": (1.7e-9, 7.9e-9),  # the same table: PRE or CLR to Q or Q-bar
    "lvc11": (1.3e-9, 6.2e-9),      # SCES487J p. 6, 3.3 V, to 125 °C
    "lvc0832": (1.8e-9, 5.9e-9),    # SCES606E p. 6, 3.3 V, to 125 °C
    "lvc04": (0.7e-9, 4.2e-9),      # SCES214AF p. 7, 3.3 V, to 125 °C: 0.7-3.3 into 15 pF, 1-4.2 into 30 or 50 pF
    "tmux": (1e-9, 22e-9),          # SCDS410D p. 7: tTRAN at most 22 ns; no least is given: 1 ns is ASSUMED
    "ucc": (4e-9, 26e-9),           # SLUSBQ0C p. 7: tD1 4-26 ns (VDD 4.5 V; 23 ns at 12 V)
}
# The two least delays above that are assumed and not a datasheet's. The on-time's and the blanking's sums and the
# simulations' least corners take them, as they did before the least period; the floor's sum (period_sum) takes none
# of them, since there a delay that is not there would make the period look longer than it is.
ASSUMED_LEAST = ("tlv3201", "tmux")


def given(k: str, hi: bool) -> float:
    """A part's delay for a sum that may rest only on datasheet figures: the most, or the least where one is given
    and nothing where it is assumed."""
    return TPD[k][hi] if hi or k not in ASSUMED_LEAST else 0.0


# What an SN74LVC1G74 needs at 3.3 V, -40 to 125 °C, s (SCES794G p. 7, timing requirements): the least width of a
# pulse on CLK, or of a low on PRE or CLR; PRE or CLR back high before CLK rises (recovery); D before CLK and after it
LVC74_NEEDS = {"pulse": 2.7e-9, "recovery": 1.2e-9, "setup": 1.3e-9, "hold": 1.2e-9}
# s: the shortest clearing pulse on the RUN latch's CLR-bar (from RUN_OFF, the button or the supervisor) after which
# the least period's logic is sure to be disarmed before RUN can rise again: the RUN latch's CLR-bar to Q-bar, the
# inverter that makes RUN_I and the armed latch's CLR-bar to Q, each at its most, held by
# test_the_cycle_logic_keeps_inside_the_flip_flops_timing. A shorter one may leave a rise of RUN free to start a
# pulse under a gate signal that is already high
RUN_CLEAR_NEEDS = 20.0e-9
MODEL_EDGE = 2.5e-9         # s: what a logic model's output stage adds to its tpd, rounded up (models.inc: 1 ns edge
                            # into 25 Ω and 5 pF), for the simulations' own allowances; it is no datasheet figure


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def ins_of(part) -> set:
    return {part.pins[p] for p in ("1", "3", "6")}


def driver(nl, net: str, mpn: str, pin: str):
    """The part of that MPN whose pin is on the net."""
    found = [p for p in nl.parts.values() if p.mpn.startswith(mpn) and p.pins.get(pin) == nl.name(net)]
    assert len(found) == 1, f"{net}: {[p.ref for p in found]}"
    return found[0]


def comparator(nl, inn: str):
    """The TLV3201 whose IN- (pin 4) is on the net."""
    return driver(nl, inn, "TLV3201", "4")


def switch(nl, d: str):
    """The TMUX1102 whose D (pin 1) is on the net."""
    return driver(nl, d, "TMUX1102", "1")


def resistor(nl, a, b) -> Network:
    """The resistor between two nets, whether one part or several (hw_common.py)."""
    found = Network(nl, a, b)
    assert found.parts, f"no resistor from {a} to {b}"
    return found


def capacitor(nl, a, b):
    found = [p for p in nl.between(a, b) if kind(p) == "C"]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def roles(nl) -> dict:
    """The timing and threshold parts, found by their nets."""
    r = {"pk_top": resistor(nl, "VREF_P", "V_PEAK"), "pk_bot": resistor(nl, "V_PEAK", "ISENSE_RTN"),
         "pk_x": resistor(nl, "V_PEAK", "V_PEAK_SW"), "filt_r": resistor(nl, "ISENSE", "ISENSE_F"),
         "filt_c": Network(nl, "ISENSE_F", "ISENSE_RTN", "C"), "ramp_r": resistor(nl, "VREF_P", "RAMP"),
         "ramp_c": capacitor(nl, "RAMP", "GNDP"), "to_top": resistor(nl, "VREF_P", "V_TIMER"),
         "to_bot": resistor(nl, "V_TIMER", "GNDP"), "to_x": resistor(nl, "V_TIMER", "V_TIMER_SW"),
         "bl_top": resistor(nl, "VREF_P", "V_BLANK"), "bl_bot": resistor(nl, "V_BLANK", "GNDP")}
    try:        # the least period's
        r.update(ramp_s=resistor(nl, "RAMP", "RAMP_SW"), per_top=resistor(nl, "VREF_P", "V_PERIOD"),
                 per_bot=resistor(nl, "V_PERIOD", "GNDP"), per_x=resistor(nl, "V_PERIOD", "V_PERIOD_SW"))
    except KeyError:
        pass    # a sheet without it: the tests that need it say so
    return r


def cycle(nl) -> dict:
    """The least period's parts, found by their nets: GATE_RUN = GATE_SRC and RUN_Q and ARMED; the armed latch, whose
    Q is ARMED, and the inverter that makes RUN_I for it; the cycle flip-flop, whose Q is CYCLE; the emptying latch,
    whose Q-bar is EMPTYING_N; the on flip-flop, whose Q is GATE_ON; the gate that ends the cycle; the period
    comparator; the period level's switch; and the gate that makes GATE_OK, which was GATE_DRV's own before the least
    period. Empty for a sheet that has none of it."""
    try:
        return {"run": driver(nl, "GATE_RUN", "SN74LVC1G11", "4"), "cycle": driver(nl, "CYCLE", "SN74LVC1G74", "5"),
                "ok": driver(nl, "GATE_OK", "SN74LVC1G11", "4"), "armed": driver(nl, "ARMED", "SN74LVC1G74", "5"),
                "run_i": driver(nl, "RUN_I", "SN74LVC1G04", "4"),
                "empty": driver(nl, "EMPTYING_N", "SN74LVC1G74", "3"), "on": driver(nl, "GATE_ON", "SN74LVC1G74", "5"),
                "end": driver(nl, "CYCLE_END_N", "SN74LVC1G0832", "4"),
                "done": driver(nl, "PERIOD_DONE_N", "TLV3201", "1"), "level": switch(nl, "V_PERIOD_SW")}
    except KeyError:
        return {}


def ramp_switch(nl):
    """The switch that empties the ramp: its D is on RAMP through the series resistor, if there is one."""
    return switch(nl, "RAMP_SW" if "ramp_s" in roles(nl) else "RAMP")


def val(part) -> float:
    if isinstance(part, Network):
        return part.value()
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def vos_max(v: float) -> float:
    """The offset over temperature plus the common-mode term at input level v (offset given at VCC/2)."""
    return VOS + abs(1.65 - v) * CMRR


def hyst(s: int) -> float:
    """The TLV3201's hysteresis at a corner: its typical value is no guarantee, so none at the low end."""
    return HYST if s > 0 else 0.0


def inside(limits, lo: float, hi: float) -> bool:
    return (limits[0] is None or limits[0] <= lo) and hi <= limits[1]


def end(r: Network, s: int) -> float:
    """The resistor or capacitor at its most (s = +1) or its least (-1)."""
    return r.most if s > 0 else r.least


def scales(r: Network, s: int) -> dict[str, float]:
    """The same for a simulation: each of its parts and its factor."""
    return {p.ref: 1 + s * spread(p) for p in r.parts}


def parallel(a, b):
    return a * b / (a + b)


# ----------------------------------------------------------------------------------------------- the sums


def peak_sum(nl, slope: float, s: int, test: bool) -> float:
    """The current, A, at which the gate drive ends, by hand: s = +1 every tolerance high, -1 low."""
    r = roles(nl)
    vref = 2.5 * (1 + s * REF)
    top, bot = end(r["pk_top"], -s), end(r["pk_bot"], s)
    if not test:
        bot = parallel(bot, end(r["pk_x"], s) + RON[s > 0])
    vp = vref * bot / (top + bot)
    vth = vp + hyst(s) / 2 + s * vos_max(vp)
    shunt = 0.01 * (1 - s * SHUNT)
    tau = end(r["filt_r"], s) * end(r["filt_c"], s)     # a ramp lags its RC filter by tau
    delay = tau + sum(TPD[k][s > 0] for k in ("tlv3201", "lvc74", "lvc11", "ucc"))
    if cycle(nl):
        delay += TPD["lvc11"][s > 0]        # GATE_OK's gate, before GATE_DRV's
    inductive = L_SHUNT * slope * 1e6 if s < 0 else 0.0      # L di/dt adds to ISENSE, so the trip comes sooner
    return (vth - inductive) / shunt + slope * 1e6 * delay


def rest(r: dict, s: int) -> float:
    """Where the emptied ramp rests, as a share of VREF_P, at its highest (s = +1) or lowest: the switch and the
    resistor in series with it against the ramp's own resistor."""
    empties = RON[s > 0] + (end(r["ramp_s"], s) if "ramp_s" in r else 0)
    return empties / (end(r["ramp_r"], -s) + empties)


def ramp_time(nl, s: int, level_top: str, level_bot: str, x: str | None) -> float:
    """GATE_DRV's width, by hand, when the ramp passes a divider's level ends it: s = +1 the longest, -1 the
    shortest. The ramp charges from where the switch and its series resistor leave it towards VREF_P. With the least
    period the ramp starts as CYCLE rises and the gate rises one flip-flop later (the on flip-flop's CLK to Q), which
    is taken the other way; and the stop latch ends the drive through GATE_OK's gate, then GATE_DRV's, which the rise
    passed too."""
    r = roles(nl)
    tau = end(r["ramp_r"], s) * (val(r["ramp_c"]) * (1 + s * CT) + SWITCH_D)   # the switch's D, typical: both ends
    top, bot = end(r[level_top], -s), end(r[level_bot], s)
    if x:
        bot = parallel(bot, end(r[x], s) + RON[s > 0])
    k = bot / (top + bot)
    level = k + (hyst(s) / 2 + s * vos_max(2.5 * k)) / 2.5     # as a share of VREF_P
    return (tau * math.log((1 - rest(r, -s)) / (1 - level))
            + sum(TPD[k][s > 0] for k in ("tmux", "tlv3201", "lvc74"))
            + (TPD["lvc11"][s > 0] - TPD["lvc74_q"][s < 0] if cycle(nl) else 0))


def period_sum(nl, s: int, test: bool, empty: int | None = None, stray: float = 0.0) -> dict:
    """The time between two accepted rises, by hand, at the cycle flip-flop's clock, by the method of ramp_time.
    s = -1: the least, for a rise accepted the moment the ramp is ready, so that the ramp starts from the blanking
    level itself (it is lower by then: the switch stays on until CYCLE has risen). s = +1: the most, from a ramp at
    rest to where a rise is sure to be accepted. In order: CYCLE rises (CLK to Q) and the switch opens; the ramp
    reaches the period level; the comparator, the gate that ends the cycle, the emptying latch (PRE to Q-bar), the
    cycle flip-flop (CLR to Q) and the switch; the ramp empties to the blanking level through the switch and its
    resistor; the blanking comparator and the emptying latch (CLR to Q-bar); and, for the most, the cycle flip-flop's
    recovery. The switch and the comparators have no least delay in their datasheets, so the least takes none for
    them (given()): the assumed 3 ns and 1 ns of TPD are not in it. Nor does the least take any capacitance on the
    ramp but the capacitor's own, at its least: the switch's D, the comparators' inputs and the layout each add some,
    and none of them has a least figure. So the least is a bound: nothing real makes the period shorter. The most
    takes the switch's typical 10 pF (SWITCH_D) and nothing for the comparators' inputs or the layout, so it is a
    sum, and no bound: stray is what else is on the ramp, F, and stray_left() is how much of it the most can carry
    before READY_BY. empty: the emptying
    parts' own corner, s unless given. Returns the total, its two long parts, the levels as shares of VREF_P (peak:
    where the ramp has got to as the emptying starts), and the time constants of the ramp and of its emptying."""
    r = roles(nl)
    assert "per_top" in r, "the sheet has no period level"
    hi, e = s > 0, s if empty is None else empty
    top, bot = end(r["per_top"], -s), end(r["per_bot"], s)
    if not test:
        bot = parallel(bot, end(r["per_x"], s) + RON[hi])
    k = bot / (top + bot)
    level = k + (hyst(s) / 2 + s * vos_max(2.5 * k)) / 2.5
    # the blanking level as the ramp falls through it: the higher it is, the sooner the ramp is ready
    kb = end(r["bl_bot"], -s) / (end(r["bl_top"], s) + end(r["bl_bot"], -s))
    ready = kb - (hyst(s) / 2 + s * vos_max(2.5 * kb)) / 2.5
    cap = val(r["ramp_c"]) * (1 + s * CT) + (SWITCH_D + stray if hi else 0.0)
    tau = end(r["ramp_r"], s) * cap
    ohms = RON[e > 0] + end(r["ramp_s"], e)
    floor = ohms / (end(r["ramp_r"], -e) + ohms)        # where the emptying ends
    runs = tau * math.log((1 - (floor if hi else ready)) / (1 - level))
    ending = sum(given(k, hi) for k in ("tlv3201", "lvc0832", "lvc74_set", "lvc74_set", "tmux"))
    peak = level + ((1 - level) * ending / tau if hi else 0)    # the ramp runs on while the cycle ends
    empties = ohms * cap * math.log((peak - floor) / (ready - floor))
    total = (sum(given(k, hi) for k in ("lvc74_q", "tmux")) + runs + ending + empties
             + sum(given(k, hi) for k in ("tlv3201", "lvc74_set")) + (LVC74_NEEDS["recovery"] if hi else 0))
    return {"total": total, "runs": runs, "empties": empties, "level": level, "ready": ready, "floor": floor,
            "peak": peak, "tau": tau, "tau_empty": ohms * cap}


def stray_left(nl) -> float:
    """F: what the ramp may carry beyond the switch's typical 10 pF (the comparators' inputs, the layout, a switch
    above its typical) before the most sum, from an accepted rise until the ramp is ready again, reaches READY_BY.
    A figure of the sum, by bisection; no datasheet gives it and nothing limits it."""
    lo, hi = 0.0, 1e-9
    assert period_sum(nl, 1, False, stray=lo)["total"] <= READY_BY < period_sum(nl, 1, False, stray=hi)["total"]
    while hi - lo > 1e-15:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if period_sum(nl, 1, False, stray=mid)["total"] <= READY_BY else (lo, mid)
    return lo


@pytest.mark.parametrize("slope", [SLOWEST, FASTEST])
def test_9a_trip_sums_are_inside_the_window(nl, slope):
    lo, hi = peak_sum(nl, slope, -1, False), peak_sum(nl, slope, 1, False)
    assert inside(TRIP_9A[slope], lo, hi), f"{lo:.3f}-{hi:.3f} A"


@pytest.mark.parametrize("slope", [SLOWEST, FASTEST])
def test_13a_trip_sums_are_inside_the_window(nl, slope):
    lo, hi = peak_sum(nl, slope, -1, True), peak_sum(nl, slope, 1, True)
    assert inside(TRIP_13A[slope], lo, hi), f"{lo:.3f}-{hi:.3f} A"


def test_timer_sums_are_inside_their_windows(nl):
    for x, (least, most) in (("to_x", ON_TIME), (None, TEST_ON_TIME)):
        lo, hi = ramp_time(nl, -1, "to_top", "to_bot", x), ramp_time(nl, 1, "to_top", "to_bot", x)
        assert least <= lo and hi <= most, f"{x}: {lo * 1e6:.3f}-{hi * 1e6:.3f} µs"
    assert ramp_time(nl, -1, "bl_top", "bl_bot", None) >= BLANK_MIN
    # the least period: at least FLOOR between accepted rises; ready again within READY_BY
    for test in (False, True):
        least = period_sum(nl, -1, test)["total"]
        assert least >= FLOOR[test], f"jumper {test}: {least * 1e6:.4f} µs between accepted rises at the least"
    most = period_sum(nl, 1, False)["total"]
    assert most <= READY_BY, f"ready after {most * 1e6:.4f} µs at the most"


def test_the_ceiling_allows_for_the_controllers_oscillator():
    """Firmware's 5.0 µs on the channel controller's own oscillator at its fastest is still CEILING or more, and
    the oscillator is inside the 2% the design allowed for."""
    assert HSI16_FAST <= HSI16_LIMIT, f"{HSI16_FAST * 100:.2f}% fast"
    assert CEILING <= 5.0e-6 / (1 + HSI16_FAST), f"{5.0e-6 / (1 + HSI16_FAST) * 1e6:.4f} µs"
    assert READY_BY < CEILING


def test_the_ceiling_holds_for_the_whole_range_oscillator():
    """With the oscillator at the fast end of DS12288's -40 to 125 °C row (HSI16_FAST_WIDE), firmware's 5.0 µs is a
    little under CEILING, and still no shorter than READY_BY: each rise finds the ramp ready, so the train is not cut
    (simulated in test_a_train_at_the_ceiling_is_never_cut)."""
    assert HSI16_FAST < HSI16_FAST_WIDE
    assert PERIOD_WIDE >= READY_BY, f"{PERIOD_WIDE * 1e6:.4f} µs, {HSI16_FAST_WIDE * 100:.2f}% fast"


# ----------------------------------------------------------------------------------------------- the netlist


def test_references_are_3xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+3\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. Besides those, KiCad reports only what follows from that: U308's
    input fed from GATE_P alone is not driven (the isolator drives it, on the link sheet), nor U327's fed from MID_OK
    and V10_OK (U105 and U106 do, on the inlet sheet), and a port that meets a single pin here is isolated. As on the
    link sheet, KiCad leaves some unconnected ports out (ISENSE's), so the ports it names are checked to be ports, not
    to be all of them. Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(HIER)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert known == sorted([("pin_not_driven", f"/: Symbol {pin} [Input, Line]")
                            for pin in ("U308 Pin 6", "U327 Pin 1", "U327 Pin 3")]
                           + [("isolated_pin_label", f"/: Hierarchical Label '{n}'")
                              for n in ("ISENSE", "GATE_P", "RUN", "OUTPUT_ENABLE_P", "MID_OK", "V10_OK")])


def test_every_trip_signal_has_a_test_point(nl):
    for net in TRIP_NETS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


def test_reference_is_its_own_and_decoupled(nl):
    """REF3425 (SBAS804G p. 4: 1 GND_F, 2 GND_S, 3 EN, 4 IN, 5 OUT_S, 6 OUT_F): on 3V3P, enabled, its output sensed
    at the part and its ground sensed on ISENSE_RTN (p. 19), so that VREF_P is 2.5 V above R401's own return;
    0.1 µF at its input to GNDP and at its output to ISENSE_RTN (pp. 6, 19)."""
    u = nl.one("REF3425")
    assert [u.pins[n] for n in "123456"] == [nl.name(n) for n in ("GNDP", "ISENSE_RTN", "3V3P", "3V3P", "VREF_P",
                                                                   "VREF_P")]
    assert sum(val(p) for p in nl.between("3V3P", "GNDP") if kind(p) == "C") >= DECOUPLING
    assert sum(val(p) for p in nl.between("VREF_P", "ISENSE_RTN") if kind(p) == "C") >= DECOUPLING
    # Ruling AQ: a spare position from the output to GNDP, not fitted, like C302, so the bench can move its return
    c302 = capacitor(nl, "VREF_P", "ISENSE_RTN")
    spare = [p for p in nl.parts.values() if p.dnp and kind(p) == "C"
             and sorted(p.pins.values()) == sorted([nl.name("VREF_P"), nl.name("GNDP")])]
    assert len(spare) == 1 and (spare[0].mpn, spare[0].value) == (c302.mpn, c302.value), [p.ref for p in spare]


def test_every_ic_is_on_3v3p_and_decoupled(nl):
    ics = [p for p in nl.parts.values() if p.ref.startswith("U")]
    vcc = {"TLV3201": "5", "TMUX1102": "5", "SN74LVC1G74": "8", "SN74LVC1G04": "5", "SN74LVC1G11": "5",
           "SN74LVC1G0832": "5", "TPS3809": "3", "REF3425": "4"}
    for u in ics:
        pin = next(v for k, v in vcc.items() if u.mpn.startswith(k))
        assert u.pins[pin] == nl.name("3V3P"), u.ref
    caps = [p for p in nl.between("3V3P", "GNDP") if kind(p) == "C" and val(p) >= DECOUPLING]
    assert len(caps) >= len(ics), f"{len(caps)} capacitors for {len(ics)} parts"


def test_peak_comparator_reads_isense_against_its_own_return(nl):
    """The 9 A comparator sees ISENSE through its filter; its divider, its filter and the reference's ground sense
    and output capacitor return to ISENSE_RTN, which meets GNDP on this sheet through one resistor only, so that
    it carries no loop current worth counting (the simulations below)."""
    u = comparator(nl, "ISENSE_F")
    assert (u.pins["3"], u.pins["1"], u.pins["2"]) == (nl.name("V_PEAK"), nl.name("PEAK_OK"), nl.name("GNDP"))
    r = roles(nl)
    sw = switch(nl, "V_PEAK_SW")
    assert (sw.pins["2"], sw.pins["4"]) == (nl.name("ISENSE_RTN"), nl.name("TEST_FITTED"))
    on_rtn = {ref for ref, _ in nl.net("ISENSE_RTN")}
    tie = [p for p in nl.between("ISENSE_RTN", "GNDP")]
    assert len(tie) == 1 and kind(tie[0]) == "R" and val(tie[0]) > 0
    ref_cap = capacitor(nl, "VREF_P", "ISENSE_RTN")
    filt = [p.ref for p in r["filt_c"].parts if nl.name("ISENSE_RTN") in p.pins.values()]
    assert on_rtn == {*r["pk_bot"].refs, *filt, sw.ref, tie[0].ref, nl.one("REF3425").ref, ref_cap.ref}


def test_gate_drv_needs_run_the_gate_signal_and_both_pulse_latches(nl):
    """RUN here is the RUN latch's own Q, the net RUN_Q (test_a_controller_pin_driven_high_cannot_enable_the_gate).
    GATE_DRV = GATE_OK and GATE_ON and CYCLE, and GATE_OK = GATE_SRC and RUN and PULSE_OK, the gate as it was
    before the least period: the gate signal, RUN and the stop latch each still reach the gate through gates alone, so
    that no flip-flop's state can drive it while one of them is low (as 3V3P rises, say).
    GATE_SRC = GATE_P, or TEST_PULSE while TEST_FITTED, and GATE_RUN = GATE_SRC and RUN and ARMED. ARMED is a latch
    that GATE_SRC low sets and RUN low clears (its clock not used), so that GATE_RUN rises only as GATE_SRC does: when
    RUN comes back under a gate signal that is already high, ARMED is low until that signal has fallen. The latch
    reads RUN as RUN_I, an inverter's copy of it made from the RUN latch's Q-bar: RUN_Q reaches a controller's pin
    through R329, and every LVC pin on it counts against an unpowered 3V3P (tests/test_hw_join.py).
    A rise of GATE_RUN clocks the cycle flip-flop (D high), unless the emptying latch holds it clear;
    CYCLE's rise clocks the on flip-flop (D high), which GATE_RUN low clears: GATE_ON. The emptying latch is set by
    CYCLE_END_N = PERIOD_DONE_N or GATE_ON (the ramp past the period level and the pulse over) and cleared by BLANK_DONE
    low (the ramp emptied). PULSE_OK is the stop latch's Q-bar: preset by the 9 A comparator, clocked by the timer,
    cleared until the blanking ends."""
    g = driver(nl, "GATE_DRV", "SN74LVC1G11", "4")
    assert ins_of(g) == {nl.name(n) for n in ("GATE_OK", "GATE_ON", "CYCLE")}
    c = cycle(nl)
    assert c, "the sheet has no least-period logic"
    assert ins_of(c["ok"]) == {nl.name(n) for n in ("GATE_SRC", "RUN_Q", "PULSE_OK")}
    assert ins_of(c["run"]) == {nl.name(n) for n in ("GATE_SRC", "RUN_Q", "ARMED")}
    clk_d_pre_clr = ("1", "2", "7", "6")
    assert [c["armed"].pins[n] for n in clk_d_pre_clr] == [nl.name(n) for n in ("GNDP", "GNDP", "GATE_SRC", "RUN_I")]
    assert c["run_i"].pins["2"] == driver(nl, "RUN_Q", "SN74LVC1G74", "5").pins["3"] == nl.name("RUN_N")
    assert [c["cycle"].pins[n] for n in clk_d_pre_clr] == [nl.name(n) for n in ("GATE_RUN", "3V3P", "3V3P", "EMPTYING_N")]
    assert [c["on"].pins[n] for n in clk_d_pre_clr] == [nl.name(n) for n in ("CYCLE", "3V3P", "3V3P", "GATE_RUN")]
    assert [c["empty"].pins[n] for n in clk_d_pre_clr] == [nl.name(n) for n in ("GNDP", "GNDP", "CYCLE_END_N",
                                                                               "BLANK_DONE")]
    assert c["end"].pins["6"] == nl.name("GATE_ON")         # Y = A.B + C (SCES606E p. 1)
    assert {c["end"].pins["1"], c["end"].pins["3"]} == {nl.name("PERIOD_DONE_N"), nl.name("3V3P")}
    # the period comparator's output is low once the ramp (IN-) has passed the period level (IN+)
    assert (c["done"].pins["3"], c["done"].pins["4"]) == (nl.name("V_PERIOD"), nl.name("RAMP"))
    assert (c["level"].pins["2"], c["level"].pins["4"]) == (nl.name("GNDP"), nl.name("TEST_FITTED"))
    src = driver(nl, "GATE_SRC", "SN74LVC1G0832", "4")      # Y = A.B + C (SCES606E p. 1)
    assert src.pins["6"] == nl.name("GATE_P")
    assert {src.pins["1"], src.pins["3"]} == {nl.name("TEST_PULSE"), nl.name("TEST_FITTED")}
    stop = driver(nl, "PULSE_OK", "SN74LVC1G74", "3")
    assert [stop.pins[n] for n in ("7", "1", "2", "6")] == [nl.name(n) for n in ("PEAK_OK", "TIMEOUT", "3V3P",
                                                                                 "BLANK_DONE")]
    timer, blank = comparator(nl, "V_TIMER"), comparator(nl, "V_BLANK")
    assert (timer.pins["3"], timer.pins["1"]) == (nl.name("RAMP"), nl.name("TIMEOUT"))
    assert (blank.pins["3"], blank.pins["1"]) == (nl.name("RAMP"), nl.name("BLANK_DONE"))
    ramp = ramp_switch(nl)          # empties the ramp while no cycle runs (on while SEL is low)
    assert (ramp.pins["2"], ramp.pins["4"]) == (nl.name("GNDP"), nl.name("CYCLE"))
    to = switch(nl, "V_TIMER_SW")
    assert (to.pins["2"], to.pins["4"]) == (nl.name("GNDP"), nl.name("TEST_FITTED"))


def test_run_latch_is_set_by_an_edge_and_cleared_by_button_run_off_and_supervisor(nl):
    """RUN_CLR_N = CLR_N and MID_OK and V10_OK, and CLR_N = BUTTON_N and not RUN_OFF and 3V3P's supervisor. V10_OK is
    the 10 V supervisor's, on the inlet sheet (protection gaps design, section 5.2; tests/test_hw_supplies.py)."""
    run = driver(nl, "RUN_Q", "SN74LVC1G74", "5")
    assert [run.pins[n] for n in ("1", "2", "7")] == [nl.name(n) for n in ("RUN_SET", "3V3P", "3V3P")]
    assert run.pins["6"] == nl.name("RUN_CLR_N")
    last = driver(nl, "RUN_CLR_N", "SN74LVC1G11", "4")
    assert ins_of(last) == {nl.name(n) for n in ("CLR_N", "MID_OK", "V10_OK")}
    clr = driver(nl, "CLR_N", "SN74LVC1G11", "4")
    inv = driver(nl, "RUN_OFF", "SN74LVC1G04", "2")
    sup = nl.one("TPS3809")
    assert sup.pins["3"] == nl.name("3V3P")
    assert ins_of(clr) == {nl.name("BUTTON_N"), inv.pins["4"], sup.pins["2"]}
    # OUTPUT_ENABLE_P: RUN and no jumper, as not (Q-bar and 1, or TEST_FITTED). From Q-bar, which goes nowhere else
    # but to the inverter that makes RUN_I for the least period's armed latch, on this sheet too: RUN_Q
    # also reaches a controller's pin, through R329
    oe = driver(nl, "OUTPUT_ENABLE_P", "SN74LVC1G04", "4")
    either = driver(nl, oe.pins["2"], "SN74LVC1G0832", "4")     # Y = A.B + C (SCES606E p. 1)
    assert either.pins["6"] == nl.name("TEST_FITTED")
    assert {either.pins["1"], either.pins["3"]} == {run.pins["3"], nl.name("3V3P")}
    assert {ref for ref, _ in nl.net(run.pins["3"])} == {run.ref, either.ref, cycle(nl)["run_i"].ref}


def test_a_controller_pin_driven_high_cannot_enable_the_gate(nl):
    """RUN's connector pin is a controller's, which firmware may drive by mistake (protection gaps design, section 5.5).
    The net RUN meets one resistor and nothing else; behind it is RUN_Q, the RUN latch's Q, and every gate that reads
    RUN reads it there: U310 for GATE_OK and U319 for GATE_RUN. The latch then outweighs the pin, either way round.
    With the latch clear and the pin at 3.6 V, the most of the controller's supply, what flows is under the 16 mA at
    which Q is still 0.4 V at most (SCES794G p. 7, VCC 3 V; 3V3P is more), under the gates' VIL, 0.8 V (SCES487J p. 4).
    With the latch set and the pin at 0 V, Q is 2.4 V at least at 16 mA (p. 7), over their VIH, 2.0 V. Not covered: 3V3P
    under 3 V, as it rises or falls."""
    ok, run_gate = driver(nl, "GATE_OK", "SN74LVC1G11", "4"), cycle(nl)["run"]
    latch = driver(nl, "RUN_Q", "SN74LVC1G74", "5")
    r = resistor(nl, "RUN_Q", "RUN")
    assert {ref for ref, _ in nl.net("RUN")} == {*r.refs}
    assert {(ref, pin) for ref, pin in nl.net("RUN_Q") if nl.parts[ref].symbol != "Connector:TestPoint"} \
        == {(latch.ref, "5")} | {(p.ref, pin) for p in (ok, run_gate) for pin in ("1", "3", "6")
                                 if p.pins[pin] == nl.name("RUN_Q")} | {(ref, pin) for ref in r.refs
                                 for pin, net in nl.parts[ref].pins.items() if net == nl.name("RUN_Q")}
    assert nl.name("RUN_Q") in ins_of(ok) and nl.name("RUN_Q") in ins_of(run_gate)
    fought = PIN_MAX / r.least
    assert fought <= LVC_Q[0], f"{fought * 1e3:.2f} mA"
    assert LVC_Q[1] < LVC_IN[0] and LVC_Q[2] > LVC_IN[1]


def test_inputs_rest_at_their_safe_level(nl):
    for net, rail in PULLS.items():
        found = [p for p in nl.between(net, rail) if kind(p) == "R"]
        assert len(found) == 1 and val(found[0]) <= PULL_MAX, f"{net}: {[p.ref for p in found]}"


def test_controller_pins_cannot_power_3v3p(nl):
    """With 3V3P at 0 V and the Nucleo on its own USB, every primary controller pin on this sheet or the link sheet
    is taken as high at 3.3 V, or pulled up (pins.csv: TX_P has the loader's pull-up, 25 kΩ at least, DS12288
    p. 128). A pin's paths are followed through any resistor that does not end on 3V3P or GNDP, such as R329 and
    R516, and the resistor is given no credit. Each such pin may meet only a resistor, an LVC pin (it takes 6.5 V
    with VCC at 0 and passes at most 10 µA, Ioff, SCES794G p. 5 and the like) or a TMUX1102 SEL (-0.5 to 6 V
    whatever VDD is, 0.05 µA, SCDS410D pp. 4, 6): nothing else is inside its absolute maximum with its supply at 0.
    Taking every such current as reaching 3V3P, the bleed R317 at its tolerance's high end keeps 3V3P below 0.55 V,
    under the 1.1 V where the supervisor's RESET is no longer driven and no logic works (TPS3809 p. 5; LVC from 1.65
    V)."""
    link = netlist.read(LINK_SHEET)
    primary = {row["signal"] for row in csv.DictReader(PINS.open()) if row["board"] == "primary"}
    current = 0.0
    for sheet in (nl, link):
        rail = sheet.name("3V3P")
        for net in sorted(primary):
            try:
                nets = [sheet.name(net)]
            except KeyError:        # not on this sheet
                continue
            on_net = []             # (the net, a part, its pin)
            for near in nets:       # grows as resistors lead on
                on_net += [(near, *node) for node in sorted(sheet.net(near))]
                for p in (sheet.parts[ref] for ref, _ in sheet.net(near)):
                    if kind(p) == "R":
                        nets += [n for n in p.pins.values() if n not in (*nets, rail, sheet.name("GNDP"))]
            for near, ref, pin in on_net:
                part = sheet.parts[ref]
                if part.symbol == "Connector:TestPoint":
                    continue
                if kind(part) == "R":
                    other = next(v for k, v in part.pins.items() if k != pin)
                    current += 3.3 / (val(part) * (1 - RF)) if other == rail else 0
                elif part.mpn.startswith("SN74LVC"):
                    current += 10e-6
                elif part.mpn.startswith("TMUX1102") and pin == "4":
                    current += 0.05e-6
                else:
                    raise AssertionError(f"{net} meets {ref} pin {pin} ({part.mpn}) on {near}")
    bleed = [p for p in nl.between("3V3P", "GNDP") if kind(p) == "R"]
    assert len(bleed) == 1
    assert current * val(bleed[0]) * (1 + RF) <= 1.1 * 0.5, f"{current * 1e6:.1f} µA"


I_LIMIT = 0.5           # A: the TPS70933's current limit at most (SBVS186H p. 5)
ISO_UVLO = 1.7          # V: ISO7762F, SLLSER1H p. 7: VCC's UVLO, falling, 1.7 V at least; below it on its own
                        # side an output is undetermined (p. 29), and R501 holds GATE_P
RISE_SLOWEST = 15e-6    # s/V: the TPS3809's power-up reset is given for rises this slow or slower (SLVS228D p. 6)
C_STABLE = 47e-6        # F: the TPS70933 is stable with 1.5-47 µF effective (SBVS186H p. 14)
LDO_MAX = 3.4               # V: the TPS70933's output at most, rounded up, for the capacitors' DC bias and charge


def test_3v3p_rises_no_faster_than_the_supervisor_is_given_for(nl):
    """Ruling AP: the TPS70933's largest current limit into the least capacitance on 3V3P (the inlet, trips_input
    and link sheets) gives a rise of 15 µs/V or slower, inside the TPS3809's power-up reset. The most capacitance
    stays within what the TPS70933 is stable with. Each part at its own least and most (hw_common.ceramic)."""
    least = most = 0.0
    for sheet in (nl, netlist.read(LINK_SHEET), netlist.read(INLET_SHEET)):
        for p in sheet.parts.values():
            if kind(p) == "C" and not p.dnp and sheet.name("3V3P") in p.pins.values():
                assert sorted(p.pins.values()) == sorted([sheet.name("3V3P"), sheet.name("GNDP")]), p.ref
                lo, hi = ceramic(p, LDO_MAX)
                least, most = least + val(p) * lo, most + val(p) * hi
    sim.note("3v3p_least", least)
    sim.note("3v3p_most", most)
    assert least / I_LIMIT >= RISE_SLOWEST, f"{least * 1e6:.2f} µF: {least / I_LIMIT * 1e6:.1f} µs/V"
    assert most <= C_STABLE, f"{most * 1e6:.1f} µF"


# ----------------------------------------------------------------------------------------------- simulations


def corner(nl, block: str, s: int, empty: int | None = None, test: bool = False) -> dict:
    """Params and scale factors for one block's corner: s = +1 high (later, longer), -1 low. The block "cycle" is the
    least period's: -1 the least time between accepted rises, +1 the most until the ramp is ready again, as
    period_sum takes them; empty is the corner of the parts that empty the ramp, s unless given, and test says whether
    the jumper is fitted."""
    r = roles(nl)
    c = cycle(nl)
    hi = s > 0
    stop = driver(nl, "PULSE_OK", "SN74LVC1G74", "3")
    gate = driver(nl, "GATE_DRV", "SN74LVC1G11", "4")
    params = {stop.ref: f"tpd={TPD['lvc74'][hi]}", gate.ref: f"tpd={TPD['lvc11'][hi]}"}
    if c:
        # GATE_DRV's width runs from the on flip-flop's answer to CYCLE, and the ramp from CYCLE itself: where a
        # width is measured against the ramp, that flip-flop is taken the other way
        on = hi if block in ("peak", "cycle") else not hi
        params.update({c["run"].ref: f"tpd={TPD['lvc11'][hi]}", c["cycle"].ref: f"tpd={TPD['lvc74_q'][hi]}",
                       c["ok"].ref: f"tpd={TPD['lvc11'][hi]}", c["armed"].ref: f"tpd={TPD['lvc74_set'][hi]}",
                       c["run_i"].ref: f"tpd={TPD['lvc04'][hi]}",
                       c["empty"].ref: f"tpd={TPD['lvc74_set'][hi]}", c["on"].ref: f"tpd={TPD['lvc74_q'][on]}",
                       c["end"].ref: f"tpd={TPD['lvc0832'][hi]}"})
    scale = {}
    if block == "cycle":
        assert c, "the sheet has no least-period logic"
        e = s if empty is None else empty
        k = val(r["per_bot"]) if test else parallel(val(r["per_bot"]), val(r["per_x"]))
        k = k / (val(r["per_top"]) + k)
        kb = val(r["bl_bot"]) / (val(r["bl_top"]) + val(r["bl_bot"]))
        # the period comparator's output falls when the ramp, on IN-, passes IN+ less vos, plus half the hysteresis
        params[c["done"].ref] = f"vos={-s * vos_max(2.5 * k)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        # the blanking comparator's output falls when the ramp, on IN+, falls to IN- plus vos, less half the hysteresis
        params[comparator(nl, "V_BLANK").ref] = f"vos={-s * vos_max(2.5 * kb)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        params[ramp_switch(nl).ref] = f"ron={RON[e > 0]} tt={TPD['tmux'][hi]}"
        params[c["level"].ref] = f"ron={RON[hi]}"
        params[driver(nl, "GATE_SRC", "SN74LVC1G0832", "4").ref] = f"tpd={TPD['lvc0832'][hi]}"
        scale = {**scales(r["ramp_r"], s), r["ramp_c"].ref: 1 + s * CT, **scales(r["ramp_s"], e),
                 **scales(r["per_top"], -s), **scales(r["per_bot"], s), **scales(r["per_x"], s),
                 **scales(r["bl_top"], s), **scales(r["bl_bot"], -s)}
    elif block == "peak":
        vp = 2.5 * parallel(val(r["pk_bot"]), val(r["pk_x"])) / (val(r["pk_top"]) + parallel(val(r["pk_bot"]),
                                                                                         val(r["pk_x"])))
        # the output falls when IN- passes IN+ less vos plus half the hysteresis
        params[comparator(nl, "ISENSE_F").ref] = f"vos={-s * vos_max(vp)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        params[nl.one("REF3425").ref] = f"vref={2.5 * (1 + s * REF)}"
        params[switch(nl, "V_PEAK_SW").ref] = f"ron={RON[hi]}"
        scale = {**scales(r["pk_top"], -s), **scales(r["pk_bot"], s), **scales(r["pk_x"], s),
                 **scales(r["filt_r"], s), **scales(r["filt_c"], s)}
    else:
        top, bot, cmp_net = ("to_top", "to_bot", "V_TIMER") if block == "timer" else ("bl_top", "bl_bot", "V_BLANK")
        k = val(r[bot]) / (val(r[top]) + val(r[bot]))
        # the output rises when IN+ passes IN- plus vos and half the hysteresis
        params[comparator(nl, cmp_net).ref] = f"vos={s * vos_max(2.5 * k)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        params[ramp_switch(nl).ref] = f"ron={RON[not hi]} tt={TPD['tmux'][hi]}"
        params[switch(nl, "V_TIMER_SW").ref] = f"ron={RON[hi]}"
        scale = {**scales(r["ramp_r"], s), r["ramp_c"].ref: 1 + s * CT, **scales(r[top], -s),
                 **scales(r[bot], s), **scales(r["to_x"], s),
                 **(scales(r["ramp_s"], -s) if "ramp_s" in r else {})}      # the ramp rests highest at the low corner
    return {"params": params, "scale": scale}


def with_params(c: dict | None, more: dict) -> dict:
    """The corner with more parameters for some parts, added to those it sets for them."""
    c = c or {"params": {}, "scale": {}}
    return {"params": {**c["params"], **{ref: f"{c['params'].get(ref, '')} {text}".strip() for ref, text in more.items()}},
            "scale": c["scale"]}


# SN74LVC3G17, SCES470F p. 5, VCC 3 V: (rising, falling) thresholds, V, that make a low on the filter reach MID_OK soonest
# and last longest (-1), as the model has them (0), and latest (+1)
SCHMITT = {-1: (1.87, 1.14), 0: None, 1: (1.5, 0.84)}


def inlet_path(sheet, s: int) -> list[str]:
    """The inlet's drawn way from MID_OVER_N to MID_OK, its supply v3p: the pull-up, the filter and the Schmitt buffer.
    s: the filter's time constant at its shortest and the buffer's falling threshold at its highest (-1), nominal, or
    the longest and the lowest (+1)."""
    r, c, buf, a, y = mid_filter(sheet)
    pull = resistor(sheet, "3V3P", "MID_OVER_N")
    ohms, farads = (r.value(), c.value()) if s == 0 else (end(r, s), end(c, s))
    text = "" if s == 0 else " vtp={:.4f} vtn={:.4f}".format(*(v / 3.3 for v in SCHMITT[s]))
    pins = {"4": "0", "8": "v3p", a: "mid_f", y: "mid_ok"}
    nodes = [pins.get(n, "0" if n in hw_common.SCHMITT_GATES else f"buf_{n}") for n in "12345678"]
    return [f"Rin_pull v3p mid_over_n {pull.value()}", f"Rin_f mid_over_n mid_f {ohms!r}", f"Cin_f mid_f 0 {farads!r}",
            f"Xin_buf {' '.join(nodes)} SN74LVC3G17{text}"]


def supervisor_path(sheet, params: str = "") -> list[str]:
    """The inlet's drawn way from 10V, the node v10, to V10_OK: the divider with its capacitor, and the supervisor."""
    sup = supervisor_10v(sheet)
    tap = sheet.on(sup, "VCC")
    top, bottom, c = (Network(sheet, *ends) for ends in (("10V", tap), (tap, "GNDP"), (tap, "GNDP", "C")))
    assert {k: sup.pins[k] for k in "12"} == {"1": sheet.name("GNDP"), "2": sheet.name("V10_OK")}
    return [f"Rin_top v10 v10_s {top.value()}", f"Rin_bottom v10_s 0 {bottom.value()}", f"Cin_s v10_s 0 {c.value()!r}",
            f"Xin_sup 0 v10_ok v10_s TPS3809 {params}"]


def supervisor_10v(nl):
    """The supervisor that makes V10_OK, read from the inlet's netlist or the module's."""
    (sup,) = [p for p in nl.parts.values() if p.mpn.startswith("TPS3809K33") and p.pins["2"] == nl.name("V10_OK")]
    return sup


def simulate(nl, measures: str, stop: str, supply="3.3", drives=None, isense="0", shunt=0.01, extra="", c=None,
             params=None, tmax="1n", ground="0", rtn_track=TRACK, inductive="0", through_inlet=None,
             filter_end: int = 0, v10: tuple | None = None) -> sim.Result:
    """drives: a port to a source's wave, through DRIVE_OHMS; isense: the primary current, A, as an expression of
    time. c: a corner from corner(). ground: GNDP at R401's pad 4 against this sheet's GNDP, a source's wave;
    rtn_track: the ISENSE_RTN track's resistance. inductive: R401's L di/dt, V, as an expression of time. MID_OK
    follows 3V3P, as the inlet's buffer does while MID is under the watcher's level, unless drives has it; or, with
    through_inlet (the inlet's netlist or the module's), it comes from MID_OVER_N through inlet_path(). V10_OK follows
    3V3P too, as the 10 V supervisor does with 10V in its range; or, with v10 (the inlet's netlist, 10V as a source's
    wave, the supervisor's parameters, and a ripple on 10V, another wave), it comes from 10V through
    supervisor_path()."""
    c = c or {"params": {}, "scale": {}}
    text = spice.subckt(nl, "trips_input", PORTS, {**c["params"], **(params or {})})

    def fix(m):
        return f"{m[1]}{float(m[3]) * c['scale'][m[2]]!r}" if m[2] in c["scale"] else m[0]
    text = re.sub(r"^([RC]_(\w+) \S+ \S+ )(\S+)$", fix, text, flags=re.M)
    nodes = {"3V3P": "v3p", "GNDP": "0"}
    lines = [f"X1 {' '.join(nodes.get(p, p.lower()) for p in PORTS)} trips_input", f"V3p v3p 0 {supply}",
             f"Bsh r401_2 r401_3 V={shunt}*({isense})+({inductive})", f"Rterm r401_3 r401_4 {TERMINAL}",
             f"Vgnd r401_4 0 {ground}",
             f"Rtrack_s r401_2 isense {TRACK}", f"Rtrack_r r401_3 isense_rtn {rtn_track}"]
    for net, wave in (drives or {}).items():
        lines += [f"Vd_{net} d_{net.lower()} 0 {wave}", f"Rd_{net} d_{net.lower()} {net.lower()} {DRIVE_OHMS}"]
    if through_inlet:
        lines += inlet_path(through_inlet, filter_end)
    elif "MID_OK" not in (drives or {}):
        lines.append(f"Rmid_ok v3p mid_ok {DRIVE_OHMS}")
    if v10:
        sheet, wave, given_, ripple = v10
        lines += [f"V10 v10 v10_r {wave}", f"V10r v10_r 0 {ripple}", *supervisor_path(sheet, given_)]
    elif "V10_OK" not in (drives or {}):
        lines.append(f"Rv10_ok v3p v10_ok {DRIVE_OHMS}")
    lines += [f"Rl_{n} {n.lower()} 0 1e9" for n in ("GATE_DRV", "RUN", "OUTPUT_ENABLE_P")]
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines + [extra]),
                                   "step": "1n", "stop": f"{stop} 0 {tmax}", "measures": measures})


def run(nl, measures: str, stop: str, **kw) -> dict:
    """simulate()'s measurements."""
    return simulate(nl, measures, stop, **kw).meas


def v(nl, net: str) -> str:
    """The voltage of a port, or of one of the sheet's own nets, as the simulation names it."""
    return f"v({net.lower()})" if net in PORTS else f"v({node(nl, net)})"


def trace(nl, nets: list[str], stop: str, **kw) -> dict:
    """The waves of the nets over the whole of simulate()'s run, and "time"."""
    names = {net: v(nl, net) for net in nets}
    waves = simulate(nl, "set wr_vecnames\nset wr_singlescale\nwrdata waves.txt " + " ".join(names.values()), stop,
                     **kw).waves
    return {"time": waves["time"], **{net: waves[name] for net, name in names.items()}}


def edges(w: dict, net: str, level=1.65) -> tuple[list[float], list[float]]:
    """When the net's wave rises through the level, and when it falls through it, s."""
    t, x = w["time"], w[net]
    above = x >= level
    at = np.nonzero(above[1:] != above[:-1])[0]
    when = t[at] + (level - x[at]) / (x[at + 1] - x[at]) * (t[at + 1] - t[at])
    return [float(a) for a, i in zip(when, at) if above[i + 1]], [float(a) for a, i in zip(when, at) if not above[i + 1]]


T0 = 1e-6                                   # s: the gate signal rises here
SET = "PWL(0 0 0.2u 0 0.202u 3.3 0.5u 3.3 0.502u 0)"     # RUN_SET: one rising edge, before T0
GATE = f"PWL(0 0 {T0} 0 {T0 + 2e-9} 3.3)"                # held high: only the trips end the drive
DRV = "meas tran t_on when v(gate_drv)=1.65 rise=1\nmeas tran t_off when v(gate_drv)=1.65 fall=1"


def gate_rise(nl, hi: bool) -> float:
    """From GATE_P's rise to GATE_DRV's, s, least or most: the gates and flip-flops on the way (GATE_SRC's gate, and
    with the least period GATE_RUN's, the cycle and on flip-flops; GATE_DRV's gate), each with what its model's
    output adds at the most."""
    path = ["lvc0832", "lvc11"] + (["lvc11", "lvc74_q", "lvc74_q"] if cycle(nl) else [])
    return sum(TPD[k][hi] + (MODEL_EDGE if hi else 0) for k in path)


def current(at: float, slope: float) -> str:
    """The primary current, A: from the gate's rise, reaching `at` 1 µs later, rising at slope A/µs."""
    return f"(time>{T0})*max(0,{at}+{slope * 1e6}*(time-{T0 + 1e-6}))*min(max((time-{T0})/1n,0),1)"


def ends(nl, slope: float, s: int, test: bool) -> float:
    """The simulated current, A, at which the gate drive ends; the low end with R401's 1 nH, the high end without."""
    start = START_13A if test else START_9A
    inductive = f"(time>{T0 + 2e-9})*{L_SHUNT * slope * 1e6}" if s < 0 else "0"
    m = run(nl, DRV, "14u" if test else "7u", drives={"RUN_SET": SET, "GATE_P": GATE, "RUN_OFF": "0",
                                                     "TEST_FITTED": "3.3" if test else "0"},
            isense=current(start, slope), shunt=0.01 * (1 - s * SHUNT), c=corner(nl, "peak", s),
            inductive=inductive)
    assert T0 < m["t_on"] < T0 + max(30e-9, gate_rise(nl, True))
    return start + slope * 1e6 * (m["t_off"] - T0 - 1e-6) + slope * 1e6 * TPD["ucc"][s > 0]


@pytest.mark.parametrize("slope", [SLOWEST, FASTEST])
def test_9a_trip_at_the_worst_case(nl, slope):
    lo, hi = ends(nl, slope, -1, False), ends(nl, slope, 1, False)
    assert inside(TRIP_9A[slope], lo, hi), f"{lo:.3f}-{hi:.3f} A"


def node(nl, net: str) -> str:
    """The node of one of the sheet's own nets inside X1."""
    return "x1.n_" + re.sub(r"\W", "_", nl.name(net).replace("+", "p").replace("-", "m"), flags=re.ASCII).lower()


def trip(nl, slope: float, ground="0", rtn_track=TRACK, c=None, shunt=0.01) -> tuple[float, float]:
    """The current, A, at which the gate drive ends, and the lowest either input of the 9 A comparator reaches."""
    start = START_9A
    lows = "\n".join(f"meas tran low_{i} min v({node(nl, n)}) from={T0} to=7u"
                     for i, n in enumerate(("V_PEAK", "ISENSE_F")))
    m = run(nl, DRV + "\n" + lows, "7u", drives={"RUN_SET": SET, "GATE_P": GATE, "RUN_OFF": "0", "TEST_FITTED": "0"},
            isense=current(start, slope), shunt=shunt, ground=ground, rtn_track=rtn_track, c=c)
    return start + slope * 1e6 * (m["t_off"] - T0 - 1e-6), min(m["low_0"], m["low_1"])


@pytest.mark.parametrize("slope", [SLOWEST, FASTEST])
@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("step", [False, True])
def test_9a_trip_does_not_move_with_gndp_between_r401_and_u302(nl, slope, sign, step):
    """GNDP at R401's pad 4 is 50 mV above or below this sheet's GNDP: from the start, or as a step while the
    current rises, when it passes 8 A. The trip moves by less than 0.05 A, and the comparator's inputs stay in
    its common-mode range."""
    base, _ = trip(nl, slope)
    if step:
        at = T0 + 1e-6 + (8.0 - START_9A) / slope * 1e-6
        wave = f"PWL(0 0 {at} 0 {at + 1e-9} {sign * GROUND})"
    else:
        wave = f"{sign * GROUND}"
    moved, low = trip(nl, slope, wave)
    assert abs(moved - base) < 0.05, f"{base:.3f} A, {moved:.3f} A with {sign * GROUND * 1e3:+.0f} mV"
    assert low >= VCM_MIN, f"{low:.3f} V"


def test_9a_trip_with_the_isense_rtn_track_open(nl):
    """The ISENSE_RTN track open: the comparator then reads ISENSE against GNDP at this sheet, through the one
    resistor. At nominal it trips within 0.05 A of the drawn trip; with every tolerance high at 5 A/µs it is
    still inside the window."""
    base, _ = trip(nl, SLOWEST)
    opened, _ = trip(nl, SLOWEST, rtn_track=1e9)
    assert abs(opened - base) < 0.05, f"{base:.3f} A, {opened:.3f} A open"
    hi, _ = trip(nl, FASTEST, rtn_track=1e9, c=corner(nl, "peak", 1), shunt=0.01 * (1 - SHUNT))
    assert hi + FASTEST * 1e6 * TPD["ucc"][1] <= TRIP_9A[FASTEST][1], f"{hi:.3f} A"


@pytest.mark.parametrize("slope", [SLOWEST, FASTEST])
def test_13a_trip_with_the_test_jumper(nl, slope):
    lo, hi = ends(nl, slope, -1, True), ends(nl, slope, 1, True)
    assert inside(TRIP_13A[slope], lo, hi), f"{lo:.3f}-{hi:.3f} A"


def step(sign: int, at: float) -> str:
    """GNDP at R401's pad 4 against this sheet's GNDP: a 50 mV step of that sign at that time."""
    return f"PWL(0 0 {at} 0 {at + 1e-9} {sign * GROUND})"


def grounds(*steps) -> list[str]:
    """GNDP at R401's pad 4 against this sheet's GNDP for a low corner: none, 50 mV of either sign throughout, and a
    50 mV step for each (sign, time) given, the worst found by scanning the step's time."""
    return ["0", f"{-GROUND}", f"{GROUND}"] + [step(sign, at) for sign, at in steps]


# The worst steps, (sign, s). The blanking's level follows VREF_P at once, so its worst step is just before its end
# (scanned in 1 ns steps). The on-time's and the period's levels have a capacitor that makes them follow VREF_P about
# as the ramp does, so a step moves them by little, and most early in the ramp (+50 mV) or two thirds through it
# (-50 mV): scanned in 0.3 µs steps (0.6 µs with the jumper), and at 5, 20, 60 and 150 ns.
BLANK_STEP = [(-1, T0 + 168e-9)]
ON_TIME_STEP = {False: [(-1, T0 + 3.1e-6), (1, T0 + 5e-9)], True: [(-1, T0 + 6.6e-6), (1, T0 + 5e-9)]}


@pytest.mark.parametrize("ground", grounds(*BLANK_STEP))
def test_9a_trip_acts_no_sooner_than_150_ns_after_the_gate_rises(nl, ground):
    """20 A already flowing at turn-on, every tolerance at its shortest, with or without the ground offset: the
    drive lasts 150 ns or more."""
    m = run(nl, DRV, "3u", drives={"RUN_SET": SET, "GATE_P": GATE, "RUN_OFF": "0", "TEST_FITTED": "0"},
            isense="20", c=corner(nl, "blank", -1), ground=ground)
    assert m["t_off"] - m["t_on"] >= BLANK_MIN, f"{(m['t_off'] - m['t_on']) * 1e9:.1f} ns"


@pytest.mark.parametrize("test,limits", [(False, ON_TIME), (True, TEST_ON_TIME)])
def test_on_time_limit(nl, test, limits):
    """The gate signal held high with no current: the drive ends at 4.3-4.9 µs, or 10 µs ± 8% with the jumper.
    The low corner also with the ground offset."""
    cases = [(-1, g) for g in grounds(*ON_TIME_STEP[test])] + [(1, "0")]
    widths = []
    for s, ground in cases:
        m = run(nl, DRV, "14u", drives={"RUN_SET": SET, "GATE_P": GATE, "RUN_OFF": "0",
                                        "TEST_FITTED": "3.3" if test else "0"}, c=corner(nl, "timer", s),
                ground=ground)
        widths.append(m["t_off"] - m["t_on"])
    assert limits[0] <= min(widths[:-1]) and widths[-1] <= limits[1], [f"{w * 1e6:.4f}" for w in widths]


def test_gate_drv_is_low_unless_run_and_the_gate_signal(nl):
    """1-2 µs: the gate signal without RUN. 3 µs: RUN set. 5-6 µs: both, so the drive passes. 7 µs: RUN_OFF.
    8-9 µs: the gate signal again."""
    gate = "PWL(0 0 1u 0 1.002u 3.3 2u 3.3 2.002u 0 5u 0 5.002u 3.3 6u 3.3 6.002u 0 8u 0 8.002u 3.3 9u 3.3 9.002u 0)"
    m = run(nl, "meas tran a max v(gate_drv) from=0 to=4.9u\nmeas tran b max v(gate_drv) from=5.1u to=5.9u\n"
                "meas tran c max v(gate_drv) from=6.1u to=10u\nmeas tran run_after max v(run) from=7.1u to=10u",
            "10u", drives={"RUN_SET": "PWL(0 0 3u 0 3.002u 3.3)", "GATE_P": gate,
                           "RUN_OFF": "PWL(0 0 7u 0 7.002u 3.3)", "TEST_FITTED": "0"})
    assert m["a"] < LOW and m["b"] > 3.0 and m["c"] < LOW and m["run_after"] < LOW


@pytest.mark.parametrize("fitted", [True, False])
def test_test_pulse_reaches_gate_drv_only_with_the_jumper(nl, fitted):
    m = run(nl, "meas tran pulse max v(gate_drv) from=1.1u to=2.9u\nmeas tran oe avg v(output_enable_p) from=1u to=3u",
            "4u", drives={"RUN_SET": SET, "GATE_P": "0", "RUN_OFF": "0", "TEST_FITTED": "3.3" if fitted else "0",
                          "TEST_PULSE": "PWL(0 0 1u 0 1.002u 3.3 3u 3.3 3.002u 0)"})
    if fitted:
        assert m["pulse"] > 3.0 and m["oe"] < LOW
    else:
        assert m["pulse"] < LOW and m["oe"] > 3.0


def test_output_enable_p_follows_run(nl):
    m = run(nl, "meas tran before max v(output_enable_p) from=0 to=0.19u\nmeas tran after min v(output_enable_p) "
                "from=0.3u to=1u", "1u", drives={"RUN_SET": SET, "RUN_OFF": "0", "TEST_FITTED": "0"})
    assert m["before"] < LOW and m["after"] > 3.0


@pytest.mark.parametrize("rise", [1e-6, 17e-6, 3.3 * RISE_SLOWEST, 10e-3, 1.0])
@pytest.mark.parametrize("held", [0.0, 3.3])
def test_run_latch_is_cleared_after_3v3p_rises(nl, rise, held):
    """3V3P rises from 0 to 3.3 V; the latch starts set, and so do the cycle and on flip-flops; RUN_OFF low and
    RUN_SET held at 0 or 3.3 V by the Nucleo on its own supply; the button not pressed. RUN is low from the end of
    the rise until well after the supervisor lets go (120-280 ms, TPS3809 p. 6). The gate signal is taken low until
    3V3P reaches the isolator's UVLO, 1.7 V at the least: 3V3P is the output's own supply, so below that the datasheet leaves the output undetermined (ISO7762F,
    SLLSER1H pp. 7, 29), and R501 (100 kOhm to GNDP, link sheet) holds it low; from there it follows 3V3P, as an
    undetermined or wrongly driven output may. GATE_DRV stays low from the start of the rise
    to the end.
    Inside the datasheets (the TPS3809's 15 µs/V or slower, SLVS228D p. 6 note 1): 49.5 µs, the fastest that
    test_3v3p_rises_no_faster_than_the_supervisor_is_given_for allows (the netlists give 130 µs at the least), 10 ms
    and 1 s. Margin cases beyond the TPS3809's datasheet, where its reset is not given: 17 µs (the least
    capacitance before C319 and C320) and 1 µs."""
    end = 10e-6 + rise
    supply = f"PWL(0 0 10u 0 {end} 3.3)"
    awake = 10e-6 + rise * ISO_UVLO / 3.3
    gate = f"PWL(0 0 {awake} 0 {awake + 1e-9} {ISO_UVLO} {end} 3.3)"
    m = run(nl, f"meas tran run max v(run) from={end + 1e-6} to={end + 0.35}\n"
                f"meas tran drv max v(gate_drv) from=0 to={end + 0.35}", f"{end + 0.35}",
            supply=supply, drives={"RUN_SET": str(held), "RUN_OFF": "0", "TEST_FITTED": "0", "GATE_P": gate},
            params={p.ref: "q0=1" for p in (driver(nl, "RUN_Q", "SN74LVC1G74", "5"), cycle(nl).get("cycle"),
                                            cycle(nl).get("on")) if p}, tmax=f"{max(rise / 200, 1e-6)}")
    assert m["run"] < LOW
    assert m["drv"] < LOW, f"GATE_DRV reached {m['drv']:.3f} V during the rise"


def test_run_latch_is_cleared_by_a_sag_to_2v(nl):
    """Set at 0.2 µs; 3V3P falls to 2 V over 10 µs at 20 µs, stays 100 µs and returns."""
    m = run(nl, "meas tran set_ min v(run) from=1u to=19u\nmeas tran run max v(run) from=145u to=0.4",
            "0.4", supply="PWL(0 3.3 20u 3.3 30u 2 130u 2 140u 3.3)",
            drives={"RUN_SET": SET, "RUN_OFF": "0", "TEST_FITTED": "0"}, tmax="1u")
    assert m["set_"] > 3.0 and m["run"] < LOW


def test_button_clears_run_with_run_set_held_high(nl):
    """RUN_SET rises at 1 µs and stays high; the button pulls BUTTON_N low from 5 to 15 µs."""
    extra = "Sb button_n 0 cb 0 swb\nVcb cb 0 PWL(0 0 5u 0 5.01u 1 15u 1 15.01u 0)\n.model swb sw vt=0.5 ron=10 roff=1e9"
    m = run(nl, "meas tran set_ min v(run) from=2u to=4.9u\nmeas tran run max v(run) from=6u to=30u", "30u",
            drives={"RUN_SET": "PWL(0 0 1u 0 1.002u 3.3)", "RUN_OFF": "0", "TEST_FITTED": "0"}, extra=extra)
    assert m["set_"] > 3.0 and m["run"] < LOW


# ------------------------------------------------------ RUN cleared by the MID watcher (protection gaps design, 5.2 and 6)
# The inlet's filter and buffer are in these runs, as drawn


@pytest.fixture(scope="module")
def inlet():
    return netlist.read(INLET_SHEET)


def low(start: float, seconds: float) -> str:
    """MID_OVER_N: low for this long from start, s, high otherwise."""
    return f"PWL(0 3.3 {start!r} 3.3 {start + 5e-9!r} 0 {start + seconds!r} 0 {start + seconds + 5e-9!r} 3.3)"


def test_mid_over_clears_run_until_a_new_edge(nl, inlet):
    """RUN_SET rises at 0.2 µs and stays high. MID_OVER_N is low from 5 to 15 µs: RUN falls and stays low after it, though
    RUN_SET is still high. RUN_SET falls at 25 µs and rises at 30 µs: RUN is set."""
    w = trace(nl, ["RUN", "MID_OK"], "35u", through_inlet=inlet, drives={
        "RUN_SET": "PWL(0 0 0.2u 0 0.202u 3.3 25u 3.3 25.002u 0 30u 0 30.002u 3.3)", "RUN_OFF": "0", "TEST_FITTED": "0",
        "MID_OVER_N": low(5e-6, 10e-6)})
    up, down = edges(w, "RUN")
    assert len(up) == 2 and len(down) == 1, (up, down)
    assert 5e-6 < down[0] < 7.5e-6 and 30e-6 < up[1] < 30.1e-6, (up, down)
    assert 15e-6 < edges(w, "MID_OK")[0][-1] < 17.5e-6


@pytest.mark.parametrize("s", [-1, 1], ids=["quickest", "slowest"])
def test_a_spike_shorter_than_the_filter_cannot_clear_run(nl, inlet, s):
    """A low on MID_OVER_N of a third of the filter's shortest time constant leaves RUN set, and one of three times its
    longest clears it, with the filter and the buffer's thresholds at either end."""
    r, c, *_ = mid_filter(inlet)
    short, long = end(r, -1) * end(c, -1) / 3, 3 * end(r, 1) * end(c, 1)
    assert 0.8e-6 <= 3 * short and long / 3 <= 1.2e-6, "a filter of about 1 µs"
    w = trace(nl, ["RUN"], "20u", through_inlet=inlet, filter_end=s, drives={
        "RUN_SET": SET, "RUN_OFF": "0", "TEST_FITTED": "0",
        "MID_OVER_N": f"PWL(0 3.3 3u 3.3 3.005u 0 {3e-6 + short!r} 0 {3.005e-6 + short!r} 3.3 10u 3.3 10.005u 0 "
                      f"{10e-6 + long!r} 0 {10.005e-6 + long!r} 3.3)"})
    up, down = edges(w, "RUN")
    assert len(up) == 1 and len(down) == 1 and 10e-6 < down[0] < 10.1e-6 + long, (up, down)


def test_mid_over_held_low_refuses_run_set(nl, inlet):
    """MID_OVER_N low throughout: three rising edges of RUN_SET do nothing."""
    m = run(nl, "meas tran run max v(run) from=6u to=30u", "30u", through_inlet=inlet, drives={
        "RUN_SET": "PULSE(0 3.3 8u 2n 2n 3u 7u)", "RUN_OFF": "0", "TEST_FITTED": "0", "MID_OVER_N": "0"})
    assert m["run"] < LOW


def test_only_a_rising_edge_of_run_set_sets_run(nl):
    """RUN_SET high from the start: RUN stays low. It falls at 5 µs and rises at 10 µs: RUN goes high."""
    m = run(nl, "meas tran held max v(run) from=0 to=9.9u\nmeas tran edge min v(run) from=10.1u to=12u", "12u",
            drives={"RUN_SET": "PWL(0 3.3 5u 3.3 5.002u 0 10u 0 10.002u 3.3)", "RUN_OFF": "0", "TEST_FITTED": "0"})
    assert m["held"] < LOW and m["edge"] > 3.0


# ------------------------------------------------------ how often the gate may pulse (protection gaps design, 5.1)
# 20 A held in R401, past the 9 A trip, while GATE_P pulses. At firmware's 200 kHz the blanking ends each pulse early.
# A pulse shorter than the blanking is never cut, so the rate is limited instead: the ramp runs on from an accepted
# rise until it has passed the period level, and no rise is accepted until it has been emptied.
HELD = "20"                         # A
PERIOD = 5e-6                       # s: firmware's 200 kHz
FIRMWARE_ON = 4.25e-6               # s: its longest pulse
TRAINS = [(150e-9, 150e-9), (180e-9, 140e-9)]   # s on, s off: on-times shorter than the blanking


def pulses(*spans) -> str:
    """A wave that is 3.3 V from each span's start to its end, s, with 2 ns edges."""
    points = ["0 0"]
    for a, b in spans:
        points += [f"{a!r} 0", f"{a + 2e-9!r} 3.3", f"{b!r} 3.3", f"{b + 2e-9!r} 0"]
    return f"PWL({' '.join(points)})"


def train(on: float, off: float) -> str:
    """A wave that is high for on and low for off, from T0."""
    return f"PULSE(0 3.3 {T0} 2n 2n {on - 2e-9} {on + off})"


def gate(wave: str, test=False) -> dict:
    """The drives for a gate signal: on GATE_P, or with the jumper on TEST_PULSE; RUN set before T0."""
    return {"RUN_SET": SET, "RUN_OFF": "0", "TEST_FITTED": "3.3" if test else "0",
            "GATE_P": "0" if test else wave, **({"TEST_PULSE": wave} if test else {})}


def train_duty(nl, on: float, off: float, s: int, span: float) -> tuple[float, float]:
    """GATE_DRV's duty over whole periods of its own, from its second rise to its last within span of T0, for a GATE_P
    train with 20 A held; and PULSE_OK's lowest there."""
    w = trace(nl, ["GATE_DRV", "PULSE_OK"], f"{T0 + span + 0.1e-6}", drives=gate(train(on, off)), isense=HELD,
              c=corner(nl, "blank", s))
    rises, falls = edges(w, "GATE_DRV")
    assert len(rises) >= 3 and len(falls) >= len(rises) - 1, f"{len(rises)} gate pulses"
    high = sum(f - r for r, f in zip(rises[1:-1], falls[1:]))
    inside_ = (w["time"] >= rises[1]) & (w["time"] <= rises[-1])
    return high / (rises[-1] - rises[1]), float(w["PULSE_OK"][inside_].min())


@pytest.mark.parametrize("s", [-1, 1], ids=["short", "long"])
def test_at_200_khz_the_blanking_ends_each_pulse(nl, s):
    """Firmware's longest pulse at 200 kHz with 20 A flowing: the drive ends at the blanking, 158-317 ns (design
    section 4.4), on every pulse."""
    duty, pok = train_duty(nl, FIRMWARE_ON, PERIOD - FIRMWARE_ON, s, 4 * PERIOD)
    assert duty * PERIOD <= 0.35e-6 and pok < LOW, f"{duty * PERIOD * 1e9:.0f} ns a pulse, PULSE_OK {pok:.2f} V"


@pytest.mark.parametrize("on,off", TRAINS, ids=lambda x: f"{x * 1e9:.0f}ns")
@pytest.mark.parametrize("s", [-1, 1], ids=["short", "long"])
def test_no_gate_train_passes_more_than_the_200_khz_case(nl, on, off, s):
    """No GATE_P waveform may let more of the gate through, 20 A flowing, than firmware's 200 kHz case does, times
    RATE_ALLOWANCE: the power stage's ratings were checked at that duty, and the least period lets the rate rise from
    200 kHz to 1 / FLOOR at the most (the owner's change of this limit, protection gaps design 5.1)."""
    limit, _ = train_duty(nl, FIRMWARE_ON, PERIOD - FIRMWARE_ON, s, 4 * PERIOD)
    duty, pok = train_duty(nl, on, off, s, 3 * PERIOD)
    assert duty <= limit * RATE_ALLOWANCE, f"duty {duty:.3f} of a commanded {on / (on + off):.3f}, PULSE_OK at least " \
                                           f"{pok:.2f} V; 200 kHz lets {limit:.3f}, times {RATE_ALLOWANCE:.3f}"


# The trains of the floor's test: the two above, two of a whole cycle's length in a few pulses, and the fastest the
# model passes: 10 ns on and off, of which the least corner's gates still make gate pulses (5 ns each would not).
FLOOR_TRAINS = TRAINS + [(500e-9, 500e-9), (250e-9, 250e-9), (10e-9, 10e-9)]
WHOLE = 300e-9                      # s: a pulse long enough to tell a whole one from a part of one


def lost(s: int) -> float:
    """What the logic may take off a pulse's start: the gate's rise passes GATE_RUN's gate and the cycle and on
    flip-flops, and its fall passes GATE_OK's gate in their place, so GATE_DRV is shorter than the gate signal by the
    two flip-flops' delays (the two gates are taken alike), with what their models' outputs add."""
    return 2 * (TPD["lvc74_q"][s > 0] + MODEL_EDGE)


def gate_pulses(nl, wave: str, stop: float, test=False, **kw) -> list[tuple[float, float]]:
    """GATE_DRV's pulses, each (rise, fall), s, for a gate signal; a last pulse that has not fallen is left out."""
    return list(zip(*edges(trace(nl, ["GATE_DRV"], f"{stop}", drives=gate(wave, test), **kw), "GATE_DRV")))


@pytest.mark.parametrize("test", [False, True], ids=["no jumper", "jumper"])
@pytest.mark.parametrize("empty", [-1, 1], ids=["emptied fast", "emptied slowly"])
@pytest.mark.parametrize("on,off", FLOOR_TRAINS, ids=lambda x: f"{x * 1e9:.0f}ns")
def test_accepted_rises_are_at_least_the_floor_apart(nl, on, off, empty, test):
    """Whatever the gate signal's rate, every two successive rises of GATE_DRV are FLOOR or more apart: 4.05 µs, and
    9.2 µs with the jumper. Every tolerance the way that makes the cycle shortest, with the ramp emptied fast (ready
    soonest) or slowly (the next ramp starts highest)."""
    stop = T0 + 2 * (1.12 * FLOOR[test] + on + off) + 0.3e-6
    found = gate_pulses(nl, train(on, off), stop, test, c=corner(nl, "cycle", -1, empty, test))
    apart = [b[0] - a[0] for a, b in zip(found, found[1:])]
    assert len(found) >= 3, f"{len(found)} gate pulses"
    sim.note("least_period", min(apart))
    assert min(apart) >= FLOOR[test], f"{min(apart) * 1e6:.4f} µs between two rises of GATE_DRV"


def test_the_floor_holds_with_gndp_between_r401_and_u302(nl):
    """The fastest train, the cycle at its shortest and the ramp emptied slowly, with GNDP at R401 50 mV above or below
    this sheet's GNDP: throughout, and as a step at the worst times in the train's second cycle (scanned, as
    ON_TIME_STEP: +50 mV as the cycle starts, -50 mV two thirds through it). Rises stay FLOOR or more apart."""
    c, wave = corner(nl, "cycle", -1, 1), train(*FLOOR_TRAINS[-1])
    stop = T0 + 3.3 * FLOOR[False]
    second = gate_pulses(nl, wave, stop, c=c)[1][0]
    for ground in (f"{GROUND}", f"{-GROUND}", step(1, second + 30e-9), step(-1, second + 3.0e-6)):
        found = gate_pulses(nl, wave, stop, c=c, ground=ground)
        apart = [b[0] - a[0] for a, b in zip(found, found[1:])]
        assert len(found) >= 3 and min(apart) >= FLOOR[False], f"{ground}: {min(apart) * 1e6:.4f} µs"


@pytest.mark.parametrize("period", [PERIOD_WIDE, CEILING, PERIOD],
                         ids=["5.0 µs on the whole-range oscillator", "4.90 µs", "5.0 µs"])
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_a_train_at_the_ceiling_is_never_cut(nl, period, s):
    """Twenty of firmware's longest pulses at 4.90 µs, which is its 200 kHz on an oscillator 2% fast, at 5.0 µs, and
    at 5.0 µs on an oscillator at the fast end of its whole temperature range (PERIOD_WIDE, about 4.899 µs): every
    one reaches GATE_DRV, shorter by no more than the cycle and on flip-flops' own delays."""
    count = 20
    found = gate_pulses(nl, train(FIRMWARE_ON, period - FIRMWARE_ON), T0 + count * period, c=corner(nl, "cycle", s),
                        tmax="2n")
    assert len(found) == count, f"{len(found)} of {count} pulses"
    assert all(abs(b[0] - a[0] - period) < 1e-9 for a, b in zip(found, found[1:]))
    shortest = min(fall - rise for rise, fall in found)
    assert shortest >= FIRMWARE_ON - lost(s), f"{shortest * 1e6:.4f} µs"


# The worst steps for the time to ready, at the corner where it is longest (scanned as ON_TIME_STEP)
READY_GROUNDS = grounds((-1, T0 + 50e-9), (1, T0 + 3.3e-6))


@pytest.mark.parametrize("ground", READY_GROUNDS, ids=["none", "-50 mV", "+50 mV", "-50 mV step", "+50 mV step"])
@pytest.mark.parametrize("width", [FIRMWARE_ON, 150e-9], ids=["4.25 µs", "150 ns"])
def test_the_ramp_is_ready_within_4_85_us(nl, width, ground):
    """After an accepted rise whose pulse is firmware's longest, or a short one, a rise READY_BY later is accepted and
    gives a whole pulse, with every tolerance the way that makes the ramp ready latest, and with the ground offset."""
    found = gate_pulses(nl, pulses((T0, T0 + width), (T0 + READY_BY, T0 + READY_BY + WHOLE)),
                        T0 + READY_BY + WHOLE + 0.1e-6, c=corner(nl, "cycle", 1), ground=ground)
    assert len(found) == 2, f"{len(found)} gate pulses"
    assert found[1][1] - found[1][0] >= WHOLE - lost(1), f"{(found[1][1] - found[1][0]) * 1e9:.1f} ns"


def ready_at(nl, wave: str, stop: float, s: int) -> tuple[list, list[float]]:
    """GATE_DRV's pulses, and when the ramp is ready again (EMPTYING_N rises), for a gate signal at a cycle corner."""
    w = trace(nl, ["GATE_DRV", "EMPTYING_N"], f"{stop}", drives=gate(wave), c=corner(nl, "cycle", s))
    return list(zip(*edges(w, "GATE_DRV"))), edges(w, "EMPTYING_N")[0]


@pytest.mark.parametrize("early", [(2.0e-6, 2.3e-6), (2.0e-6, 4.8e-6), (4.0e-6, 4.3e-6)],
                         ids=["at 2 µs", "from 2 µs to 4.8 µs", "at 4 µs"])
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_an_early_rise_is_dropped_whole(nl, s, early):
    """A rise 2 µs or 4 µs after an accepted one, before the ramp is ready: no gate pulse, then or later while the
    signal stays high (it is not delayed); the ramp is ready when it would have been without it (it is neither
    restarted nor shortened); and the rise at READY_BY is accepted."""
    first, last = (T0, T0 + 150e-9), (T0 + READY_BY, T0 + READY_BY + WHOLE)
    stop = last[1] + 0.1e-6
    found = gate_pulses(nl, pulses(first, (T0 + early[0], T0 + early[1]), last), stop, c=corner(nl, "cycle", s))
    assert len(found) == 2, f"{len(found)} gate pulses, at {[f'{(a - T0) * 1e6:.3f}' for a, _ in found]} µs"
    assert found[1][0] > last[0] and found[1][1] - found[1][0] >= WHOLE - lost(s)
    assert cycle(nl), "the sheet has no least-period logic"
    alone = ready_at(nl, pulses(first, last), stop, s)[1][0]
    with_early = ready_at(nl, pulses(first, (T0 + early[0], T0 + early[1]), last), stop, s)[1][0]
    assert abs(with_early - alone) < 1e-9, f"ready {(with_early - alone) * 1e9:+.1f} ns from where it was"


# Each cause of the gate's fall: (the gate signal's first pulse, the rise that must give nothing, other drives)
SECOND_RUN = "PWL(0 0 0.2u 0 0.202u 3.3 0.5u 3.3 0.502u 0 2.5u 0 2.502u 3.3 2.8u 3.3 2.802u 0)"
FALLS = {
    "the 9 A trip": ((T0, T0 + 1.0e-6), (T0 + 1.2e-6, T0 + 1.8e-6), {"isense": HELD}),
    "the on-time limit": ((T0, T0 + 4.95e-6), (T0 + 4.97e-6, T0 + 5.15e-6), {}),
    "RUN": ((T0, T0 + 3.0e-6), None, {"RUN_SET": SECOND_RUN, "RUN_OFF": "PWL(0 0 2u 0 2.002u 3.3 2.1u 3.3 2.102u 0)"}),
    "a fall inside the blanking": ((T0, T0 + 60e-9), (T0 + 120e-9, T0 + 0.6e-6), {}),
}


@pytest.mark.parametrize("cause", list(FALLS))
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_one_gate_pulse_for_each_accepted_rise(nl, s, cause):
    """Once GATE_DRV has fallen it stays low until the next accepted rise. For the 9 A trip (20 A flowing), a second
    rise 1.2 µs into the cycle gives nothing. For the on-time limit, the signal stays high past it, falls and rises
    again 20 ns later, while the ramp is being emptied: nothing. For RUN, cleared 1 µs into a 3 µs pulse and set again
    0.5 µs later with the gate signal still high: nothing. For a fall of the gate signal 60 ns into its pulse, inside
    the blanking, a second rise 60 ns later: nothing. In each a later rise, with the ramp ready, gives a whole pulse."""
    first, second, more = FALLS[cause]
    at = max(first[1], second[1] if second else 0.0, T0 + READY_BY - 0.3e-6) + 0.3e-6
    last = (at, at + WHOLE)
    spans = [x for x in (first, second, last) if x]
    drives = {**gate(pulses(*spans)), **{k: x for k, x in more.items() if k != "isense"}}
    w = trace(nl, ["GATE_DRV"], f"{last[1] + 0.1e-6}", drives=drives, isense=more.get("isense", "0"),
              c=corner(nl, "cycle", s))
    found = list(zip(*edges(w, "GATE_DRV")))
    assert len(found) == 2, f"{len(found)} gate pulses, at {[f'{(a - T0) * 1e6:.3f}' for a, _ in found]} µs"
    assert found[0][0] < T0 + gate_rise(nl, True) and found[1][0] > last[0]
    assert found[0][1] < (second[0] if second else T0 + 1.2e-6), "the first pulse ended for another cause"
    if "isense" not in more:
        assert found[1][1] - found[1][0] >= WHOLE - lost(s)


@pytest.mark.parametrize("test", [False, True], ids=["no jumper", "jumper"])
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_gate_src_held_high_gives_one_pulse(nl, s, test):
    """The gate signal held high for 8 µs (15 µs with the jumper): one pulse, ended at the on-time limit as it was,
    and nothing more while it stays high. It falls, rises again 0.5 µs later, and that rise is accepted."""
    held = 15e-6 if test else 8e-6
    again = (T0 + held + 0.5e-6, T0 + held + 0.5e-6 + WHOLE)
    found = gate_pulses(nl, pulses((T0, T0 + held), again), again[1] + 0.1e-6, test, c=corner(nl, "cycle", s, test=test))
    assert len(found) == 2, f"{len(found)} gate pulses, at {[f'{(a - T0) * 1e6:.3f}' for a, _ in found]} µs"
    limits = TEST_ON_TIME if test else ON_TIME
    assert limits[0] <= found[0][1] - found[0][0] <= limits[1], f"{(found[0][1] - found[0][0]) * 1e6:.4f} µs"
    assert found[1][0] > again[0] and found[1][1] - found[1][0] >= WHOLE - lost(s)


# The gate signal held high while RUN is cleared and set again: when RUN comes back, against the cycle that the one
# pulse started. The last has the gate signal fall and rise again while RUN is low, and RUN come back after that:
# only a rise of the gate signal may start a pulse, not a rise of RUN under a gate signal that is already high.
RUN_BACK = ["mid-cycle", "during the emptying", "at the edge of readiness", "after the cycle's end",
            "after the gate signal rose with RUN low"]
RUN_CLEARED = T0 + 1.0e-6           # s: RUN_OFF's pulse, inside the gate pulse
SET_EDGE = 0.201e-6                 # s: the middle of SET's rising edge


def run_drives(back: float | None) -> dict:
    """RUN_SET and RUN_OFF: RUN set before T0, cleared at RUN_CLEARED, and RUN_SET's second rising edge at back."""
    again = f" {back - 1e-9!r} 0 {back + 1e-9!r} 3.3 {back + 0.3e-6!r} 3.3 {back + 0.302e-6!r} 0" if back else ""
    return {"RUN_SET": SET[:-1] + again + ")",
            "RUN_OFF": f"PWL(0 0 {RUN_CLEARED!r} 0 {RUN_CLEARED + 2e-9!r} 3.3 {RUN_CLEARED + 0.1e-6!r} 3.3 "
                       f"{RUN_CLEARED + 0.102e-6!r} 0)"}


@pytest.mark.parametrize("back", RUN_BACK)
@pytest.mark.parametrize("test", [False, True], ids=["no jumper", "jumper"])
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_run_set_again_gives_no_pulse_until_the_gate_signal_rises_again(nl, s, test, back):
    """The gate signal rises once and stays high; RUN is cleared 1 µs into its pulse, which ends the pulse, and set
    again: while the cycle still runs, while the ramp is emptied, in 1 ns steps across the instant the ramp is ready
    (from 10 ns before it, for the logic's own delays, to 3 ns after), and 1 µs after that. None gives a gate pulse:
    held high, the gate signal gives one pulse and no other until it has fallen and risen again (design 5.1). Nor
    does RUN coming back under a gate signal that fell and rose again while RUN was low. In each the gate signal then
    falls, and its next rise, with RUN set and the ramp ready, gives a whole pulse."""
    c = corner(nl, "cycle", s, test=test)
    span = (hw_common.LEAST_PERIOD_TEST if test else hw_common.LEAST_PERIOD)[1]
    w = trace(nl, ["CYCLE", "EMPTYING_N", "RUN"], f"{T0 + span + 0.5e-6}",
              drives={**gate(pulses((T0, T0 + span + 1e-6)), test), **run_drives(None)}, c=c)
    ended = edges(w, "CYCLE")[1][0]
    ready = next(x for x in edges(w, "EMPTYING_N")[0] if x > ended)
    delay = edges(w, "RUN")[0][0] - SET_EDGE        # from RUN_SET's edge to RUN's
    backs = {"mid-cycle": [T0 + 2.0e-6], "during the emptying": [(ended + ready) / 2],
             "at the edge of readiness": [ready + n * 1e-9 for n in range(-10, 4)]}.get(back, [ready + 1.0e-6])
    fall = ready + 2.0e-6
    again = (fall + 0.5e-6, fall + 0.5e-6 + WHOLE)
    spans = [(T0, fall), again]
    if back == RUN_BACK[-1]:        # the gate signal falls with RUN low, and is high again before RUN is
        spans = [(T0, T0 + 1.5e-6), (ready + 0.5e-6, fall), again]
    for at in backs:
        w = trace(nl, ["GATE_DRV", "RUN"], f"{again[1] + 0.1e-6}",
                  drives={**gate(pulses(*spans), test), **run_drives(at - delay)}, c=c)
        found, set_ = list(zip(*edges(w, "GATE_DRV"))), edges(w, "RUN")[0]
        figures = f"RUN set again {(at - ready) * 1e9:+.0f} ns from the ramp ready: gate pulses at " \
                  f"{[f'{(a - T0) * 1e6:.4f}' for a, _ in found]} µs"
        assert len(set_) == 2 and abs(set_[1] - at) < 1e-9, f"RUN rose at {[f'{x * 1e6:.4f}' for x in set_]} µs"
        assert len(found) == 2, figures
        assert found[0][1] < RUN_CLEARED + 0.1e-6, "RUN's clearing did not end the first pulse"
        assert found[1][0] > again[0] and found[1][1] - found[1][0] >= WHOLE - lost(s), figures


@pytest.mark.parametrize("fast", [False, True], ids=["200 kHz", "10 ns pulses"])
@pytest.mark.parametrize("s", [-1, 1], ids=["least", "most"])
def test_the_armed_latch_adds_nothing_while_run_stays_set(nl, s, fast):
    """While RUN stays set the armed latch stays set, whatever the gate signal does: through a train at 5.0 µs, and
    through the floor's fastest train, 10 ns on and 10 ns off, ARMED does not leave its high level; and at 5.0 µs
    each rise of GATE_RUN follows GATE_SRC's by its own gate's delay alone. The latch is not on the gate's way, so
    the gate's delays (hw_common.GATE_PATH_ADDED, which the interlock's sums take) are what they were without it.
    ARMED is read from 0.1 µs after RUN rises: the model's latch, cleared and set together, shows its Q low for one
    delay as the clear lets go, which the part does not (SCES794G p. 10)."""
    c, hi = corner(nl, "cycle", s), s > 0
    spans = [(T0 + n * PERIOD, T0 + n * PERIOD + WHOLE) for n in range(3)]
    wave = train(10e-9, 10e-9) if fast else pulses(*spans)
    w = trace(nl, ["ARMED", "GATE_SRC", "GATE_RUN", "RUN"], f"{spans[-1][1] + 0.2e-6}", drives=gate(wave), c=c)
    set_ = edges(w, "RUN")[0]
    assert len(set_) == 1 and set_[0] < T0 - 0.2e-6
    armed = float(w["ARMED"][w["time"] > set_[0] + 0.1e-6].min())
    sim.note("armed_least", armed)
    assert armed > 3.0, f"ARMED falls to {armed:.2f} V"
    if fast:
        return
    src, run_ = edges(w, "GATE_SRC")[0], edges(w, "GATE_RUN")[0]
    assert len(src) == len(run_) == len(spans)
    took = [b - a for a, b in zip(src, run_)]
    sim.note("gate_run_after_gate_src", max(took))
    assert all(TPD["lvc11"][hi] - 0.5e-9 <= x <= TPD["lvc11"][hi] + MODEL_EDGE for x in took), \
        f"{[f'{x * 1e9:.2f}' for x in took]} ns"


@pytest.mark.parametrize("states", [(a, e, o, m) for a in (0, 1) for e in (0, 1) for o in (0, 1) for m in (0, 1)],
                         ids=lambda x: "cycle %d, emptying %d, on %d, armed %d" % x)
def test_the_cycle_logic_reaches_ready_from_any_start(nl, states):
    """Nothing says what state a flip-flop starts in. From each of the sixteen states of the cycle flip-flop, the
    emptying latch, the on flip-flop and the armed latch, with RUN set at 0.2 µs and no gate signal: GATE_DRV stays
    low, and the first rise, 6 µs later, is accepted and gives a whole pulse. The ramp starts empty (an initial
    condition: with the cycle flip-flop set and no ramp yet, there is no state of rest for the simulation to start
    from)."""
    c = cycle(nl)
    assert c, "the sheet has no least-period logic"
    start = with_params(corner(nl, "cycle", 1),
                        {c[k].ref: f"q0={q}" for k, q in zip(("cycle", "empty", "on", "armed"), states)})
    found = gate_pulses(nl, pulses((T0 + 6e-6, T0 + 6e-6 + WHOLE)), T0 + 6e-6 + WHOLE + 0.1e-6, c=start, tmax="2n",
                        extra=f".ic v({node(nl, 'RAMP')})=0")
    assert len(found) == 1 and found[0][0] > T0 + 6e-6, f"gate pulses at {[f'{(a - T0) * 1e6:.3f}' for a, _ in found]} µs"
    assert found[0][1] - found[0][0] >= WHOLE - lost(1)


@pytest.mark.parametrize("slow", [False, True], ids=["ramp fast", "ramp slow"])
def test_a_train_at_the_ceiling_keeps_its_blanking(nl, slow):
    """A rise is accepted once the ramp is under the blanking level, which is before it is quite empty; a ramp that
    starts higher ends the blanking sooner. At 4.90 µs it has emptied: with 20 A flowing, the blanking at its
    shortest and the ramp emptied slowly, the second pulse of the train still lasts 150 ns or more. The ramp's own
    parts are taken both ways: fast, for the shortest blanking, and slow, with the period level and its comparator
    late, for the latest emptying."""
    c = corner(nl, "blank", -1)
    if slow:
        r, late = roles(nl), corner(nl, "cycle", 1)
        done = cycle(nl)["done"].ref
        c = {"params": {**c["params"], done: late["params"][done]},
             "scale": {**c["scale"], **scales(r["ramp_r"], 1), r["ramp_c"].ref: 1 + CT,
                       **{ref: x for k in ("per_top", "per_bot", "per_x") for ref, x in late["scale"].items()
                          if ref in r[k].refs}}}
    found = gate_pulses(nl, pulses((T0, T0 + FIRMWARE_ON), (T0 + CEILING, T0 + CEILING + 0.6e-6)),
                        T0 + CEILING + 0.7e-6, c=c, isense=HELD)
    assert len(found) == 2, f"{len(found)} gate pulses"
    widths = [fall - rise for rise, fall in found]
    assert min(widths) >= BLANK_MIN, f"{[f'{x * 1e9:.1f}' for x in widths]} ns"


# (the cycle's corner, the emptying parts' corner, the period comparator at its slowest whatever the corner)
SWEEP = [(-1, -1, False), (-1, 1, False), (1, 1, False), (-1, -1, True)]


@pytest.mark.parametrize("s,empty,late", SWEEP, ids=["least", "least, emptied slowly", "most",
                                                     "least, the period comparator slow"])
def test_a_rise_at_the_edge_of_readiness_is_safe_either_way(nl, s, empty, late):
    """A rise swept in 1 ns steps from before the cycle ends, across the whole emptying of the ramp, to after it is
    ready. Each gives a whole gate pulse or none; none is accepted with the ramp above the blanking level; and after
    the earliest accepted one, which starts its ramp highest, the next rise cannot be accepted until FLOOR has passed.
    The sweep starts each run 20 mV under the period level with the cycle running (an initial condition), to save the
    4 µs before it; the last check runs the whole of both cycles from rest. The last case has the period comparator
    at its slowest and all else at its quickest: the comparator then stops saying that the cycle is ending just as
    the ramp is ready (within a nanosecond), the nearest the datasheets allow to PRE-bar and CLR-bar of the emptying
    latch low together (test_the_cycle_logic_keeps_inside_the_flip_flops_timing)."""
    parts = cycle(nl)
    assert parts, "the sheet has no least-period logic"
    c = corner(nl, "cycle", s, empty)
    if late:
        done = parts["done"].ref
        c["params"][done] = re.sub(r"tpd=\S+", f"tpd={TPD['tlv3201'][1]}", c["params"][done])
    figures = period_sum(nl, s, False, empty)
    begun = with_params(c, {parts["cycle"].ref: "q0=1", driver(nl, "RUN_Q", "SN74LVC1G74", "5").ref: "q0=1"})
    ic = f".ic v({node(nl, 'RAMP')})={2.5 * figures['level'] - 0.02}"
    quiet = {"RUN_SET": "0", "RUN_OFF": "0", "TEST_FITTED": "0"}
    m = run(nl, f"meas tran ended when {v(nl, 'CYCLE')}=1.65 fall=1\nmeas tran ready when {v(nl, 'EMPTYING_N')}=1.65 "
                "rise=1", "0.8u", drives={**quiet, "GATE_P": "0"}, c=begun, extra=ic)
    accepted, dropped = [], []
    for at in map(float, np.arange(m["ended"] - 30e-9, m["ready"] + 10e-9, 1e-9)):
        stop = at + WHOLE / 3 + 60e-9
        got = run(nl, f"meas tran high avg v(gate_drv) from={at} to={stop}\nmeas tran top max v(gate_drv) from={at} "
                      f"to={stop}\nmeas tran low min {v(nl, 'RAMP')} from={at} to={stop}", f"{stop}",
                  drives={**quiet, "GATE_P": pulses((at, at + WHOLE / 3))}, c=begun, extra=ic)
        after = at - m["ended"]
        if got["top"] < LOW:
            dropped.append(after)
            continue
        width = got["high"] / 3.3 * (stop - at)     # the edges' own 1 ns is in the 1 ns of slack
        assert width >= WHOLE / 3 - lost(s) - 1e-9, f"a rise {after * 1e9:.0f} ns after the cycle's end gave " \
                                                    f"{width * 1e9:.1f} ns of gate"
        accepted.append((after, got["low"]))
    assert accepted and dropped, f"{len(accepted)} rises accepted, {len(dropped)} dropped"
    sim.note("edge_accepted_from", accepted[0][0])
    # every rise while the cycle ran or the ramp was emptied was dropped, and every one from the first accepted on
    # was accepted: in the simulation the edge is one instant
    assert accepted[0][0] > 0 and max(dropped) < accepted[0][0], f"dropped {max(dropped) * 1e9:.0f} ns after the " \
        f"cycle's end, accepted from {accepted[0][0] * 1e9:.0f} ns"
    assert accepted[0][0] <= m["ready"] - m["ended"] + gate_rise(nl, True), "not accepted once the ramp was ready"
    highest = max(low for _, low in accepted)
    assert highest <= 2.5 * figures["ready"], f"a ramp restarted at {highest * 1e3:.1f} mV, above the blanking level"
    assert accepted[0][1] >= highest - 1e-6, "the earliest accepted rise did not start its ramp highest"
    # from rest: the first cycle, then a rise as early after its end as is accepted, then one FLOOR - 1 ns after that
    first = (T0, T0 + 150e-9)
    ended = run(nl, f"meas tran ended when {v(nl, 'CYCLE')}=1.65 fall=1", f"{T0 + 1.2 * READY_BY}",
                drives=gate(pulses(first)), c=c)["ended"]
    for later in range(4):      # the two runs' edges may be a nanosecond apart
        second = ended + accepted[0][0] + later * 1e-9
        spans = (first, (second, second + 150e-9), (second + FLOOR[False] - 1e-9, second + FLOOR[False] + 150e-9))
        w = trace(nl, ["GATE_DRV", "CYCLE", "EMPTYING_N"], f"{second + 1.1 * READY_BY}", drives=gate(pulses(*spans)),
                  c=c)
        found = list(zip(*edges(w, "GATE_DRV")))
        if len(found) >= 2 and found[1][0] < second + 0.1e-6:
            break
    assert len(found) == 2 and found[1][0] < second + 0.1e-6, \
        f"gate pulses at {[f'{(a - T0) * 1e6:.4f}' for a, _ in found]} µs, the second rise at {(second - T0) * 1e6:.4f}"
    starts, ready = edges(w, "CYCLE")[0], edges(w, "EMPTYING_N")[0]
    cycle_ = ready[1] - starts[1] + TPD["lvc74_q"][s > 0]       # to the earliest that CYCLE could rise again
    sim.note("edge_cycle", cycle_)
    assert cycle_ >= FLOOR[False], f"{cycle_ * 1e6:.4f} µs after a rise accepted at the edge of readiness"


def test_the_cycle_logic_keeps_inside_the_flip_flops_timing(nl):
    """What the least period's logic rests on in the SN74LVC1G74's timing (LVC74_NEEDS), each against the datasheet.
    It rests on no set-up or hold time: every D is tied to a supply. The gate signal's own pulses are not its to
    keep: a pulse on GATE_RUN shorter than the flip-flops take may or may not be seen, as at the edge of readiness."""
    c = cycle(nl)
    assert c, "the sheet has no least-period logic"
    rails = {nl.name("3V3P"), nl.name("GNDP")}
    assert all(c[k].pins["2"] in rails for k in ("cycle", "empty", "on", "armed"))
    # The armed latch has no clock either, and its two inputs are the gate signal and RUN's level: it adds no
    # recovery, set-up or hold time, and no pulse that the logic makes for itself. While RUN stays high it is set and
    # stays set, whatever the gate signal does (a low on PRE-bar of a set latch changes nothing), so a running train
    # rests on none of its timing. It acts only after RUN has been low, and then it must be clear before RUN can rise
    # again, so that the rise finds ARMED low at GATE_RUN's gate. From the start of a clearing pulse on the RUN
    # latch's CLR-bar: its Q-bar is high within CLR-bar to Q-bar, RUN_I low one inverter later, and ARMED low within
    # the armed latch's own CLR-bar to Q, each at its most; and RUN cannot be high again before that pulse's end (no
    # figure is taken for how soon after it: a clock edge inside the recovery time may be taken). So a clearing pulse
    # of RUN_CLEAR_NEEDS does it
    assert (c["armed"].pins["1"], c["armed"].pins["2"]) == (nl.name("GNDP"), nl.name("GNDP"))
    latch = driver(nl, "RUN_Q", "SN74LVC1G74", "5")
    assert c["armed"].pins["6"] == c["run_i"].pins["4"] and c["run_i"].pins["2"] == latch.pins["3"]
    assert latch.pins["2"] == nl.name("3V3P")
    copied = TPD["lvc74_set"][1] + TPD["lvc04"][1]              # from the pulse's start to RUN_I low
    clear = copied + TPD["lvc74_set"][1]
    assert clear == pytest.approx(RUN_CLEAR_NEEDS, abs=0.05e-9), f"{clear * 1e9:.1f} ns"
    # the low on the armed latch's CLR-bar then lasts from RUN_I's fall to the pulse's end at the least: a whole pulse
    assert RUN_CLEAR_NEEDS - copied >= LVC74_NEEDS["pulse"]
    # Each supervisor's low, on 3V3P (U314) and on 10V (inlet sheet), lasts its release delay at the least, SUP_DELAY
    # (TPS3809K33, SLVS228D p. 6), and both reach the latch through gates alone, whose two edges may differ by a gate's
    # whole delay each: what is left is far more than the clear needs. The button's low lasts as long as a finger, and
    # RUN_OFF's is the primary controller's to keep
    clears = {supervisor_10v(netlist.read(INLET_SHEET)).mpn, nl.one("TPS3809").mpn}
    assert all(m.startswith("TPS3809K33") for m in clears), clears
    last = driver(nl, "RUN_CLR_N", "SN74LVC1G11", "4")
    assert {nl.name("V10_OK"), nl.name("CLR_N")} <= ins_of(last)
    shortest = SUP_DELAY - 2 * TPD["lvc11"][1]
    assert shortest >= RUN_CLEAR_NEEDS, f"{shortest * 1e3:.3f} ms"
    # the on flip-flop's CLR-bar (GATE_RUN) is high again before its clock (CYCLE) rises: the cycle flip-flop is between
    assert TPD["lvc74_q"][0] >= LVC74_NEEDS["recovery"]
    # the low on the emptying latch's PRE-bar ends only once the latch, the cycle flip-flop and the gate have answered
    # it, the switch and the comparator taken as no time at all (neither has a least delay)
    assert 2 * TPD["lvc74_set"][0] + TPD["lvc0832"][0] >= LVC74_NEEDS["pulse"]
    # the low on the cycle flip-flop's CLR-bar lasts while the ramp empties from the period level to the blanking level
    emptying = min(period_sum(nl, -1, test, e)["empties"] for test in (False, True) for e in (-1, 1))
    assert emptying >= LVC74_NEEDS["pulse"], f"{emptying * 1e9:.1f} ns"
    # the low on the CLR-bar of the emptying latch and of the stop latch (BLANK_DONE) lasts, after the ramp is ready,
    # until the emptying latch and the cycle flip-flop have let a new ramp start
    again = TPD["lvc74_set"][0] + TPD["lvc74_q"][0]
    assert again >= LVC74_NEEDS["pulse"]
    # The emptying latch can have PRE-bar and CLR-bar low together, if the period comparator is still answering as
    # the ramp is ready: its Q-bar is then high, as after a clear (SCES794G p. 10, Table 8-1). PRE-bar must be high
    # again before CLR-bar is, or the latch would be set once more, in the next cycle, and cut its pulse short. Both
    # are timed from the emptying's start, with every part at its own worst end and no delay taken for a part whose
    # datasheet gives no least one. PRE-bar is high once the ramp is back under the period level, from as far above it
    # as the ramp ran on while the cycle ended, with the comparator's hysteresis, and the comparator and its gate have
    # answered. CLR-bar is low until the ramp is above the blanking level again: after the emptying, the switch stays
    # on at least while the latch and the cycle flip-flop answer (a rise accepted at once), the ramp falling on under
    # the level; and then the ramp has that much to climb at its own rate
    sums = [period_sum(nl, s, test, e) for s in (-1, 1) for e in (-1, 1) for test in (False, True)]
    slowest = max(x["tau_empty"] for x in sums)
    under = max(slowest * math.log((x["peak"] - x["floor"]) / (x["level"] - HYST / 2.5 - x["floor"])) for x in sums)
    pre_high = under + TPD["tlv3201"][1] + TPD["lvc0832"][1]
    fell = min(x["ready"] - x["floor"] for x in sums) * (1 - math.exp(-again / slowest))
    climbs = min(x["tau"] for x in sums) * math.log1p(fell / (1 - min(x["ready"] for x in sums)))
    clr_high = emptying + again + climbs
    # and CLR-bar is then low alone for a whole pulse of its own
    assert pre_high + LVC74_NEEDS["pulse"] <= clr_high, f"{pre_high * 1e9:.1f} ns, {clr_high * 1e9:.1f} ns"


def test_hw_common_holds_the_drawn_least_period(nl):
    """LEAST_PERIOD, LEAST_PERIOD_TEST, READY_STRAY_LEFT and GATE_PATH_ADDED in hw_common.py, which other tests read
    without this sheet, are this sheet's: the sums' least and most time between accepted rises; what the ramp may
    carry beyond the switch's typical capacitance before the most reaches READY_BY; and the most delay the least
    period's logic adds to the gate's rise (GATE_RUN's gate, the cycle and on flip-flops in place of GATE_OK's gate,
    and GATE_DRV's new gate) and to its fall (GATE_DRV's new gate, after GATE_OK's)."""
    for held, test in ((hw_common.LEAST_PERIOD, False), (hw_common.LEAST_PERIOD_TEST, True)):
        drawn = [period_sum(nl, s, test)["total"] for s in (-1, 1)]
        assert held == pytest.approx(drawn, abs=0.05e-9), [f"{x * 1e6:.4f}" for x in drawn]
    left = stray_left(nl)
    assert hw_common.READY_STRAY_LEFT == pytest.approx(left, abs=0.05e-12), f"{left * 1e12:.1f} pF"
    c, last = cycle(nl), driver(nl, "GATE_DRV", "SN74LVC1G11", "4")
    src = nl.name("GATE_SRC")
    # the rise: GATE_SRC, GATE_RUN's gate, the cycle flip-flop's clock, the on flip-flop's clock, GATE_DRV's gate
    assert src in ins_of(c["run"]) and c["cycle"].pins["1"] == c["run"].pins["4"]
    assert c["on"].pins["1"] == c["cycle"].pins["5"] and c["on"].pins["5"] in ins_of(last)
    # the fall: GATE_SRC, GATE_OK's gate, GATE_DRV's gate
    assert src in ins_of(c["ok"]) and c["ok"].pins["4"] in ins_of(last)
    added = (TPD["lvc11"][1] + 2 * TPD["lvc74_q"][1], TPD["lvc11"][1])
    assert hw_common.GATE_PATH_ADDED == pytest.approx(added, abs=0.05e-9), [f"{x * 1e9:.1f}" for x in added]


# A switch that empties (or fills) a capacitor takes its whole voltage across its own resistance at first, so the peak
# current is that voltage over the switch's lowest on-resistance and what is drawn in series. TMUX1101 and TMUX1102,
# SCDS410D (both parts): the on-resistance at 3.3 V has no minimum (p. 6: 3.7 Ω typical, 8.8 Ω most, 25 °C), so the
# typical figure is taken; a part below it takes more.
SWITCH_RON = 3.7                    # Ω, typical
# The rated peak, p. 4: for a 1 ms period at most and 10% duty at most, against the junction's temperature. The board's
# hottest is 90 °C (DT's), and the switch adds nothing to speak of; between two points of the table, a straight line.
SWITCH_PEAK = ((25, 85, 125, 130), (0.300, 0.300, 0.180, 0.160))    # °C, A
HOTTEST = 25 + DT                   # °C
FLYBACK_SHEET = ROOT / "hardware" / "channel" / "flyback.kicad_sch"
RAMP_MAX = 2.5 * (1 + REF)          # V: VREF_P, where the ramp ends if GATE_P or TEST_PULSE stays high
TIMER_MAX = 3.377                   # V: 3V3 at its highest (housekeeping sheet), as U405 closes on an empty timer, or
                                    # as an isolated-side switch closes on a full one
OUTPUT_SHEET = ROOT / "hardware" / "channel" / "trips_output.kicad_sch"
TIMER_RECORDED = 0.9127             # A: a sum, so exact
TIMER_OPEN = ("known open: {} empties {} from 3V3 with nothing in series, 913 mA at first against 285 mA, as the "
              "TMUX1101 or TMUX1102 there always has; cured by {}; the board has the position, {}, not fitted")
TIMER_CURE = ("two 10 Ω parts in series (175 mA with no on-resistance at all; one leaves 350 mA), which would take the "
              "interlock's least dead times from 263.7 to 234.8 ns of 234.3 (221.7 without the switch's typical 6 pF, "
              "so not enough by itself), and from 71.0 to 60.1 ns of 52.9")
# (sheet, the capacitor's net, its highest voltage across the switch, the recorded peak of a known-open item)
SWITCHED_CAPACITORS = [
    pytest.param(SHEET, "RAMP", RAMP_MAX, None, id="U305-ramp"),
    # the test jumper's switches close on the capacitors of the on-time and period levels through 20 kΩ
    pytest.param(SHEET, "V_TIMER", RAMP_MAX, None, id="U307-on-time-level"),
    pytest.param(SHEET, "V_PERIOD", RAMP_MAX, None, id="U318-period-level"),
    pytest.param(FLYBACK_SHEET, "BLEED_T", TIMER_MAX, None, id="U405-bleed-timer"),
    pytest.param(OUTPUT_SHEET, "GATE_TMR", TIMER_MAX, TIMER_RECORDED, id="U709-gate-timer",
                 marks=pytest.mark.xfail(strict=True, raises=KnownOpen,
                                         reason=TIMER_OPEN.format("U709", "C711", TIMER_CURE,
                                                                  "JP701, cut, with R749 and R750"))),
    pytest.param(OUTPUT_SHEET, "RECT_TMR", TIMER_MAX, TIMER_RECORDED, id="U716-rectifier-timer",
                 marks=pytest.mark.xfail(strict=True, raises=KnownOpen,
                                         reason=TIMER_OPEN.format("U716", "C712", TIMER_CURE,
                                                                  "JP702, cut, with R751 and R752"))),
    pytest.param(OUTPUT_SHEET, "RECT_RAMP", TIMER_MAX, None, id="U720-on-time-ramp"),
    pytest.param(OUTPUT_SHEET, "RECT_RC", TIMER_MAX, None, id="U726-rectifier-delay"),
]


def pull_ups(nl, net: str) -> list:
    """The resistors from 3V3 straight to the net; none if it is 3V3 itself or the sheet has no 3V3."""
    try:
        return [p for p in nl.between("3V3", net) if kind(p) == "R" and net != nl.name("3V3")]
    except KeyError:
        return []


def switch_on_capacitor(nl, net: str) -> tuple:
    """The TMUX1101 or TMUX1102 with a pin on the capacitor's net, directly or through a resistor of its own, and
    that resistor (None if there is none). A resistor is the switch's own if the switch's pin meets nothing else but
    resistors from 3V3 (pull_ups): a switch with a pin on a supply is not on every capacitor that a resistor joins to
    that supply."""
    net = nl.name(net)
    assert any(kind(p) == "C" for p in nl.parts.values() if net in p.pins.values()), f"no capacitor on {net}"
    found = []
    for s in nl.parts.values():
        if s.mpn.startswith(("TMUX1101", "TMUX1102")):
            for pin in ("1", "2"):
                if s.pins[pin] == net:
                    found.append((s, None))
                elif (r := Network(nl, s.pins[pin], net)).parts and {
                        ref for ref, _ in nl.net(s.pins[pin])
                        if nl.parts[ref].symbol != "Connector:TestPoint"} - {p.ref for p in pull_ups(nl, s.pins[pin])
                                                                             } <= {s.ref, *r.refs}:
                    found.append((s, r))
    assert len(found) == 1, f"{net}: {[s.ref for s, _ in found]}"
    return found[0]


@pytest.mark.parametrize("sheet,net,volts,recorded", SWITCHED_CAPACITORS)
def test_a_switch_on_a_capacitor_stays_inside_its_peak_current(sheet, net, volts, recorded):
    """The capacitor's whole voltage across the switch and what is in series with it and, where the switch's pin also
    has a resistor from 3V3 (R725, on U720's side of its two), that resistor's current as well."""
    nl = netlist.read(sheet)
    s, resistor_ = switch_on_capacitor(nl, net)
    series = val(resistor_) if resistor_ else 0.0
    (pin,) = [n for n in ("1", "2") if resistor_ and s.pins[n] in (resistor_.a, resistor_.b)] or [None]
    pulled = sum(TIMER_MAX / (val(p) * (1 - spread(p))) for p in pull_ups(nl, s.pins[pin])) if pin else 0.0
    peak = volts / (SWITCH_RON + series) + pulled
    rated = float(np.interp(HOTTEST, *SWITCH_PEAK))
    figures = f"{s.ref} on {net}: {volts:.3f} V over {SWITCH_RON} + {series:g} Ω is {peak * 1e3:.4g} mA, against " \
              f"{rated * 1e3:.0f} mA at {HOTTEST} °C"
    if series:      # with a resistor in series there is a bound: the resistor at its least and no on-resistance
        bound = volts / resistor_.least + pulled
        assert bound <= rated, f"{figures}; {bound * 1e3:.0f} mA with no on-resistance"
    if recorded is not None:
        keep(peak, recorded, 5e-4, figures)
    if peak > rated:
        raise (KnownOpen if recorded is not None else AssertionError)(figures)


def test_the_peak_threshold_switch_has_no_capacitor(nl):
    """U306 only switches a resistor onto the peak threshold: no capacitor on either side of it, so it needs no row
    above. The on-time and period levels each have a capacitor, and their switches have rows."""
    for net in ("V_PEAK", "V_PEAK_SW"):
        assert not [p.ref for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()], net

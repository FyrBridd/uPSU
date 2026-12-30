# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The trips_output sheet: the isolated side's hardware trips (design section 4.4), their latch, KILL, the
interlock between the gate and the rectifier, and the rectifier's zero-current and on-time limits.

The netlist checks find each block by its wiring. The simulations run the drawn sheet through spice.subckt with
ideal sources; the interlock and the 3V3P dip also run the link and trips_input sheets. Worst cases: every
tolerance taken the way that makes the result highest (s = +1) or lowest (s = -1), from 25 to 90 °C. The same
sums are done by hand from the drawn values and asserted too.
"""
import csv
import functools
import math
import pathlib
import random
import re

import numpy as np
import pytest

import erc
import kicad
import netlist
import sim
import spice
from hw_common import GATE_PATH_ADDED, PARTS, ROOT, Network, ceramic, spread
from known_open import KnownOpen, keep
from netlist import kind, si
from test_hw_pins import PINS

SHEET = ROOT / "hardware" / "channel" / "trips_output.kicad_sch"
INPUT_SHEET = ROOT / "hardware" / "channel" / "trips_input.kicad_sch"
LINK_SHEET = ROOT / "hardware" / "channel" / "link.kicad_sch"
PORTS = ["COM", "+9V3", "+5V", "-5V", "3V3", "MID", "OUT", "VSW", "GATE_CMD", "RECT_CMD", "TRIP_RESET", "TRIP_PWM",
         "OUTPUT_ENABLE", "GATE_OUT", "RECT_DRV", "TRIPPED", "KILL", "THR", "V3_BAD"]
INPUT_PORTS = ["3V3P", "GNDP", "ISENSE", "ISENSE_RTN", "GATE_P", "GATE_DRV", "RUN_SET", "RUN_OFF", "BUTTON_N",
               "TEST_PULSE", "TEST_FITTED", "RUN", "OUTPUT_ENABLE_P", "MID_OK", "V10_OK"]
LINK_PORTS = ["3V3P", "GNDP", "RX_P", "TRIP_PWM_P", "BOOT0_P", "OUTPUT_ENABLE_P", "GATE_P", "TX_P",
              "3V3", "COM", "RX", "TRIP_PWM", "BOOT0", "OUTPUT_ENABLE", "GATE_OUT", "TX", "MID", "MID_OVER_N"]
# the signals inside the trips, each with a test point
TRIP_NETS = ["VREF_T", "MID_S", "OUT_S33", "OUT_S", "THR_F", "P9_S", "FAULT_N", "TRIP_SET_N", "POR_N", "TRIPPED",
             "TRIP_OK", "KILL", "HALF", "GATE_HOLD", "GATE_TMR", "GATE_CHG", "GC_OK", "RECT_HOLD", "RECT_TMR",
             "RECT_CHG", "RC_OK", "RECT_REQ", "RECT_RC", "RECT_DLY", "RECT_RAMP", "RECT_TIMEOUT", "RECT_BLANK_DONE",
             "RECT_OK", "VSW_C", "ZC_N", "GATE_OUT", "RECT_DRV", "V3_BAD"]
PULL_MAX = 100e3        # pins.md: at most 100 kΩ to the safe level
PULLS = {"GATE_CMD": "COM", "RECT_CMD": "COM", "TRIP_RESET": "COM"}
CONTROLLER = ["GATE_CMD", "RECT_CMD", "TRIP_RESET", "TRIPPED", "THR"]       # the channel controller's pins here
DECOUPLING = 100e-9
LOW = 0.1               # V: low in the simulations
DRIVE_OHMS = 50         # the controller's and the isolator's outputs

# The brief's limits
MID_TRIP = (34.5, 35.5)                 # V
OUT_TRIP = (32.7, 33.3)                 # V
ACT = 5e-6                              # s: each trip acts within this
INTERLOCK = 100e-9                      # s: between the gate at the primary MOSFET and RECT_DRV, both ways
LINK = (40e-9, 90e-9)                   # s: the link's delays the interlock must allow for
VOS_MAX = 5e-3                          # V: the comparator's offset over temperature (x14 at the output)
RECT_ON = (4.3e-6, 4.9e-6)              # s: the rectifier's on-time limit; 4.3 µs is above any pulse firmware sends
RECT_BLANK_MIN = 150e-9                 # s: the zero-current comparator is ignored this long after the rectifier rises
KILL_HIGH = 2.5                         # V: KILL holds the linear stage's SET pull-down on (Task 14's logic MOSFET)
KILL_MAX = 20.0                         # V: that MOSFET's gate
UCC = (4e-9, 26e-9)                     # s: UCC27517A tD1, SLUSBQ0C p. 7, on the input side's gate drive
UCC_ON, UCC_OFF = 2.2, 1.0              # V: UCC27517A inputs, SLUSBQ0C p. 6: rising threshold 2.2-2.4 V, falling
                                        # 1.0-1.2 V; a drive counts as on from 2.2 V rising to 1.0 V falling, the
                                        # longest it could be on

# Tolerances; temperatures 25 to 90 °C (65 K)
DT = 65                             # each resistor has its own order code's (hw_common.py)
CT = 0.01 + 30e-6 * DT              # CC0603FRNPO: 1% C0G, 30 ppm/K
REF = 0.0005 + 6e-6 * DT + 35e-6 + 30e-6    # REF3425, SBAS804G p. 6
LM_VOS = 4e-3                       # LM2901AV, SLCS142F p. 6: 4 mV from -40 to 125 °C
LM_IB, LM_IO = 500e-9, 200e-9       # p. 6: bias and offset current at most over temperature, out of the inputs
LM_TPD = 1.3e-6                     # p. 6: 1.3 µs typical at 5 mV overdrive; no maximum (report)
VOS = 4e-3                          # TLV3201, SBOS561C p. 6: 4 mV over -40 to 125 °C at VCM = VCC/2
HYST = 1.2e-3                       # p. 6: typical only, so 0 at the low end and this at the high end
RON = (1e-3, 9.8)                   # TMUX1102, SCDS410D p. 6: at most, from 0 V to VDD, 3.3 V ±10%, -40 to 125 °C
TPD = {   # (least, most) delays, s
    "tlv3201": (3e-9, 55e-9),       # SBOS561C p. 6; no least is given (38 ns at the lowest, typical): 3 ns is assumed
    "lvc74": (1.7e-9, 8.2e-9),      # SCES794G p. 7
    "lvc74_q": (2.2e-9, 7.9e-9),    # the same table: CLK to Q, the input side's cycle and on flip-flops
    "lvc11": (1.3e-9, 6.2e-9),      # SCES487J p. 6
    "lvc04": (0.7e-9, 3.3e-9),      # SCES214AF p. 7
    "lvc0832": (1.8e-9, 5.9e-9),    # SCES606E p. 6, on the input side
    "tmux": (1e-9, 22e-9),          # SCDS410D p. 7: tTRAN; no least is given (14 ns typical): 1 ns is assumed
    "lvc17": (1.2e-9, 6.4e-9),      # SN74LVC3G17, SCES470F p. 6
}
V3V3 = (3.248, 3.377)               # V: the channel's 3V3
# SN74LVC3G17 rising threshold, SCES470F p. 5: 1.5-1.87 V at VCC 3 V, 2.16-2.74 V at 4.5 V. The least is taken as
# 1.5 V (it rises with VCC), the most as the line between the two rows at 3V3's least
VT_PLUS = (1.5 / V3V3[1], (1.87 + (2.74 - 1.87) * (V3V3[0] - 3) / 1.5) / V3V3[0])
VT_MINUS = (0.84 / V3V3[1], (1.14 + (1.79 - 1.14) * (V3V3[0] - 3) / 1.5) / V3V3[0])    # falling: 0.84-1.14, 1.41-1.79
TICK = 1 / 170e6                    # s: the channel controller's timers (STM32G431 at 170 MHz), the finest step
                                    # between its commands
PARASITIC = (6e-12, 16e-12)         # F on each timer: the switch's S, 6 pF (SCDS410D p. 7, typical, in its model), and
                                    # the TLV3201's input and the layout, 0-10 pF more. With none of it the least dead
                                    # times still pass: 249.0 ns of 234.3 and 67.2 of 52.9
RAMP_PARASITIC = (10e-12, 20e-12)   # F on the ramp: the TMUX1102's D, 10 pF (in its model), and the two comparators'
                                    # inputs and the layout, 0-10 pF more
LVC_ROH, LVC_ROL = 75.0, 37.5       # Ω: SN74LVC1G11 at 2.3 V, SCES487J p. 5: 1.7 V at -8 mA, 0.3 V at 8 mA
# "3V3 is bad" (protection gaps design, section 7.1): the comparator must say so somewhere between these two levels of
# 3V3. Under 1.7 V the logic's outputs are no longer guaranteed (SN74LVC1G74: 1.65 V, SCES794G p. 6); 2.87 V is the
# TPS3809K33's lowest threshold (SLVS228D p. 5), over which the trip latch may not be set yet
V3_BAD_WINDOW = (1.7, 2.87)
V5V = (4.83, 5.17)                  # V: +5V (tests/test_hw_housekeeping.py: LT3032-5, 3%)
TLV_IB = 5e-9                       # A: TLV3201, SBOS561C p. 5: input bias at most, -40 to 125 °C, of either sign
TLV_CMRR = 10 ** (-60 / 20)         # p. 5: 60 dB at least at VCC 5 V. A 25 °C limit, used here over temperature
TLV_PSRR = 10 ** (-65 / 20)         # p. 5: 65 dB at least, 25 °C, used the same way. Both ten times worse would move
                                    # the level by about 2 mV
TLV_CIN = 10e-12                    # F at the comparator's input: 2 pF common mode and 4 pF differential, typical
                                    # (p. 5), and 4 pF for the layout, assumed
LVC_IOFF = 10e-6                    # A: what an unpowered LVC pin passes at most, the sheet's count for back-powering
TRIP_PWM_HZ = 20e3                  # the primary controller's TRIP_PWM (design 4.4)
PWD = 5.9e-9 + 2e-9                 # s: the ISO7762F's pulse width distortion (SLLSER1H p. 19) and the buffer's
LINK_NOMINAL = 70e-9                # s: the link's delay in the drawn trips() of tests/test_trips.py


@pytest.fixture(scope="module")
def nl():
    return read(SHEET)


def val(part) -> float:
    if isinstance(part, Network):
        return part.value()
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def resistor(nl, a, b) -> Network:
    """The resistor between two nets, whether one part or several (hw_common.py)."""
    found = Network(nl, a, b)
    assert found.parts, f"no resistor from {a} to {b}"
    return found


def end(r: Network, s: int) -> float:
    """The resistor at its most (s = +1) or its least (-1)."""
    return r.most if s > 0 else r.least


def scales(r: Network, s: int) -> dict[str, float]:
    """The same for a simulation: each of its parts and its factor."""
    return {p.ref: 1 + s * spread(p) for p in r.parts}


def capacitor(nl, a, b):
    found = [p for p in nl.between(a, b) if kind(p) == "C"]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def driver(nl, net: str, mpn: str, pin: str):
    """The part of that MPN whose pin is on the net."""
    found = [p for p in nl.parts.values() if p.mpn.startswith(mpn) and p.pins.get(pin) == nl.name(net)]
    assert len(found) == 1, f"{net}: {[p.ref for p in found]}"
    return found[0]


def ins_of(part) -> set:
    return {part.pins[p] for p in ("1", "3", "6")}


# LM2901AV units: (IN+, IN-, OUT) pins, SLCS142F p. 3
LM_UNITS = {1: ("7", "6", "1"), 2: ("5", "4", "2"), 3: ("9", "8", "14"), 4: ("11", "10", "13")}


def lm_unit(nl, inn: str) -> int:
    """The LM2901AV comparator whose IN- is on the net."""
    lm = nl.one("LM2901AV")
    found = [u for u, (_, n, _) in LM_UNITS.items() if lm.pins[n] == nl.name(inn)]
    assert len(found) == 1, inn
    return found[0]


def ramp_switch(nl):
    """The switch that empties the on-time ramp's capacitor: the TMUX1102 whose SEL is RECT_DLY."""
    return driver(nl, "RECT_DLY", "TMUX1102", "4")


def roles(nl) -> dict:
    """The parts that set the trips and the timers, found by their nets. The ramp charges through R725 and then the
    resistors that U720 empties it through (ramp_s), R725 being on U720's side of them."""
    r = {"mid_top": resistor(nl, "MID", "MID_S"), "mid_bot": resistor(nl, "MID_S", "COM"),
         "mid_ref": resistor(nl, "VREF_T", "MID_REF"),
         "o33_top": resistor(nl, "OUT", "OUT_S33T"), "o33_mid": resistor(nl, "OUT_S33T", "OUT_S33"),
         "o33_bot": resistor(nl, "OUT_S33", "COM"), "o33_ref": resistor(nl, "VREF_T", "OUT33_REF"),
         "o_top": resistor(nl, "OUT", "OUT_D"), "o_bot": resistor(nl, "OUT_D", "COM"),
         "o_ser": resistor(nl, "OUT_D", "OUT_S"),
         "thr_r1": resistor(nl, "THR_PWM", "THR_1"), "thr_c1": Network(nl, "THR_1", "COM", "C"),
         "thr_r2": resistor(nl, "THR_1", "THR_F"), "thr_c2": Network(nl, "THR_F", "COM", "C"),
         "thr_adc": resistor(nl, "THR_PWM", "THR"),
         "g_r": resistor(nl, "3V3", "GATE_TMR"), "g_c": capacitor(nl, "GATE_TMR", "COM"),
         "r_r": resistor(nl, "3V3", "RECT_TMR"), "r_c": capacitor(nl, "RECT_TMR", "COM"),
         "half_top": resistor(nl, "3V3", "HALF"), "half_bot": resistor(nl, "HALF", "COM"),
         "ramp_r": resistor(nl, "3V3", ramp_switch(nl).pins["1"]),
         "ramp_s": Network(nl, ramp_switch(nl).pins["1"], "RECT_RAMP"), "ramp_c": capacitor(nl, "RECT_RAMP", "COM"),
         "bl_top": resistor(nl, "3V3", "V_RBLANK"), "bl_bot": resistor(nl, "V_RBLANK", "COM"),
         "dly_r": resistor(nl, "RECT_REQ", "RECT_RC"), "dly_c": capacitor(nl, "RECT_RC", "COM")}
    return r


def parallel(a, b):
    return a * b / (a + b)


# ----------------------------------------------------------------------------------------------- the sums


def bias(rp: float, rn: float, s: int) -> float:
    """What the bias currents add to IN+ against IN-, V, with rp and rn the resistances the inputs see: each input
    sources 0 to LM_IB, the two differ by LM_IO at most (SLCS142F p. 6). s = +1 the most, -1 the least."""
    if s > 0:
        return max(LM_IB * (rp - rn) + LM_IO * rn, LM_IO * rp)
    return min(LM_IB * (rp - rn) - LM_IO * rp, -LM_IO * rn)


def fixed_sum(nl, which: str, s: int) -> float:
    """MID's or OUT's trip level, V, by hand: s = +1 every tolerance high, -1 low. The monitored divider is on IN-,
    the reference through a resistor of about the divider's own on IN+, so that the bias currents cancel but for
    the offset current."""
    r = roles(nl)
    top = end(r["mid_top"], s) if which == "MID" else end(r["o33_top"], s) + end(r["o33_mid"], s)
    bot = end(r["mid_bot" if which == "MID" else "o33_bot"], -s)
    ref_r = end(r["mid_ref" if which == "MID" else "o33_ref"], s)
    k = bot / (top + bot)
    vref = 2.5 * (1 + s * REF)
    return (vref + bias(ref_r, parallel(top, bot), s) + s * LM_VOS) / k


def adjustable_sum(nl, volts: float, s: int) -> float:
    """The adjustable trip's level, V, for a threshold of `volts` at the output, by hand."""
    r = roles(nl)
    # the filter's resistors at their least: each error they carry is then at its most, whichever its sign
    v = {k: p.least for k, p in r.items() if k in ("thr_r1", "thr_r2", "thr_adc")}
    duty = min(volts / 35, 1.0)
    # the filter's capacitors at their least with the threshold across them;
    c1, c2 = (r[k].farads(lambda p: ceramic(p, 2.5 * duty)[0]) for k in ("thr_c1", "thr_c2"))
    top, bot = end(r["o_top"], s), end(r["o_bot"], -s)
    k = bot / (top + bot)
    vref = 2.5 * (1 + s * REF)
    # the buffer's output resistances: the filter's capacitor takes no average current, so THR_PWM's mean is
    # duty x VREF_T moved by duty (1 - duty) VREF_T (Rol - Roh) / R1; highest with Rol at its most and Roh at none,
    # lowest the other way. THR's branch draws through the same output.
    r1 = v["thr_r1"]
    share = 1 + r1 / v["thr_adc"]
    buf = vref * duty * (1 - duty) * (LVC_ROL if s > 0 else -LVC_ROH) / r1 * share
    pwd = s * PWD * TRIP_PWM_HZ * vref
    ripple = s * vref * duty * (1 - duty) / (TRIP_PWM_HZ * r1 * c1) \
        / (2 * math.pi * TRIP_PWM_HZ * v["thr_r2"] * c2) / 2
    thr_f = duty * vref + buf + pwd + ripple
    r_thr = end(r["thr_r1"], s) + end(r["thr_r2"], s)
    r_out = parallel(top, bot) + end(r["o_ser"], -s)
    return (thr_f + bias(r_thr, r_out, s) + s * LM_VOS) / k


TIMERS = {"g_r": "GATE_TMR", "r_r": "RECT_TMR"}


def hold_delay(nl, rkey: str, hi: bool) -> float:
    """From a hold flip-flop's Q to its switch's SEL: the inverter between them, if the drawing has one. rkey: the
    timer's resistor in roles(), g_r or r_r."""
    timer = TIMERS[rkey]
    sw = [p for p in nl.parts.values() if p.mpn.startswith("TMUX110") and p.pins.get("2") == nl.name(timer)]
    assert len(sw) == 1, timer
    via = [p for p in nl.parts.values() if p.mpn.startswith("SN74LVC1G04") and p.pins["4"] == sw[0].pins["4"]]
    return TPD["lvc04"][hi] if via else 0.0


def timer_start(nl, rkey: str, ckey: str) -> float:
    """The most a timer's capacitor holds, as a share of 3V3, when its switch opens. The comparator sees it below
    HALF, at the soonest, and lets go through the flip-flop, the inverter and the switch, each at its quickest; from
    HALF the switch (Ron at its most) takes it towards its share against the timer's own resistor meanwhile."""
    r = roles(nl)
    share = RON[1] / (r[rkey].least + RON[1])
    held = TPD["tlv3201"][0] + TPD["lvc74"][0] + hold_delay(nl, rkey, False) + TPD["tmux"][0]
    return share + 0.5 * math.exp(-held / (RON[1] * (val(r[ckey]) * (1 + CT) + PARASITIC[1])))


def timer_sum(nl, rkey: str, ckey: str, s: int) -> float:
    """From a timer's switch opening to its comparator's output, by hand: the RC to half of 3V3, s = +1 longest."""
    r = roles(nl)
    hi = s > 0
    tau = end(r[rkey], s) * (val(r[ckey]) * (1 + s * CT) + PARASITIC[hi])
    top, bot = end(r["half_top"], -s), end(r["half_bot"], s)
    k = bot / (top + bot)
    level = k + (s * VOS + (HYST / 2 if hi else 0)) / 3.3     # IN- at about VCC/2: no common-mode term
    start = 0 if hi else timer_start(nl, rkey, ckey)            # after the shortest request
    return tau * math.log((1 - start) / (1 - level)) + TPD["tmux"][hi] + TPD["tlv3201"][hi]


def rect_delay(nl, s: int) -> float:
    """From RECT_REQ rising to RECT_DLY rising at U713: U726 letting go, the RC from empty to the SN74LVC3G17's
    rising threshold, and the buffer. U726's S adds 6 pF, U725's input and the layout 0-10 pF more, and the high
    corner the driver's output resistance. U726's own delay counts only at the high corner: through R738 C717 already
    charges while the switch is still on, so at the low corner that delay adds next to nothing (0.05 ns)."""
    r = roles(nl)
    hi = s > 0
    sw = rect_switch(nl)
    # with U726: its S (6 pF, in its model) on RECT_RC
    added = PARASITIC[hi] if sw else (10e-12 if hi else 0)
    tau = (end(r["dly_r"], s) + (LVC_ROH if hi else 0)) * (val(r["dly_c"]) * (1 + s * CT) + added)
    return tau * math.log(1 / (1 - VT_PLUS[hi])) + TPD["lvc17"][hi] + (TPD["tmux"][1] if sw and hi else 0)


def rect_switch(nl):
    """(the switch that empties RECT_RC while RECT_REQ is low, the resistor between them), if there are any."""
    rc = nl.name("RECT_RC")
    for p in nl.parts.values():
        if p.mpn.startswith("TMUX1102"):
            series = Network(nl, "RECT_RC", p.pins["2"]) if p.pins["2"] != rc else None
            if series is None or series.parts:
                return p, series
    return None


def rc_ok_return_full(nl) -> float:
    """The least time from RECT_REQ falling to RC_OK rising: U714, U715, U728, the rectifier timer (at its quickest)
    and U718. Before this the gate cannot follow a new RECT_REQ."""
    return TPD["lvc04"][0] + TPD["lvc74"][0] + hold_delay(nl, "r_r", False) + timer_sum(nl, "r_r", "r_c", -1) \
        + TPD["lvc11"][0]


def rect_rc_left(nl, t: float) -> float:
    """RECT_RC's most volts t after RECT_REQ falls from a long request, at the slow corner: with the switch, it
    closes after its longest delay and empties C717 through the resistor in series and its most Ron; without it, C717
    runs down through R736, R743 and the driver's output resistance alone."""
    r = roles(nl)
    sw = rect_switch(nl)
    c = val(r["dly_c"]) * (1 + CT) + (PARASITIC[1] if sw else 10e-12)
    r_down = r["dly_r"].most + LVC_ROL
    if sw is None:
        return V3V3[1] * math.exp(-t / (r_down * c))
    t_on = max(t - TPD["tmux"][1], 0.0)
    r_sw = RON[1] + (sw[1].most if sw[1] else 0)
    return V3V3[1] * math.exp(-t / (r_down * c)) * math.exp(-t_on / (r_sw * c))


def race_window() -> float:
    """The longest RECT_REQ a gate command can leave in flight, at the slow corner. A RECT_REQ that rose more than
    (SN74LVC1G04 + SN74LVC1G11) before GATE_CMD has already pulled RC_OK low through U714 and U718; one that rises
    later is cut once GATE_CMD_N falls, the same two delays after GATE_CMD. A GATE_CMD pulse too short for the
    hold flip-flop to answer first lets RECT_REQ rise again until GC_OK falls (U707, U708, U711, U712)."""
    seen = TPD["lvc04"][1] + TPD["lvc11"][1]
    cut = TPD["lvc04"][1] + TPD["lvc11"][1]
    again = TPD["lvc04"][1] + TPD["lvc74"][1] + 2 * TPD["lvc11"][1]
    return seen + max(cut, again)


def rect_delay_from(nl, v0: float) -> float:
    """rect_delay at the quick corner with RECT_RC starting at v0 volts, not at none, as RECT_REQ rises."""
    r = roles(nl)
    sw = rect_switch(nl)
    tau = r["dly_r"].least * (val(r["dly_c"]) * (1 - CT) + (PARASITIC[0] if sw else 0))
    vtp = VT_PLUS[0] * V3V3[1]
    if v0 >= vtp:
        return 0.0
    return tau * math.log((V3V3[1] - v0) / (V3V3[1] - vtp)) + TPD["lvc17"][0]


def interlock_sums(nl, s: int) -> tuple[float, float]:
    """(A, B), by hand: A from GATE_OUT falling to RECT_DRV rising, B from RECT_DRV falling to GATE_OUT rising.
    A: GATE_CMD falls; GATE_CMD_N rises (SN74LVC1G04) and releases the hold flip-flop's PRE-bar, which its CLR-bar
    (the timer, long since run down) then clears (SN74LVC1G74); the switch opens, one inverter later (SN74LVC1G04);
    the timer runs to HALF; GC_OK and RECT_REQ follow (two SN74LVC1G11), RECT_DLY after its delay, and RECT_DRV (one
    more), less GATE_OUT's own fall (one, at its quickest). B from RECT_REQ falling, through U714, U715, U728, the
    timer, RC_OK and GATE_OUT, less RECT_DRV's own fall after RECT_REQ (U713, at its slowest)."""
    hi = s > 0
    a = TPD["lvc04"][hi] + TPD["lvc74"][hi] + hold_delay(nl, "g_r", hi) + timer_sum(nl, "g_r", "g_c", s) \
        + 3 * TPD["lvc11"][hi] + rect_delay(nl, s) - TPD["lvc11"][not hi]
    b = TPD["lvc04"][hi] + TPD["lvc74"][hi] + hold_delay(nl, "r_r", hi) + timer_sum(nl, "r_r", "r_c", s) \
        + 2 * TPD["lvc11"][hi] - TPD["lvc11"][not hi]
    return a, b


def needed() -> tuple[float, float]:
    """The least A and B the brief's 100 ns needs, with the link at 40-90 ns, trips_input's GATE_P to GATE_DRV and
    the input side's UCC27517A. A needs the gate's fall at its slowest: GATE_SRC's gate (SN74LVC1G0832), GATE_OK's
    (SN74LVC1G11) and what the least period adds to the fall, GATE_DRV's new gate (hw_common.GATE_PATH_ADDED, which
    tests/test_hw_trips_input.py keeps to the drawn sheet). B needs the gate's rise at its quickest: the least
    period's flip-flops only make it later, so it is taken as it was, through one SN74LVC1G0832 and one
    SN74LVC1G11 (drawn, it is 8.8 ns at the least, not 3.1)."""
    path = (TPD["lvc0832"][0] + TPD["lvc11"][0], TPD["lvc0832"][1] + TPD["lvc11"][1] + GATE_PATH_ADDED[1])
    a = INTERLOCK + LINK[1] + path[1] + UCC[1]
    b = INTERLOCK - LINK[0] - path[0] - UCC[0]
    return a, b


def ramp_sum(nl, s: int, top: str | None, left: float = 0.0) -> float:
    """RECT_DRV's on-time when the ramp passes HALF (top None) or V_RBLANK's level: the ramp starts as RECT_DLY
    rises, RECT_DRV one SN74LVC1G11 later (taken at its other extreme). left: what the ramp still holds as it starts, as
    a share of 3V3, beyond what U720's resistance leaves against R725."""
    r = roles(nl)
    hi = s > 0
    ohms = end(r["ramp_r"], s) + (end(r["ramp_s"], s) if r["ramp_s"].parts else 0.0)
    tau = ohms * (val(r["ramp_c"]) * (1 + s * CT) + RAMP_PARASITIC[hi])
    if top is None:
        t, b = end(r["half_top"], -s), end(r["half_bot"], s)
    else:
        t, b = end(r["bl_top"], -s), end(r["bl_bot"], s)
    k = b / (t + b)
    level = k + (s * (VOS + abs(1.65 - 3.3 * k) * 10 ** (-56 / 20)) + (HYST / 2 if hi else 0)) / 3.3
    start = (0 if hi else RON[1] / (r["ramp_r"].least + RON[1])) + left
    return (tau * math.log((1 - start) / (1 - level))
            + sum(TPD[x][hi] for x in ("tmux", "tlv3201", "lvc74", "lvc11")) - TPD["lvc11"][not hi])


def v3_comparator(nl):
    """The comparator that says 3V3 is bad: V3_BAD is its output."""
    return driver(nl, "V3_BAD", "TLV3201", "1")


def v3_inputs(nl) -> tuple[Network, Network]:
    """The resistors from the reference to its IN+ and from 3V3 to its IN- (SBOS561C p. 3: 3 IN+, 4 IN-)."""
    u = v3_comparator(nl)
    return resistor(nl, "VREF_T", u.pins["3"]), resistor(nl, "3V3", u.pins["4"])


def bad_level(nl, s: int, hyst: float = HYST) -> float:
    """3V3's level, V, at which V3_BAD changes, with every part the way that puts it highest (s = +1: 3V3 rising, V3_BAD
    lets go) or lowest (-1: 3V3 falling, V3_BAD comes). The reference and the offset are limits over temperature, and so
    is the bias current, taken the opposite way in the two inputs' resistors; the hysteresis has a typical figure only
    (1.2 mV, SBOS561C p. 5), counted as half of it each way."""
    ref, top = v3_inputs(nl)
    vref = 2.5 * (1 + s * REF)
    away = max(abs(vref - v / 2) for v in V5V) * TLV_CMRR + max(abs(v - 5) for v in V5V) * TLV_PSRR
    return vref + s * (VOS + hyst / 2 + away + TLV_IB * (ref.most + top.most))


def bad_tau(nl) -> float:
    """The longest time constant between 3V3 and the comparator's IN-, s."""
    u = v3_comparator(nl)
    return v3_inputs(nl)[1].most * (val(capacitor(nl, u.pins["4"], "COM")) * (1 + CT) + TLV_CIN)


def bad_corner(nl, s: int, hyst: float = HYST) -> dict:
    """Params and scale factors that put the simulated comparator's level where bad_level() has it, and its input's RC
    at the longest. The model's IN+ passes IN- by vos, so every error of the sum goes into vos."""
    vref = 2.5 * (1 + s * REF)
    centre = bad_level(nl, s, 0.0)
    cap = capacitor(nl, v3_comparator(nl).pins["4"], "COM")
    return {"params": {v3_comparator(nl).ref: f"vos={vref - centre!r} hyst={hyst}",
                       nl.one("REF3425").ref: f"vref={vref!r}"},
            "scale": {**scales(v3_inputs(nl)[1], 1), cap.ref: 1 + CT + TLV_CIN / val(cap)}}


def test_3v3_bad_reads_between_1_7_and_2_87_v(nl):
    """V3_BAD is high while 3V3 is under the trips' reference, both through resistors. Its level with every part at its
    limit stays above 1.7 V and under 2.87 V. How far 3V3 falls while the RC on it lags: tests/test_hw_board.py."""
    lo, hi = bad_level(nl, -1), bad_level(nl, 1)
    sim.note("low", lo)
    sim.note("high", hi)
    assert V3_BAD_WINDOW[0] < lo and hi < V3_BAD_WINDOW[1], f"{lo:.4f}-{hi:.4f} V"
    # both inputs inside the comparator's range, 0.2 V beyond either supply (p. 5), whatever 3V3 is
    assert max(V3V3[1], 2.5 * (1 + REF)) <= V5V[0] + 0.2


@pytest.mark.parametrize("which,limits", [("MID", MID_TRIP), ("OUT", OUT_TRIP)])
def test_fixed_trip_sums_are_inside_the_limits(nl, which, limits):
    lo, hi = fixed_sum(nl, which, -1), fixed_sum(nl, which, 1)
    assert limits[0] <= lo and hi <= limits[1], f"{lo:.3f}-{hi:.3f} V"


@pytest.mark.parametrize("volts", [1, 2, 5, 10, 17.5, 25, 33])
def test_adjustable_trip_sums_are_inside_the_limits(nl, volts):
    lo, hi = adjustable_sum(nl, volts, -1), adjustable_sum(nl, volts, 1)
    margin = 0.02 * volts + 0.1
    assert volts - margin <= lo and hi <= volts + margin, f"{lo:.3f}-{hi:.3f} V"


def test_comparator_offset_is_inside_5mv():
    assert LM_VOS <= VOS_MAX


def test_interlock_sums_allow_for_the_link(nl):
    a_need, b_need = needed()
    a, b = interlock_sums(nl, -1)
    assert a >= a_need and b >= b_need, f"A {a * 1e9:.1f} ns (needs {a_need * 1e9:.1f}), B {b * 1e9:.1f} ns " \
                                        f"(needs {b_need * 1e9:.1f})"


def test_rectifier_delay_outlasts_any_race(nl):
    """RECT_DRV needs RECT_REQ to have been high for RECT_DLY's delay: a RECT_REQ the gate cuts short never drives
    the rectifier, and one long enough to has already held GATE_OUT off through RC_OK."""
    assert rect_delay(nl, -1) > race_window(), f"{rect_delay(nl, -1) * 1e9:.1f} ns, {race_window() * 1e9:.1f} ns"


def test_rectifier_delay_starts_from_empty(nl):
    """A new RECT_REQ the gate can race comes once RC_OK is back, or up to U714 and U718's delay before (it has
    not yet pulled RC_OK low). By then RECT_RC must have run down far enough that RECT_DLY has fallen and the delay
    from there still outlasts any race."""
    t = rc_ok_return_full(nl) - (TPD["lvc04"][1] + TPD["lvc11"][1])
    left = rect_rc_left(nl, t)
    sim.note("rect_rc_left", left)
    assert left < VT_MINUS[0] * V3V3[0], f"{left:.3f} V at {t * 1e9:.1f} ns"
    d = rect_delay_from(nl, left)
    assert d > race_window(), f"{d * 1e9:.1f} ns from {left:.3f} V, {race_window() * 1e9:.1f} ns"


def test_rectifier_timer_sums_are_inside_their_windows(nl):
    """From an empty ramp: at rest, or after a pulse of RAMP_GATE or more at GATE_OUT (test_the_ramp_empties_between_
    drives). After a shorter pulse the blanking is under its limit: test_the_blanking_after_a_short_gate_pulse."""
    lo, hi = ramp_sum(nl, -1, None), ramp_sum(nl, 1, None)
    assert RECT_ON[0] <= lo and hi <= RECT_ON[1], f"{lo * 1e6:.3f}-{hi * 1e6:.3f} µs"
    assert ramp_sum(nl, -1, "bl") >= RECT_BLANK_MIN


def ramp_emptying(nl, gate: float) -> float:
    """How long U720 has, at least, to empty the ramp between two drives of the rectifier with a gate pulse of `gate`
    (at GATE_OUT) between them. From RECT_REQ's fall: RC_OK's return and GATE_OUT's rise, the pulse, the gate timer and
    RECT_REQ, and RECT_DLY's delay, each at its quickest; less RECT_DLY's own fall (C717 through R738 and U726 to
    U725's lowest falling threshold) and U720's switching, at their slowest."""
    falls = next(t for t in np.arange(0, 200e-9, 1e-9) if rect_rc_left(nl, t) <= VT_MINUS[0] * V3V3[1])
    return (rc_ok_return_full(nl) + TPD["lvc11"][0] + gate + TPD["lvc04"][0] + TPD["lvc74"][0]
            + hold_delay(nl, "g_r", False) + timer_sum(nl, "g_r", "g_c", -1) + 2 * TPD["lvc11"][0] + rect_delay(nl, -1)
            - falls - TPD["lvc17"][1] - TPD["tmux"][1])


def blanking_after(nl, gate: float) -> float:
    """The least blanking after a pulse of `gate` at GATE_OUT, from a ramp that had reached 3V3 in the drive before it:
    U720 empties C713 through R747 and R748, and the ramp starts from what is left."""
    r = roles(nl)
    ohms = RON[1] + (r["ramp_s"].most if r["ramp_s"].parts else 0.0)
    tau = ohms * (val(r["ramp_c"]) * (1 + CT) + RAMP_PARASITIC[1])
    return ramp_sum(nl, -1, "bl", math.exp(-ramp_emptying(nl, gate) / tau))


# s, at GATE_OUT: the length at which the blanking is held. Not a limit from elsewhere: the sum needs 188 ns, and this is
# above it. Firmware may send shorter pulses, and the drawn logic passes them: test_the_blanking_after_a_short_gate_pulse
RAMP_GATE = 200e-9
FIRMWARE_GATE = 100e-9      # firmware sends no shorter pulse (t_on_min_s, simulation/cosim/shim.c)
FIRMWARE_DEAD = 50e-9       # DEAD_TIME_S, firmware/ctrl/flyback.c: RECT_CMD's fall to GATE_CMD's rise


def test_the_ramp_empties_between_drives(nl):
    """The case that holds: after a pulse of RAMP_GATE or more at GATE_OUT the next blanking is RECT_BLANK_MIN or more,
    from a ramp that had reached 3V3. Shorter pulses do not hold it, and are the known-open case below."""
    w = blanking_after(nl, RAMP_GATE)
    figures = f"blanking {w * 1e9:.1f} ns after {RAMP_GATE * 1e9:.0f} ns at GATE_OUT"
    print(figures)
    assert w >= RECT_BLANK_MIN, figures


def firmware_gate(nl) -> float:
    """What is counted at GATE_OUT of firmware's shortest GATE_CMD when the rectifier's drive ended a dead time before it:
    GATE_CMD rises before RC_OK is back, and the front of the pulse is lost. Both dead time and pulse taken as exact."""
    return FIRMWARE_DEAD + FIRMWARE_GATE - rc_ok_return_full(nl) - TPD["lvc11"][1]


BLANK_OPEN = ("known open, for the owner: after a pulse under 188 ns (by sum) at GATE_OUT the on-time ramp is not empty, and "
              "the rectifier's blanking is under 150 ns. Nothing on the sheet bounds the pulse from below: U719 is an "
              "AND, and the hold flip-flops lengthen the dead times, not the pulse. Simulated at one corner, with no "
              "current at the blanking's end, the drive ends early and does not come again in that cycle. Its drives "
              "there were 102-159 ns wide, longer than these sums: test_a_short_blanking_only_ends_the_drive_early")


@pytest.mark.parametrize("gate, recorded", [
    pytest.param(lambda nl: 0.0, 47.03e-9, id="almost-no-pulse"),
    pytest.param(lambda nl: FIRMWARE_GATE, 131.62e-9, id="100ns-at-GATE_OUT"),
    pytest.param(firmware_gate, 116.37e-9, id="100ns-at-GATE_CMD-after-50ns"),
])
@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=BLANK_OPEN)
def test_the_blanking_after_a_short_gate_pulse(nl, gate, recorded):
    """The blanking after the shortest pulse the drawn hardware passes, which is one of almost no length, and after
    firmware's shortest, taken at GATE_OUT and at GATE_CMD. From a ramp that had reached 3V3, as in the case above."""
    g = gate(nl)
    w = blanking_after(nl, g)
    figures = f"blanking {w * 1e9:.2f} ns after {g * 1e9:.1f} ns at GATE_OUT, {RECT_BLANK_MIN * 1e9:.0f} needed"
    print(figures)
    keep(w, recorded, 0.05e-9, figures)
    if w < RECT_BLANK_MIN:
        raise KnownOpen(figures)


# ----------------------------------------------------------------------------------------------- the netlist


# The positions for two later fixes (protection gaps design, section 9): a solder jumper drawn bridged, in series, with
# footprints across it that are not fitted. Cut the bridge and fit the parts, and they are in the path. For each: the
# sheet, the bridged net, the part and pin the position is for, and the values of what goes across it, in series
FLYBACK_SHEET = SHEET.with_name("flyback.kicad_sch")
POSITIONS = [
    pytest.param(SHEET, "GATE_TMR", ("TMUX1102", "2"), ["10", "10"], id="U709"),
    pytest.param(SHEET, "RECT_TMR", ("TMUX1102", "2"), ["10", "10"], id="U716"),
    pytest.param(FLYBACK_SHEET, "VIN", ("SMCJ20A", "2"), ["SMCJ20A"], id="clamp"),
]
BRIDGED = "Jumper:SolderJumper_2_Bridged"


def position(nl, net: str) -> tuple:
    """(the bridged jumper on the net, the parts across it that are not fitted, in order from the jumper's pin 1)."""
    found = [p for p in nl.parts.values() if p.symbol == BRIDGED and nl.name(net) in p.pins.values()]
    assert len(found) == 1, f"{net}: bridged jumpers {[p.ref for p in found]}"
    (jumper,) = found
    ends = nl.drawn(jumper)     # the jumper's two nets as drawn, not joined
    chain, at = [], ends["1"]
    spare = [p for p in nl.parts.values() if p.dnp and len(p.pins) == 2]
    while at != ends["2"]:
        on = [p for p in spare if p not in chain and at in nl.drawn(p).values()]
        assert len(on) == 1, f"{jumper.ref}: {at} has {[p.ref for p in on]} not fitted"
        chain.append(on[0])
        (at,) = [n for n in nl.drawn(on[0]).values() if n != at]
    return jumper, chain


@pytest.mark.parametrize("sheet,net,through,values", POSITIONS)
def test_the_positions_closed_in_copper_change_no_net(sheet, net, through, values):
    """The bridge is drawn closed and read as closed: both its sides are the one net, with the name the net had, and
    every part on that net is on it whichever side of the bridge it is drawn. Of the fitted parts' pins the far side has
    only the one the position is for: the switch's, or the clamp's second TVS's anode. So the position is in that part's
    path and nothing else's, and cutting the bridge with nothing fitted opens that path alone."""
    nl = read(sheet)
    jumper, chain = position(nl, net)
    assert "_Bridged_" in jumper.footprint and not jumper.dnp
    assert set(jumper.pins.values()) == {nl.name(net)}
    assert sorted(p.value for p in chain) == sorted(values)
    assert all(p.dnp for p in chain)
    mpn, pin = through
    sides = [{(p.ref, n) for p in nl.parts.values() if not p.dnp and p is not jumper and p.symbol != "Connector:TestPoint"
              for n, at in nl.drawn(p).items() if at == end_} for end_ in nl.drawn(jumper).values()]
    far, near = sorted(sides, key=len)
    assert len(far) == 1 and near, f"{jumper.ref}: {far} | {near}"
    ((ref, number),) = far
    assert nl.parts[ref].mpn.startswith(mpn) and number == pin, (ref, number)
    # read as closed: one net, and what is on it is what is on the two sides, the jumper and what goes across it
    across = {(p.ref, n) for p in [jumper, *chain] for n in p.pins}
    points = {(p.ref, n) for p in nl.parts.values() if p.symbol == "Connector:TestPoint" for n in p.pins}
    assert nl.net(net) - across - points == far | near
    if mpn == "SMCJ20A":        # the spare TVS lies the way the clamp's own do, its anode on VIN
        assert nl.drawn(chain[0])["2"] == nl.name(net) and nl.drawn(chain[0])["1"] == nl.drawn(nl.parts[ref])[pin]


def test_the_positions_add_no_fitted_part():
    """bom.csv: the bridges are bare copper, so in no row at all; what goes across them is only in the rows of parts not
    fitted."""
    with open(ROOT / "hardware" / "channel" / "bom.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    listed = {fitted: {ref for r in rows if (r["fitted"] != "no") == fitted for ref in r["references"].split()}
              for fitted in (True, False)}
    for case in POSITIONS:
        sheet, net, _, values = case.values
        jumper, chain = position(read(sheet), net)
        assert jumper.ref not in listed[True] | listed[False], jumper.ref
        refs = {p.ref for p in chain}
        assert len(refs) == len(values) and refs <= listed[False] and not refs & listed[True], refs


def test_references_are_7xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+7\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. Besides those, KiCad reports only what follows from that: the
    two LVC inputs fed from a port alone (TRIP_PWM at U702, OUTPUT_ENABLE at U705; the link sheet drives them and
    holds them low with R502 and R503) are not driven, and a port that meets a single pin here is isolated. As on
    the other sheets, the ports KiCad names are checked to be ports, not to be all of them.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(PORTS)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert known == sorted([("pin_not_driven", "/: Symbol U702 Pin 1 [Input, Line]"),
                            ("pin_not_driven", "/: Symbol U705 Pin 3 [Input, Line]")]
                           + [("isolated_pin_label", f"/: Hierarchical Label '{n}'")
                              for n in ("VSW", "TRIP_PWM", "OUTPUT_ENABLE", "-5V")])


def test_every_trip_signal_has_a_test_point(nl):
    for net in TRIP_NETS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


def test_only_ports_and_no_global_labels(nl):
    """The isolated side has no global nets: every supply and signal leaves through a port. Nothing here meets
    VREF, the measurement's reference (design 4.4: the trips use their own)."""
    text = SHEET.read_text()
    assert "(global_label" not in text
    assert set(re.findall(r'\(lib_id "power:(\w+)"', text)) <= {"PWR_FLAG"}
    with pytest.raises(KeyError):
        nl.net("VREF")


def test_reference_is_its_own_and_decoupled(nl):
    """REF3425 (SBAS804G p. 4: 1 GND_F, 2 GND_S, 3 EN, 4 IN, 5 OUT_S, 6 OUT_F) on +9V3, enabled; 0.1 µF at its input
    and at least 0.1 µF at its output (pp. 6, 19)."""
    u = nl.one("REF3425")
    assert [u.pins[n] for n in "123456"] == [nl.name(n) for n in ("COM", "COM", "+9V3", "+9V3", "VREF_T", "VREF_T")]
    assert sum(val(p) for p in nl.between("+9V3", "COM") if kind(p) == "C") >= DECOUPLING
    assert sum(val(p) for p in nl.between("VREF_T", "COM") if kind(p) == "C") >= DECOUPLING


def test_every_ic_is_decoupled(nl):
    supply = {"TLV3201": ("5", "3V3"), "TLV3501": ("4", "3V3"), "TMUX1102": ("5", "3V3"),
              "SN74LVC1G74": ("8", "3V3"), "SN74LVC3G17": ("8", "3V3"),
              "SN74LVC1G04": ("5", "3V3"), "SN74LVC1G11": ("5", None), "TPS3809": ("3", "3V3"),
              "REF3425": ("4", "+9V3"), "LM2901AV": ("3", "+9V3")}
    ics = [p for p in nl.parts.values() if p.ref.startswith("U")]
    def on(u):
        """(its supply pin, the rail it must be on): "3V3 is bad" is said by the one comparator on +5V."""
        pin, rail = next(v for k, v in supply.items() if u.mpn.startswith(k))
        return pin, "+5V" if u is v3_comparator(nl) else rail
    for u in ics:
        pin, rail = on(u)
        if rail:
            assert u.pins[pin] == nl.name(rail), u.ref
        rail_net = u.pins[pin]
        caps = [p for p in nl.parts.values() if kind(p) == "C" and val(p) >= DECOUPLING and not p.dnp
                and sorted(p.pins.values()) == sorted([rail_net, nl.name("COM")])]
        assert caps, f"{u.ref} has no 100 nF on its supply"
    for rail in ("3V3", "+9V3", "+5V"):
        there = [u for u in ics if u.pins[on(u)[0]] == nl.name(rail)]
        caps = [p for p in nl.between(rail, "COM") if kind(p) == "C" and val(p) >= DECOUPLING]
        assert len(caps) >= len(there), f"{rail}: {len(caps)} capacitors for {len(there)} parts"


def test_3v3_bad_is_supplied_from_5v_and_decoupled(nl):
    """TLV3201 (SBOS561C p. 3: 1 OUT, 2 GND, 3 IN+, 4 IN-, 5 VCC) on +5V, so that it still answers with 3V3 at 0, with
    100 nF (p. 18); IN+ from the trips' reference and IN- from 3V3, so V3_BAD is high while 3V3 is under it. Nothing
    from 3V3 meets it but the net it watches. V3_BAD leaves the sheet and drives one BSS138 here."""
    u = v3_comparator(nl)
    assert u.pins["5"] == nl.name("+5V") and u.pins["2"] == nl.name("COM")
    assert [p for p in nl.between("+5V", "COM") if kind(p) == "C" and val(p) >= DECOUPLING]
    ref, top = v3_inputs(nl)
    assert ref.parts and top.parts
    assert nl.name("3V3") not in u.pins.values()
    meets = {(nl.parts[r].mpn[:6], pin) for r, pin in nl.net("V3_BAD") if nl.parts[r].symbol != "Connector:TestPoint"}
    assert meets == {("TLV320", "1"), ("BSS138", "1")}


def test_5v_and_3v3_cannot_power_each_other_through_3v3_bad(nl):
    """By the count the sheet uses for its other parts: an input of an unpowered part passes 10 µA at most (an LVC pin's
    Ioff). With +5V lost, the comparator's inputs are clamped to it (SBOS561C p. 4, note 2), so 3V3 and the reference
    each pass what their resistor lets through with the clamp's drop taken as none; what the two do to KILL is summed in
    tests/test_hw_board.py (test_kill_rises_with_a_rail_lost). With 3V3 lost, a powered comparator's input gives its
    bias current alone. No other part of the sheet joins the two."""
    ref, top = v3_inputs(nl)
    assert V3V3[1] / top.least <= LVC_IOFF, f"{V3V3[1] / top.least * 1e6:.1f} µA"
    assert 2.5 * (1 + REF) / ref.least <= LVC_IOFF, f"{2.5 * (1 + REF) / ref.least * 1e6:.1f} µA"
    assert TLV_IB <= LVC_IOFF
    both = [p.ref for p in nl.parts.values() if {nl.name("+5V"), nl.name("3V3")} <= set(p.pins.values())]
    assert both == []


def test_comparator_is_the_a_grade_lm2901():
    """The offset is multiplied by 14: the LM339's 15 mV (and the LM339A's, rated only to 70 °C) would not do."""
    rows = [r for r in csv.DictReader(open(ROOT / "hardware" / "lib" / "parts.csv")) if r["key"] == "lm2901av"]
    assert rows and rows[0]["mpn"].startswith("LM2901AV")


def test_fixed_trips_are_wired(nl):
    """Each LM2901AV output pulls FAULT_N down while its IN- is above its IN+: MID and OUT over their levels, OUT
    over THR_F, and +9V3 under about 6.2 V (P9_S below VREF_T), so that the trips still work while it falls."""
    lm = nl.one("LM2901AV")
    for inn, inp in (("MID_S", "MID_REF"), ("OUT_S33", "OUT33_REF"), ("OUT_S", "THR_F"), ("VREF_T", "P9_S")):
        p, n, o = LM_UNITS[lm_unit(nl, inn)]
        assert (lm.pins[p], lm.pins[o]) == (nl.name(inp), nl.name("FAULT_N")), inn
    assert lm.pins["3"] == nl.name("+9V3") and lm.pins["12"] == nl.name("COM")
    pull = resistor(nl, "FAULT_N", "3V3")
    assert val(pull) <= 10e3
    for a, b in (("+9V3", "P9_S"), ("P9_S", "COM")):
        resistor(nl, a, b)


def test_trip_latch_is_set_by_faults_output_enable_and_the_supervisor(nl):
    """SN74LVC1G74 (SCES794G p. 4: 1 CLK, 2 D, 3 Q-bar, 5 Q, 6 CLR-bar, 7 PRE-bar): preset while TRIP_SET_N is low,
    cleared only by a rising edge of TRIP_RESET (D at COM), never while a preset is held (p. 10). TRIP_SET_N =
    FAULT_N and OUTPUT_ENABLE and POR_N; POR_N is the TPS3809's RESET on 3V3."""
    latch = driver(nl, "TRIPPED", "SN74LVC1G74", "5")
    assert [latch.pins[n] for n in "12367"] == [nl.name(n) for n in ("TRIP_RESET", "COM", "TRIP_OK", "3V3",
                                                                    "TRIP_SET_N")]
    g = driver(nl, "TRIP_SET_N", "SN74LVC1G11", "4")
    assert ins_of(g) == {nl.name(n) for n in ("FAULT_N", "OUTPUT_ENABLE", "POR_N")}
    sup = nl.one("TPS3809")
    assert (sup.pins["2"], sup.pins["3"]) == (nl.name("POR_N"), nl.name("3V3"))


def test_gate_and_rectifier_logic(nl):
    """GATE_OUT = GATE_CMD and TRIP_OK and RC_OK. RECT_REQ = RECT_CMD and not GATE_CMD and GC_OK, RECT_DRV = RECT_REQ
    and RECT_OK and RECT_DLY, RECT_DLY being RECT_REQ through an RC and a Schmitt buffer (SN74LVC3G17, SCES470F p. 3:
    1 1A, 7 1Y; the other two inputs at COM). GC_OK: the gate timer has run out since GATE_CMD last fell, and
    TRIP_OK; RC_OK: the rectifier's has since RECT_REQ last fell, and RECT_REQ is low. Each timer's switch, a TMUX1102
    (on while SEL is low, SCDS410D p. 4), is held on through an inverter by a flip-flop that the drive presets (PRE-bar,
    a level) and that only the timer's own comparator, once the capacitor is below HALF, clears: however short the
    pulse, the timer starts again from empty. With both low, Q stays high (SCES794G p. 10), and so does Q-bar: the
    switch must follow Q, not Q-bar. The on-time ramp runs from RECT_DLY."""
    g = driver(nl, "GATE_OUT", "SN74LVC1G11", "4")
    assert ins_of(g) == {nl.name(n) for n in ("GATE_CMD", "TRIP_OK", "RC_OK")}
    r = driver(nl, "RECT_REQ", "SN74LVC1G11", "4")
    assert ins_of(r) == {nl.name(n) for n in ("RECT_CMD", "GATE_CMD_N", "GC_OK")}
    d = driver(nl, "RECT_DRV", "SN74LVC1G11", "4")
    assert ins_of(d) == {nl.name(n) for n in ("RECT_REQ", "RECT_OK", "RECT_DLY")}
    buf = nl.one("SN74LVC3G17")
    assert [buf.pins[n] for n in "134678"] == [nl.name(n) for n in ("RECT_RC", "COM", "COM", "COM", "RECT_DLY",
                                                                     "3V3")]
    assert ins_of(driver(nl, "GC_OK", "SN74LVC1G11", "4")) == {nl.name(n) for n in ("GATE_CHG", "GATE_HOLD_N",
                                                                                     "TRIP_OK")}
    assert ins_of(driver(nl, "RC_OK", "SN74LVC1G11", "4")) == {nl.name(n) for n in ("RECT_CHG", "RECT_HOLD_N",
                                                                                     "RECT_REQ_N")}
    for name, pre in (("GATE", "GATE_CMD_N"), ("RECT", "RECT_REQ_N")):
        ff = driver(nl, f"{name}_HOLD", "SN74LVC1G74", "5")
        assert [ff.pins[n] for n in "12367"] == [nl.name(n) for n in ("COM", "COM", f"{name}_HOLD_N", f"{name}_CHG",
                                                                     pre)]
        c = driver(nl, f"{name}_CHG", "TLV3201", "1")
        assert (c.pins["3"], c.pins["4"]) == (nl.name(f"{name}_TMR"), nl.name("HALF"))
        sw = driver(nl, f"{name}_TMR", "TMUX1102", "2")
        assert (sw.pins["1"], sw.pins["4"]) == (nl.name("COM"), nl.name(f"{name}_EMPTY_N"))
        assert driver(nl, f"{name}_EMPTY_N", "SN74LVC1G04", "4").pins["2"] == nl.name(f"{name}_HOLD")
    assert driver(nl, "GATE_CMD_N", "SN74LVC1G04", "4").pins["2"] == nl.name("GATE_CMD")
    assert driver(nl, "RECT_REQ_N", "SN74LVC1G04", "4").pins["2"] == nl.name("RECT_REQ")
    zc = driver(nl, "RECT_OK", "SN74LVC1G74", "3")
    assert [zc.pins[n] for n in "1267"] == [nl.name(n) for n in ("RECT_TIMEOUT", "3V3", "RECT_BLANK_DONE", "ZC_N")]
    ramp = ramp_switch(nl)
    assert ramp.pins["2"] == nl.name("COM")
    # it empties the ramp through resistors of its own, and R725 charges it from the switch's side of them
    assert Network(nl, ramp.pins["1"], "RECT_RAMP").parts, "nothing in series between the switch and RECT_RAMP"
    assert Network(nl, "3V3", ramp.pins["1"]).parts, "the ramp's charging resistor is not on the switch's side"
    # RECT_RC emptied while RECT_REQ is low: a TMUX1102 is on while SEL is low (SCDS410D p. 4)
    assert rect_switch(nl) is not None, "nothing empties RECT_RC"
    empty, series = rect_switch(nl)
    assert series is not None and series.parts, "nothing in series between the switch and RECT_RC"
    assert [empty.pins[n] for n in "1345"] == [nl.name(n) for n in ("COM", "COM", "RECT_REQ", "3V3")]


def test_zero_current_comparator_reads_vsw_through_its_clamp(nl):
    """TLV3501 (SBOS321E p. 3: 1 -IN, 2 V-, 3 +IN, 4 V+, 5 OUT, 6 SHDN) on 3V3, enabled (SHDN at V-): -IN is VSW
    through the BSS131 cascode (its gate held at 3V3) and a resistor, clamped by the BAT54S to COM and 3V3."""
    u = nl.one("TLV3501")
    assert [u.pins[n] for n in "123456"] == [nl.name(n) for n in ("VSW_C", "COM", "ZC_REF", "3V3", "ZC_N", "COM")]
    q = nl.one("BSS131")
    assert (q.pins["3"], q.pins["2"]) == (nl.name("VSW"), nl.name("VSW_S"))
    resistor(nl, "VSW_S", "VSW_C")
    d = nl.one("BAT54S")
    assert [d.pins[n] for n in "123"] == [nl.name(n) for n in ("COM", "3V3", "VSW_C")]


def test_kill_is_made_from_mid_and_held_off(nl):
    """KILL: MID through a resistor, clamped by the Zener; two BSS138 in series to COM hold it low, one switched by
    TRIP_OK and one by +5V, each with a pull-down on its gate. A third pulls the +5V one's gate to COM while V3_BAD is
    high (its own gate's pull-down is on the flyback sheet)."""
    resistor(nl, "MID", "KILL")
    z = nl.one("BZT52C10")
    assert (z.pins["1"], z.pins["2"]) == (nl.name("KILL"), nl.name("COM"))
    qs = [p for p in nl.parts.values() if p.mpn.startswith("BSS138")]
    # a third turns the +5V one off while 3V3 is bad
    (off,) = [q for q in qs if q.pins["1"] == nl.name("V3_BAD")]
    qs.remove(off)
    assert len(qs) == 2
    top = next(q for q in qs if q.pins["3"] == nl.name("KILL"))
    bot = next(q for q in qs if q is not top)
    assert top.pins["2"] == bot.pins["3"] and bot.pins["2"] == nl.name("COM")
    assert top.pins["1"] == nl.name("TRIP_OK")
    resistor(nl, "+5V", bot.pins["1"])
    assert (off.pins["2"], off.pins["3"]) == (nl.name("COM"), bot.pins["1"])
    for q in (top, bot):
        assert [p for p in nl.between(q.pins["1"], "COM") if kind(p) == "R"], q.ref


def test_inputs_rest_at_their_safe_level(nl):
    for net, rail in PULLS.items():
        found = [p for p in nl.between(net, rail) if kind(p) == "R"]
        assert len(found) == 1 and val(found[0]) <= PULL_MAX, f"{net}: {[p.ref for p in found]}"


def test_controller_pins_meet_only_safe_parts(nl):
    """The channel controller's logic pins on this sheet (pins.csv) meet only resistors, capacitors and LVC pins
    on the same 3V3, which take 6.5 V with VCC at 0 and pass at most 10 µA then (Ioff), so that neither side can
    power the other. THR is the one fed from another rail: VREF_T's buffer through 100 kOhm, at most 25.5 µA into
    PB0 while 3V3 is still off at start-up, against the rail's own load."""
    channel = {row["signal"] for row in csv.DictReader(PINS.open()) if row["board"] == "channel"}
    assert set(CONTROLLER) <= channel
    for net in CONTROLLER:
        for ref, pin in nl.net(net):
            part = nl.parts[ref]
            if part.symbol == "Connector:TestPoint" or kind(part) in ("R", "C"):
                continue
            assert part.mpn.startswith("SN74LVC"), f"{net} meets {ref} ({part.mpn})"
    thr = resistor(nl, "THR_PWM", "THR")
    assert 2.5 / thr.least <= 25.5e-6


# ----------------------------------------------------------------------------------------------- simulations


def node(nl, net: str, inst: str = "x1") -> str:
    """The node of one of the sheet's own nets inside an instance."""
    return f"{inst}.n_" + re.sub(r"\W", "_", nl.name(net).replace("+", "p").replace("-", "m"), flags=re.ASCII).lower()


def pwm(volts: float) -> str:
    """TRIP_PWM for a threshold of `volts` at the output: 3.3 V for duty volts/35 at TRIP_PWM_HZ."""
    duty = volts / 35
    if duty <= 0:
        return "0"
    if duty >= 1:
        return "3.3"
    period = 1 / TRIP_PWM_HZ
    return f"PULSE(0 3.3 0 1n 1n {duty * period - 1e-9!r} {period!r})"


def thr_ic(nl, volts: float, inst: str = "x1", thr: str = "thr") -> str:
    """The filters' settled state for a threshold, as the operating point of a PWM-driven RC is not. thr: THR's
    node outside the instance."""
    v = 2.5 * min(max(volts / 35, 0), 1)
    return ".ic " + " ".join(f"v({n})={v!r}" for n in (node(nl, "THR_1", inst), node(nl, "THR_F", inst), thr))


SUPPLY_NODES = {"COM": "0", "+9V3": "p9v3", "+5V": "p5v", "-5V": "m5v", "3V3": "v3v3"}
SUPPLY_DEFAULT = {"+9V3": "9.3", "+5V": "5", "-5V": "-5", "3V3": "3.3"}
LOADS = ("Cl_gate gate_out 0 5p\nRl_gate gate_out 0 1e9\nCl_rect rect_drv 0 5p\nRl_rect rect_drv 0 200k\n"
         "Cl_kill kill 0 100p\nRl_kill kill 0 1e9\nCl_trip tripped 0 5p\nRl_trip tripped 0 1e9\n"
         "Cl_thr thr 0 5p\nRl_thr thr 0 1e9\n"
         "Rl_bad v3_bad 0 750")     # the flyback sheet's pull-down


def corner(nl, block: str, s: int) -> dict:
    """Params and scale factors for one block's corner: s = +1 high (later, longer, trips higher), -1 low."""
    r = roles(nl)
    lm = nl.one("LM2901AV")
    params, scale = {}, {}
    if block in ("MID", "OUT", "THR"):
        unit = lm_unit(nl, {"MID": "MID_S", "OUT": "OUT_S33", "THR": "OUT_S"}[block])
        # the output sinks once IN- passes IN+ by vos; the offset current comes out of IN+
        # out of IN+ ib + ios, out of IN- ib: the high corner IN+ 500 nA and IN- 300 nA, the low the other way
        params[lm.ref] = f"vos{unit}={s * LM_VOS} ib={LM_IB - LM_IO * (s > 0)} ios={s * LM_IO} tpd={LM_TPD}"
        params[nl.one("REF3425").ref] = f"vref={2.5 * (1 + s * REF)}"
        tops = {"MID": ("mid_top",), "OUT": ("o33_top", "o33_mid"), "THR": ("o_top",)}[block]
        bot = {"MID": "mid_bot", "OUT": "o33_bot", "THR": "o_bot"}[block]
        refs = {"MID": ("mid_ref",), "OUT": ("o33_ref",), "THR": ("thr_r1", "thr_r2")}[block]
        for name in tops + refs:
            scale |= scales(r[name], s)
        for name in (bot, "o_ser") if block == "THR" else (bot,):
            scale |= scales(r[name], -s)
    elif block in ("gate", "rect", "ramp"):
        return mixed(nl, **{k: s for k in MIXED})
    return {"params": params, "scale": scale}


# the parts of the interlock whose tolerances mixed() sets independently: the logic's delays, each timer's path
# (its RC, switch and comparator), HALF, the on-time ramp, RECT_DLY's RC and switch, and U725's two thresholds
MIXED = ("logic", "gate", "rect", "half", "ramp", "dly", "vtp", "vtn")


def mixed(nl, logic: int, gate: int, rect: int, half: int, ramp: int, dly: int, vtp: int, vtn: int) -> dict:
    """Params and scale factors with each of MIXED at its own end: +1 later or longer (for half and the
    thresholds, higher), -1 the other way."""
    r = roles(nl)
    params, scale = {}, {}
    # a switch or comparator is in the path of the timer node on its S or D, or on its IN+ or IN-
    path = {nl.name(net): s for net, s in (("GATE_TMR", gate), ("RECT_TMR", rect), ("RECT_RAMP", ramp),
                                            (ramp_switch(nl).pins["1"], ramp),
                                            ("RECT_RC", dly))}
    rc_switch = rect_switch(nl)
    lo = logic > 0
    for p in nl.parts.values():
        if p.mpn.startswith("SN74LVC1G11"):
            params[p.ref] = f"tpd={TPD['lvc11'][lo]}"
        elif p.mpn.startswith("SN74LVC1G74"):
            params[p.ref] = f"tpd={TPD['lvc74'][lo]}"
        elif p.mpn.startswith("SN74LVC1G04"):
            params[p.ref] = f"tpd={TPD['lvc04'][lo]}"
        elif rc_switch and p is rc_switch[0]:
            params[p.ref] = f"ron={RON[dly > 0]} tt={TPD['tmux'][dly > 0]}"     # +1: empties RECT_RC slowest
        elif p.mpn.startswith("TMUX110"):
            s = next(path[p.pins[n]] for n in "12" if p.pins.get(n) in path)
            params[p.ref] = f"ron={RON[s < 0]} tt={TPD['tmux'][s > 0]}"
        elif p.mpn.startswith("TLV3201") and p is not v3_comparator(nl):      # V3_BAD is in no path of the interlock
            s = next(path[p.pins[n]] for n in "34" if p.pins.get(n) in path)
            params[p.ref] = f"vos={s * VOS} hyst={HYST if s > 0 else 0} tpd={TPD['tlv3201'][s > 0]}"
        elif p.mpn.startswith("SN74LVC3G17"):
            params[p.ref] = f"tpd={TPD['lvc17'][dly > 0]} vtp={VT_PLUS[vtp > 0]} vtn={VT_MINUS[vtn > 0]}"
    for k, s in (("ramp_r", ramp), ("ramp_s", ramp), ("bl_bot", ramp), ("bl_top", -ramp), ("g_r", gate), ("r_r", rect),
                 ("half_bot", half), ("half_top", -half)):
        scale |= scales(r[k], s)
    # the models hold 6 pF at each switch's S already; the high end adds the other 10 pF
    for k, s in (("g_c", gate), ("r_c", rect)):
        scale[r[k].ref] = 1 + s * CT + (PARASITIC[1] - PARASITIC[0]) / val(r[k]) * (s > 0)
    scale[r["ramp_c"].ref] = 1 + ramp * CT + 10e-12 / val(r["ramp_c"]) * (ramp > 0)
    # the driver's output resistance, in series with R736 and R743, as the same share more of each
    most = r["dly_r"].most
    scale |= {ref: f * ((most + LVC_ROH) / most if dly > 0 else 1) for ref, f in scales(r["dly_r"], dly).items()}
    scale[r["dly_c"].ref] = 1 + dly * CT + 10e-12 / val(r["dly_c"]) * (dly > 0)
    return {"params": params, "scale": scale}


def scaled(text: str, c: dict | None) -> str:
    if not c:
        return text

    def fix(m):
        return f"{m[1]}{float(m[3]) * c['scale'][m[2]]!r}" if m[2] in c["scale"] else m[0]
    return re.sub(r"^([RC]_(\w+) \S+ \S+ )(\S+)$", fix, text, flags=re.M)


def run(nl, measures: str, stop: str, supplies=None, sources=None, drives=None, c=None, params=None, tmax="10n",
        extra="", thr=4.13, waves: str = "") -> sim.Result:
    """supplies: a rail to its source's wave. sources: MID, OUT and VSW, ideal. drives: the controller's and the
    isolator's pins, through DRIVE_OHMS; TRIP_PWM follows `thr` (output volts) unless drives sets it. waves:
    vectors to write, as a wrdata list."""
    c = c or {"params": {}, "scale": {}}
    text = scaled(spice.subckt(nl, "trips_output", PORTS, {**c["params"], **(params or {})}), c)
    nodes = {p: SUPPLY_NODES.get(p, p.lower().replace("-", "m").replace("+", "p")) for p in PORTS}
    lines = [f"X1 {' '.join(nodes[p] for p in PORTS)} trips_output"]
    for rail, wave in {**SUPPLY_DEFAULT, **(supplies or {})}.items():
        lines.append(f"V_{nodes[rail]} {nodes[rail]} 0 {wave}")
    for net, wave in {"MID": "32", "OUT": "3.3", "VSW": "-0.05", **(sources or {})}.items():
        lines.append(f"V_{net} {nodes[net]} 0 {wave}")
    for net, wave in {"GATE_CMD": "0", "RECT_CMD": "0", "TRIP_RESET": "0", "OUTPUT_ENABLE": "3.3",
                      "TRIP_PWM": pwm(thr), **(drives or {})}.items():
        n = nodes[net]
        lines += [f"Vd_{n} d_{n} 0 {wave}", f"Rd_{n} d_{n} {n} {DRIVE_OHMS}"]
    lines += [LOADS, thr_ic(nl, thr), extra]
    if waves:
        measures += f"\nset wr_vecnames\nset wr_singlescale\nwrdata waves.txt {waves}"
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "1n",
                                   "stop": f"{stop} 0 {tmax}", "measures": measures})


# ------------------------------------------------------------------ fixed and adjustable trips at their corners


def level(nl, block: str, s: int, volts: float = 0.0) -> float:
    """The simulated trip level, V: MID or OUT ramps slowly through the window; FAULT_N falls; the level is the
    ramp's value one comparator delay earlier."""
    if block == "MID":
        lo, hi = MID_TRIP[0] - 0.3, MID_TRIP[1] + 0.3
    elif block == "OUT":
        lo, hi = OUT_TRIP[0] - 0.3, OUT_TRIP[1] + 0.3
    else:
        margin = 0.02 * volts + 0.1
        lo, hi = volts - 1.3 * margin, volts + 1.3 * margin
    t0, t1 = 20e-6, 1.02e-3
    wave = f"PWL(0 {lo} {t0} {lo} {t1} {hi})"
    sources = {"MID": wave} if block == "MID" else {"OUT": wave, "MID": "32"}
    thr = 40 if block in ("MID", "OUT") else volts
    m = run(nl, f"meas tran t_f when v({node(nl, 'FAULT_N')})=1.65 fall=1", "1.04m", sources=sources,
            c=corner(nl, block, s), thr=thr, tmax="200n").meas
    t = m["t_f"] - LM_TPD
    return lo + (hi - lo) * (t - t0) / (t1 - t0)


@pytest.mark.parametrize("block,limits", [("MID", MID_TRIP), ("OUT", OUT_TRIP)])
def test_fixed_trips_at_the_worst_case(nl, block, limits):
    lo, hi = level(nl, block, -1), level(nl, block, 1)
    sim.note("low", lo)
    sim.note("high", hi)
    assert limits[0] <= lo and hi <= limits[1], f"{lo:.3f}-{hi:.3f} V"


@pytest.mark.parametrize("volts", [1, 10, 33])
def test_adjustable_trip_at_the_worst_case(nl, volts):
    lo, hi = level(nl, "THR", -1, volts), level(nl, "THR", 1, volts)
    sim.note("low", lo)
    sim.note("high", hi)
    margin = 0.02 * volts + 0.1
    assert volts - margin <= lo and hi <= volts + margin, f"{lo:.3f}-{hi:.3f} V"


ACTS = """meas tran t_trip when v(tripped)=1.65 rise=1
meas tran t_gate when v(gate_out)=1.65 fall=1
meas tran t_kill when v(kill)={kill} rise=1"""


@pytest.mark.parametrize("case", ["MID", "OUT", "THR"])
def test_each_trip_acts_within_5us(nl, case):
    """A step through the level at 50 µs, the gate command held high: TRIPPED rises, GATE_OUT falls and KILL rises
    within 5 µs, the LM2901AV at its typical 1.3 µs (it has no maximum)."""
    step = "PWL(0 {a} 50u {a} 50.01u {b})"
    if case == "MID":
        sources, thr = {"MID": step.format(a=34, b=36)}, 40
    elif case == "OUT":
        sources, thr = {"OUT": step.format(a=32, b=34)}, 40
    else:
        sources, thr = {"OUT": step.format(a=9.5, b=10.7)}, 10
    m = run(nl, ACTS.format(kill=KILL_HIGH), "60u", sources=sources, thr=thr,
            drives={"GATE_CMD": "PWL(0 0 10u 0 10.002u 3.3)"}).meas
    for name in ("t_trip", "t_gate", "t_kill"):
        assert 50e-6 < m[name] <= 50e-6 + ACT, f"{name} {m[name] * 1e6:.2f} µs"


# TRIP_PWM lost, the case of tests/test_trips.py (test_lost_threshold_signal_trips) and its limit: the threshold is
# 4.13 V with OUT at 3.3 V, the signal goes at 0.2 ms and KILL rises by 1.2 ms
LOST_THR, LOST_AT, LOST_BY = 4.13, 0.2e-3, 1.2e-3


def lost_signal(nl) -> float:
    """When KILL passes the test's 1.65 V, in tests/test_trips.py's time, with everything the way that makes it late:
    OUT's comparator, dividers, reference and the filter's resistors at corner(THR, +1); C704 and C705 at their most
    (10% for tolerance and a further 15% for temperature), with no credit for DC bias; the buffer at its largest
    resistance to COM, in R701 and in the duty's mean, with the link's pulse width distortion; the logic, KILL's chain
    and the BSS138s' leakage at their most. The signal goes at the end of a pulse, when the filter holds most, after 3 ms of running."""
    r, c = roles(nl), corner(nl, "THR", 1)
    params, scale = c["params"], c["scale"]
    for ref in r["thr_r1"].refs:
        scale[ref] *= 1 + LVC_ROL / r["thr_r1"].most
    scale |= scales(resistor(nl, "MID", "KILL"), 1)
    scale |= {p.ref: ceramic(p, 0)[1] for k in ("thr_c1", "thr_c2") for p in r[k].parts}
    for p in nl.parts.values():
        for mpn, kind_of in (("SN74LVC1G11", "lvc11"), ("SN74LVC1G74", "lvc74"), ("SN74LVC1G04", "lvc04")):
            if p.mpn.startswith(mpn):
                params[p.ref] = f"tpd={TPD[kind_of][1]}"
        if p.mpn.startswith("BSS138"):
            params[p.ref] = "vth=1.5 ileak=5u"
    duty, period, lost = LOST_THR / 35, 1 / TRIP_PWM_HZ, 3e-3
    r1 = r["thr_r1"].least
    duty += duty * (1 - duty) * LVC_ROL / r1 * (1 + r1 / r["thr_adc"].least) + PWD * TRIP_PWM_HZ
    points = ["0 0"]
    for k in reversed(range(round(lost / period))):
        end_, start = lost - k * period, lost - k * period - duty * period
        points += [f"{start:.9g} 0", f"{start + 1e-9:.9g} 3.3", f"{end_ - 1e-9:.9g} 3.3", f"{end_:.9g} 0"]
    m = run(nl, f"meas tran before max v(kill) from=10u to={lost}\nmeas tran t_kill when v(kill)=1.65 rise=1\n"
                "meas tran t_gate when v(gate_out)=1.65 fall=last", "5m", c=c, tmax="200n", thr=duty * 35,
            drives={"TRIP_PWM": f"PWL({' '.join(points)})", "GATE_CMD": "PWL(0 0 10u 0 10.002u 3.3)"}).meas
    assert m["before"] < LOW and lost < m["t_gate"] <= m["t_kill"] + 1e-6, m
    return m["t_kill"] - lost + LOST_AT


def test_a_lost_threshold_signal_trips_at_the_worst_case(nl):
    """TRIP_PWM lost and stuck low, every part of its path at its slow end, against tests/test_trips.py's limit."""
    t = lost_signal(nl)
    figures = f"KILL at {t * 1e3:.4f} ms against {LOST_BY * 1e3:.1f} ms"
    sim.note("lost_kill", t)
    assert t <= LOST_BY, figures


# ------------------------------------------------------------------ the latch


def test_a_reset_held_high_cannot_clear_the_latch(nl):
    """TRIP_RESET high from the start; MID over 35 V from 20 to 30 µs; the latch stays set to the end."""
    m = run(nl, "meas tran held min v(tripped) from=35u to=80u\nmeas tran gate max v(gate_out) from=35u to=80u",
            "80u", sources={"MID": "PWL(0 32 20u 32 20.01u 36 30u 36 30.01u 32)"},
            drives={"TRIP_RESET": "3.3", "GATE_CMD": "PULSE(0 3.3 1u 2n 2n 2.5u 5u)"}).meas
    assert m["held"] > 3.0 and m["gate"] < LOW


def test_a_fault_still_present_cannot_be_reset(nl):
    m = run(nl, "meas tran held min v(tripped) from=25u to=80u", "80u",
            sources={"MID": "PWL(0 32 20u 32 20.01u 36)"},
            drives={"TRIP_RESET": "PULSE(0 3.3 40u 2n 2n 5u 10u)"}).meas
    assert m["held"] > 3.0


def test_a_reset_edge_clears_the_latch_once_the_fault_has_gone(nl):
    m = run(nl, "meas tran during min v(tripped) from=25u to=39u\nmeas tran after max v(tripped) from=42u to=80u\n"
                "meas tran gate max v(gate_out) from=45u to=80u", "80u",
            sources={"MID": "PWL(0 32 20u 32 20.01u 36 30u 36 30.01u 32)"},
            drives={"TRIP_RESET": "PWL(0 0 40u 0 40.002u 3.3 45u 3.3 45.002u 0)",
                    "GATE_CMD": "PULSE(0 3.3 1u 2n 2n 2.5u 5u)"}).meas
    assert m["during"] > 3.0 and m["after"] < LOW and m["gate"] > 3.0


def test_output_enable_low_sets_the_latch(nl):
    """OUTPUT_ENABLE low for 1 µs at 20 µs sets the latch, which then holds after OUTPUT_ENABLE returns."""
    m = run(nl, "meas tran before max v(tripped) from=0 to=19u\nmeas tran held min v(tripped) from=21u to=60u\n"
                "meas tran gate max v(gate_out) from=21u to=60u", "60u",
            drives={"OUTPUT_ENABLE": "PWL(0 3.3 20u 3.3 20.002u 0 21u 0 21.002u 3.3)",
                    "GATE_CMD": "PULSE(0 3.3 1u 2n 2n 2.5u 5u)"}).meas
    assert m["before"] < LOW and m["held"] > 3.0 and m["gate"] < LOW


@pytest.mark.parametrize("rail,wave", [("3V3", "PWL(0 3.3 20u 3.3 25u 2.5 60u 2.5 65u 3.3)"),
                                       ("+9V3", "PWL(0 9.3 20u 9.3 60u 5 100u 5 140u 9.3)")])
def test_a_supply_sag_sets_the_latch(nl, rail, wave):
    """3V3 below the TPS3809's 2.93 V, or +9V3 below about 6.2 V while the comparators still work: the latch sets
    and holds. The TPS3809 is given its shortest delay here (it holds POR_N low 120-280 ms after, SLVS228D p. 6)."""
    m = run(nl, "meas tran held min v(tripped) from=150u to=200u", "200u", supplies={rail: wave},
            params={nl.one("TPS3809").ref: "td=50u"}).meas
    assert m["held"] > 3.0


# ------------------------------------------------------------------ KILL


@pytest.mark.parametrize("mid", [3, 32])
@pytest.mark.parametrize("missing", [("3V3",), ("+5V",), ("3V3", "+5V")])
def test_kill_is_high_while_a_logic_supply_is_missing(nl, mid, missing):
    """MID 3 or 32 V; 3V3, +5V or both at 0. The BSS138s leak 5 µA (their most at 150 °C) and the gates are at
    their highest threshold."""
    params = {p.ref: "vth=1.5 ileak=5u" for p in nl.parts.values() if p.mpn.startswith("BSS138")}
    m = run(nl, "meas tran kill min v(kill) from=10u to=20u", "20u", supplies={r: "0" for r in missing},
            sources={"MID": str(mid)}, params=params, thr=0).meas
    assert m["kill"] >= KILL_HIGH, f"{m['kill']:.3f} V"


def test_kill_is_low_while_running_and_clamped_when_high(nl):
    """Running, MID just under its trip, the BSS138s at their highest threshold: KILL low. With 3V3 off and MID at
    40 V, the Zener at its highest: KILL under the gate's 20 V."""
    params = {p.ref: "vth=1.5" for p in nl.parts.values() if p.mpn.startswith("BSS138")}
    m = run(nl, "meas tran low max v(kill) from=5u to=20u", "20u", sources={"MID": "34.5"}, params=params).meas
    assert m["low"] <= LOW
    m = run(nl, "meas tran high max v(kill) from=5u to=20u", "20u", sources={"MID": "40"},
            supplies={"3V3": "0"}, params={nl.one("BZT52C10").ref: "bv=10.6"}).meas
    assert m["high"] <= KILL_MAX


# ------------------------------------------------------------------ the zero-current comparator's input


@pytest.mark.parametrize("vth", [0.8, 1.8])
@pytest.mark.parametrize("v3", [3.248, 3.377])
def test_tlv3501_input_stays_within_its_supply(nl, vth, v3):
    """VSW from -1 to 110 V, slowly and in 20 ns edges, with the BSS131 at either threshold (Infineon p. 2) and 3V3
    at either end of its tolerance: -IN stays within 0.3 V of COM and 3V3 (SBOS321E p. 4)."""
    wave = "PWL(0 -1 10u -1 20u 110 30u 110 30.02u -1 35u -1 35.02u 110 37.5u 110 37.52u -1 40u -1 50u -1)"
    m = run(nl, f"meas tran lo min v({node(nl, 'VSW_C')}) from=1u to=50u\n"
                f"meas tran hi max v({node(nl, 'VSW_C')}) from=1u to=50u", "50u", sources={"VSW": wave},
            supplies={"3V3": str(v3)}, params={nl.one("BSS131").ref: f"vth={vth}"}, tmax="2n").meas
    assert m["lo"] >= -0.3 and m["hi"] <= v3 + 0.3, f"{m['lo']:.3f} to {m['hi']:.3f} V"


# ------------------------------------------------------------------ the rectifier's own limits


def rect_width(nl, s: int, vsw: str = "-0.05") -> float:
    m = run(nl, "meas tran t_on when v(rect_drv)=1.65 rise=1\nmeas tran t_off when v(rect_drv)=1.65 fall=1",
            "10u", sources={"VSW": vsw}, drives={"RECT_CMD": "PWL(0 0 1u 0 1.002u 3.3)"}, c=corner(nl, "ramp", s),
            tmax="1n").meas
    return m["t_off"] - m["t_on"]


def test_rectifier_on_time_limit(nl):
    lo, hi = rect_width(nl, -1), rect_width(nl, 1)
    sim.note("low", lo)
    sim.note("high", hi)
    assert RECT_ON[0] <= lo and hi <= RECT_ON[1], f"{lo * 1e6:.3f}-{hi * 1e6:.3f} µs"


def test_rectifier_stops_when_no_current_flows_after_the_blanking(nl):
    """VSW above zero from the start: the rectifier is driven only for the blanking, 150 ns at least. From a ramp at
    rest, with no drive before it; after a short gate pulse it is less (test_the_blanking_after_a_short_gate_pulse)."""
    w = rect_width(nl, -1, vsw="0.05")
    sim.note("width", w)
    assert RECT_BLANK_MIN <= w <= 0.4e-6, f"{w * 1e9:.1f} ns"


# VSW after the drive before, as rect_width() has it: a level either side of the zero-current point. "late" is no
# current until LATE_EDGE and current after it. At this corner that is after the short blanking and after a rested one too
# (169 ns in a run), so the case shows that current which comes later does not restart the drive, and not a drive lost
# that a rested blanking would have kept
LATE_EDGE = 480e-9      # s, from RECT_CMD's return: RECT_DRV rises 281 ns after it here, so 199 ns into the drive


@pytest.mark.parametrize("vsw", ["none", "late", "current"])
@pytest.mark.parametrize("rise, fall, passed", [
    pytest.param(1.05e-6, 1.15e-6, 1, id="100ns-at-GATE_CMD"),
    pytest.param(1.01e-6, 1.092e-6, 1, id="almost-no-pulse"),
    pytest.param(1.01e-6, 1.03e-6, 0, id="no-pulse-at-GATE_OUT"),
])
def test_a_short_blanking_only_ends_the_drive_early(nl, rise, fall, passed, vsw):
    """RECT_CMD falls at 1 µs with the ramp at 3V3, a short GATE_CMD follows, and RECT_CMD comes back with GATE_CMD's
    fall and stays high. The rectifier is driven once. With no current at the blanking's end the drive ends there,
    and it does not come back although RECT_CMD stays high and, in "late", current then flows; with current it runs to
    the on-time limit, and no longer.
    The drives with no current were 102-159 ns wide in these runs, at this one corner (printed, not held: only 0.4 µs at
    the most is). That is longer than the blankings by the sums, 47, 132 and 116 ns, so a drive as short as those was not
    simulated.
    Not covered: how much current the body diode carries after an early end, for how long, and what that heats. That is
    the power stage's, not this sheet's. VSW is a level here, not a ringing edge, and one corner is run."""
    stop = 8e-6
    after = {"none": "0.05", "current": "-0.05",
             "late": f"0.05 {fall + LATE_EDGE!r} 0.05 {fall + LATE_EDGE + 5e-9!r} -0.05"}[vsw]
    m = run(nl, "", f"{stop!r}", sources={"VSW": f"PWL(0 -0.05 1u -0.05 1.005u {after})"},
            drives={"RECT_CMD": f"PWL(0 3.3 1u 3.3 1.002u 0 {fall!r} 0 {fall + 2e-9!r} 3.3)",
                    "GATE_CMD": f"PWL(0 0 {rise!r} 0 {rise + 1e-9!r} 3.3 {fall!r} 3.3 {fall + 1e-9!r} 0)"},
            c=corner(nl, "ramp", -1), tmax="1n", waves="v(rect_drv) v(gate_out)")
    ons, offs = edges(m.waves["time"], m.waves["v(rect_drv)"])
    pulses = [b - a for a, b in zip(*edges(m.waves["time"], m.waves["v(gate_out)"]))]
    figures = f"GATE_OUT {[f'{x * 1e9:.1f}' for x in pulses]} ns, RECT_DRV on {ons}, off {offs}"
    assert len(pulses) == passed, figures        # the pulses that reach GATE_OUT
    assert len(ons) == 1 and len(offs) == 2, figures            # the drive before ends, then one drive and its end
    assert offs[0] < ons[0] < offs[1] < stop - 1e-6, figures
    width = offs[1] - ons[0]
    sim.note("width", width)
    print(f"{width * 1e9:.1f} ns; {figures}")
    if vsw == "current":
        assert 1e-6 < width <= RECT_ON[1], figures
    else:
        assert width <= 0.4e-6, figures     # the most the rested blanking's test allows


# ------------------------------------------------------------------ the interlock, with the link and trips_input


def chain(nl, link_delay: float, c=None, input_corner: bool | None = None) -> tuple[str, list[str]]:
    """trips_output as X1, its GATE_OUT through a delay line as trips_input's GATE_P (X2), with RUN set at 0.2 µs.
    Returns the subcircuits and the lines that join them; GATE_CMD and RECT_CMD are left to the caller."""
    nl_in = read(INPUT_SHEET)
    p_in = {}
    if input_corner is not None:
        hi = input_corner
        for p in nl_in.parts.values():
            if p.mpn.startswith("SN74LVC1G11"):
                p_in[p.ref] = f"tpd={TPD['lvc11'][hi]}"
            elif p.mpn.startswith("SN74LVC1G0832"):
                p_in[p.ref] = f"tpd={TPD['lvc0832'][hi]}"
            elif p.mpn.startswith("SN74LVC1G74"):       # the least period's flip-flops are on the gate's way
                p_in[p.ref] = f"tpd={TPD['lvc74_q'][hi]}"
    c = c or {"params": {}, "scale": {}}
    text = scaled(spice.subckt(nl, "trips_output", PORTS, c["params"]), c) + "\n" + \
        spice.subckt(nl_in, "trips_input", INPUT_PORTS, p_in)
    nodes = {p: SUPPLY_NODES.get(p, p.lower().replace("-", "m").replace("+", "p")) for p in PORTS}
    nodes_in = {"3V3P": "v3p", "GNDP": "0", "GATE_P": "gate_p", "GATE_DRV": "gate_drv", "ISENSE": "0",
                "ISENSE_RTN": "0"}
    lines = [f"X1 {' '.join(nodes[p] for p in PORTS)} trips_output",
             f"X2 {' '.join(nodes_in.get(p, 'i_' + p.lower()) for p in INPUT_PORTS)} trips_input",
             "V3p v3p 0 3.3", "Rmok v3p i_mid_ok 1k", "Rvok v3p i_v10_ok 1k",
             "Vrs d_run_set 0 PWL(0 0 0.2u 0 0.202u 3.3)", "Rrs d_run_set i_run_set 50",
             "Vro i_run_off 0 0", "Vtf i_test_fitted 0 0", "Vtp i_test_pulse 0 0", "Vbn i_button_n 0 3.3",
             "Rl_run i_run 0 1e9", "Rl_oep i_output_enable_p 0 1e9", "Cl_drv gate_drv 0 50p",
             "Eg dl_a 0 gate_out 0 2", "Rdl dl_a dl_b 50", f"Tdl dl_b 0 dl_c 0 Z0=50 TD={link_delay!r}",
             "Rdlt dl_c 0 50", "Ep gp 0 dl_c 0 1", f"Rgp gp gate_p {DRIVE_OHMS}"]
    for rail, wave in SUPPLY_DEFAULT.items():
        lines.append(f"V_{nodes[rail]} {nodes[rail]} 0 {wave}")
    lines += ["V_mid mid 0 32", "V_out out 0 3.3", "V_vsw vsw 0 -0.05", "Vd_rst d_rst 0 0",
              f"Rd_rst d_rst trip_reset {DRIVE_OHMS}", "Vd_oe d_oe 0 3.3", f"Rd_oe d_oe output_enable {DRIVE_OHMS}",
              f"Vd_pwm d_pwm 0 {pwm(4.13)}", f"Rd_pwm d_pwm trip_pwm {DRIVE_OHMS}", LOADS, thr_ic(nl, 4.13)]
    return text, lines


def edges(t: np.ndarray, v: np.ndarray) -> tuple[list[float], list[float]]:
    """(on, off) times of a drive: on from crossing UCC_ON rising, off at crossing UCC_OFF falling."""
    ons, offs = [], []
    state = v[0] > UCC_ON
    for i in range(1, len(t)):
        if not state and v[i - 1] < UCC_ON <= v[i]:
            ons.append(t[i - 1] + (UCC_ON - v[i - 1]) / (v[i] - v[i - 1]) * (t[i] - t[i - 1]))
            state = True
        elif state and v[i - 1] > UCC_OFF >= v[i]:
            offs.append(t[i - 1] + (v[i - 1] - UCC_OFF) / (v[i - 1] - v[i]) * (t[i] - t[i - 1]))
            state = False
    return ons, offs


def gap(gate_on, gate_off, rect_on, rect_off) -> tuple[float, float]:
    """The shortest time between the gate at the primary MOSFET (GATE_DRV's on-interval, the UCC27517A's shortest
    delay after its start and its longest after its end) and any RECT_DRV on-interval, either way round; negative if
    they overlap. Returns it and where it is."""
    gates = [(a + UCC[0], b + UCC[1]) for a, b in zip(gate_on, gate_off + [math.inf])]
    rects = list(zip(rect_on, rect_off + [math.inf]))
    worst = (math.inf, 0.0)
    for g0, g1 in gates:
        for r0, r1 in rects:
            worst = min(worst, (max(r0 - g1, g0 - r1), min(g0, r0)))
    return worst


def unanswered(t: np.ndarray, gate_p: np.ndarray, gate_on: list[float]) -> list[float]:
    """The rises of GATE_P, s, that the input side's least period owed a gate pulse and gave none
    (tests/test_hw_trips_input.py): the pulse lasts 150 ns or more, no other rise of GATE_P came in the 4.85 µs before
    it (the input side's READY_BY), and GATE_DRV does not follow within 100 ns. A sequence that means every gate
    pulse to reach the MOSFET leaves that long between their rises. A rise of any length counts as one before it: a
    runt of a few nanoseconds on GATE_P can start the input side's cycle and give no gate pulse, and the pulse behind
    it is then dropped, as GATE_OUT's runts do when RECT_CMD pulses for 5 ns and GATE_CMD follows 10 ns later."""
    above = gate_p >= 1.65
    at = np.nonzero(above[1:] != above[:-1])[0]
    rises = [float(t[i]) for i in at if above[i + 1]]
    falls = [float(t[i]) for i in at if not above[i + 1]]
    if falls and rises and falls[0] < rises[0]:
        falls = falls[1:]
    spans = list(zip(rises, falls + [math.inf]))
    return [a for n, (a, b) in enumerate(spans)
            if b - a >= 150e-9 and not (n and a - spans[n - 1][0] < 4.85e-6)
            and not any(a < on < a + 100e-9 for on in gate_on)]


def commands() -> tuple[str, str, float]:
    """GATE_CMD and RECT_CMD: normal cycles with the firmware's 50 ns dead times; overlapping commands; edges at the
    same time; short pulses of each; and the rectifier's end swept past the gate's start. The gate's rises are 5 µs
    or more apart, so that the input side's least period drops none of them."""
    g, r = [(0, 0)], [(0, 0)]

    def pulse(seq, t0, t1):
        seq += [(t0, 0), (t0 + 2e-9, 3.3), (t1, 3.3), (t1 + 2e-9, 0)]
    t = 2e-6
    for _ in range(2):                              # 200 kHz, 50 ns dead times
        pulse(g, t, t + 2.5e-6)
        pulse(r, t + 2.55e-6, t + 4.95e-6)
        t += 5e-6
    t += 2e-6
    pulse(g, t, t + 3e-6)                           # overlapping
    pulse(r, t + 1e-6, t + 5.9e-6)
    pulse(g, t + 5e-6, t + 8e-6)
    t += 12e-6
    pulse(r, t, t + 2e-6)                           # rectifier and gate rise together
    pulse(g, t + 1e-6, t + 3e-6)
    t += 7e-6
    for width in (5e-9, 20e-9, 80e-9):              # short gate pulses, the rectifier asked for 20 ns after
        pulse(g, t, t + width)
        pulse(r, t + width + 20e-9, t + width + 1e-6)
        t += 5.5e-6
    for width in (5e-9, 20e-9, 80e-9):              # short rectifier pulses, the gate asked for 10 ns after
        pulse(r, t, t + width)
        pulse(g, t + width + 10e-9, t + width + 1e-6)
        t += 5.5e-6
    for skew in (-20e-9, -5e-9, 0, 5e-9, 20e-9):    # the rectifier's end against the gate's start
        pulse(r, t, t + 1e-6 + skew)
        pulse(g, t + 1e-6, t + 2e-6)
        t += 5.5e-6
    wave = lambda seq: "PWL(" + " ".join(f"{a!r} {b}" for a, b in seq) + ")"    # noqa: E731
    return wave(g), wave(r), t


@pytest.mark.parametrize("link_delay", LINK)
@pytest.mark.parametrize("s", [-1, 1])
def test_interlock_keeps_100ns_between_the_gate_and_the_rectifier(nl, link_delay, s):
    """Through the link (40 or 90 ns) and trips_input, every delay at its least or most: from the end of the gate
    at the primary MOSFET (GATE_DRV off, plus the UCC27517A's 26 ns) to RECT_DRV on, and from RECT_DRV off to the
    gate at the primary MOSFET (GATE_DRV on, plus 4 ns), 100 ns at least, whatever GATE_CMD and RECT_CMD do."""
    text, lines = chain(nl, link_delay, corner(nl, "gate", s), input_corner=s > 0)
    g, r, stop = commands()
    lines += [f"Vg d_gate 0 {g}", f"Rg d_gate gate_cmd {DRIVE_OHMS}", f"Vr d_rect 0 {r}",
              f"Rr d_rect rect_cmd {DRIVE_OHMS}"]
    res = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "1n",
                                  "stop": f"{stop!r} 0 4n",
                                  "measures": "set wr_vecnames\nset wr_singlescale\n"
                                              "wrdata waves.txt v(gate_drv) v(rect_drv) v(gate_p)"}, timeout_s=3600)
    w = res.waves
    gate_on, gate_off = edges(w["time"], w["v(gate_drv)"])
    rect_on, rect_off = edges(w["time"], w["v(rect_drv)"])
    assert len(gate_on) >= 10 and len(rect_on) >= 5
    lost = unanswered(w["time"], w["v(gate_p)"], gate_on)
    assert not lost, f"the least period dropped the gate pulses at {[f'{x * 1e6:.3f}' for x in lost]} µs"
    least, where = gap(gate_on, gate_off, rect_on, rect_off)
    sim.note("interlock_least", least)
    assert least >= INTERLOCK, f"{least * 1e9:.1f} ns at {where * 1e6:.3f} µs"


# each corner of MIXED that leads somewhere different: the least and most of everything; RECT_RC emptying slowest
# (slow drain, low VT-) with the logic slow, as in the review, and quick; the logic slow against everything else
# quick; the RC refilling from where it was with the gate's timer long; and two splits
CORNERS = {
    "least": dict(logic=-1, gate=-1, rect=-1, half=-1, ramp=-1, dly=-1, vtp=-1, vtn=-1),
    "most": dict(logic=1, gate=1, rect=1, half=1, ramp=1, dly=1, vtp=1, vtn=1),
    "drain": dict(logic=1, gate=-1, rect=-1, half=-1, ramp=-1, dly=1, vtp=-1, vtn=-1),
    "drain_quick": dict(logic=-1, gate=-1, rect=-1, half=-1, ramp=-1, dly=1, vtp=-1, vtn=-1),
    "race": dict(logic=1, gate=-1, rect=-1, half=-1, ramp=-1, dly=-1, vtp=-1, vtn=-1),
    "refill": dict(logic=1, gate=1, rect=-1, half=-1, ramp=-1, dly=1, vtp=1, vtn=-1),
    "late": dict(logic=-1, gate=1, rect=1, half=1, ramp=1, dly=1, vtp=1, vtn=1),
    "split": dict(logic=1, gate=-1, rect=1, half=1, ramp=1, dly=-1, vtp=-1, vtn=1),
}


def sequences(family: str) -> tuple[str, str, float]:
    """GATE_CMD and RECT_CMD for one family of command sequences, at the firmware's resolution where it matters.
    rerect: a 1 µs RECT_CMD, low for 6 ns to 250 ns, high again, and GATE_CMD from 10 ns before that to 15 ns after
    (or not until 1 µs). regate: a 1 µs GATE_CMD, low for 6 ns to 300 ns, high again, with RECT_CMD rising in the
    gap. random: both commands changing at random ticks, overlapping and together.
    The input side's least period (tests/test_hw_trips_input.py) passes a gate pulse only once 4.05-4.85 µs have gone
    since the last it passed. rerect and regate leave 5.5 µs between one sequence's first gate pulse and the next's,
    so that each reaches the MOSFET; regate's second gate pulse, and most of random's, now end at the input side."""
    g, r = [(0, 0)], [(0, 0)]

    def pulse(seq, t0, t1):
        seq += [(t0, 0), (t0 + 2e-9, 3.3), (t1, 3.3), (t1 + 2e-9, 0)]
    t = 2e-6
    if family == "rerect":
        for space in (TICK, 20e-9, 40e-9, 60e-9, 80e-9, 90e-9, 100e-9, 110e-9, 120e-9, 140e-9, 180e-9, 250e-9):
            for skew in (-10e-9, -3e-9, 0, 3e-9, 6e-9, 9e-9, 15e-9, 1e-6):
                again = t + 1e-6 + space
                pulse(r, t, t + 1e-6)
                pulse(r, again, again + 0.5e-6)
                pulse(g, again + skew, again + skew + 1e-6)
                t += 5.5e-6 + max(skew, 0.0)
    elif family == "regate":
        for space in (TICK, 2 * TICK, 20e-9, 50e-9, 100e-9, 150e-9, 200e-9, 300e-9):
            for when in (0, TICK, 0.5, 1):         # RECT_CMD's rise after the first GATE_CMD's fall: s or a share
                again = t + 1e-6 + space
                pulse(g, t, t + 1e-6)
                pulse(g, again, again + 1e-6)
                rise = t + 1e-6 + (when * space if when in (0.5, 1) else when)
                pulse(r, rise, rise + 1.5e-6)
                t += 5.5e-6
    else:
        rng = random.Random(13)
        ends = []
        for seq in (g, r):
            s, level = t, 0.0
            while s < 80e-6:            # each level held 1 to 170 ticks
                s += rng.choice((1, 1, 2, 3, 5, 8, 13, 20, 40, 80, 170)) * TICK
                seq += [(s, level), (s + 2e-9, 3.3 - level)]
                level = 3.3 - level
            if level:
                seq += [(s + 1e-6, 3.3), (s + 1e-6 + 2e-9, 0)]
            ends.append(s + 1e-6)
        t = max(ends)
    wave = lambda seq: "PWL(" + " ".join(f"{a!r} {b}" for a, b in seq) + ")"    # noqa: E731
    return wave(g), wave(r), t + 1e-6


@pytest.mark.parametrize("family", ["rerect", "regate", "random"])
@pytest.mark.parametrize("link_delay", LINK)
@pytest.mark.parametrize("name", list(CORNERS))
def test_interlock_holds_for_requests_again(nl, name, link_delay, family):
    """As above, with each part of the interlock at its own end (CORNERS), and commands that come again soon after
    they end: RECT_RC must start each delay from empty, or a runt of RECT_DRV leaves too little time before the gate."""
    k = CORNERS[name]
    text, lines = chain(nl, link_delay, mixed(nl, **k), input_corner=k["logic"] > 0)
    g, r, stop = sequences(family)
    lines += [f"Vg d_gate 0 {g}", f"Rg d_gate gate_cmd {DRIVE_OHMS}", f"Vr d_rect 0 {r}",
              f"Rr d_rect rect_cmd {DRIVE_OHMS}"]
    res = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "1n",
                                  "stop": f"{stop!r} 0 2n",
                                  "measures": "set wr_vecnames\nset wr_singlescale\n"
                                              "wrdata waves.txt v(gate_drv) v(rect_drv) v(gate_p)"}, timeout_s=3600)
    w = res.waves
    gate_on, gate_off = edges(w["time"], w["v(gate_drv)"])
    rect_on, rect_off = edges(w["time"], w["v(rect_drv)"])
    assert len(gate_on) >= 10 and len(rect_on) >= 5
    if family == "rerect":
        lost = unanswered(w["time"], w["v(gate_p)"], gate_on)
        assert not lost, f"the least period dropped the gate pulses at {[f'{x * 1e6:.3f}' for x in lost]} µs"
    least, where = gap(gate_on, gate_off, rect_on, rect_off)
    sim.note("interlock_least", least)
    assert least >= INTERLOCK, f"{least * 1e9:.1f} ns at {where * 1e6:.3f} µs"


# ------------------------------------------------------------------ 3V3P dips, with the link


@pytest.mark.parametrize("dip", ["PWL(0 3.3 80u 3.3 81u 0 180u 0 181u 3.3)",
                                 "PWL(0 3.3 80u 3.3 81u 2.0 130u 2.0 131u 3.3)"])
def test_gate_stays_off_after_3v3p_dips_until_reset(nl, dip):
    """The isolated side stays powered and the firmware keeps sending GATE_CMD. RUN is set at 30 µs and the latch
    reset at 40 µs (OUTPUT_ENABLE was low until RUN). 3V3P then falls to 0 V or 2.0 V at 81 µs and returns; the
    primary controller sets RUN again at 260 µs. The isolator's OUTPUT_ENABLE fell (at 2.0 V once trips_input's
    supervisor cleared RUN), so the trip latch is set before 100 µs, and GATE_OUT and GATE_DRV stay low from then
    until TRIP_RESET rises at 360 µs, though OUTPUT_ENABLE is back. trips_input's
    TPS3809 is given a 20 µs delay to keep the run short (it is 120-280 ms)."""
    nl_in, nl_link = read(INPUT_SHEET), read(LINK_SHEET)
    sup = nl_in.one("TPS3809").ref
    text = "\n".join([spice.subckt(nl, "trips_output", PORTS), spice.subckt(nl_in, "trips_input", INPUT_PORTS,
                                                                            {sup: "td=20u"}),
                      spice.subckt(nl_link, "link", LINK_PORTS)])
    nodes = {p: SUPPLY_NODES.get(p, p.lower().replace("-", "m").replace("+", "p")) for p in PORTS}
    n_in = {"3V3P": "v3p", "GNDP": "0", "ISENSE": "0", "ISENSE_RTN": "0", "GATE_P": "gate_p", "GATE_DRV": "gate_drv",
            "OUTPUT_ENABLE_P": "oe_p"}
    n_link = {"3V3P": "v3p", "GNDP": "0", "3V3": "v3v3", "COM": "0", "GATE_P": "gate_p", "GATE_OUT": "gate_out",
              "OUTPUT_ENABLE_P": "oe_p", "OUTPUT_ENABLE": "output_enable", "TRIP_PWM": "trip_pwm",
              "TRIP_PWM_P": "pwm_p", "MID": "mid"}
    lines = [f"X1 {' '.join(nodes[p] for p in PORTS)} trips_output",
             f"X2 {' '.join(n_in.get(p, 'i_' + p.lower()) for p in INPUT_PORTS)} trips_input",
             f"X3 {' '.join(n_link.get(p, 'l_' + p.lower()) for p in LINK_PORTS)} link",
             f"V3p v3p 0 {dip}", "Rmok v3p i_mid_ok 1k", "Rvok v3p i_v10_ok 1k",
             # the primary controller, on 3V3P: RUN set at 30 µs and again at 260 µs; TRIP_PWM for 4.13 V
             "Brs d_run_set 0 V=min(V(v3p),3.3)*((time>30u && time<32u) || (time>260u && time<262u) ? 1 : 0)",
             "Rrs d_run_set i_run_set 50", "Vro i_run_off 0 0", "Vtf i_test_fitted 0 0", "Vtp i_test_pulse 0 0",
             "Rbn i_button_n v3p 1k", "Rl_run i_run 0 1e9", "Cl_drv gate_drv 0 50p",
             f"Vpw d_pw 0 {pwm(4.13)}", "Bpw d_pwb 0 V=V(d_pw)*min(V(v3p),3.3)/3.3", "Rpw d_pwb pwm_p 50",
             "Vl_rx l_rx_p 0 3.3", "Vl_boot l_boot0_p 0 0", "Rl_tx l_tx_p 0 1e9", "Rl_rxi l_rx 0 1e9",
             "Rl_boot l_boot0 0 1e9", "Vl_tx l_tx 0 3.3", "Rl_over l_mid_over_n v3p 100k"]
    for rail, wave in SUPPLY_DEFAULT.items():
        lines.append(f"V_{nodes[rail]} {nodes[rail]} 0 {wave}")
    lines += ["V_mid mid 0 32", "V_out out 0 3.3", "V_vsw vsw 0 -0.05",
              "Vd_rst d_rst 0 PWL(0 0 40u 0 40.002u 3.3 42u 3.3 42.002u 0 360u 0 360.002u 3.3 362u 3.3 362.002u 0)",
              f"Rd_rst d_rst trip_reset {DRIVE_OHMS}",
              f"Vd_g d_g 0 PULSE(0 3.3 1u 2n 2n 2.5u 5u)", f"Rd_g d_g gate_cmd {DRIVE_OHMS}", "Vd_r d_r 0 0",
              f"Rd_r d_r rect_cmd {DRIVE_OHMS}", LOADS.replace("Cl_gate gate_out 0 5p\nRl_gate gate_out 0 1e9\n", ""),
              thr_ic(nl, 4.13)]
    m = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "1n",
                                "stop": "440u 0 20n",
                                # a measurement named like a node hides the node from later ones: m_ names
                                "measures": "meas tran m_before avg v(gate_drv) from=50u to=80u\n"
                                            "meas tran t_trip when v(tripped)=1.65 rise=1 td=80u\n"
                                            "meas tran m_tripped min v(tripped) from=100u to=358u\n"
                                            "meas tran m_gate_out max v(gate_out) from=100u to=358u\n"
                                            "meas tran m_gate_drv max v(gate_drv) from=100u to=358u\n"
                                            "meas tran m_oe min v(output_enable) from=270u to=358u\n"
                                            "meas tran m_after avg v(gate_drv) from=370u to=440u"},
                timeout_s=3600).meas
    assert m["m_before"] > 1.0 and m["t_trip"] < 100e-6, f"{m['t_trip'] * 1e6:.1f} µs"
    assert m["m_tripped"] > 3.0 and m["m_gate_out"] < LOW and m["m_gate_drv"] < LOW
    assert m["m_oe"] > 3.0 and m["m_after"] > 1.0


# ------------------------------------------------------------------ 3V3 off with VREF_T up


def test_trip_pwm_is_held_by_the_link(nl):
    """TRIP_PWM's only pull is on the link sheet (R502, 100 kΩ to COM): the isolator's side 2 output is undetermined
    while 3V3 is off (SLLSER1H p. 29), and U702 runs from VREF_T, which +9V3 brings up first."""
    nl_link = read(LINK_SHEET)
    pulls = [p for p in nl_link.between("TRIP_PWM", "COM") if kind(p) == "R"]
    assert len(pulls) == 1 and val(pulls[0]) <= PULL_MAX


@pytest.mark.parametrize("v3p", [0, 3.3])
def test_thr_is_defined_while_3v3_is_off(nl, v3p):
    """3V3 at 0 and +9V3 up, so VREF_T is up and U702 powered; the primary side off, or on and sending TRIP_PWM_P
    for 33 V. With the link sheet's R502 (100 kΩ) and U702's input leakage at its most, 5 µA out of the pin
    (SN74LVC1G11, SCES487J p. 5), TRIP_PWM stays below U702's 0.7 V low level at 2.3-2.7 V (p. 4), so THR_PWM, THR_F
    and THR stay at COM. PB0 (TT_a) can take no positive injection below 4 V and leaks at most 150 nA with its
    input at or below VDD (DS12589 Rev 6, Tables 15 and 53, pp. 70 and 111): with THR at COM nothing flows."""
    nl_link = read(LINK_SHEET)
    text = spice.subckt(nl, "trips_output", PORTS) + "\n" + spice.subckt(nl_link, "link", LINK_PORTS)
    nodes = {p: SUPPLY_NODES.get(p, p.lower().replace("-", "m").replace("+", "p")) for p in PORTS}
    n_link = {"3V3P": "v3p", "GNDP": "0", "3V3": "v3v3", "COM": "0", "GATE_OUT": "gate_out",
              "OUTPUT_ENABLE": "output_enable", "TRIP_PWM": "trip_pwm", "TRIP_PWM_P": "pwm_p",
              "MID": "mid"}
    lines = [f"X1 {' '.join(nodes[p] for p in PORTS)} trips_output",
             f"X3 {' '.join(n_link.get(p, 'l_' + p.lower()) for p in LINK_PORTS)} link",
             f"V3p v3p 0 {v3p}", f"Vpw d_pw 0 {pwm(33) if v3p else 0}", "Rpw d_pw pwm_p 50",
             "Vl_rx l_rx_p 0 0", "Vl_boot l_boot0_p 0 0", "Rl_tx l_tx_p 0 1e9", "Rl_rxi l_rx 0 1e9",
             "Rl_boot l_boot0 0 1e9", "Vl_tx l_tx 0 0", "Rl_over l_mid_over_n v3p 100k",
             "Rl_gp l_gate_p 0 1e9", "Vl_oep l_output_enable_p 0 0",
             "I_leak 0 trip_pwm 5u"]
    for rail, wave in {**SUPPLY_DEFAULT, "3V3": "0"}.items():
        lines.append(f"V_{nodes[rail]} {nodes[rail]} 0 {wave}")
    lines += ["V_mid mid 0 32", "V_out out 0 0", "V_vsw vsw 0 0", "Vd_rst trip_reset 0 0", "Vd_g gate_cmd 0 0",
              "Vd_r rect_cmd 0 0", LOADS.replace("Cl_gate gate_out 0 5p\nRl_gate gate_out 0 1e9\n", ""),
              thr_ic(nl, 0)]
    m = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines), "step": "10n",
                                "stop": "400u 0 50n",
                                "measures": f"meas tran m_pwm max v(trip_pwm) from=10u to=400u\n"
                                            f"meas tran m_thr_pwm max v({node(nl, 'THR_PWM')}) from=10u to=400u\n"
                                            f"meas tran m_thr_f max v({node(nl, 'THR_F')}) from=10u to=400u\n"
                                            f"meas tran m_thr max v(thr) from=10u to=400u\n"
                                            f"meas tran m_vref min v({node(nl, 'VREF_T')}) from=10u to=400u"},
                timeout_s=1800).meas
    for k in ("m_pwm", "m_thr_pwm", "m_thr_f", "m_thr", "m_vref"):
        sim.note(k, m[k])
    assert m["m_vref"] > 2.4, "VREF_T is not up"
    assert m["m_pwm"] < 0.7 and m["m_thr_pwm"] < LOW and m["m_thr_f"] < LOW and m["m_thr"] < LOW


# ------------------------------------------------------------------ for tests/test_trips.py


@functools.cache
def read(sheet: pathlib.Path) -> netlist.Netlist:
    return netlist.read(sheet)


@functools.cache
def drawn_trips(link_delay: float = LINK_NOMINAL) -> str:
    """The drawn trips_input and trips_output sheets wrapped with the ports of models/trips.inc: logic 0/1 V as
    0/3.3 V, ipri as ISENSE at 10 mV/A, the link as link_delay, VSW as vsw + mid (trips.inc takes the winding end
    against MID), THR as TRIP_PWM at TRIP_PWM_HZ with the duty thr/35, OUTPUT_ENABLE high, RUN set at 0.2 µs. KILL
    and the outputs are divided by 3.3 too, and gate_out is GATE_DRV, the gate drive on the input side."""
    nl, nl_in = read(SHEET), read(INPUT_SHEET)
    nodes = {"COM": "com", "+9V3": "p9v3", "+5V": "p5v", "-5V": "m5v", "3V3": "v3v3", "MID": "mid", "OUT": "out",
             "VSW": "vswd", "GATE_CMD": "gcmd", "RECT_CMD": "rcmd", "TRIP_RESET": "rst", "TRIP_PWM": "tpwm",
             "OUTPUT_ENABLE": "oe", "GATE_OUT": "go", "RECT_DRV": "rd", "TRIPPED": "trp", "KILL": "kl",
             "THR": "thrn", "V3_BAD": "v3b"}
    n_in = {"3V3P": "v3p", "GNDP": "gndp", "ISENSE": "isense", "ISENSE_RTN": "gndp", "GATE_P": "gate_p",
            "GATE_DRV": "gate_drv"}
    period = 1 / TRIP_PWM_HZ
    body = [
        ".subckt trips mid out com ipri gndp vsw thr gate_in sr_in reset gate_out sr_out kill tripped",
        f"X1 {' '.join(nodes[p] for p in PORTS)} trips_output",
        f"X2 {' '.join(n_in.get(p, 'i_' + p.lower()) for p in INPUT_PORTS)} trips_input",
        "Rv3b v3b com 750", "V9 p9v3 com 9.3", "V5 p5v com 5", "Vm5 m5v com -5", "V33 v3v3 com 3.3", "V3p v3p gndp 3.3",
        "Rmok v3p i_mid_ok 1k", "Rvok v3p i_v10_ok 1k", "Bvsw vswd com V=V(vsw,com)+V(mid,com)",
        "Bg d_g com V=3.3*V(gate_in,com)", "Rg d_g gcmd 50", "Bs d_s com V=3.3*V(sr_in,com)", "Rs d_s rcmd 50",
        "Br d_r com V=3.3*V(reset,com)", "Rr d_r rst 50", "Voe d_oe com 3.3", "Roe d_oe oe 50",
        f"Vsaw saw com PULSE(0 1 0 {period - 10e-9!r} 10n 0 {period!r})",
        "Btp d_tp com V=V(saw,com) < V(thr,com)/35 ? 3.3 : 0", "Rtp d_tp tpwm 50",
        "Bsh isense gndp V=0.01*V(ipri,gndp)",
        "Egd dl_a com go com 2", "Rdl dl_a dl_b 50", f"Tdl dl_b com dl_c com Z0=50 TD={link_delay!r}",
        "Rdlt dl_c com 50", "Egp gp gndp dl_c com 1", "Rgp gp gate_p 50",
        "Vrs d_rs gndp PWL(0 0 0.2u 0 0.202u 3.3)", "Rrs d_rs i_run_set 50", "Vro i_run_off gndp 0",
        "Vtf i_test_fitted gndp 0", "Vtp i_test_pulse gndp 0", "Vbn i_button_n gndp 3.3",
        "Rl_run i_run gndp 1e9", "Rl_oep i_output_enable_p gndp 1e9", "Cl_drv gate_drv gndp 50p",
        "Cl_go go com 5p", "Rl_rd rd com 200k", "Cl_rd rd com 5p", "Cl_kl kl com 100p", "Cl_trp trp com 5p",
        "Rl_thr thrn com 1e9",
        "Bgo gate_out com V=V(gate_drv,gndp)/3.3", "Bso sr_out com V=V(rd,com)/3.3", "Bk kill com V=V(kl,com)/3.3",
        "Btr tripped com V=V(trp,com)/3.3",
        ".ends"]
    return "\n".join([spice.subckt(nl, "trips_output", PORTS), spice.subckt(nl_in, "trips_input", INPUT_PORTS)]
                      + body)


def first(wave: str) -> float:
    """A source's value at time 0."""
    m = re.fullmatch(r"\s*(?:PWL\(\s*0\s+|PULSE\(\s*)?([-+\d.eE]+).*", wave)
    return float(m[1])


class Drawn:
    """tests/test_trips.py's circuit fixture for the drawn sheets.

    The rectifier's command in QUIET leaves 100 ns either side of the gate's; the interlock here holds the
    rectifier off for its dead times, up to 0.48 µs after the gate and 0.18 µs before it (sums above), which the
    model leaves out. So the drawn case's rectifier command starts at 3.9 µs and ends at 5.8 µs, and the share of
    the time it is on is 1.91 / 5, less RECT_DLY's 0.07 µs (within the test's 0.02). delay: from GATE_CMD to
    gate_out, measured once; the tests that place a current on the gate's edges move it by this."""
    name = "drawn"
    quiet = {"sr": "PULSE(0 1 3.9u 10n 10n 1.9u 5u)"}
    sr_share = (1.9e-6 + 10e-9) / 5e-6

    @functools.cached_property
    def delay(self) -> float:
        m = self.run("meas tran t_on when v(gate_out)=0.5 rise=1", "3u",
                     dict(mid="32", out="3.3", thr="4.13", ipri="0", vsw="-32.05", gate="PULSE(0 1 1u 10n 10n 1u 5u)",
                          sr="0", reset="0"))
        return m["t_on"] - 1.005e-6

    def run(self, measures: str, stop: str, inputs: dict, most_step: str = "20n") -> dict:
        lines = [f"V{name} {name} 0 {inputs[key]}" for name, key in
                 (("mid", "mid"), ("out", "out"), ("thr", "thr"), ("ipri", "ipri"), ("vsw", "vsw"),
                  ("gate_in", "gate"), ("sr_in", "sr"), ("reset", "reset"))]
        lines += ["Xt mid out 0 ipri 0 vsw thr gate_in sr_in reset gate_out sr_out kill tripped trips",
                  "Rl_g gate_out 0 1e9", "Rl_s sr_out 0 1e9", "Rl_k kill 0 1e9", "Rl_t tripped 0 1e9",
                  thr_ic(read(SHEET), first(inputs["thr"]), "xt.x1", "xt.thrn")]
        return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": drawn_trips(), "circuit": "\n".join(lines),
                                       "step": "10n", "stop": f"{stop} 0 {most_step}", "measures": measures}).meas


def drawn_circuit() -> Drawn:
    return Drawn()

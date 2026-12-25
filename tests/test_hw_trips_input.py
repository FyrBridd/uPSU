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
from hw_common import PARTS, ROOT
from test_hw_link import SHEET as LINK_SHEET
from known_open import KnownOpen
from test_hw_board import keep
from test_hw_pins import PINS

SHEET = ROOT / "hardware" / "channel" / "trips_input.kicad_sch"
INLET_SHEET = ROOT / "hardware" / "channel" / "inlet.kicad_sch"
PORTS = ["3V3P", "GNDP", "ISENSE", "ISENSE_RTN", "GATE_P", "GATE_DRV", "RUN_SET", "RUN_OFF", "BUTTON_N",
         "TEST_PULSE", "TEST_FITTED", "RUN", "OUTPUT_ENABLE_P"]
HIER = [p for p in PORTS if p not in ("3V3P", "GNDP")]
# the signals inside the trips, each with a test point
TRIP_NETS = ["VREF_P", "V_PEAK", "ISENSE_F", "PEAK_OK", "RAMP", "TIMEOUT", "BLANK_DONE", "PULSE_OK", "GATE_SRC",
             "GATE_DRV", "RUN", "CLR_N"]
PULL_MAX = 100e3        # pins.md: at most 100 kΩ to the safe level
PULLS = {"RUN_SET": "GNDP", "TEST_PULSE": "GNDP", "TEST_FITTED": "GNDP", "RUN_OFF": "3V3P", "BUTTON_N": "3V3P"}
DECOUPLING = 100e-9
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

# Tolerances; temperatures 25 to 90 °C (65 K)
DT = 65
RT = 0.001 + 25e-6 * DT             # RT0603BRD: 0.1%, 25 ppm/K (Yageo RT_L)
RF = 0.01 + 100e-6 * DT             # 0603WAF: 1%, 100 ppm/K (UNI-ROYAL 0603WAF)
CF = 0.05 + 30e-6 * DT              # CC0603JRNPO: 5% C0G, 30 ppm/K
CT = 0.01 + 30e-6 * DT              # CC0603FRNPO: 1% C0G, 30 ppm/K
SHUNT = 0.01 + 50e-6 * DT           # R401, RLP25FEGR010: 1%, 50 ppm/K
REF = 0.0005 + 6e-6 * DT + 35e-6 + 30e-6    # REF3425, SBAS804G p. 6: 0.05%, 6 ppm/K, 35 ppm drift, 30 ppm hysteresis
VOS = 4e-3                          # TLV3201, SBOS561C p. 6: 4 mV over -40 to 125 °C at VCM = VCC/2
CMRR = 10 ** (-56 / 20)             # p. 6: 56 dB at least, VCC 2.7 V (60 dB at 5 V)
HYST = 1.2e-3                       # p. 6: typical only, so 0 at the low end and this at the high end
RON = (1e-3, 9.8)                   # TMUX1102 on-resistance, SCDS410D p. 6: at most 9.8 Ω at 3.3 V, 125 °C
# R401's return, modelled in every simulation: R401's own metal from its sense pad 3 to its GNDP pad 4 (about
# 1 mΩ, TRLP-250S008F p. 3), and each sense track from R401 to this sheet at most TRACK (the layout task's limit)
TERMINAL = 1e-3                     # Ω
TRACK = 0.05                        # Ω
GROUND = 50e-3                      # V: GNDP at R401 against GNDP at U302, either sign, the review's figure
VCM_MIN = -0.2                      # V: TLV3201's inputs, SBOS561C p. 6
TPD = {   # (least, most) delays, s
    "tlv3201": (3e-9, 55e-9),       # SBOS561C p. 6: 55 ns most over temperature; no least, 3 ns taken
    "lvc74": (1.7e-9, 8.2e-9),      # SCES794G p. 7, 3.3 V, to 125 °C: PRE or CLR 1.7-7.9, CLK to Q-bar 2.6-8.2
    "lvc11": (1.3e-9, 6.2e-9),      # SCES487J p. 6, 3.3 V, to 125 °C
    "tmux": (1e-9, 22e-9),          # SCDS410D p. 7: tTRAN at most 22 ns
    "ucc": (4e-9, 26e-9),           # SLUSBQ0C p. 7: tD1 4-26 ns (VDD 4.5 V; 23 ns at 12 V)
}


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


def resistor(nl, a, b):
    found = [p for p in nl.between(a, b) if kind(p) == "R"]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def capacitor(nl, a, b):
    found = [p for p in nl.between(a, b) if kind(p) == "C"]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def roles(nl) -> dict:
    """The timing and threshold parts, found by their nets."""
    r = {"pk_top": resistor(nl, "VREF_P", "V_PEAK"), "pk_bot": resistor(nl, "V_PEAK", "ISENSE_RTN"),
         "pk_x": resistor(nl, "V_PEAK", "V_PEAK_SW"), "filt_r": resistor(nl, "ISENSE", "ISENSE_F"),
         "filt_c": capacitor(nl, "ISENSE_F", "ISENSE_RTN"), "ramp_r": resistor(nl, "VREF_P", "RAMP"),
         "ramp_c": capacitor(nl, "RAMP", "GNDP"), "to_top": resistor(nl, "VREF_P", "V_TIMER"),
         "to_bot": resistor(nl, "V_TIMER", "GNDP"), "to_x": resistor(nl, "V_TIMER", "V_TIMER_SW"),
         "bl_top": resistor(nl, "VREF_P", "V_BLANK"), "bl_bot": resistor(nl, "V_BLANK", "GNDP")}
    return r


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def vos_max(v: float) -> float:
    """The offset over temperature plus the common-mode term at input level v (offset given at VCC/2)."""
    return VOS + abs(1.65 - v) * CMRR


def hyst(s: int) -> float:
    """The TLV3201's hysteresis at a corner: its typical value is no guarantee, so none at the low end."""
    return HYST if s > 0 else 0.0


def inside(limits, lo: float, hi: float) -> bool:
    return (limits[0] is None or limits[0] <= lo) and hi <= limits[1]


def parallel(a, b):
    return a * b / (a + b)


# ----------------------------------------------------------------------------------------------- the sums


def peak_sum(nl, slope: float, s: int, test: bool) -> float:
    """The current, A, at which the gate drive ends, by hand: s = +1 every tolerance high, -1 low."""
    v = {k: val(p) for k, p in roles(nl).items()}
    vref = 2.5 * (1 + s * REF)
    top, bot = v["pk_top"] * (1 - s * RT), v["pk_bot"] * (1 + s * RT)
    if not test:
        bot = parallel(bot, v["pk_x"] * (1 + s * RT) + RON[s > 0])
    vp = vref * bot / (top + bot)
    vth = vp + hyst(s) / 2 + s * vos_max(vp)
    shunt = 0.01 * (1 - s * SHUNT)
    tau = v["filt_r"] * (1 + s * RF) * v["filt_c"] * (1 + s * CF)     # a ramp lags its RC filter by tau
    delay = tau + sum(TPD[k][s > 0] for k in ("tlv3201", "lvc74", "lvc11", "ucc"))
    inductive = L_SHUNT * slope * 1e6 if s < 0 else 0.0      # L di/dt adds to ISENSE, so the trip comes sooner
    return (vth - inductive) / shunt + slope * 1e6 * delay


def ramp_time(nl, s: int, level_top: str, level_bot: str, x: str | None) -> float:
    """From the gate signal to the end of the drive, by hand, when the ramp passes a divider's level: s = +1 the
    longest, -1 the shortest. The ramp charges from what the switch's Ron leaves towards VREF_P."""
    v = {k: val(p) for k, p in roles(nl).items()}
    tau = v["ramp_r"] * (1 + s * RT) * (v["ramp_c"] * (1 + s * CT) + 10e-12)    # 10 pF: the switch's D
    top, bot = v[level_top] * (1 - s * RT), v[level_bot] * (1 + s * RT)
    if x:
        bot = parallel(bot, v[x] * (1 + s * RT) + RON[s > 0])
    k = bot / (top + bot)
    level = k + (hyst(s) / 2 + s * vos_max(2.5 * k)) / 2.5     # as a share of VREF_P
    start = 0 if s > 0 else RON[1] / (v["ramp_r"] + RON[1])
    return (tau * math.log((1 - start) / (1 - level))
            + sum(TPD[k][s > 0] for k in ("tmux", "tlv3201", "lvc74")))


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


# ----------------------------------------------------------------------------------------------- the netlist


def test_references_are_3xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+3\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports. Besides those, KiCad reports only what follows from that: U308's
    input fed from GATE_P alone is not driven (the isolator drives it, on the link sheet), and a port that meets a
    single pin here is isolated. As on the link sheet, KiCad leaves some unconnected ports out (ISENSE's), so the
    ports it names are checked to be ports, not to be all of them.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(HIER)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert known == sorted([("pin_not_driven", "/: Symbol U308 Pin 6 [Input, Line]")]
                           + [("isolated_pin_label", f"/: Hierarchical Label '{n}'")
                              for n in ("ISENSE", "GATE_P", "OUTPUT_ENABLE_P")])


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
    assert on_rtn == {r["pk_bot"].ref, r["filt_c"].ref, sw.ref, tie[0].ref, nl.one("REF3425").ref, ref_cap.ref}


def test_gate_drv_needs_run_the_gate_signal_and_both_pulse_latches(nl):
    """GATE_DRV = GATE_SRC and RUN and PULSE_OK. GATE_SRC = GATE_P, or TEST_PULSE while TEST_FITTED. PULSE_OK is the
    stop latch's Q-bar: preset by the 9 A comparator, clocked by the timer, cleared until the blanking ends."""
    g = driver(nl, "GATE_DRV", "SN74LVC1G11", "4")
    assert ins_of(g) == {nl.name(n) for n in ("GATE_SRC", "RUN", "PULSE_OK")}
    src = driver(nl, "GATE_SRC", "SN74LVC1G0832", "4")      # Y = A.B + C (SCES606E p. 1)
    assert src.pins["6"] == nl.name("GATE_P")
    assert {src.pins["1"], src.pins["3"]} == {nl.name("TEST_PULSE"), nl.name("TEST_FITTED")}
    stop = driver(nl, "PULSE_OK", "SN74LVC1G74", "3")
    assert [stop.pins[n] for n in ("7", "1", "2", "6")] == [nl.name(n) for n in ("PEAK_OK", "TIMEOUT", "3V3P",
                                                                                 "BLANK_DONE")]
    timer, blank = comparator(nl, "V_TIMER"), comparator(nl, "V_BLANK")
    assert (timer.pins["3"], timer.pins["1"]) == (nl.name("RAMP"), nl.name("TIMEOUT"))
    assert (blank.pins["3"], blank.pins["1"]) == (nl.name("RAMP"), nl.name("BLANK_DONE"))
    ramp = switch(nl, "RAMP")       # discharges the ramp while the gate signal is low (on while SEL is low)
    assert (ramp.pins["2"], ramp.pins["4"]) == (nl.name("GNDP"), nl.name("GATE_SRC"))
    to = switch(nl, "V_TIMER_SW")
    assert (to.pins["2"], to.pins["4"]) == (nl.name("GNDP"), nl.name("TEST_FITTED"))


def test_run_latch_is_set_by_an_edge_and_cleared_by_button_run_off_and_supervisor(nl):
    run = driver(nl, "RUN", "SN74LVC1G74", "5")
    assert [run.pins[n] for n in ("1", "2", "7")] == [nl.name(n) for n in ("RUN_SET", "3V3P", "3V3P")]
    clr = driver(nl, run.pins["6"], "SN74LVC1G11", "4")
    inv = driver(nl, "RUN_OFF", "SN74LVC1G04", "2")
    sup = nl.one("TPS3809")
    assert sup.pins["3"] == nl.name("3V3P")
    assert ins_of(clr) == {nl.name("BUTTON_N"), inv.pins["4"], sup.pins["2"]}
    # OUTPUT_ENABLE_P: RUN and no jumper, as not (Q-bar and 1, or TEST_FITTED). From Q-bar, which goes nowhere else:
    # RUN is also on a controller's pin
    oe = driver(nl, "OUTPUT_ENABLE_P", "SN74LVC1G04", "4")
    either = driver(nl, oe.pins["2"], "SN74LVC1G0832", "4")     # Y = A.B + C (SCES606E p. 1)
    assert either.pins["6"] == nl.name("TEST_FITTED")
    assert {either.pins["1"], either.pins["3"]} == {run.pins["3"], nl.name("3V3P")}
    assert {ref for ref, _ in nl.net(run.pins["3"])} == {run.ref, either.ref}


def test_inputs_rest_at_their_safe_level(nl):
    for net, rail in PULLS.items():
        found = [p for p in nl.between(net, rail) if kind(p) == "R"]
        assert len(found) == 1 and val(found[0]) <= PULL_MAX, f"{net}: {[p.ref for p in found]}"


def test_controller_pins_cannot_power_3v3p(nl):
    """With 3V3P at 0 V and the Nucleo on its own USB, every primary controller pin on this sheet or the link sheet
    is taken as high at 3.3 V, or pulled up (pins.csv: TX_P has the loader's pull-up, 25 kΩ at least, DS12288
    p. 128). Each such pin may meet only a resistor, an LVC pin (it takes 6.5 V with VCC at 0 and passes at most
    10 µA, Ioff, SCES794G p. 5 and the like) or a TMUX1102 SEL (-0.5 to 6 V whatever VDD is, 0.05 µA, SCDS410D
    pp. 4, 6): nothing else is inside its absolute maximum with its supply at 0. Taking every such current as
    reaching 3V3P, the bleed R317 at its tolerance's high end keeps 3V3P below 0.55 V, under the 1.1 V where the
    supervisor's RESET is no longer driven and no logic works (TPS3809 p. 5; LVC from 1.65 V)."""
    link = netlist.read(LINK_SHEET)
    primary = {row["signal"] for row in csv.DictReader(PINS.open()) if row["board"] == "primary"}
    current = 0.0
    for sheet in (nl, link):
        rail = sheet.name("3V3P")
        for net in sorted(primary):
            try:
                on_net = sheet.net(net)
            except KeyError:        # not on this sheet
                continue
            for ref, pin in on_net:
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
                    raise AssertionError(f"{net} meets {ref} pin {pin} ({part.mpn})")
    bleed = [p for p in nl.between("3V3P", "GNDP") if kind(p) == "R"]
    assert len(bleed) == 1
    assert current * val(bleed[0]) * (1 + RF) <= 1.1 * 0.5, f"{current * 1e6:.1f} µA"


I_LIMIT = 0.5           # A: the TPS70933's current limit at most (SBVS186H p. 5)
ISO_UVLO = 1.7          # V: ISO7762F, SLLSER1H p. 7: VCC's UVLO, falling, 1.7 V at least; below it on its own
                        # side an output is undetermined (p. 29), and R501 holds GATE_P
RISE_SLOWEST = 15e-6    # s/V: the TPS3809's power-up reset is given for rises this slow or slower (SLVS228D p. 6)
C_STABLE = 47e-6        # F: the TPS70933 is stable with 1.5-47 µF effective (SBVS186H p. 14)
# Each capacitor on 3V3P at its least: less its tolerance, its DC bias at 3.3 V and its temperature
C_LEAST = {
    "CC0603KRX7R9BB104": 0.9 * 0.95 * 0.85,     # 100 nF 50 V X7R: 5% for DC bias at 3.3 V (assumed), 15% X7R
    "CL21A475KAQNNNE": 0.9 * 0.32 * 0.85,       # 4.7 µF 25 V X5R: the inlet sheet's 68% for DC bias (assumed)
    "CL32A106KBJNNNE": 0.9 * 0.4281 * 0.85,     # 10 µF 50 V X5R: Samsung leaves 42.81% at 29.4 V, so more at 3.3 V
}


def test_3v3p_rises_no_faster_than_the_supervisor_is_given_for(nl):
    """Ruling AP: the TPS70933's largest current limit into the least capacitance on 3V3P (the inlet, trips_input
    and link sheets) gives a rise of 15 µs/V or slower, inside the TPS3809's power-up reset. The most capacitance,
    each part 10% high and nothing lost, stays within what the TPS70933 is stable with."""
    least = most = 0.0
    for sheet in (nl, netlist.read(LINK_SHEET), netlist.read(INLET_SHEET)):
        for p in sheet.parts.values():
            if kind(p) == "C" and not p.dnp and sheet.name("3V3P") in p.pins.values():
                assert sorted(p.pins.values()) == sorted([sheet.name("3V3P"), sheet.name("GNDP")]), p.ref
                least += val(p) * C_LEAST[p.mpn]
                most += val(p) * 1.1
    assert least / I_LIMIT >= RISE_SLOWEST, f"{least * 1e6:.2f} µF: {least / I_LIMIT * 1e6:.1f} µs/V"
    assert most <= C_STABLE, f"{most * 1e6:.1f} µF"


# ----------------------------------------------------------------------------------------------- simulations


def corner(nl, block: str, s: int) -> dict:
    """Params and scale factors for one block's corner: s = +1 high (later, longer), -1 low."""
    r = roles(nl)
    hi = s > 0
    stop = driver(nl, "PULSE_OK", "SN74LVC1G74", "3")
    gate = driver(nl, "GATE_DRV", "SN74LVC1G11", "4")
    params = {stop.ref: f"tpd={TPD['lvc74'][hi]}", gate.ref: f"tpd={TPD['lvc11'][hi]}"}
    scale = {}
    if block == "peak":
        vp = 2.5 * parallel(val(r["pk_bot"]), val(r["pk_x"])) / (val(r["pk_top"]) + parallel(val(r["pk_bot"]),
                                                                                         val(r["pk_x"])))
        # the output falls when IN- passes IN+ less vos plus half the hysteresis
        params[comparator(nl, "ISENSE_F").ref] = f"vos={-s * vos_max(vp)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        params[nl.one("REF3425").ref] = f"vref={2.5 * (1 + s * REF)}"
        params[switch(nl, "V_PEAK_SW").ref] = f"ron={RON[hi]}"
        scale = {r["pk_top"].ref: 1 - s * RT, r["pk_bot"].ref: 1 + s * RT, r["pk_x"].ref: 1 + s * RT,
                 r["filt_r"].ref: 1 + s * RF, r["filt_c"].ref: 1 + s * CF}
    else:
        top, bot, cmp_net = ("to_top", "to_bot", "V_TIMER") if block == "timer" else ("bl_top", "bl_bot", "V_BLANK")
        k = val(r[bot]) / (val(r[top]) + val(r[bot]))
        # the output rises when IN+ passes IN- plus vos and half the hysteresis
        params[comparator(nl, cmp_net).ref] = f"vos={s * vos_max(2.5 * k)} hyst={hyst(s)} tpd={TPD['tlv3201'][hi]}"
        params[switch(nl, "RAMP").ref] = f"ron={RON[not hi]} tt={TPD['tmux'][hi]}"
        params[switch(nl, "V_TIMER_SW").ref] = f"ron={RON[hi]}"
        scale = {r["ramp_r"].ref: 1 + s * RT, r["ramp_c"].ref: 1 + s * CT, r[top].ref: 1 - s * RT,
                 r[bot].ref: 1 + s * RT, r["to_x"].ref: 1 + s * RT}
    return {"params": params, "scale": scale}


def run(nl, measures: str, stop: str, supply="3.3", drives=None, isense="0", shunt=0.01, extra="", c=None,
        params=None, tmax="1n", ground="0", rtn_track=TRACK, inductive="0") -> dict:
    """drives: a port to a source's wave, through DRIVE_OHMS; isense: the primary current, A, as an expression of
    time. c: a corner from corner(). ground: GNDP at R401's pad 4 against this sheet's GNDP, a source's wave;
    rtn_track: the ISENSE_RTN track's resistance. inductive: R401's L di/dt, V, as an expression of time."""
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
    lines += [f"Rl_{n} {n.lower()} 0 1e9" for n in ("GATE_DRV", "RUN", "OUTPUT_ENABLE_P")]
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": "\n".join(lines + [extra]),
                                   "step": "1n", "stop": f"{stop} 0 {tmax}", "measures": measures}).meas


T0 = 1e-6                                   # s: the gate signal rises here
SET = "PWL(0 0 0.2u 0 0.202u 3.3 0.5u 3.3 0.502u 0)"     # RUN_SET: one rising edge, before T0
GATE = f"PWL(0 0 {T0} 0 {T0 + 2e-9} 3.3)"                # held high: only the trips end the drive
DRV = "meas tran t_on when v(gate_drv)=1.65 rise=1\nmeas tran t_off when v(gate_drv)=1.65 fall=1"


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
    assert T0 < m["t_on"] < T0 + 30e-9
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


def grounds(step_at: float) -> list[str]:
    """GNDP at R401's pad 4 against this sheet's GNDP for a low corner: none, -50 mV throughout, and a -50 mV step
    at step_at, the worst time found by scanning the step in 2.5 ns (1 ns for the blanking) steps."""
    return ["0", f"{-GROUND}", f"PWL(0 0 {step_at} 0 {step_at + 1e-9} {-GROUND})"]


BLANK_STEP = T0 + 153e-9                                    # s: the worst -50 mV step for the blanking
ON_TIME_STEP = {False: T0 + 4.3025e-6, True: T0 + 8.8e-6}   # s: and for the on-time, without and with the jumper


@pytest.mark.parametrize("ground", grounds(BLANK_STEP))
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
    cases = [(-1, g) for g in grounds(ON_TIME_STEP[test])] + [(1, "0")]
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
    """3V3P rises from 0 to 3.3 V; the latch starts set; RUN_OFF low and RUN_SET held at 0 or 3.3 V by the Nucleo
    on its own supply; the button not pressed. RUN is low from the end of the rise until well after the supervisor
    lets go (120-280 ms, TPS3809 p. 6). The gate signal is taken low until 3V3P reaches the isolator's UVLO, 1.7 V at
    the least: 3V3P is the output's own supply, so below that the datasheet leaves the output undetermined (ISO7762F,
    SLLSER1H pp. 7, 29), and R501 (100 kOhm to GNDP, link sheet) holds it low; from there it follows 3V3P, as an
    undetermined or wrongly driven output may. GATE_DRV stays low from the start of the rise
    to the end.
    Inside the datasheets (the TPS3809's 15 µs/V or slower, SLVS228D p. 6 note 1): 49.5 µs, the fastest that
    test_3v3p_rises_no_faster_than_the_supervisor_is_given_for allows (the netlists give 60 µs at the least), 10 ms
    and 1 s. Margin cases beyond the TPS3809's datasheet, where its reset is not given: 17 µs (the least
    capacitance before C319 and C320) and 1 µs."""
    end = 10e-6 + rise
    supply = f"PWL(0 0 10u 0 {end} 3.3)"
    awake = 10e-6 + rise * ISO_UVLO / 3.3
    gate = f"PWL(0 0 {awake} 0 {awake + 1e-9} {ISO_UVLO} {end} 3.3)"
    m = run(nl, f"meas tran run max v(run) from={end + 1e-6} to={end + 0.35}\n"
                f"meas tran drv max v(gate_drv) from=0 to={end + 0.35}", f"{end + 0.35}",
            supply=supply, drives={"RUN_SET": str(held), "RUN_OFF": "0", "TEST_FITTED": "0", "GATE_P": gate},
            params={driver(nl, "RUN", "SN74LVC1G74", "5").ref: "q0=1"}, tmax=f"{max(rise / 200, 1e-6)}")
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


def test_only_a_rising_edge_of_run_set_sets_run(nl):
    """RUN_SET high from the start: RUN stays low. It falls at 5 µs and rises at 10 µs: RUN goes high."""
    m = run(nl, "meas tran held max v(run) from=0 to=9.9u\nmeas tran edge min v(run) from=10.1u to=12u", "12u",
            drives={"RUN_SET": "PWL(0 3.3 5u 3.3 5.002u 0 10u 0 10.002u 3.3)", "RUN_OFF": "0", "TEST_FITTED": "0"})
    assert m["held"] < LOW and m["edge"] > 3.0


# --------------------------------------------- C1: nothing limits how often the gate may pulse (Ruling BG, known open)
# 20 A held in R401, past the 9 A trip, while GATE_P pulses. At firmware's 200 kHz the blanking ends each pulse early.
# Pulses shorter than the blanking are never cut, and the latch re-arms in the off-time, so a train of them passes
# whole: the 9 A trip and the on-time limit bound each pulse, not the rate. Firmware alone holds 200 kHz.
HELD = "20"                         # A
PERIOD = 5e-6                       # s: firmware's 200 kHz
FIRMWARE_ON = 4.25e-6               # s: its longest pulse
TRAINS = [(150e-9, 150e-9), (180e-9, 140e-9)]   # s on, s off: on-times shorter than the blanking
PULSES = 12
# GATE_DRV's duty, measured on the drawn sheet (2026-12-23), for each train at the short (-1) and long (+1)
# blanking corner; a simulated figure, so a band of RECORDED_BAND either way. Firmware's 200 kHz case lets through
# 0.032 (short) and 0.061 (long). At the short corner the 180 ns pulses are cut at the blanking, yet still pass 0.494.
TRAIN_DUTY = {(150e-9, 150e-9, -1): 0.500, (150e-9, 150e-9, 1): 0.500,
              (180e-9, 140e-9, -1): 0.494, (180e-9, 140e-9, 1): 0.563}
RECORDED_BAND = 0.02


def train_duty(nl, on: float, off: float, s: int, pulses=PULSES) -> tuple[float, float]:
    """GATE_DRV's duty over pulses 3 to `pulses` of a GATE_P train, 20 A held, and PULSE_OK's lowest there."""
    per = on + off
    first, last = T0 + 2 * per, T0 + pulses * per
    m = run(nl, f"meas tran duty avg v(gate_drv) from={first} to={last}\n"
                f"meas tran pok min v({node(nl, 'PULSE_OK')}) from={first} to={last}", f"{last + 0.1e-6}",
            drives={"RUN_SET": SET, "GATE_P": f"PULSE(0 3.3 {T0} 2n 2n {on - 2e-9} {per})", "RUN_OFF": "0",
                    "TEST_FITTED": "0"}, isense=HELD, c=corner(nl, "blank", s))
    return m["duty"] / 3.3, m["pok"]


@pytest.mark.parametrize("s", [-1, 1], ids=["short", "long"])
def test_at_200_khz_the_blanking_ends_each_pulse(nl, s):
    """Firmware's longest pulse at 200 kHz with 20 A flowing: the drive ends at the blanking, 157-302 ns (design
    section 4.4), on every pulse."""
    duty, pok = train_duty(nl, FIRMWARE_ON, PERIOD - FIRMWARE_ON, s, pulses=4)
    assert duty * PERIOD <= 0.35e-6 and pok < LOW, f"{duty * PERIOD * 1e9:.0f} ns a pulse, PULSE_OK {pok:.2f} V"


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason="C1 (Ruling BG): pulses shorter than the blanking pass "
                                                         "whole at any rate; firmware alone holds 200 kHz")
@pytest.mark.parametrize("on,off", TRAINS, ids=lambda v: f"{v * 1e9:.0f}ns")
@pytest.mark.parametrize("s", [-1, 1], ids=["short", "long"])
def test_no_gate_train_passes_more_than_the_200_khz_case(nl, on, off, s):
    """No GATE_P waveform may let more of the gate through, 20 A flowing, than firmware's 200 kHz case does: that
    duty is what the power stage's ratings were checked at. The recorded figure must hold within its band, so the
    test fails if the item is cured or gets worse."""
    limit, _ = train_duty(nl, FIRMWARE_ON, PERIOD - FIRMWARE_ON, s, pulses=4)
    duty, pok = train_duty(nl, on, off, s)
    figures = f"duty {duty:.3f} of a commanded {on / (on + off):.3f}, PULSE_OK at least {pok:.2f} V; 200 kHz " \
              f"lets {limit:.3f}"
    assert duty == pytest.approx(TRAIN_DUTY[(on, off, s)], abs=RECORDED_BAND), figures
    if duty > limit:
        raise KnownOpen(figures)


# A switch that empties (or fills) a capacitor takes its whole voltage across its own resistance at first, so the peak
# current is that voltage over the switch's lowest on-resistance and what is drawn in series. TMUX1101 and TMUX1102,
# SCDS410D (both parts): the on-resistance at 3.3 V has no minimum (p. 6: 3.7 Ω typical, 8.8 Ω most, 25 °C), so the
# typical figure is taken; a part below it takes more.
SWITCH_RON = 3.7                    # Ω, typical
# The rated peak, p. 4: for a 1 ms period at most and 10% duty at most, against the junction's temperature. The board's
# hottest is 90 °C (DT's), and the switch adds nothing to speak of; between two points of the table, a straight line.
SWITCH_PEAK = ((25, 85, 125, 130), (0.300, 0.300, 0.180, 0.160))    # °C, A
HOTTEST = 25 + DT                   # °C
# SN74LVC1G3157, SCES424O: 128 mA through the switch, p. 5, an absolute maximum at any temperature and for any time. Its
# on-resistance has no minimum (p. 7) and is not counted at all: the resistors in series hold the current alone.
THROW_PEAK = 0.128                  # A
FLYBACK_SHEET = ROOT / "hardware" / "channel" / "flyback.kicad_sch"
RAMP_MAX = 2.5 * (1 + REF)          # V: VREF_P, where the ramp ends if GATE_P or TEST_PULSE stays high
TIMER_MAX = 3.377                   # V: 3V3 at its highest (housekeeping sheet), as U405 closes on an empty timer, or
                                    # as an isolated-side switch closes on a full one
OUTPUT_SHEET = ROOT / "hardware" / "channel" / "trips_output.kicad_sch"
RAMP_RECORDED = 0.6763              # A: a sum, so exact
RAMP_OPEN = ("known open: U305 empties C304 with nothing in series, 676 mA at first from VREF_P against 285 mA; cured "
             "by about 10 Ω between C304 and U305, with V_BLANK's divider changed to keep the 150 ns blanking")
TIMER_RECORDED = 0.9127             # A: a sum, so exact
RAMP_TIMER_OPEN = ("known open: U720 empties C713 from 3V3 with nothing in series, 913 mA at first against 285 mA, as "
                   "the TMUX1101 or TMUX1102 there always has; cured by two 10 Ω parts in series (175 mA with no "
                   "on-resistance at all; one leaves 350 mA), with R725 moved to the switch's side of them so that the "
                   "blanking keeps its 150 ns; the on-time limit's most would go from 4.826 to 4.858 µs of 4.9")
# (sheet, the capacitor's net, its highest voltage across the switch, the recorded peak of a known-open item)
SWITCHED_CAPACITORS = [
    pytest.param(SHEET, "RAMP", RAMP_MAX, RAMP_RECORDED, id="U305-ramp",
                 marks=pytest.mark.xfail(strict=True, raises=KnownOpen, reason=RAMP_OPEN)),
    pytest.param(FLYBACK_SHEET, "BLEED_T", TIMER_MAX, None, id="U405-bleed-timer"),
    pytest.param(OUTPUT_SHEET, "GATE_TMR", TIMER_MAX, None, id="U709-gate-timer"),
    pytest.param(OUTPUT_SHEET, "RECT_TMR", TIMER_MAX, None, id="U716-rectifier-timer"),
    pytest.param(OUTPUT_SHEET, "RECT_RAMP", TIMER_MAX, TIMER_RECORDED, id="U720-on-time-ramp",
                 marks=pytest.mark.xfail(strict=True, raises=KnownOpen, reason=RAMP_TIMER_OPEN)),
    pytest.param(OUTPUT_SHEET, "RECT_RC", TIMER_MAX, None, id="U726-rectifier-delay"),
]


def switch_on_capacitor(nl, net: str) -> tuple:
    """(the switch that empties or fills the capacitor on the net, the resistors in series between them, the
    resistors from its supply, pin 5, to its own pin): a TMUX1101 or TMUX1102 with its S or D, or an SN74LVC1G3157 with
    a throw, on the net, or on the end of a string of resistors that meet nothing else but one from that supply."""
    net = nl.name(net)
    assert any(kind(p) == "C" for p in nl.parts.values() if net in p.pins.values()), f"no capacitor on {net}"
    found = []

    def follow(s, here, path):
        """From the switch's pin through resistors, one to a net, to the capacitor."""
        if here == net:
            found.append((s, path))
            return
        step = [r for ref, _ in nl.net(here) for r in [nl.parts[ref]] if kind(r) == "R" and r not in path
                and s.pins["5"] not in r.pins.values()]
        if len(step) == 1 and len(path) < 4:
            follow(s, next(n for n in step[0].pins.values() if n != here), [*path, step[0]])

    for s in nl.parts.values():
        pins = {"TMUX110": "12", "SN74LVC1G3157": "13"}.get(next(
            (m for m in ("TMUX110", "SN74LVC1G3157") if s.mpn.startswith(m)), None), "")
        for pin in pins:
            follow(s, s.pins[pin], [])
    assert len(found) == 1, f"{net}: {[(s.ref, [r.ref for r in path]) for s, path in found]}"
    s, path = found[0]
    if not path:
        return s, path, []
    pin = next(n for n in path[0].pins.values() if n in s.pins.values())
    return s, path, [r for r in nl.between(pin, s.pins["5"]) if kind(r) == "R"]


def least(r) -> float:
    """A resistor's least value, Ω, by its MPN: 0603WAF100J, the 10 Ω part, is 1% and 400 ppm/K."""
    e = {"0603WAF100J": 0.01 + 400e-6 * DT, "RT0603BRD": RT, "0603WAF": RF}
    return si(r.value, "Ω") * (1 - e[next(m for m in e if r.mpn.startswith(m))])


@pytest.mark.parametrize("sheet,net,volts,recorded", SWITCHED_CAPACITORS)
def test_a_switch_on_a_capacitor_stays_inside_its_peak_current(sheet, net, volts, recorded):
    s, series, feed = switch_on_capacitor(netlist.read(sheet), net)
    tmux = s.mpn.startswith("TMUX110")
    rated = float(np.interp(HOTTEST, *SWITCH_PEAK)) if tmux else THROW_PEAK
    figures = f"{s.ref} on {net}: {volts:.3f} V"
    if series:      # a bound: every resistor at its least and no on-resistance
        bound = volts / sum(map(least, series)) + sum(volts / least(r) for r in feed)
        figures += f" over {'+'.join(r.ref for r in series)} is at most {bound * 1e3:.2f} mA"
        sim.note("peak_mA", bound * 1e3)
        assert bound <= rated, f"{figures}, against {rated * 1e3:.0f} mA"
        return
    assert tmux, f"{figures}: nothing in series, and the switch's on-resistance has no minimum"
    peak = volts / SWITCH_RON
    figures += f" over {SWITCH_RON} Ω is {peak * 1e3:.4g} mA, against {rated * 1e3:.0f} mA at {HOTTEST} °C"
    if recorded is not None:
        keep(peak, recorded, 5e-4, figures)
    if peak > rated:
        raise (KnownOpen if recorded is not None else AssertionError)(figures)


def test_the_threshold_switches_have_no_capacitor(nl):
    """U306 and U307 only switch a resistor onto the peak and on-time thresholds: no capacitor on either side of it, so
    neither needs a row above."""
    for net in ("V_PEAK", "V_PEAK_SW", "V_TIMER", "V_TIMER_SW"):
        assert not [p.ref for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()], net

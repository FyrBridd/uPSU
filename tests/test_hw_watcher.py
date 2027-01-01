# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The MID watcher (protection gaps design, section 6): on the isolated side a divider, a shunt reference and an
optocoupler's LED, all fed from MID itself (link sheet); on the input side the optocoupler's output through a filter and
a Schmitt buffer (inlet sheet) into the RUN latch's clear (trips_input sheet).

The sums read the module's netlist and take datasheet limits, each way that makes the result worse. What a datasheet
gives only as a typical figure, or not at all, is labelled where it is used. Datasheets: ATL431LI, TI SLVSDU6D; TLP2361,
Toshiba Rev 5.0 (2015-11-02); BZT52C10, Diodes DS18004 Rev 38-2; SN74LVC3G17, TI SCES470F.
"""
import math
import re

import numpy as np
import pytest

import fit
import hw_common
import netlist
import sim
import spice
import test_hw_board as board
import test_hw_inlet as inlet
import test_hw_trips_input as trips
import test_hw_trips_output as trips_output
from hw_common import DT, LEAST_PERIOD_TEST, MID_LEAST, MID_RISE_LEVEL, MID_RISE_MAX, PARTS, Network, mid_filter, spread
from known_open import KnownOpen, keep
from netlist import kind, si
from test_power_stage import BLANKINGS, HIGH_SHUNT, LEAKAGES, gate_rate, longest_pulses

WATCH_NEVER = 35.6          # V: the watcher never acts at or below this (design section 6)
MID_MAX = 40.0              # V: MID never passes this (global constraint; the LT3081's 40 V, 3081fc pp. 2, 22)
REST_A = 1e-3               # A: the most it takes from MID at rest
MID_REST = 35.3             # V: MID just under the isolated MID trip's highest level
MID_ABS = 50.0              # V: MID's capacitors' rating; the watcher's parts stay inside their absolute ratings here

# ATL431LIBQDBZR, TI SLVSDU6D
# p. 5: 2.487-2.512 V at 25 °C (1 mA, cathode on REF), and it spans 27 mV at most over -40 to 125 °C. So a part may be 27 mV
# from its 25 °C figure either way: 2.460-2.539 V
VREF = (2.487 - 27e-3, 2.512 + 27e-3)
# A into REF: p. 5's table gives 0.4 µA at most at 25 °C and 0.3 µA more over temperature; p. 15 says "IREF can be as high
# as 4 µA". It raises the level, so the most is p. 15's and the least is none (no least is given)
IREF = (0.0, 4e-6)
# p. 5 gives the next three at 25 °C only. HOT is an ALLOWANCE for the board's hottest, 90 °C, and no bound: Figure 6 (p. 6,
# TYPICAL) has the first grow from 0.531 mV/V at 25 °C to 0.633 at 90 °C, 1.19 times, and half as much growth again is
# taken. No plot shows the other two over temperature: they are ASSUMED to grow by no more
HOT = 1.3
# V/V: how far the reference falls as its cathode rises, from the reference to 10 V and from 10 to 36 V, at the most. No
# least is given: none at the high end
DV = (2.7e-3 * HOT, 2e-3 * HOT)
ZKA = 0.65 * HOT            # Ohm: at most, 1-15 mA. ASSUMED to hold under 1 mA too (it moves the level by 11 mV)
IMIN = 80e-6 * HOT          # A: the most cathode current it needs to regulate; ASSUMED to be the most it takes below
IOFF = 1e-6                 # A, p. 5: off-state cathode current at 36 V, at most, at 25 °C; Figure 5 (typical) is far under it
KA_MAX, KA_ABS = 36.0, 37.0     # V, p. 4: recommended, absolute
IK_MAX, IK_ABS = 15e-3, 18e-3   # A, p. 4
REF_W = (150 - 90) / 371.7  # W, p. 4: TJ 150 °C, 371.7 K/W, at the board's hottest, 90 °C (hw_common.DT)
# Its speed. The datasheet gives no limit, only Figure 24 (p. 15, TYPICAL): a cathode pulled down as the input steps up. Read
# from the plot's own points, 4 µs apart: from a 10 kOhm supply (0.5 mA fully on, p. 14) the cathode falls 2.96 V in 64 µs;
# from 1 kOhm (5 mA) in 4 to 8 µs. This circuit's 3.16 kOhm lies between, but up to the LED's threshold the cathode carries
# only 0.07-1.9 mA, and p. 14 says small currents are slow: response() takes the slow curve. The input stands at 2.491 V, the
# mean of its points, so against the least reference p. 5 gives for any grade, 2.475 V, REF was at most 16 mV over it
PLOT_T, PLOT_SWING, PLOT_OVER = 64e-6, 2.96, 16e-3
ISTART = 65e-6              # A: its own current just before it acts, TYPICAL (p. 5, and Figure 4, p. 6)

# TLP2361, Toshiba Rev 5.0
ITH = 1.6e-3                # A, p. 4: the LED current that turns the output low, at most, -40 to 125 °C
VF = (1.35, 1.65)           # V, p. 4: at 2 mA and 25 °C only
VF_TC = 2.0e-3              # V/K, p. 4: TYPICAL, falling with temperature
VF_DARK = 0.8               # V, p. 4: the output is high with this across the LED, -40 to 125 °C
IF_MAX, IF_ABS = 6e-3, 10e-3    # A, p. 3: recommended; absolute, up to 110 °C
LED_W = 20e-3               # W, p. 3
TPHL = 80e-9                # s, p. 5: at most, for LED edges of 5 ns
VOL = 0.4                   # V, p. 4: at 3.2 mA, at most
CMTI = 20e3                 # V/µs, p. 5: least, both levels, at 25 °C and 1000 V
CREEPAGE = 5.0              # mm, p. 2
ISOLATION_DC = 10000.0      # V, p. 4: 60 s in oil; 3750 V RMS for 60 s in air (p. 3)

# BZT52C10, Diodes DS18004 p. 2: 9.4-10.6 V at 5 mA and 25 °C; 150 Ohm at 1 mA at most; 0.2 µA at 7 V at most, so above 0.2 µA
# it stands at 7 V or more; its temperature coefficient is 4.5-8.0 mV/K at 5 mA
VZ, VZ_LEAK, VZ_TC, ZZ = (9.4, 10.6), 7.0, 8.0e-3, 150.0
ZENER_W = 0.370             # W, p. 2, at 25 °C

BARRIER_V, BARRIER_MM = 500.0, 1.5      # V DC test, mm along a surface (global constraints)


@pytest.fixture(scope="module")
def nl():
    return board.board_netlist()


# ------------------------------------------------------------------------------------------------ the drawn circuit


def watcher(nl) -> dict:
    """The watcher's isolated side by its wiring: MID, series resistors, the LED with a resistor across it, Zeners in
    series, the reference's cathode; and the divider on its REF."""
    ref, opto = nl.one("ATL431LI"), nl.one("TLP2361")
    cathode, sense, anode = (ref.pins[n] for n in "123")            # p. 3, SOT-23
    assert anode == nl.name("COM")
    led_a, led_k = opto.pins["1"], opto.pins["3"]                   # p. 2
    zeners, at = [], led_k
    while at != cathode:
        (z,) = [p for p in nl.parts.values() if p.mpn.startswith("BZT52C10") and p.pins["1"] == at]
        zeners.append(z)
        at = z.pins["2"]
    w = {"ref": ref, "opto": opto, "zeners": zeners, "top": Network(nl, "MID", sense), "bottom": Network(nl, sense, "COM"),
         "series": Network(nl, "MID", led_a), "shunt": Network(nl, led_a, led_k), "sense": sense, "cathode": cathode}
    assert all(w[k].parts for k in ("top", "bottom", "series", "shunt")) and zeners
    return w


def parts(w) -> list:
    """Every part of the watcher on the isolated side, and the optocoupler."""
    return [w["ref"], w["opto"], *w["zeners"], *(p for k in ("top", "bottom", "series", "shunt") for p in w[k].parts)]


def forward(amps: float, s: int) -> float:
    """The LED's forward voltage, V, at its least (s = -1) or most: p. 4's limits at 2 mA and 25 °C, moved by DT with the
    TYPICAL coefficient, and to another current by the library model's slope, fitted to p. 7's plot (TYPICAL)."""
    return VF[s > 0] + s * VF_TC * DT + 3.0 * (amps - 2e-3) + 1.3 * 0.025865 * math.log(max(amps, 1e-6) / 2e-3)


def zener(amps: float, s: int) -> float:
    """One Zener's voltage at its least (s = -1) or most, over DT. Under 5 mA the least falls by the knee's 150 Ohm; under
    1 mA, where no figure is given for the slope, it is taken at the leakage's 7 V. The most does not rise (it falls with the
    current). Over 5 mA the most rises by 150 Ohm."""
    if s < 0:
        return (VZ_LEAK if amps < 1e-3 else VZ[0] - ZZ * max(5e-3 - amps, 0)) - VZ_TC * DT
    return VZ[1] + VZ_TC * DT + ZZ * max(amps - 5e-3, 0)


def chain(w, mid: float, s: int, cathode: float) -> tuple[float, float]:
    """(the current from MID through the chain, the LED's share), A, with the cathode at this voltage: s = +1 the most
    current, every drop and resistor at its least, or -1 the least."""
    r = w["series"].least if s > 0 else w["series"].most
    lo, hi = 0.0, 0.1
    for _ in range(60):         # the drops rise with the current, so there is one answer
        amps = (lo + hi) / 2
        left = mid - cathode - len(w["zeners"]) * zener(amps, -s) - forward(amps, -s) - amps * r
        lo, hi = (amps, hi) if left > 0 else (lo, amps)
    shunt = w["shunt"].most if s > 0 else w["shunt"].least
    return amps, amps - forward(amps, -s) / shunt


def level(nl, s: int) -> float:
    """MID, V, at which the watcher acts, every tolerance high (s = +1) or low.

    High: the reference at its most with no shift from its cathode, 4 µA into REF through the divider's top, and the
    cathode carrying what the LED's highest threshold and the resistor across it need, more than the 1 mA the reference is
    given at. Low: the reference at its least, no current into REF, and its cathode as high as it can stand while the LED
    still has the least that could light it (over VF_DARK), which lowers the reference the most."""
    w = watcher(nl)
    if s > 0:
        amps = ITH + forward(ITH, 1) / w["shunt"].least
        vref = VREF[1] + ZKA * max(amps - 1e-3, 0)
        return vref * (1 + w["top"].most / w["bottom"].least) + IREF[1] * w["top"].most
    amps = VF_DARK / w["shunt"].most
    ratio, mid = 1 + w["top"].least / w["bottom"].most, 36.0
    for _ in range(20):
        cathode = mid - amps * w["series"].least - VF_DARK - len(w["zeners"]) * zener(amps, -1)
        assert cathode > 10
        vref = VREF[0] - DV[0] * (10 - VREF[0]) - DV[1] * (cathode - 10) - ZKA * (1e-3 - amps)
        mid = vref * ratio + IREF[0] * w["top"].least
    return mid


def swing(nl) -> float:
    """How far the reference's cathode falls, V, at the most, from the reference's own current alone to the LED's highest
    threshold: across the series resistors, the LED with the resistor across it, and the Zeners. Theirs is an ASSUMPTION:
    150 Ohm at 1 mA (DS18004 p. 2, at most), and in inverse proportion to the current."""
    w = watcher(nl)
    lit = ITH + forward(ITH, 1) / w["shunt"].least
    return (w["series"].most * (lit - ISTART) + forward(ITH, 1) - ISTART * w["shunt"].least
            + len(w["zeners"]) * ZZ * 1e-3 * math.log(lit / ISTART))


def response(nl) -> float:
    """The reference's response, s, from MID at the level to the LED at its threshold. An ESTIMATE from a typical plot and
    no bound: to be measured on the first board (break_points()).

    The slow curve's time, scaled by the cathode's swing here against the plot's. That curve had up to PLOT_OVER on REF
    from its start; here MID's rise brings it slowly, by the divider's ratio. The speed is taken to grow in proportion to
    it up to PLOT_OVER, which costs half the time that MID takes to bring it, and not to grow beyond, though p. 14 says
    it does (REF is about 0.1 V over by the end). MID's rise is the one simulated over the level, not the sum's faster
    one: the slower rise makes the longer time.

    Not used: the part as an integrator of REF's excess, as Figure 7's slope suggests (p. 7). It gives a shorter time, but
    one that goes with the root of the plot's overdrive, which cannot be read well enough: 0.1 ms at 16 mV, 0.15 at 40."""
    w = watcher(nl)
    ratio = 1 + w["top"].most / w["bottom"].least
    return PLOT_T * swing(nl) / PLOT_SWING + PLOT_OVER * ratio / min(MID_RISE_LEVEL.values()) / 2


def filter_ohms(nl) -> float:
    """What discharges the filter at the most: its resistor, and the optocoupler's output, 0.4 V at 3.2 mA."""
    return mid_filter(nl)[0].most + VOL / 3.2e-3


def delay_parts(nl) -> dict[str, float]:
    """What delay() adds up, s, each at the most."""
    c = mid_filter(nl)[1].most + 10e-12         # F: 10 pF ASSUMED for the buffer's input and the tracks (none is given)
    rail = inlet.V3V3P[1]
    tpd = trips.TPD
    return {
        "the reference (estimate)": response(nl),
        "the optocoupler": TPHL,
        # from 3V3P at its highest towards 0.4 V, to the buffer's falling threshold at its least
        "the filter": filter_ohms(nl) * c * math.log((rail - VOL) / (inlet.VT_MINUS_MIN - VOL)),
        "U105": 5.4e-9,                         # SCES470F p. 6, 3.3 V: 1.2-5.4 ns
        "the clear's AND": tpd["lvc11"][1],
        "the RUN latch": tpd["lvc74_set"][1],
        "GATE_OK's AND": tpd["lvc11"][1], "GATE_DRV's AND": tpd["lvc11"][1],
        "the gate driver": tpd["ucc"][1],
        # the longer of the two, the test jumper's, at its most: a pulse that has begun is over inside it
        "a pulse already begun": LEAST_PERIOD_TEST[1],
    }


def delay(nl) -> float:
    """s, at the most, from MID at the level to the gate's last fall."""
    # the path the sum takes is the drawn one
    clear = trips.driver(nl, "RUN_CLR_N", "SN74LVC1G11", "4")
    assert nl.name("MID_OK") in trips.ins_of(clear)
    assert trips.driver(nl, "RUN_Q", "SN74LVC1G74", "5").pins["6"] == nl.name("RUN_CLR_N")
    assert nl.name("RUN_Q") in trips.ins_of(trips.driver(nl, "GATE_OK", "SN74LVC1G11", "4"))
    assert nl.name("GATE_OK") in trips.ins_of(trips.driver(nl, "GATE_DRV", "SN74LVC1G11", "4"))
    return sum(delay_parts(nl).values())


def break_points(nl) -> dict[bool, float]:
    """The longest response of the reference, s, at which the 40 V sum still holds, without and with the jumper: the pass
    marks for the measurement on the first board."""
    rest_of = delay(nl) - response(nl)
    return {test: (MID_MAX - level(nl, 1)) / rise - rest_of for test, rise in MID_RISE_MAX.items()}


def rest(nl, mid: float) -> float:
    """A, the most the watcher takes from MID while it does not act: the divider, REF's current, and the reference's own
    current through the chain."""
    w = watcher(nl)
    return mid / (w["top"].least + w["bottom"].least) + IREF[1] + IMIN


# ------------------------------------------------------------------------------------------------ level and delay


def test_the_watcher_never_trips_at_or_below_35_6_v(nl):
    sim.note("watch_level_least", level(nl, -1))
    assert level(nl, -1) >= WATCH_NEVER, f"{level(nl, -1):.3f} V"


def test_35_6_v_is_over_the_isolated_trip_and_one_more_pulse(nl):
    """The isolated MID trip at its highest, by its sheet's own sum, and what one more pulse puts into MID's least
    capacitance: all of T1's energy at the 9 A trip's latest, T1 at its most inductance."""
    top = trips_output.fixed_sum(netlist.read(trips_output.SHEET), "MID", 1)
    joules = board.L_T1_MAX * board.TRIP_MAX ** 2 / 2
    after = math.sqrt(top ** 2 + 2 * joules / MID_LEAST)
    assert after < WATCH_NEVER, f"{top:.3f} V, {after:.3f} V after one more pulse"


# V, by test jumper: sums, so exact. PASS_MARKS: s, break_points()
TOP_RECORDED = {False: 41.922, True: 42.127}
PASS_MARKS = {False: 83.5e-6, True: 78.3e-6}
TOP_OPEN = ("known open, for the owner: the sum takes MID to 41.92 V, and to 42.13 V with the jumper, before RUN is cleared. "
            "192 of its 205 µs are the reference's response, an estimate from a typical plot at a small cathode current "
            "(TI SLVSDU6D p. 15, Figure 24), scaled to this circuit's swing. The sum holds if the reference responds within "
            "83 µs, 78 µs with the jumper: to be measured on the first board. The sum takes MID's fastest rise from "
            "empty; simulated at the rise it has there, 180 and 190 µs are enough at every corner "
            "(tests/test_power_stage.py: test_mid_stays_under_40_v_at_the_references_pass_mark)")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=TOP_OPEN)
@pytest.mark.parametrize("test", [False, True], ids=["no_jumper", "jumper"])
def test_run_is_cleared_before_mid_passes_40_v(nl, test):
    """The level at its most, and MID's fastest rise for the whole delay. That rise is simulated at nominal parts and
    no bound, but it is MID's from empty: over 33 V it is about half (hw_common.MID_RISE_MAX). The other corner is
    simulated in tests/test_power_stage.py::test_mid_driven_up_stays_under_40_v."""
    top = level(nl, 1) + MID_RISE_MAX[test] * delay(nl)
    sim.note("watch_level_most", level(nl, 1))
    sim.note("watch_delay", delay(nl))
    sim.note("watch_mid_top", top)
    figures = f"{level(nl, 1):.3f} V, then {delay(nl) * 1e6:.1f} µs: {top:.2f} V; " \
        + ", ".join(f"{k} {v * 1e6:.3f} µs" for k, v in delay_parts(nl).items())
    marks = break_points(nl)
    figures += f"; it holds with a response of {marks[test] * 1e6:.1f} µs"
    keep(top, TOP_RECORDED[test], 0.005, figures)
    keep(marks[test], PASS_MARKS[test], 0.1e-6, figures)
    if top > MID_MAX:
        raise KnownOpen(figures)


def test_hw_common_holds_the_drawn_watcher(nl):
    """The figures tests/test_power_stage.py takes, so that it needs no netlist."""
    drawn = (level(nl, -1), level(nl, 1))
    assert hw_common.WATCH_LEVEL == pytest.approx(drawn, abs=0.005), drawn
    assert hw_common.WATCH_RELEASE == hw_common.WATCH_LEVEL[0]
    assert hw_common.WATCH_DELAY == pytest.approx(delay(nl), abs=0.1e-6), delay(nl)
    assert hw_common.WATCH_REFERENCE == pytest.approx(response(nl), abs=0.1e-6), response(nl)
    assert hw_common.WATCH_REST == pytest.approx(rest(nl, 32.0), abs=5e-6), rest(nl, 32.0)


# ---------------------------------------------------------------------------------------------- currents and ratings


def test_the_watcher_takes_at_most_1_ma_at_rest(nl):
    amps = rest(nl, MID_REST)
    sim.note("watch_rest", amps)
    assert amps <= REST_A, f"{amps * 1e3:.3f} mA"


def shares(network: Network, volts: float) -> list[tuple[float, float]]:
    """(V, W) of each part of a network with volts across it, by the part's own share: equal strings of equal parts, or
    parts in series."""
    values = [si(p.value, "Ω") for p in network.parts]
    if network.ohms() == pytest.approx(sum(values)):
        return [(volts * r / sum(values), (volts / sum(values)) ** 2 * r) for r in values]
    r, n = values[0], len(values)
    in_series = math.sqrt(network.ohms() / r * n)
    assert set(values) == {r} and in_series == pytest.approx(round(in_series)), network.refs
    return [(volts / in_series, (volts / in_series) ** 2 / r)] * n


def worst(nl, mid: float) -> dict[str, tuple[float, float, float | None, float | None]]:
    """Each part's (V, its rating, W, its rating) with MID held here, at the corner that is worst for it. The cathode is
    taken at 0 V for the currents: the plot shows about 2 V (p. 15, typical), and no limit is given."""
    w = watcher(nl)
    amps, led = chain(w, mid, 1, 0.0)
    drop = amps * w["series"].least
    found = {}
    for net, volts in ((w["series"], drop), (w["shunt"], forward(amps, 1)),
                       (w["top"], mid - VREF[0]), (w["bottom"], mid * w["bottom"].most / (w["top"].least
                                                                                        + w["bottom"].most))):
        for p, (v, p_w) in zip(net.parts, shares(net, volts)):
            # the least resistance has the most power: the network's own spread, on top of the nominal shares
            found[p.ref] = (v, board.rating(p, "max_v"), p_w * (1 + spread(p)), board.rating(p, "max_w"))
    for z in w["zeners"]:
        found[z.ref] = (0.0, None, amps * zener(amps, 1), ZENER_W)     # it works at its breakdown: no voltage rating
    found["LED"] = (0.0, None, led * forward(led, 1), LED_W)
    # the reference's most power is with its cathode part of the way down, where it stands as MID crosses the level
    r, top = w["series"].least, mid - len(w["zeners"]) * zener(0.0, -1) - VF[0] + VF_TC * DT
    found["the reference"] = (0.0, None, max(v * (top - v) / r for v in np.linspace(0, top, 200)), REF_W)
    return found


def test_the_watchers_parts_stay_inside_their_ratings(nl):
    """With MID held at the highest level, 60% of each part's ratings; with MID at 50 V, the ratings themselves. The
    reference's cathode is highest with the reference off, taken at 50 V too though it is hard on there: MID less the
    Zeners at their leakage's 7 V. The LED's current: 60% of its absolute 10 mA, which is also the recommended most."""
    w = watcher(nl)
    for mid, share in ((level(nl, 1), 0.6), (MID_ABS, 1.0)):
        found = worst(nl, mid)
        if share < 1:
            chain_r = [p.ref for p in w["series"].parts]
            assert all(found[r][2] == pytest.approx(board.POWER_FIGURES[r][0], abs=1e-4) for r in chain_r)
        for ref, (volts, max_v, watts, max_w) in found.items():
            assert max_v is None or volts <= share * max_v, f"{ref} at {mid:.1f} V: {volts:.1f} V"
            assert watts <= share * max_w, f"{ref} at {mid:.1f} V: {watts * 1e3:.1f} mW against {max_w * 1e3:.0f} mW"
        amps, led = chain(w, mid, 1, 0.0)
        sim.note(f"watch_led_most_{mid:.0f}", led)
        assert led <= share * IF_ABS and amps <= share * IK_ABS, f"at {mid:.1f} V: LED {led * 1e3:.2f} mA"
        cathode = mid - len(w["zeners"]) * (VZ_LEAK - (0 if share == 1.0 else VZ_TC * DT))
        assert cathode <= (KA_MAX if share < 1 else KA_ABS), f"cathode {cathode:.1f} V with MID at {mid:.1f} V"
    assert 0.6 * IF_ABS <= IF_MAX and chain(w, MID_ABS, 1, 0.0)[0] <= IK_MAX


def test_the_led_gets_twice_its_threshold_current(nl):
    """At the highest level, with the LED's forward voltage, the Zeners and the series resistors at their most, and the
    cathode at the reference's own highest: with REF over the reference it takes 1-15 mA there (p. 5's test circuit)."""
    w = watcher(nl)
    _, led = chain(w, level(nl, 1), -1, VREF[1] + ZKA * IK_MAX)
    sim.note("watch_led_least", led)
    assert led >= 2 * ITH, f"{led * 1e3:.2f} mA against {2e3 * ITH:.1f} mA"


def test_the_led_is_dark_below_the_level(nl):
    """The reference's own current at its most, all of it through the resistor across the LED, against the voltage at
    which the datasheet still gives the output as high (0.8 V, over temperature), and so under the forward voltage at its
    least, 1.35 V at 25 °C less a TYPICAL 2 mV/K."""
    w = watcher(nl)
    volts = (IMIN + IOFF) * w["shunt"].most
    assert volts <= VF_DARK < VF[0] - VF_TC * DT, f"{volts:.2f} V"


# --------------------------------------------------------------------------------------------------- the barrier


def test_the_optocoupler_meets_the_barrier(nl):
    """Its rated isolation, creepage and immunity by its datasheet; the pads' distance by the drawn footprint."""
    opto = nl.one("TLP2361")
    assert opto.ref in fit.BARRIER
    assert ISOLATION_DC >= BARRIER_V and CREEPAGE >= BARRIER_MM and CMTI >= 20e3
    text = fit._footprint_path(opto.footprint).read_text()
    sizes = {m[1]: (float(m[2]), float(m[3])) for m in re.finditer(
        r'\(pad "(\d+)" smd \w+\s+\(at [^)]*\)\s+\(size ([\d.]+) ([\d.]+)\)', text)}
    sides = fit.side(nl)
    ends = {s: [(x, sizes[n][0] / 2) for n, x, _ in fit.pads(opto.footprint) if sides[opto.pins[n]] == s]
            for s in ("isolated", "input")}
    assert len(ends["isolated"]) == 2 and len(ends["input"]) == 3
    gap = min(x - h for x, h in ends["input"]) - max(x + h for x, h in ends["isolated"])
    assert gap >= BARRIER_MM, f"{gap:.2f} mm between the pads"


def test_the_optocoupler_runs_from_3v3p_and_is_decoupled(nl):
    """TLP2361 p. 3: 0.1 µF between pins 6 and 4, within 1 cm (the layout's); 2.7-5.5 V."""
    opto = nl.one("TLP2361")
    assert (opto.pins["6"], opto.pins["4"], opto.pins["5"]) == tuple(nl.name(n) for n in ("3V3P", "GNDP", "MID_OVER_N"))
    assert 2.7 <= inlet.V3V3P[0] and inlet.V3V3P[1] <= 5.5
    link = [p for p in nl.between("3V3P", "GNDP") if kind(p) == "C" and board.sheet_of(p.ref) == "link"]
    assert len([p for p in link if si(p.value, "F") >= 100e-9]) >= 4        # U501, U502, U503 and this


def test_the_watcher_needs_no_isolated_rail(nl):
    """It works with every isolated rail lost."""
    lost = {nl.name(n) for n in ("3V3", "+5V", "-5V", "+9V3", "-9V3")}
    for p in parts(watcher(nl)):
        assert not lost & set(p.pins.values()), p.ref


# kV/µs, by (leakage, corner). Simulated
SLEW_RECORDED = {(0.325, "nominal"): 31.1, (0.325, "high-0nH"): 34.3, (0.325, "high-1nH"): 33.3,
                 (0.43, "nominal"): 37.9, (0.43, "high-0nH"): 40.2, (0.43, "high-1nH"): 40.5}
SLEW_OPEN = ("known open, for the owner: the modelled drain's edges are 31.1-40.5 kV/µs over 1 ns, over the 20 kV/µs "
             "the TLP2361 is rated for (Toshiba Rev 5.0 p. 5, at least, 25 °C). The model turns the MOSFET with an ideal "
             "gate, faster than its driver can; and COM moves by less than the drain, by a part that no figure gives (T1's "
             "capacitance against the module's own). Over 10 ns the edges are 8 kV/µs (a trial run). If the output does "
             "answer an edge, the inlet's filter and Schmitt buffer take spikes under a third of a microsecond, and a "
             "longer one clears RUN, which is safe. To be measured on the first board; C504, across the barrier, is the place for a cure")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=SLEW_OPEN)
@pytest.mark.parametrize("corner", ["nominal", *HIGH_SHUNT])
@pytest.mark.parametrize("leakage", LEAKAGES)
def test_the_drains_fastest_edge_is_inside_the_optocouplers_immunity(leakage, corner):
    """With C504 not fitted, what moves COM against GNDP is T1's capacitance, and the fastest node on it is the primary
    MOSFET's drain; COM moves by a part of it. A MODELLED figure (SLEW_OPEN). The longest pulses, MID from 0 and from
    32 V."""
    period, on = longest_pulses(False)
    slew = max(gate_rate(on, period, BLANKINGS[1], leakage, mid_trip=False, mid0=mid, high=HIGH_SHUNT.get(corner),
                         drain=True)["drain_slew"] for mid in (0.0, 32.0)) / 1e9
    sim.note("drain_slew", slew * 1e3)
    figures = f"{slew:.1f} kV/µs against {CMTI / 1e3:.0f} kV/µs"
    keep(slew, SLEW_RECORDED[leakage, corner], 1.0, figures)
    if slew * 1e3 >= CMTI:
        raise KnownOpen(figures)


# ------------------------------------------------------------------------------------------ the path, simulated


@pytest.mark.parametrize("slope", [1e3, MID_RISE_MAX[True]], ids=["1 V per ms", "fastest"])
@pytest.mark.parametrize("ripple", [0.0, 0.025], ids=["smooth", "50 mV ripple"])
def test_a_slow_rise_of_mid_clears_run_once(nl, slope, ripple):
    """Toshiba asks for LED edges under 0.5 µs (p. 3, note 1), and the reference is slower, so the optocoupler's output may
    chatter as the LED's current passes its threshold. The three drawn sheets together, MID rising slowly through the
    level, with its 200 kHz ripple (50 mV at the most, tests/test_power_stage.py) or without: RUN falls once, before MID
    is 40 V, and stays low.

    RUN_SET is high from before the crossing on, which must not set RUN again, and rises anew once MID is well over the
    level, which must do nothing while MID_OK is low. In none of these runs does MID_OK chatter: it falls once, and the
    test holds that, so what the latch does with a MID_OK that falls and rises again is not shown here
    (tests/test_hw_trips_input.py: test_mid_over_clears_run_until_a_new_edge). The reference is the library's model
    (ATL431LIB in models.inc), which is typical and far faster than response()'s estimate: a slower part lets MID rise
    further before RUN falls, which this test does not cover."""
    link = netlist.read(trips.LINK_SHEET)
    from test_hw_link import PORTS as LINK_PORTS
    start = level(nl, 1) - 2.5 if slope < 5e3 else 35.0
    stop = 3.0 / slope + 20e-6
    again = stop - 5e-6         # s: RUN_SET's second rise, with MID 3 V over its start
    nodes = {"3V3P": "v3p", "GNDP": "0", "COM": "0", "3V3": "v3", "GATE_P": "lk_gate_p"}
    own = ("MID", "MID_OVER_N")
    at = [p.lower() if p in own else nodes.get(p, "lk_" + p.lower()) for p in LINK_PORTS]
    lines = [spice.subckt(link, "link", LINK_PORTS), f"Xlink {' '.join(at)} link",
             "V3iso v3 0 0",
             f"Bmid mid 0 V={start}+{slope}*max(time-10u,0)+{ripple}*sin(6.2831853*200k*time)",
             *(f"Rlk_{p} lk_{p.lower()} 0 1e6" for p in LINK_PORTS if p not in nodes and p not in own),
             "Rlk_gate lk_gate_p 0 1e6"]
    w = trips.trace(netlist.read(trips.SHEET), ["RUN", "MID_OK"], repr(stop), extra="\n".join(lines),
                    through_inlet=nl, tmax="100n",
                    drives={"RUN_SET": f"PWL(0 0 0.2u 0 0.202u 3.3 {again - 2e-6} 3.3 {again - 1.998e-6} 0 "
                                       f"{again} 0 {again + 2e-9} 3.3)", "RUN_OFF": "0", "TEST_FITTED": "0"})
    ok_up, ok_down = trips.edges(w, "MID_OK")
    sim.note("mid_ok_falls", len(ok_down))
    assert len(ok_down) == 1 and not [t for t in ok_up if t > ok_down[0]], f"MID_OK chatters: {ok_up}, {ok_down}"
    assert ok_down[0] < again - 2e-6, "MID_OK is low before RUN_SET rises anew"
    up, down = trips.edges(w, "RUN")
    assert len(up) == 1 and len(down) == 1 and w["RUN"][-1] < 0.8, (up, down)
    fell = start + slope * (down[0] - 10e-6)
    assert WATCH_NEVER < fell < MID_MAX, f"RUN cleared at {fell:.2f} V"


def test_the_buffer_gives_no_pulse_too_short_for_the_latch(nl):
    """A low on MID_OK lasts at least as long as the filter takes from the buffer's highest falling threshold to its
    lowest rising one (SCES470F p. 5, VCC 3 V: 1.14 and 1.5 V), towards 3V3P at its most with the optocoupler's output
    high: longer than the clearing pulse that the least period's logic needs (trips.RUN_CLEAR_NEEDS)."""
    r, c, *_ = mid_filter(nl)
    rail = inlet.V3V3P[1]
    least = r.least * c.least * math.log((rail - 1.14) / (rail - inlet.VT_PLUS[0]))
    assert least >= 2 * trips.RUN_CLEAR_NEEDS, f"{least * 1e9:.0f} ns"


# ------------------------------------------------------------------------------------------- the two library models


def model_run(circuit: str, measures: str, stop: str) -> dict:
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "", "circuit": circuit, "step": "1n",
                                   "stop": f"{stop} 0 10n", "measures": measures}).meas


def test_the_references_model_reads_its_datasheet():
    """TI SLVSDU6D p. 5's test circuit, cathode on REF: 1 mA at 2.500 V, and 0.3 Ohm typical from 1 to 15 mA; with 36 V
    on the cathode and 1 mA the reference is 1.4 mV/V to 10 V and 1 mV/V beyond lower (typical): 36.5 mV."""
    m = model_run("I1 0 k1 1m\nX1 k1 k1 0 ATL431LIB\nI2 0 k2 15m\nX2 k2 k2 0 ATL431LIB\n"
                  "V3 k3 0 36\nX3 k3 r3 0 ATL431LIB\nB3 r3 0 V=2.4635",
                  "meas tran a avg v(k1) from=90u to=100u\nmeas tran b avg v(k2) from=90u to=100u\n"
                  "meas tran c avg i(V3) from=90u to=100u", "100u")
    assert m["a"] == pytest.approx(2.500, abs=1e-3)
    assert (m["b"] - m["a"]) / 14e-3 == pytest.approx(0.3, rel=0.05)
    assert -m["c"] == pytest.approx(1e-3, rel=0.05)


def test_the_optocouplers_model_reads_its_datasheet():
    """TLP2361 p. 5's switching test, 0 to 2 mA and back with 5 ns edges, 15 pF, 3.3 V: 49 ns to low and 39 ns to high
    (typical), the LED's 20 pF adding about 18 ns to the first; p. 4: 1.50 V across the LED at 2 mA."""
    m = model_run("I1 0 a PULSE(0 2m 1u 5n 5n 1u 10u)\nV1 vcc 0 3.3\nX1 a 0 0 out vcc TLP2361\nC1 out 0 10p",
                  "meas tran vf find v(a) at=1.9u\nmeas tran low when v(out)=1.65 fall=1\n"
                  "meas tran high when v(out)=1.65 rise=last", "3u")
    assert m["vf"] == pytest.approx(1.50, abs=0.02)
    assert m["low"] - 1.0025e-6 == pytest.approx(49e-9 + 18e-9, abs=4e-9)
    assert m["high"] - 2.0075e-6 == pytest.approx(39e-9, abs=4e-9)

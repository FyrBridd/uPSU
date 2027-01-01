# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import functools
import inspect
import math
import pathlib
import re

import numpy as np
import pytest

import sim
from hw_common import (CLAMP_SHARE, CLAMP_W, FLYBACK_IIN_MEAN, FLYBACK_IPRI_RMS, GATE_PATH_ADDED, LEAKAGE_FLOOR,
                       LEAKAGES, LEAST_PERIOD, LEAST_PERIOD_TEST, MID_LEAST, MID_RISE_LEVEL, MID_RISE_MAX,
                       SNUBBER_W, WATCH_DELAY,
                       WATCH_LEVEL, WATCH_MARKS, WATCH_REFERENCE, WATCH_RELEASE, WATCH_REST)
from known_open import KnownOpen, keep
from test_hw_input import FET_HOT, FET_RDS_ON, FUSE_R, VAK_REG_MAX
from test_hw_trips_input import L_SHUNT

INPUT_SHEET_W = 0.35    # W, the input sheet's loss at full load: design section 5.1's estimate at its most
SHIM = pathlib.Path(sim.__file__).parent / "cosim" / "fixed_duty_shim.c"
# s, (after, before): gate off to rectifier on, and rectifier off to gate on, at the MOSFETs. NOMINAL is the drawn
# interlock's pair with the models' own delays (the shim's default), which test_the_nominal_dead_times_are_the_drawn_chains
# measures; WORST the longest of each by its hand sums (test_shim_dead_times_are_the_drawn_interlocks checks both)
NOMINAL = (266.8e-9, 225.8e-9)
WORST = (453.7e-9, 327.8e-9)
LIMITS = {20: .90, 28: .915}                    # the flyback stage's efficiency, design section 5.1
FLOORS = {NOMINAL: {20: .8921, 28: .9097}, WORST: {20: .8891, 28: .90854}}   # what it reads now, less a little
FULL_DUTY = {20: .5138, 28: .4235}


def test_t1_current_and_saturation():
    m = sim.run("t1_pulse", shim=None).meas
    assert m["i_5us"] == pytest.approx(4.9, rel=0.03)
    assert m["i_10us"] == pytest.approx(9.8, rel=0.03)
    assert m["i_12us"] > 20  # saturated


def t1_model(leakage: float, inductance: float = 20) -> str:
    """t1.inc's text with its leakage and inductance, both in µH; power.inc gives T1 no parameters."""
    text = (sim.MODELS / "t1.inc").read_text()
    for default, value in ((" Lm=20 ", f" Lm={inductance:.6g} "), (" Llk=0.43u ", f" Llk={leakage:.6g}u ")):
        assert text.count(default) == 1
        text = text.replace(default, value)
    return text


def open_loop(vin, duty, iload, dead=NOMINAL, leakage=LEAKAGES[1]):
    """At a fixed duty. The MID watcher's rest current, at its most, is on MID beside the load, and is no output."""
    return sim.run("flyback_open", "fixed_duty_shim",
                   dict(vin=vin, duty=duty, iload=iload, t1=t1_model(leakage), after=repr(dead[0]),
                        before=repr(dead[1]), watch=repr(WATCH_REST))).meas


@pytest.mark.parametrize("vin,duty,vmid,iload", [
    (20, .5138, 32, 1.5), (4.5, .8273, 32, .19), (29.4, .4110, 32, 1.5)])
def test_open_loop_flyback(vin, duty, vmid, iload):
    m = open_loop(vin, duty, iload)
    assert m["vmid"] == pytest.approx(vmid, rel=0.08)
    assert m["vds_pri_pk"] <= 80
    assert m["vds_sec_pk"] <= 120
    assert m["iin_min"] >= -0.001


@pytest.mark.parametrize("dead", [NOMINAL, WORST], ids=["nominal", "worst"])
@pytest.mark.parametrize("vin", [20, 28])
def test_full_load_ripple_and_efficiency(vin, dead):
    """What the models leave out should cost a further 1 to 2%. See section 5.1 of the board design. The floor is
    what the stage reads with the drawn interlock's dead times, less a little, to catch a regression; the design's
    own limits are test_efficiency_meets_the_design_limits, known open.

    The efficiency is the flyback stage's, from the drawn VIN net (after L101 and R102) to MID, where the limits
    were set. The input sheet's loss is checked on its own against section 5.1's estimate: the modelled L101 and
    R102, plus the fuse and the reverse protection carrying the source's current, at their worst hot figures
    from tests/test_hw_input.py. The ideal diode holds up to VAK_REG_MAX across itself while its MOSFET's own
    drop is smaller, so it takes the larger of the two."""
    m = open_loop(vin, FULL_DUTY[vin], 1.5, dead)
    i = m["iin_rms"]
    fuse = i ** 2 * FUSE_R
    diode = i * max(VAK_REG_MAX, i * FET_RDS_ON * FET_HOT)
    loss = m["p_path"] + fuse + diode
    sim.note("fuse_w", fuse)
    sim.note("diode_w", diode)
    sim.note("input_sheet_w", loss)
    for k in ("efficiency", "q402_ch", "q402_bd", "vds_sec_pk"):
        sim.note(k, m[k])
    assert m["ripple_mid"] <= .050 and m["efficiency"] >= FLOORS[dead][vin], f"{m['efficiency']:.4f}"
    assert loss <= INPUT_SHEET_W, f"input sheet: path {m['p_path']:.3f} W, fuse {fuse:.3f} W, diode {diode:.3f} W"


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="known open (Ruling AS): the interlock's dead times leave Q402's body diode carrying; "
                          "the owner decides")
@pytest.mark.parametrize("vin", [20, 28])
def test_efficiency_meets_the_design_limits(vin):
    """The flyback stage's efficiency from VIN to MID against section 5.1's limits, at the drawn interlock's
    nominal dead times: 0.894 at 20 V and 0.911 at 28 V against 0.90 and 0.915."""
    m = open_loop(vin, FULL_DUTY[vin], 1.5)
    sim.note("efficiency", m["efficiency"])
    assert m["efficiency"] >= LIMITS[vin], f"{m['efficiency']:.4f}"


@pytest.mark.kicad
def test_shim_dead_times_are_the_drawn_interlocks():
    """The shim's default pair is NOMINAL, and it lies inside the range the drawn interlock's hand sums allow at the
    MOSFETs: A or B from tests/test_hw_trips_output.py, the link (40-90 ns), trips_input's GATE_P to GATE_DRV and
    the two UCC27517A drivers. WORST is the top of each range. The input side's least period adds to GATE_DRV's rise
    and to its fall (hw_common.GATE_PATH_ADDED, at the most: 22.0 ns and 6.2 ns); at the least each is taken as it
    was."""
    import test_hw_trips_output as trips
    text = SHIM.read_text()
    shim = tuple(float(re.search(rf"#define {name} (\S+)", text)[1]) for name in ("AFTER", "BEFORE"))
    assert shim == pytest.approx(NOMINAL, abs=1e-12)
    nl = trips.read(trips.SHEET)
    (a_lo, b_lo), (a_hi, b_hi) = trips.interlock_sums(nl, -1), trips.interlock_sums(nl, 1)
    path = (trips.TPD["lvc0832"][0] + trips.TPD["lvc11"][0], trips.TPD["lvc0832"][1] + trips.TPD["lvc11"][1])
    rise, fall = (path[0], path[1] + GATE_PATH_ADDED[0]), (path[0], path[1] + GATE_PATH_ADDED[1])
    link, ucc = trips.LINK, trips.UCC
    after = (a_lo + ucc[0] - (link[1] + fall[1] + ucc[1]), a_hi + ucc[1] - (link[0] + fall[0] + ucc[0]))
    before = (b_lo + link[0] + rise[0] + ucc[0] - ucc[1], b_hi + link[1] + rise[1] + ucc[1] - ucc[0])
    for name, (lo, hi) in (("after", after), ("before", before)):
        sim.note(f"{name}_least", lo)
        sim.note(f"{name}_most", hi)
    assert after[0] <= NOMINAL[0] <= after[1] and before[0] <= NOMINAL[1] <= before[1]
    assert WORST == pytest.approx((after[1], before[1]), abs=0.5e-9)


@pytest.mark.kicad
def test_the_nominal_dead_times_are_the_drawn_chains():
    """NOMINAL, measured again on the two drawn trips sheets with the models' own delays and the link at 70 ns: commands
    50 ns apart, a 2.5 µs gate at 200 kHz, the fourth cycle, from half of one drive to half of the other."""
    import test_hw_trips_output as trips
    on, gap, period = 2.5e-6, 50e-9, 5e-6
    m = trips.drawn_circuit().run("""
meas tran gate_on when v(gate_out)=0.5 rise=5
meas tran gate_off when v(gate_out)=0.5 fall=4
meas tran sr_on when v(sr_out)=0.5 rise=4
meas tran sr_off when v(sr_out)=0.5 fall=4""", "25u", dict(
        mid="32", out="3.3", thr="4.13", ipri="0", vsw="-32.05", reset="0",
        gate=f"PULSE(0 1 1u 10n 10n {on - 10e-9!r} 5u)",
        sr=f"PULSE(0 1 {1e-6 + on + gap!r} 10n 10n {period - on - 2 * gap - 10e-9!r} 5u)"), most_step="1n")
    drawn = (m["sr_on"] - m["gate_off"], m["gate_on"] - m["sr_off"])
    assert NOMINAL == pytest.approx(drawn, abs=1e-9), [f"{x * 1e9:.1f} ns" for x in drawn]


@pytest.mark.kicad
def test_the_blankings_are_the_drawn_sheets():
    """BLANKINGS are the drawn trips_input sheet's least and most, by its sums, and trips.inc's default is the least."""
    import test_hw_trips_input as trips
    nl = trips.netlist.read(trips.SHEET)
    drawn = [trips.ramp_time(nl, s, "bl_top", "bl_bot", None) for s in (-1, 1)]
    figures = [f"{x * 1e9:.1f} ns" for x in drawn]
    assert [float(b.removesuffix("n")) * 1e-9 for b in BLANKINGS] == pytest.approx(drawn, abs=0.5e-9), figures
    assert re.search(r"^\.subckt trips .*\btblank=(\S+)", (sim.MODELS / "trips.inc").read_text(), re.M)[1] == BLANKINGS[0]


@pytest.mark.parametrize("vin,duty,iload", [(9, .7108, .72), (20, .5138, 1.5), (29.4, .4110, 1.5)])
def test_stress_on_parts(vin, duty, iload):
    """RMS currents for the windings and capacitors, and heat in the clamp, at full power."""
    m = open_loop(vin, duty, iload)
    assert m["ipri_rms"] <= 5
    assert m["isec_rms"] <= 3.5
    assert m["ipoly_rms"] <= 2.5
    assert m["icer_rms"] <= 2.5
    assert m["p_clamp"] <= 1.8  # shared by two suppressors in SMC packages
    if vin == 20:
        keep(m["p_clamp"], CLAMP_W, 0.01, f"the clamp {m['p_clamp']:.4f} W")
    assert m["isn_rms"] ** 2 * 68 <= 1.0  # half the snubber resistor's 2 W rating


@pytest.mark.parametrize("vin,duty", [(20, .5138), (29.4, .4110)])
def test_stress_that_rises_as_the_leakage_falls(vin, duty):
    """At the floor of T1's leakage and full load: the primary's RMS current, the source's mean at its worst input for
    the ripple, and the snubber's heat, against the figures the sheets' tests take; and the rectifier's peak voltage."""
    m = open_loop(vin, duty, 1.5, leakage=LEAKAGE_FLOOR)
    assert m["ipri_rms"] <= FLYBACK_IPRI_RMS
    if vin == 20:
        assert m["pin_avg"] / vin >= FLYBACK_IIN_MEAN
    assert m["isn_rms"] ** 2 * 68 <= SNUBBER_W
    assert m["vds_sec_pk"] <= 120


# --------------------------------------------------------- C1: how often the gate may pulse (Ruling BG)
# A gate train into an empty MID (its capacitors at 0 V), VIN 29.4 V, with the trips as modelled and the blanking at the
# drawn sheet's least and most (158 and 317 ns, design section 4.4; test_the_blankings_are_the_drawn_sheets). The model
# drops a gate rise that comes sooner than the least period after the last one passed, as the drawn trips_input sheet
# does. The tests give it LEAST_PERIOD's least. How often it then passes a pulse depends on the request's own period: only
# a period that goes a whole number of times into the least period gives the highest rate, one pulse each 4.10 µs.
# trips.inc's own filter, logic and gate delay add 62 ns to the blanking, which the sheet's figures already contain, so
# a pulse ended at the blanking lasts longer here than on the board: the hard side.
WINDOW = 10.3           # A: the 9 A trip at its latest (trips_input sheet; Rulings AM and AR)
T1_POINT = 11.4         # A: T1's 0.32 T point (design section 4.3)
CLAMP_PART_W = 1.5      # W: each of the clamp's two SMCJ20A (parts.csv; design section 4.3); the worse takes CLAMP_SHARE
BLANKINGS = ["158n", "317n"]
RATE_RUN = 200e-6       # s: a run, unless a test gives its own; the powers are averaged over its last RATE_MEAN
RATE_MEAN = 50e-6       # s
SLEW_OVER = 1e-9        # s: a drain edge's speed is its mean over this
FIRMWARE_ON = 4.25e-6   # s: firmware's longest pulse
# s: the least time the request must be low before a rise that the least period passes. By the sheet's sum the cycle's
# end and the ramp's emptying take 63 ns at the least (4098.6 ns less the ramp's 4033.4 and a flip-flop's 2.2:
# hardware/channel/draw/trips_input.py), so 60 ns is a little harder than the hardware. A 4.25 µs pulse does not fit
# into a period of 4.10 µs: the longest that does is the period less this
REQUEST_LOW = 60e-9
# 200 kHz: the primary's peak, A, where it passes WINDOW. Simulated
TRAIN_RECORDED = {(LEAKAGE_FLOOR, "317n"): 10.62}
TRAIN_OPEN = (f"known open: at {LEAKAGE_FLOOR} µH, the modelled floor of T1's leakage (ideal turns at the least board "
              "tolerance), and the longest blanking, 317 ns, a 200 kHz train into an empty MID rings the primary's "
              "current to 10.62 A about 170 ns after turn-on (read from a waveform; no test holds the timing), over the "
              "window's 10.3 A and under T1's 11.4 A point. At 158 ns, and at 0.43 µH, it stays inside. A measured "
              "leakage of 0.41 µH or more would close it: in trial runs in steps of 0.01 µH, that no test holds, it "
              "read 10.31 A at 0.40 µH and 10.29 A at 0.41 µH. That is nominal parts with no load on MID; with a "
              "load, or at the high corner, it goes to 11.14 A (TRAIN_MORE_RECORDED)")
# The same at the least period, by (leakage, blanking, corner, load in A, train). Simulated; the model's blanking is 62 ns
# long (above). T1's leakage is to be measured, but 0.43 µH, the highest modelled, does not close it
BURST_RECORDED = {
    (LEAKAGE_FLOOR, "158n", "nominal", 0.0, "long"): 10.36, (LEAKAGE_FLOOR, "158n", "nominal", 2.2, "long"): 10.37,
    (LEAKAGE_FLOOR, "317n", "nominal", 0.0, "long"): 11.27, (LEAKAGE_FLOOR, "317n", "nominal", 2.2, "long"): 12.49,
    (0.43, "317n", "nominal", 0.0, "long"): 10.71, (0.43, "317n", "nominal", 2.2, "long"): 10.95,
    (LEAKAGE_FLOOR, "158n", "high-0nH", 0.0, "long"): 10.94, (LEAKAGE_FLOOR, "158n", "high-0nH", 2.2, "long"): 10.95,
    (LEAKAGE_FLOOR, "317n", "high-0nH", 0.0, "long"): 12.59, (LEAKAGE_FLOOR, "317n", "high-0nH", 2.2, "long"): 13.07,
    (0.43, "158n", "high-0nH", 0.0, "long"): 10.79, (0.43, "158n", "high-0nH", 2.2, "long"): 10.80,
    (0.43, "317n", "high-0nH", 0.0, "long"): 11.04, (0.43, "317n", "high-0nH", 2.2, "long"): 11.25,
    (LEAKAGE_FLOOR, "158n", "high-1nH", 0.0, "long"): 10.79, (LEAKAGE_FLOOR, "158n", "high-1nH", 2.2, "long"): 10.79,
    (LEAKAGE_FLOOR, "317n", "high-1nH", 0.0, "long"): 12.30, (LEAKAGE_FLOOR, "317n", "high-1nH", 2.2, "long"): 12.84,
    (0.43, "158n", "high-1nH", 0.0, "long"): 10.63, (0.43, "158n", "high-1nH", 2.2, "long"): 10.63,
    (0.43, "317n", "high-1nH", 0.0, "long"): 11.89, (0.43, "317n", "high-1nH", 2.2, "long"): 11.88,
    (LEAKAGE_FLOOR, "317n", "nominal", 2.2, "short"): 11.48, (LEAKAGE_FLOOR, "317n", "high-0nH", 2.2, "short"): 12.15,
    (LEAKAGE_FLOOR, "158n", "high-1nH", 0.0, "short"): 10.86, (LEAKAGE_FLOOR, "158n", "high-1nH", 2.2, "short"): 10.90,
    (LEAKAGE_FLOOR, "317n", "high-1nH", 0.0, "short"): 10.90, (LEAKAGE_FLOOR, "317n", "high-1nH", 2.2, "short"): 12.02,
    (0.43, "317n", "high-1nH", 0.0, "short"): 10.85, (0.43, "317n", "high-1nH", 2.2, "short"): 11.88}
BURST_OPEN = ("known open, for the owner: gate pulses at the least period into an empty MID ring the primary's current over "
              "the window's 10.3 A, with no load on MID or with 2.2 A and the bleed. With nominal parts (R401's own "
              "inductance at power.inc's 1 nH): 10.36-12.49 A. At the high corner, T1 at 18.3 µH and the 9 A trip at its "
              "highest: 10.79-13.07 A with no inductance in R401 and 10.63-12.84 A with its most, 1 nH. The worst "
              "against T1's 11.4 A point, over all of these: 13.07 A at 0.325 µH of leakage, 1.67 A over it, and "
              "11.89 A at 0.43 µH, 0.49 A over it, both at 317 ns of blanking; so no leakage modelled keeps the current "
              "under the point. With nominal parts it passes the point at 0.325 µH: under load, and in a trial run with "
              "no inductance in R401 without a load too (11.68 A; 12.63 A with it). The model's blanking is 62 ns "
              "longer than the sheet's, which makes these figures hard")
# The MID watcher stops the gate at most hw_common.WATCH_DELAY after MID passes WATCH_LEVEL's most, and lets go at
# WATCH_RELEASE at the lowest: the drawn board's sums (tests/test_hw_watcher.py keeps them)
MID_MAX = 40.0          # V: MID never passes this (the LT3081's 40 V, 3081fc pp. 2, 22)
WATCH_NEVER = 35.6      # V: the watcher never acts at or below this (protection gaps design, section 6)


# The high corner of tests/test_hw_supplies.py, what ends a pulse at the most current: T1 at its least inductance, µH; the
# 9 A trip at its highest threshold, A, and how much later than trips.inc's the drawn one then acts, s. Kept by
# test_the_high_corner_is_the_drawn_boards. R401's own inductance is 0 to L_SHUNT. None of it gives the most current on a
# clean ramp (peak_sum(), so test_hw_supplies.py's corner takes that end), but not always in the ring here: so both ends,
# H, by the corner's name; 1 pH stands for none. The nominal cases have power.inc's own 1 nH
HIGH_SHUNT = {"high-0nH": 1e-12, f"high-{L_SHUNT * 1e9:.0f}nH": L_SHUNT}
HIGH_L = 18.3
L_T1_MOST = 22.0        # µH: T1 at its most (design section 4.3)
HIGH_TRIP = (9.4156, 84.42e-9)
HIGH_TRIP_TEST = (13.7296, 84.42e-9)     # the 13 A trip, with the jumper, by the same sums
MODEL_FILTER = 30e-9    # s: trips.inc's filter on ipri


def late_trip(threshold: float, late: float) -> str:
    """From power.inc's ipri to trips.inc's isense, so that its 9 A trip acts at this threshold, A, and this much later:
    a comparator after the filter; trips.inc then sees 20 A."""
    return f"""Rsense ipri isf 1k
Csense isf 0 {MODEL_FILTER / 1e3:.6g}
Bsense isc 0 V=min(max(V(isf)-{threshold:.6g}+0.5,0),1)
Asense [isc] [dsense] csense
.model csense adc_bridge(in_low=0.45 in_high=0.55 rise_delay={late:.6g} fall_delay=1n)
Aout [dsense] [isense] osense
.model osense dac_bridge(out_low=0 out_high=20 t_rise=1n t_fall=1n)"""


def gate_rate(on: float, period: float, blanking: str, leakage: float, *, tperiod: float = LEAST_PERIOD[0],
              iload: float = 0.0, mid_trip: bool = True, watch: float | None = None, watch_delay: float = 0.0,
              release: float | None = None, stop: float = RATE_RUN, bleed: bool = False,
              jumper: bool = False, mid0: float = 0.0, sr: str = "0", high: float | None = None,
              inductance: float = HIGH_L, drain: bool = False) -> dict:
    """The power stage with a gate request that is high for on in every period, s. tperiod: the least gate period.
    iload: a constant current from MID, A, and with bleed the 54 Ohm of the bleed too, on throughout. mid_trip: the
    isolated side's MID trip. watch: the gate stops watch_delay after MID first passes this many volts, for good or,
    with release, until MID has fallen to that many.
    jumper: the test jumper's trips, 13 A and 10 µs. sr: the rectifier's request, a source. high: T1 and the 9 A trip at
    the high corner, with this inductance in R401, H; nominal without. With the jumper it is the 13 A trip. inductance:
    T1's at that corner, µH. drain: give drain_slew too, the primary drain's fastest edge, V/s, either way, as its mean
    over SLEW_OVER: a single step of the simulator's gives noise.

    Besides the circuit's measures: mid_slope, MID's fastest rise over any 100 µs, V/s; and i_reverse, the most
    current the wrong way in the rectifier's channel later than SR_EMPTIES after it turns on, A; gate_rises, s; and the
    clamp's power and MID over time, clamp, (s, W), and mid, (s, V)."""
    r = sim.run("gate_rate", None, dict(
        vin=29.4, width=repr(on - 5e-9), period=repr(period), mid0=mid0, rload=1e6, sr=sr,
        t1=t1_model(leakage, inductance) if high else t1_model(leakage), shunt=f" lsh={high!r}" if high else "",
        sense=late_trip(*(HIGH_TRIP_TEST if jumper else HIGH_TRIP)) if high else "Vsense ipri isense 0",
        tblank=blanking, tperiod=repr(tperiod),
        vmid=35 if mid_trip else 1e6, ipk=13 if jumper else 9,
        ton="10u" if jumper else "4.6u", iload=repr(iload), bleed=int(bleed), watch=watch or 1e6,
        watch_delay=repr(max(watch_delay, 10e-9)), release=-1 if release is None else release,
        more_waves=" v(xpow.drain)" if drain else "", stop=repr(stop), **{"from": repr(stop - RATE_MEAN)}))
    t, mid = r.waves["time"], r.waves["v(mid)"]
    starts = np.arange(0, t[-1] - 100e-6, 1e-6)
    slope = float(((np.interp(starts + 100e-6, t, mid) - np.interp(starts, t, mid)) / 100e-6).max())
    turns_on = np.concatenate([[-1.0], rises(t, r.waves["v(sr)"])])
    settled = t - turns_on[np.searchsorted(turns_on, t, side="right") - 1] > SR_EMPTIES
    edge = {}
    if drain:
        even = np.arange(0, t[-1], SLEW_OVER / 10)
        v = np.interp(even, t, r.waves["v(xpow.drain)"])
        edge["drain_slew"] = float(np.abs(v[10:] - v[:-10]).max() / SLEW_OVER)
    return {**r.meas, **edge, "mid_slope": slope, "i_reverse": float(r.waves["i(v.xpow.vsr)"][settled].max()),
            "gate_rises": rises(t, r.waves["v(gate)"]), "clamp": (t, r.waves["pcl"]), "mid": (t, mid)}


def rises(t: np.ndarray, v: np.ndarray) -> np.ndarray:
    """When a 0/1 V drive passes half, rising, s."""
    i = np.flatnonzero((v[1:] >= 0.5) & (v[:-1] < 0.5))
    return t[i] + (0.5 - v[i]) / (v[i + 1] - v[i]) * (t[i + 1] - t[i])


# s: as the rectifier turns on with no current in T1, its channel first empties its own drain's capacitance (an 8.9 A
# spike of about 3 ns) and the snubber's capacitor through its 68 Ohm (1.1 A, 46 ns time constant). Neither is current
# in T1. Read from a waveform; twice the time constant and a little
SR_EMPTIES = 100e-9


def test_the_models_least_period_is_the_drawn_sheets():
    """hw_common.LEAST_PERIOD, which tests/test_hw_trips_input.py keeps to the drawn sheet: trips.inc's default is the
    middle of it, the tests' figure its least. And the model acts on it: a train a little faster than the least period
    has every second pulse dropped whole; at the least period none is."""
    default = re.search(r"\btperiod=([\d.]+)u", (sim.MODELS / "trips.inc").read_text())
    assert default and float(default[1]) * 1e-6 == pytest.approx(sum(LEAST_PERIOD) / 2, abs=5e-9)
    assert inspect.signature(gate_rate).parameters["tperiod"].default == LEAST_PERIOD[0]
    for period, passed in ((LEAST_PERIOD[0], 1), (LEAST_PERIOD[0] - 5e-9, 2)):
        gaps = np.diff(gate_rate(500e-9, period, BLANKINGS[0], LEAKAGES[1])["gate_rises"])
        assert gaps == pytest.approx(passed * period, abs=2e-9), gaps


def train_cases(recorded: dict, reason: str) -> list:
    """Every leakage and blanking; those recorded are known open."""
    known = pytest.mark.xfail(strict=True, raises=KnownOpen, reason=reason)
    return [pytest.param(leakage, blanking, marks=[known] if (leakage, blanking) in recorded else [])
            for leakage in LEAKAGES for blanking in BLANKINGS]


def inside_the_window(i_pk: float, recorded: float | None, figures: str) -> None:
    """The primary's peak against WINDOW, or a known-open case's against its record."""
    if recorded:
        keep(i_pk, recorded, 0.05, figures)
        if i_pk > WINDOW:
            raise KnownOpen(figures)
    assert i_pk <= WINDOW, figures


@pytest.mark.parametrize("leakage,blanking", train_cases(TRAIN_RECORDED, TRAIN_OPEN))
def test_at_200_khz_the_primary_stays_inside_the_trip_window(leakage, blanking):
    """Firmware's longest pulse, 4.25 µs in 5 µs, from an empty MID."""
    m = gate_rate(FIRMWARE_ON, 5e-6, blanking, leakage)
    part = m["p_clamp"] * CLAMP_SHARE
    sim.note("clamp_part_w", part)
    figures = f"primary peak {m['i_pk']:.3f} A against {WINDOW} A; the clamp {m['p_clamp']:.3f} W, at most " \
              f"{part:.3f} W in one SMCJ20A against {CLAMP_PART_W} W"
    assert part <= CLAMP_PART_W, figures
    inside_the_window(m["i_pk"], TRAIN_RECORDED.get((leakage, blanking)), figures)


# The same train with the load of BURST_LOADS and the bleed, and at the high corner, where the nominal case above has
# neither. By (leakage, blanking, corner, load in A): the peak, A, where it passes WINDOW. Simulated over TRAIN_RUN, s,
# as a load holds MID low for longer
TRAIN_RUN = 1e-3
TRAIN_MORE_RECORDED = {
    (LEAKAGE_FLOOR, "317n", "nominal", 2.2): 10.82, (0.43, "317n", "nominal", 2.2): 10.30,
    (LEAKAGE_FLOOR, "158n", "high-0nH", 0.0): 10.87, (LEAKAGE_FLOOR, "158n", "high-0nH", 2.2): 10.87,
    (LEAKAGE_FLOOR, "317n", "high-0nH", 0.0): 11.06, (LEAKAGE_FLOOR, "317n", "high-0nH", 2.2): 11.14,
    (0.43, "158n", "high-0nH", 0.0): 10.71, (0.43, "158n", "high-0nH", 2.2): 10.72,
    (0.43, "317n", "high-0nH", 0.0): 10.73, (0.43, "317n", "high-0nH", 2.2): 10.77,
    (LEAKAGE_FLOOR, "158n", "high-1nH", 0.0): 10.81, (LEAKAGE_FLOOR, "158n", "high-1nH", 2.2): 10.82,
    (LEAKAGE_FLOOR, "317n", "high-1nH", 0.0): 10.97, (LEAKAGE_FLOOR, "317n", "high-1nH", 2.2): 11.09,
    (0.43, "158n", "high-1nH", 0.0): 10.55, (0.43, "158n", "high-1nH", 2.2): 10.55,
    (0.43, "317n", "high-1nH", 0.0): 10.93, (0.43, "317n", "high-1nH", 2.2): 11.13}
TRAIN_MORE_OPEN = ("known open, for the owner: firmware's normal 200 kHz, with its longest pulse, into an empty MID rings the "
                   "primary's current over the window's 10.3 A with 2.2 A and the bleed on MID at the longest blanking "
                   "(nominal parts: 10.82 A at 0.325 µH of leakage, 10.301 A at 0.43 µH, 1 mA over), and at the high "
                   "corner in every case: 10.55-11.06 A with no load, 10.55-11.14 A with it. 11.13 A at 0.43 µH, so no "
                   "leakage modelled closes it. All are under T1's 11.4 A point")
TRAIN_MORE = [(leakage, blanking, corner, iload) for corner in ("nominal", *HIGH_SHUNT) for iload in (0.0, 2.2)
              for leakage in LEAKAGES for blanking in BLANKINGS if corner != "nominal" or iload]


@pytest.mark.parametrize("leakage,blanking,corner,iload", [
    pytest.param(*c, id="{}-{}-{}-{}A".format(*c), marks=[pytest.mark.xfail(strict=True, raises=KnownOpen,
                                                                            reason=TRAIN_MORE_OPEN)]
                 if c in TRAIN_MORE_RECORDED else []) for c in TRAIN_MORE])
def test_at_200_khz_the_primarys_peak_with_a_load_and_at_the_high_corner(leakage, blanking, corner, iload):
    """Firmware's normal rate, and its longest pulse, from an empty MID: with 2.2 A and the bleed on MID, at the high
    corner (HIGH_L, HIGH_TRIP, HIGH_SHUNT), and with both. The peak only: the clamp's heat under a load is not held
    here."""
    m = gate_rate(FIRMWARE_ON, 5e-6, blanking, leakage, iload=iload, bleed=iload > 0, high=HIGH_SHUNT.get(corner),
                  stop=TRAIN_RUN)
    figures = f"primary peak {m['i_pk']:.3f} A against {WINDOW} A and T1's {T1_POINT} A; MID up to {m['mid_pk']:.2f} V"
    inside_the_window(m["i_pk"], TRAIN_MORE_RECORDED.get((leakage, blanking, corner, iload)), figures)


@pytest.mark.parametrize("blanking", BLANKINGS)
@pytest.mark.parametrize("leakage", LEAKAGES)
def test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings(leakage, blanking):
    """A wrong period of 1 MHz, 500 ns on and 500 off, for 200 µs. What it holds: the least period passes every fifth
    rise, so the passed train is 500 ns at 200 kHz, not at the least period. The same pulses at the least period are the
    short-pulse train of the burst's tests below."""
    m = gate_rate(500e-9, 1e-6, blanking, leakage)
    part = m["p_clamp"] * CLAMP_SHARE
    sim.note("clamp_part_w", part)
    figures = f"primary peak {m['i_pk']:.2f} A against {WINDOW} A; clamp {m['p_clamp']:.2f} W, at most {part:.2f} W " \
              f"in one SMCJ20A against {CLAMP_PART_W} W"
    assert m["i_pk"] <= WINDOW and part <= CLAMP_PART_W, figures


# ------------------------------------------------------------- the start-up burst at the least period
# The longest pulses at the least period, from an empty MID until the watcher stops the gate, with the isolated side's
# trip taken as failed. The owner judges the clamp in it as a pulse (protection gaps design, section 5.1).
# Littelfuse SMCJ series, revised 11/20/15. Fig. 2 (p. 3), peak pulse power against pulse width, single die, 25 °C:
# (s, kW). Read from the graph, each taken on the low side: the line itself lies at 32, 11.7, 4.2, 1.55 and 0.56 kW.
# It ends at 10 ms.
PULSE_KW = ((1e-6, 28.0), (1e-5, 11.0), (1e-4, 4.0), (1e-3, 1.5), (1e-2, 0.5))
PULSE_DERATE = 0.6      # Fig. 3 (p. 4), read from the graph: what is left for a junction that starts at 150 °C
# (drawn to 60.3% there, then straight down to nothing). The worse part starts cooler, at about 104 °C: the board's 90
# °C and 0.932 W through 15 K/W to its leads (p. 1, typical), where the curve gives about 75%


def pulse_joules(seconds: float) -> float:
    """The energy one SMCJ20A may take in one pulse of this length that starts at a junction of 150 °C or less."""
    s = min(seconds, PULSE_KW[-1][0])
    kw = 10 ** np.interp(math.log10(s), [math.log10(x) for x, _ in PULSE_KW], [math.log10(y) for _, y in PULSE_KW])
    return float(kw) * 1e3 * PULSE_DERATE * s


def test_pulse_joules_follows_the_curve():
    assert pulse_joules(1e-3) == pytest.approx(0.9)         # 1.5 kW x 0.6 x 1 ms
    assert pulse_joules(20e-3) == pulse_joules(10e-3) == pytest.approx(3.0)
    assert 4.0e3 > pulse_joules(3e-4) / 3e-4 / PULSE_DERATE > 1.5e3


# The short-pulse train: pulses of SHORT_ON requested SHORT_REQUESTS times in each least period, so that the passed ones
# are the least period apart, the highest rate there is. The primary's current climbs to the 9 A trip while MID is under
# about 6 V. Then each pulse starts from no current and brings little, so MID never reaches the watcher's level
SHORT_ON, SHORT_REQUESTS = 500e-9, 4


def longest_pulses(jumper: bool) -> tuple[float, float]:
    """The least period and the longest pulse that fits it, s. With the jumper the pulse is as long as its least period
    leaves room for, which is just under its on-time limit's least (9.66 µs)."""
    period = (LEAST_PERIOD_TEST if jumper else LEAST_PERIOD)[0]
    return period, period - REQUEST_LOW if jumper else min(FIRMWARE_ON, period - REQUEST_LOW)


@functools.lru_cache(maxsize=4)     # a long run's waves take 100 MB or more
def burst(leakage: float, blanking: str, iload: float = 0.0, bleed: bool = False, stop: float = 4.5e-3,
          release: float | None = None, mid0: float = 0.0, jumper: bool = False, train: str = "long",
          high: float | None = None) -> dict:
    period, on = longest_pulses(jumper)
    request = period
    if train == "short":
        on, request = SHORT_ON, period / SHORT_REQUESTS
    m = gate_rate(on, request, blanking, leakage, tperiod=period, iload=iload, bleed=bleed, mid_trip=False,
                  watch=WATCH_LEVEL[1], watch_delay=WATCH_DELAY, release=release, stop=stop, mid0=mid0, jumper=jumper,
                  high=high)
    # every pulse passed comes the least period after the last, but for the watcher's pause and the gap after it: the model
    # may let go inside a request and pass the rest of that pulse, which the drawn sheet drops
    gaps = np.diff(m["gate_rises"])
    pauses = gaps > 10 * period
    after = np.concatenate([[False], pauses[:-1]])
    assert gaps[~(pauses | after)] == pytest.approx(period, abs=5e-9), "passed at the least period"
    return m


def part_mean(m: dict, start: float, end: float) -> float:
    """The clamp's worse part's mean power between two times, W."""
    t, watts = m["clamp"]
    span = (t >= start) & (t <= end)
    return float(np.trapezoid(watts[span], t[span])) / (end - start) * CLAMP_SHARE


def ends(m: dict, kind: str) -> None:
    """How the run is expected to go: "stops", the watcher ends the train; or "sustained", MID never reaches its level."""
    assert (m["mid_pk"] > WATCH_LEVEL[1]) == (kind == "stops"), f"not {kind}: MID up to {m['mid_pk']:.2f} V"


def settled_mean(m: dict, stop: float) -> float:
    """A sustained run's mean in the worse part over its last SUSTAINED_MEAN, W, once it has settled: the clamp's power
    and MID are as they were in the window before. A MID that still charges slowly fails it."""
    windows = [(stop - k * SUSTAINED_MEAN, stop - (k - 1) * SUSTAINED_MEAN) for k in (2, 1)]
    powers = [part_mean(m, *w) for w in windows]
    t, mid = m["mid"]
    mids = [float(np.interp(np.linspace(*w, 1000), t, mid).mean()) for w in windows]
    figures = f"not settled: {powers[0]:.3f} then {powers[1]:.3f} W, MID {mids[0]:.2f} then {mids[1]:.2f} V"
    assert powers[1] == pytest.approx(powers[0], rel=0.03, abs=0.01), figures
    assert mids[1] == pytest.approx(mids[0], rel=0.01), figures
    return powers[1]


def pulse_rating(joules: float, seconds: float, instant: float) -> None:
    """The worse part's energy in a burst of this length, and its highest instant, W, against the part's curve."""
    allowed, peak = pulse_joules(seconds), PULSE_KW[0][1] * 1e3 * PULSE_DERATE
    for name, value in (("burst_part_j", joules), ("burst_s", seconds), ("energy_share", joules / allowed),
                        ("pulse_part_w", instant), ("peak_share", instant / peak)):
        sim.note(name, value)
    figures = f"{joules * 1e3:.2f} mJ in {seconds * 1e3:.2f} ms against {allowed:.2f} J; {instant:.0f} W against " \
              f"{peak / 1e3:.1f} kW"
    assert joules <= allowed and instant <= peak, figures


@pytest.mark.parametrize("blanking", BLANKINGS)
@pytest.mark.parametrize("leakage", LEAKAGES)
def test_a_burst_at_the_least_period_stays_inside_the_clamps_pulse_rating(leakage, blanking):
    """The longest pulses. The worse clamp part's energy over the whole burst, against what its curve allows for one
    pulse of the burst's length; and its power at the highest instant, against the curve at 1 µs, its shortest."""
    m = burst(leakage, blanking)
    ends(m, "stops")
    assert m["t_stop"] < 4.4e-3, "the watcher ends the burst"
    pulse_rating(m["e_clamp"] * CLAMP_SHARE, m["t_stop"], m["p_pulse"] * CLAMP_SHARE)


def test_a_burst_of_short_pulses_stays_inside_the_clamps_pulse_rating():
    """The short-pulse train, where the longest pulses take the most energy. MID never reaches the watcher's level, so
    the burst is the part in which the clamp is hot: until it has taken 99% of the run's energy. After that the train goes
    on for good, and its settled mean is held to the part's continuous rating. The bleed is on: without it MID climbs for
    over 0.1 s with nothing in the clamp, and the burst's energy is 1% less (trial run)."""
    m = burst(LEAKAGES[1], BLANKINGS[1], 0.0, True, SUSTAINED_RUN, train="short")
    ends(m, "sustained")
    t, watts = m["clamp"]
    joules = np.concatenate([[0], np.cumsum((watts[1:] + watts[:-1]) / 2 * np.diff(t))])
    length = float(t[np.searchsorted(joules, 0.99 * joules[-1])])
    pulse_rating(joules[-1] * CLAMP_SHARE, length, m["p_pulse"] * CLAMP_SHARE)
    mean = settled_mean(m, SUSTAINED_RUN)
    sim.note("sustained_part_w", mean)
    assert mean <= CLAMP_PART_W, f"{mean:.3f} W"


def case_id(leakage, blanking, corner, iload, train) -> str:
    return f"{leakage}-{blanking}-{corner}-{iload}A-{train}"


# Without a load, and with the most: it holds MID low for longer, so the current climbs further before each pulse's ring.
# The load draws from MID's first tenth of a volt, sooner than the LT3081 would. The short-pulse train is in every
# case at the high corner with R401's inductance at its most, where it is the worse of the two in some. Elsewhere it is
# at the worst leakage, blanking and load only: it was the milder in all 16 pairs of trial runs there (both leakages and
# blankings, 0 and 2.2 A, nominal parts and the high corner with no inductance)
BURST_LOADS = (0.0, 2.2)
CORNERS = ("nominal", *HIGH_SHUNT)
BURST_CASES = [(leakage, blanking, corner, iload, "long") for corner in CORNERS for leakage in LEAKAGES
               for blanking in BLANKINGS for iload in BURST_LOADS]
BURST_CASES += [(LEAKAGE_FLOOR, "317n", corner, 2.2, "short") for corner in CORNERS[:-1]]
BURST_CASES += [(leakage, blanking, CORNERS[-1], iload, "short") for leakage in LEAKAGES for blanking in BLANKINGS
                for iload in BURST_LOADS]


@pytest.mark.parametrize("leakage,blanking,corner,iload,train", [
    pytest.param(*c, id=case_id(*c), marks=[pytest.mark.xfail(strict=True, raises=KnownOpen, reason=BURST_OPEN)]
                 if c in BURST_RECORDED else []) for c in BURST_CASES])
def test_the_primarys_peak_in_a_burst_at_the_least_period(leakage, blanking, corner, iload, train):
    """With nominal parts, and at the high corner (HIGH_L, HIGH_TRIP, HIGH_SHUNT). The highest instant comes in the first
    millisecond, so a case that never stops needs no settled run."""
    m = burst(leakage, blanking, iload, iload > 0, train=train, high=HIGH_SHUNT.get(corner))
    ends(m, "stops" if train == "long" and not iload else "sustained")
    figures = f"primary peak {m['i_pk']:.3f} A against {WINDOW} A and T1's {T1_POINT} A"
    inside_the_window(m["i_pk"], BURST_RECORDED.get((leakage, blanking, corner, iload, train)), figures)


@pytest.mark.kicad
def test_the_high_corner_is_the_drawn_boards():
    """HIGH_L and HIGH_TRIP are tests/test_hw_supplies.py's high corner, by the drawn trips_input sheet's sums."""
    import test_hw_supplies as supplies
    threshold, late = supplies.high_trip(supplies.netlist.read(supplies.TRIPS))
    assert HIGH_L == supplies.TRIP_CORNERS["high"][0] and L_T1_MOST == pytest.approx(supplies.board.L_T1_MAX * 1e6)
    assert HIGH_TRIP == (pytest.approx(threshold, abs=5e-4), pytest.approx(late, abs=0.05e-9)), (threshold, late)
    threshold = supplies.peak_sum(supplies.netlist.read(supplies.TRIPS), 0.0, 1, True)
    assert HIGH_TRIP_TEST == (pytest.approx(threshold, abs=5e-4), HIGH_TRIP[1]), threshold     # the same path, so as late


# A: the loads for the repeated bursts. 3081fc gives the LT3081's internal limit as 1.5 A at the least and 2 A typical
# (p. 3), and no most. Its typical curves (p. 6) reach 2.2 A at -50 °C (read from the graph, taken up), at 7 V across
# it, and fall as the voltage across it rises, which is left out. So 2.2 A is the most the datasheet shows and no
# bound. 1.8 A is kept beside it because the clamp is hotter there: MID settles higher.
# s: a run whose load holds MID below the watcher's level, and what its powers are averaged over. MID nears its end
# value slowly: from empty it is 0.3 V short of it after 25 ms at 1.8 A, and 4 V short after 10 ms (trial runs)
SUSTAINED_RUN, SUSTAINED_MEAN = 25e-3, 2.5e-3
# (train, A): what the run is expected to do, and its length, s
REPEAT_LOADS = {("long", 0.0): ("stops", 6e-3), ("long", 0.5): ("stops", 6e-3), ("long", 1.0): ("stops", 8e-3),
                ("long", 1.8): ("sustained", SUSTAINED_RUN), ("long", 2.2): ("sustained", SUSTAINED_RUN),
                ("short", 0.0): ("sustained", SUSTAINED_RUN),
                **{("short", i): ("sustained", 10e-3) for i in (0.5, 1.0, 1.8, 2.2)}}
BLEED_OHMS = 54.0       # flyback sheet: two 27 Ohm in series
MID_EMPTY = 1.0         # V: MID counts as empty. The bleed alone never quite empties it; a burst from here is as from 0
# The clamp's worse part, W, at the loads that hold MID below the watcher's level. Simulated
REPEAT_RECORDED = {("long", 1.8): 2.629, ("long", 2.2): 2.389}
REPEAT_OPEN = ("known open, for the owner (protection gaps design, section 5.1): with 1.8 or 2.2 A and the bleed on MID, "
               "the longest pulses at the least period never charge MID to the watcher's level: it ends near 35.9 and "
               "29 V. So the watcher does not stop the train, and the clamp's worse part takes 2.63 or 2.39 W without "
               "end against its 1.5 W. A working MID trip (35 V) ends the 1.8 A case but not the 2.2 A one. It needs "
               "the gate commanded wrongly and an output held at the LT3081's current limit")


def part_cases(loads: dict, recorded: dict, reason: str) -> list:
    known = pytest.mark.xfail(strict=True, raises=KnownOpen, reason=reason)
    return [pytest.param(train, iload, kind, stop, id=f"{train}-{iload}", marks=[known] if (train, iload) in recorded else [])
            for (train, iload), (kind, stop) in loads.items()]


def inside_the_rating(mean: float, recorded: float | None, figures: str) -> None:
    """The worse part's mean against CLAMP_PART_W, or a known-open case's against its record."""
    if recorded:
        keep(mean, recorded, 0.05, figures)
        if mean > CLAMP_PART_W:
            raise KnownOpen(figures)
    assert mean <= CLAMP_PART_W, figures


@pytest.mark.parametrize("train,iload,kind,stop", part_cases(REPEAT_LOADS, REPEAT_RECORDED, REPEAT_OPEN))
def test_repeated_bursts_keep_the_clamp_inside_its_continuous_rating(train, iload, kind, stop):
    """The restart from an empty MID only: test_bursts_restarted_at_once_keep_the_clamp_inside_its_continuous_rating
    has the restart as the watcher lets go, which nothing in hardware prevents.

    The worse part's mean power, with the bleed on throughout and the next burst starting as MID is empty: one
    burst's energy over the burst and the time the load and the bleed take to empty MID's least capacitance. A load
    that holds MID below the watcher's level is a sustained case: there, the settled mean. The short-pulse train is one
    at every load. At 0.43 µH, where the clamp is hottest."""
    m = burst(LEAKAGES[1], BLANKINGS[1], iload, True, stop, train=train)
    ends(m, kind)
    if kind == "sustained":
        mean, how = settled_mean(m, stop), f"sustained, MID {m['mid_avg']:.1f} V"
    else:
        assert m["t_stop"] < stop - 2 * RATE_MEAN, "the burst ends inside the run"
        # MID falls from its level at the end by C dv/dt = iload + v / R
        i0 = iload * BLEED_OHMS
        empties = MID_LEAST * BLEED_OHMS * math.log((m["mid_end"] + i0) / (MID_EMPTY + i0))
        mean = m["e_clamp"] * CLAMP_SHARE / (m["t_stop"] + empties)
        how = f"{m['e_clamp'] * CLAMP_SHARE * 1e3:.2f} mJ in {m['t_stop'] * 1e3:.2f} ms, then {empties * 1e3:.2f} ms " \
              "to empty MID"
    sim.note("repeat_part_w", mean)
    figures = f"{train}, {iload} A: {mean:.3f} W in one SMCJ20A against {CLAMP_PART_W} W; {how}"
    inside_the_rating(mean, REPEAT_RECORDED.get((train, iload)), figures)


# RUN can be set again at once, so the train can start again as soon as the watcher lets go. The worse part's mean, W,
# where it passes CLAMP_PART_W. Simulated
# (train, A): as REPEAT_LOADS. The short-pulse train lets MID fall from 35.7 V, to where it holds it from empty too. At 0 A
# that takes about 50 ms, so it was a trial run only
RESTART_LOADS = {**{("long", i): ("stops", 5.5e-3) for i in (0.0, 0.5, 1.0)}, ("long", 1.8): ("sustained", SUSTAINED_RUN),
                 **{("short", i): ("sustained", 25e-3) for i in (0.5, 1.0, 1.8)}}
RESTART_RECORDED = {("long", 1.0): 1.883, ("long", 1.8): 2.642}
RESTART_OPEN = ("known open, for the owner, as the clamp part's heat already is until T1's leakage is measured: with the "
                "gate commanded wrongly, the MID trip failed and the train started again as soon as the watcher lets go "
                "at 35.7 V, the clamp's worse part takes 1.88 W on average at 1.0 A and the bleed, and at 1.8 A, where MID "
                "stays under the watcher's level and the train never stops, 2.64 W, against its 1.5 W. Inside at 0 and "
                "0.5 A (0.78 and 1.33 W)")


@pytest.mark.parametrize("train,iload,kind,stop", part_cases(RESTART_LOADS, RESTART_RECORDED, RESTART_OPEN))
def test_bursts_restarted_at_once_keep_the_clamp_inside_its_continuous_rating(train, iload, kind, stop):
    """The worse part's mean power over whole cycles, each from one start of the train to the next: the watcher stops
    it, the load and the bleed, on throughout, take MID down, and the train starts again the moment the watcher lets
    go. The run starts from there, so every cycle should be alike; the last two are taken. A load that holds MID below
    the watcher's level is a sustained case: there, the settled mean. At 0.43 µH and the longest blanking, where the
    clamp is hottest."""
    m = burst(LEAKAGES[1], BLANKINGS[1], iload, True, stop, WATCH_RELEASE, WATCH_RELEASE, train=train)
    ends(m, kind)
    if kind == "sustained":
        mean, how = settled_mean(m, stop), f"sustained, MID {m['mid_avg']:.1f} V"
    else:
        on = m["gate_rises"]
        starts = on[np.concatenate([[True], np.diff(on) > 10 * LEAST_PERIOD[0]])]
        assert len(starts) >= 3, f"two whole cycles at the least: the train starts at {starts * 1e3} ms"
        means = [part_mean(m, a, b) for a, b in zip(starts[-3:-1], starts[-2:])]
        assert means[0] == pytest.approx(means[1], rel=0.03), f"the cycles repeat: {means} W"
        mean = float(np.mean(means))
        how = f"a cycle of {np.diff(starts)[-1] * 1e3:.2f} ms, MID up to {m['mid_pk']:.2f} V"
    sim.note("restart_part_w", mean)
    figures = f"{train}, {iload} A: {mean:.3f} W in one SMCJ20A against {CLAMP_PART_W} W; {how}"
    inside_the_rating(mean, RESTART_RECORDED.get((train, iload)), figures)


# V: the primary MOSFET's drain, the limit test_stress_on_parts and the dropped pulse's test hold. The highest instant of
# the burst where it passes it, by (leakage, blanking, jumper, load in A, train). Simulated
DRAIN_LIMIT = 80
DRAIN_RECORDED = {
    (LEAKAGE_FLOOR, "317n", False, 0.0, "long"): 80.07, (LEAKAGE_FLOOR, "317n", False, 2.2, "long"): 80.39,
    (LEAKAGE_FLOOR, "317n", False, 2.2, "short"): 80.12,
    (LEAKAGE_FLOOR, "158n", True, 0.0, "long"): 80.63, (LEAKAGE_FLOOR, "158n", True, 2.2, "long"): 80.63,
    (LEAKAGE_FLOOR, "317n", True, 0.0, "long"): 80.83, (LEAKAGE_FLOOR, "317n", True, 2.2, "long"): 80.83,
    (0.43, "158n", True, 0.0, "long"): 80.54, (0.43, "158n", True, 2.2, "long"): 80.54,
    (0.43, "317n", True, 0.0, "long"): 80.74, (0.43, "317n", True, 2.2, "long"): 80.74}
DRAIN_OPEN = ("known open, for the owner: in the burst the primary drain reaches 80.07 V, 80.39 V with 2.2 A and the bleed "
              "on MID, and 80.12 V with short pulses, at 0.325 µH and the longest blanking; and 80.54-80.83 V with the "
              "longest pulses in every case with the test jumper, over the 80 V this file holds it to. The MOSFET is a "
              "100 V part")


DRAIN_CASES = [(leakage, blanking, jumper, iload, "long") for leakage in LEAKAGES for blanking in BLANKINGS
               for jumper in (False, True) for iload in BURST_LOADS]
DRAIN_CASES += [(LEAKAGE_FLOOR, "317n", jumper, 2.2, "short") for jumper in (False, True)]


@pytest.mark.parametrize("leakage,blanking,jumper,iload,train", [
    pytest.param(*c, id=case_id(c[0], c[1], "jumper" if c[2] else "no_jumper", *c[3:]),
                 marks=[pytest.mark.xfail(strict=True, raises=KnownOpen, reason=DRAIN_OPEN)]
                 if c in DRAIN_RECORDED else []) for c in DRAIN_CASES])
def test_the_primarys_drain_in_a_burst_at_the_least_period(leakage, blanking, jumper, iload, train):
    """Without and with the test jumper, at nominal parts only. In the peak test's runs at the high corner (no jumper) the
    drain reads 79.80 V at the most with no inductance in R401, but 80.48 V with its most, 1 nH, which is over the
    nominal cases' 80.39 V."""
    m = burst(leakage, blanking, iload, iload > 0, jumper=jumper, train=train)
    ends(m, "sustained" if iload else "stops")
    sim.note("vds_pri_pk", m["vds_pri_pk"])
    figures = f"the primary drain {m['vds_pri_pk']:.3f} V against {DRAIN_LIMIT} V"
    recorded = DRAIN_RECORDED.get((leakage, blanking, jumper, iload, train))
    if recorded:
        keep(m["vds_pri_pk"], recorded, 0.1, figures)
        if m["vds_pri_pk"] > DRAIN_LIMIT:
            raise KnownOpen(figures)
    assert m["vds_pri_pk"] <= DRAIN_LIMIT, figures


@pytest.mark.parametrize("jumper", [False, True], ids=["no_jumper", "jumper"])
def test_mid_rises_no_faster_than_recorded(jumper):
    """hw_common.MID_RISE_MAX: the longest pulses at the least period from an empty MID, where it rises fastest, at the
    leakage and blanking that make it fastest."""
    period, on = longest_pulses(jumper)
    slopes = [gate_rate(on, period, b, leakage, tperiod=period, mid_trip=False, jumper=jumper)["mid_slope"]
              for leakage in LEAKAGES for b in BLANKINGS]
    sim.note("mid_slope", max(slopes))
    assert max(slopes) == pytest.approx(MID_RISE_MAX[jumper], rel=0.05), [f"{x:.0f} V/s" for x in slopes]


# What ends MID's rise when the isolated side's trip does not: the MID watcher. The corner is the one that charges MID
# fastest. Its trip is at its highest and R401's inductance at both ends, as the high corner has them. T1 is taken at both
# ends of its inductance too: at the least the trip acts later in current, but at the most each pulse's mean current is
# nearer its peak. MID's capacitance is at its least in the model (power.inc's 312 µF against MID_LEAST)
MID_CORNERS = [("nominal", None, HIGH_L)] + [(f"{name}-{l:g}uH", lsh, l) for name, lsh in HIGH_SHUNT.items()
                                             for l in (HIGH_L, L_T1_MOST)]


# V, MID's highest, by (jumper, leakage, corner), where it passes 40 V. Simulated
MID_TOP_RECORDED = {(False, 0.325, "high-0nH-22uH"): 40.016, (False, 0.43, "high-0nH-22uH"): 40.010}
MID_TOP_OPEN = ("known open, for the owner: with T1 at 22 µH, the 9 A trip at its highest and no inductance in R401, MID is "
                "at 40.02 V (0.325 µH) and 40.01 V (0.43 µH) when the gate stops. 192 of the watcher's 205 µs are its "
                "shunt reference's response, an estimate from a typical plot (tests/test_hw_watcher.py). MID stays under "
                "40 V at every corner if the reference responds within 180 µs, and with the jumper within 190 µs "
                "(test_mid_stays_under_40_v_at_the_references_pass_mark): to be measured on the first board")


def mid_top_cases() -> list:
    known = pytest.mark.xfail(strict=True, raises=KnownOpen, reason=MID_TOP_OPEN)
    return [pytest.param(jumper, leakage, *corner, id=f"{'jumper' if jumper else 'no_jumper'}-{leakage}-{corner[0]}",
                         marks=[known] if (jumper, leakage, corner[0]) in MID_TOP_RECORDED else [])
            for jumper in (False, True) for leakage in LEAKAGES for corner in MID_CORNERS]


def watched_peak(jumper: bool, leakage: float, high: float | None, inductance: float, delay: float) -> float:
    """MID's highest, V, when the longest pulses at the least period are stopped this long, s, after MID passes the
    watcher's highest level."""
    period, on = longest_pulses(jumper)
    mid0, stop = (0.0, 4.5e-3) if high is None else (30.0, 1.5e-3)
    m = gate_rate(on, period, BLANKINGS[0], leakage, tperiod=period, mid_trip=False, watch=WATCH_LEVEL[1],
                  watch_delay=delay, stop=stop, mid0=mid0, jumper=jumper, high=high, inductance=inductance)
    ends(m, "stops")
    assert m["t_stop"] < stop - 100e-6, "the watcher ends the train"
    sim.note("mid_pk", m["mid_pk"])
    return m["mid_pk"]


@pytest.mark.parametrize("jumper,leakage,corner,high,inductance", mid_top_cases())
def test_mid_driven_up_stays_under_40_v(jumper, leakage, corner, high, inductance):
    """The longest pulses at the least period with the MID trip failed and nothing on MID: the watcher, at its highest
    level and its longest delay, ends them before MID is 40 V. With nominal parts from an empty MID; at the corners from
    30 V, where the train settles long before the level. At the shortest blanking: over a few volts on MID the trip comes
    later than either."""
    top = watched_peak(jumper, leakage, high, inductance, WATCH_DELAY)
    figures = f"MID up to {top:.3f} V"
    if (recorded := MID_TOP_RECORDED.get((jumper, leakage, corner))):
        keep(top, recorded, 0.05, figures)
        if top >= MID_MAX:
            raise KnownOpen(figures)
    assert top < MID_MAX, figures


@pytest.mark.parametrize("corner,high,inductance", MID_CORNERS, ids=[c[0] for c in MID_CORNERS])
@pytest.mark.parametrize("leakage", LEAKAGES)
@pytest.mark.parametrize("jumper", [False, True], ids=["no_jumper", "jumper"])
def test_mid_stays_under_40_v_at_the_references_pass_mark(jumper, leakage, corner, high, inductance):
    """The same cases with the shunt reference as slow as its pass mark for the first board, and the rest of the delay as
    summed. The peak moves in steps of a pulse, about 0.04 V, and 0.085 V with the jumper, so each mark was taken from
    runs at every corner, 5 µs apart, with 0.08 V to spare: 39.92 V at the most, with and without the jumper. At 190 µs
    without it and 200 µs with it the most is 39.995 and 39.992 V (trial runs)."""
    top = watched_peak(jumper, leakage, high, inductance, WATCH_DELAY - WATCH_REFERENCE + WATCH_MARKS[jumper])
    assert top < MID_MAX, f"MID up to {top:.3f} V"


@pytest.mark.parametrize("corner,high,inductance", MID_CORNERS, ids=[c[0] for c in MID_CORNERS])
@pytest.mark.parametrize("jumper", [False, True], ids=["no_jumper", "jumper"])
def test_mid_rises_slower_over_35_6_v_than_from_empty(jumper, corner, high, inductance):
    """tests/test_hw_watcher.py's sum takes hw_common.MID_RISE_MAX, simulated with nominal parts, for the whole delay. MID
    rises no faster than that from the watcher's least level up, at the corner that charges it fastest."""
    period, on = longest_pulses(jumper)
    slopes = [gate_rate(on, period, BLANKINGS[0], leakage, tperiod=period, mid_trip=False, mid0=WATCH_NEVER, stop=400e-6,
                        jumper=jumper, high=high, inductance=inductance)["mid_slope"] for leakage in LEAKAGES]
    sim.note("mid_slope", max(slopes))
    assert max(slopes) <= MID_RISE_MAX[jumper], [f"{x:.0f} V/s" for x in slopes]
    if corner == "high-0nH-22uH":       # the fastest: what tests/test_hw_watcher.py's response() takes
        assert max(slopes) == pytest.approx(MID_RISE_LEVEL[jumper], rel=0.01)


@pytest.mark.parametrize("mid", [5.0, 32.0])
@pytest.mark.parametrize("leakage", LEAKAGES)
def test_a_dropped_gate_pulse_leaves_the_rectifier_harmless(leakage, mid):
    """Gate requests of 1 µs at twice the rate the least period allows, so that every second one is dropped, with the
    rectifier commanded after each as the controller does, NOMINAL's dead times apart. MID starts at 5 V (current flows
    throughout) or at 32 V (it has ended before the dropped pulse, so the rectifier turns on with none), with the load
    that holds 32 V. The zero-current stop ends the rectifier: the current the wrong way stays under the 1 A of
    tests/test_faults.py's test_stuck_drive; the drains and MID stay inside this file's limits and the MID trip."""
    on, period = 1e-6, LEAST_PERIOD[0] / 2
    after, before = NOMINAL
    sr = f"PULSE(0 1 {1e-6 + on + after!r} 5n 5n {period - on - after - before - 5e-9!r} {period!r})"
    m = gate_rate(on, period, BLANKINGS[1], leakage, mid0=mid, iload=0.165, sr=sr)
    assert np.diff(m["gate_rises"]) == pytest.approx(2 * period, abs=5e-9), "every second pulse is dropped"
    for k in ("i_reverse", "vds_pri_pk", "vds_sec_pk", "mid_pk"):
        sim.note(k, m[k])
    assert m["i_reverse"] <= 1 and m["vds_pri_pk"] <= 80 and m["vds_sec_pk"] <= 120, m
    assert m["mid_pk"] <= 35 and m["tripped_max"] < .1, m

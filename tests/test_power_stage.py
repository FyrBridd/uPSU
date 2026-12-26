# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import pathlib
import re

import pytest

import sim
from known_open import KnownOpen
from test_hw_input import FET_HOT, FET_RDS_ON, FUSE_R, VAK_REG_MAX

INPUT_SHEET_W = 0.35    # W, the input sheet's loss at full load: design section 5.1's estimate at its most
SHIM = pathlib.Path(sim.__file__).parent / "cosim" / "fixed_duty_shim.c"
# s, (after, before): gate off to rectifier on, and rectifier off to gate on, at the MOSFETs. NOMINAL is the drawn
# interlock's pair with the models' own delays (the shim's default); WORST the longest of each by its hand sums
# (test_shim_dead_times_are_the_drawn_interlocks checks both)
NOMINAL = (271.7e-9, 210.7e-9)
WORST = (453.7e-9, 305.8e-9)
LIMITS = {20: .90, 28: .915}                    # the flyback stage's efficiency, design section 5.1
FLOORS = {NOMINAL: {20: .8921, 28: .9097}, WORST: {20: .8891, 28: .909}}     # what it reads now, less a little
FULL_DUTY = {20: .5138, 28: .4235}


def test_t1_current_and_saturation():
    m = sim.run("t1_pulse", shim=None).meas
    assert m["i_5us"] == pytest.approx(4.9, rel=0.03)
    assert m["i_10us"] == pytest.approx(9.8, rel=0.03)
    assert m["i_12us"] > 20  # saturated


def open_loop(vin, duty, iload, dead=NOMINAL):
    return sim.run("flyback_open", "fixed_duty_shim",
                   dict(vin=vin, duty=duty, iload=iload, after=repr(dead[0]), before=repr(dead[1]))).meas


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
    nominal dead times: 0.894 at 20 V and 0.912 at 28 V against 0.90 and 0.915."""
    m = open_loop(vin, FULL_DUTY[vin], 1.5)
    sim.note("efficiency", m["efficiency"])
    assert m["efficiency"] >= LIMITS[vin], f"{m['efficiency']:.4f}"


@pytest.mark.kicad
def test_shim_dead_times_are_the_drawn_interlocks():
    """The shim's default pair is NOMINAL, and it lies inside the range the drawn interlock's hand sums allow at the
    MOSFETs: A or B from tests/test_hw_trips_output.py, the link (40-90 ns), trips_input's GATE_P to GATE_DRV and
    the two UCC27517A drivers. WORST is the top of each range."""
    import test_hw_trips_output as trips
    text = SHIM.read_text()
    shim = tuple(float(re.search(rf"#define {name} (\S+)", text)[1]) for name in ("AFTER", "BEFORE"))
    assert shim == pytest.approx(NOMINAL, abs=1e-12)
    nl = trips.read(trips.SHEET)
    (a_lo, b_lo), (a_hi, b_hi) = trips.interlock_sums(nl, -1), trips.interlock_sums(nl, 1)
    path = (trips.TPD["lvc0832"][0] + trips.TPD["lvc11"][0], trips.TPD["lvc0832"][1] + trips.TPD["lvc11"][1])
    link, ucc = trips.LINK, trips.UCC
    after = (a_lo + ucc[0] - (link[1] + path[1] + ucc[1]), a_hi + ucc[1] - (link[0] + path[0] + ucc[0]))
    before = (b_lo + link[0] + path[0] + ucc[0] - ucc[1], b_hi + link[1] + path[1] + ucc[1] - ucc[0])
    for name, (lo, hi) in (("after", after), ("before", before)):
        sim.note(f"{name}_least", lo)
        sim.note(f"{name}_most", hi)
    assert after[0] <= NOMINAL[0] <= after[1] and before[0] <= NOMINAL[1] <= before[1]
    assert WORST == pytest.approx((after[1], before[1]), abs=0.5e-9)


@pytest.mark.parametrize("vin,duty,iload", [(9, .7108, .72), (20, .5138, 1.5), (29.4, .4110, 1.5)])
def test_stress_on_parts(vin, duty, iload):
    """RMS currents for the windings and capacitors, and heat in the clamp, at full power."""
    m = open_loop(vin, duty, iload)
    assert m["ipri_rms"] <= 5
    assert m["isec_rms"] <= 3.5
    assert m["ipoly_rms"] <= 2.5
    assert m["icer_rms"] <= 2.5
    assert m["p_clamp"] <= 1.8  # shared by two suppressors in SMC packages
    assert m["isn_rms"] ** 2 * 68 <= 1.0  # half the snubber resistor's 2 W rating


# ---------------------------------------------- C1: nothing limits how often the gate may pulse (Ruling BG, known open)
# A gate train into an empty, unloaded MID (its capacitors at 0 V), VIN 29.4 V, with the trips as modelled and the
# blanking at the drawn sheet's least and most (157 and 302 ns, design section 4.4). Firmware's 200 kHz keeps the
# primary inside the 9 A trip's 10.3 A window; a wrong period of 1 MHz (500 ns on, 500 off), which nothing on the
# board stops, does not. The trips_input sheet's own test of the same item is
# test_hw_trips_input.py::test_no_gate_train_passes_more_than_the_200_khz_case.
WINDOW = 10.3           # A: the 9 A trip at its latest (trips_input sheet; Rulings AM and AR)
T1_POINT = 11.4         # A: T1's 0.32 T point (design section 4.3)
CLAMP_PART_W = 1.5      # W: each of the clamp's two SMCJ20A (parts.csv; design section 4.3), which share its power
BLANKINGS = ["157n", "302n"]
RATE_RUN, RATE_FROM = 200e-6, 150e-6    # s: the run, and where its powers are averaged from
# 1 MHz, recorded 2026-12-26 at T1's 0.43 µH: (primary peak, A; the clamp's power, W) at each blanking. Simulated, so
# +-5%. T1's highest leakage is the kind side for the peaks: less leakage raises them, at 200 kHz as
# well: 10.39 A at 0.36 µH and 302 ns, over WINDOW, in a trial run that no test holds.
FAST_RECORDED = {"157n": (12.03, 18.17), "302n": (20.79, 66.37)}


def gate_rate(on: float, period: float, blanking: str) -> dict:
    return sim.run("gate_rate", None, dict(vin=29.4, width=repr(on - 5e-9), period=repr(period), mid0=0, rload=1e6,
                                           tblank=blanking, stop=repr(RATE_RUN), **{"from": repr(RATE_FROM)})).meas


@pytest.mark.parametrize("blanking", BLANKINGS)
def test_at_200_khz_the_primary_stays_inside_the_trip_window(blanking):
    """Firmware's longest pulse, 4.25 µs in 5 µs, from an empty MID."""
    m = gate_rate(4.25e-6, 5e-6, blanking)
    assert m["i_pk"] <= WINDOW and m["p_clamp"] / 2 <= CLAMP_PART_W, m


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason="C1 (Ruling BG): a 1 MHz gate train passes the 9 A trip's "
                                                         "window, T1's 0.32 T point and the clamp's rating")
@pytest.mark.parametrize("blanking", BLANKINGS)
def test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings(blanking):
    """The recorded figures must hold within 5%, so the test fails if the item is cured or gets worse."""
    m = gate_rate(500e-9, 1e-6, blanking)
    peak, clamp = FAST_RECORDED[blanking]
    figures = f"primary peak {m['i_pk']:.2f} A against {WINDOW} A and T1's {T1_POINT} A; clamp {m['p_clamp']:.1f} W, " \
              f"{m['p_clamp'] / 2:.1f} W in each SMCJ20A against {CLAMP_PART_W} W; no trip latched " \
              f"({m['tripped_max']:.2f})"
    assert m["i_pk"] == pytest.approx(peak, rel=0.05) and m["p_clamp"] == pytest.approx(clamp, rel=0.05), figures
    if m["i_pk"] > WINDOW or m["p_clamp"] / 2 > CLAMP_PART_W:
        raise KnownOpen(figures)

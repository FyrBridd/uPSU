# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import pathlib
import re

import pytest

import sim
from hw_common import (CLAMP_SHARE, CLAMP_W, FLYBACK_IIN_MEAN, FLYBACK_IPRI_RMS, GATE_PATH_ADDED, LEAKAGE_FLOOR,
                       LEAKAGES, SNUBBER_W)
from known_open import KnownOpen, keep
from test_hw_input import FET_HOT, FET_RDS_ON, FUSE_R, VAK_REG_MAX

INPUT_SHEET_W = 0.35    # W, the input sheet's loss at full load: design section 5.1's estimate at its most
SHIM = pathlib.Path(sim.__file__).parent / "cosim" / "fixed_duty_shim.c"
# s, (after, before): gate off to rectifier on, and rectifier off to gate on, at the MOSFETs. NOMINAL is the drawn
# interlock's pair with the models' own delays (the shim's default), which test_the_nominal_dead_times_are_the_drawn_chains
# measures; WORST the longest of each by its hand sums (test_shim_dead_times_are_the_drawn_interlocks checks both)
NOMINAL = (266.8e-9, 225.8e-9)
WORST = (453.7e-9, 327.8e-9)
LIMITS = {20: .90, 28: .915}                    # the flyback stage's efficiency, design section 5.1
FLOORS = {NOMINAL: {20: .8921, 28: .9097}, WORST: {20: .8891, 28: .909}}     # what it reads now, less a little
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
    return sim.run("flyback_open", "fixed_duty_shim",
                   dict(vin=vin, duty=duty, iload=iload, t1=t1_model(leakage), after=repr(dead[0]),
                        before=repr(dead[1]))).meas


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


# ---------------------------------------------- C1: nothing limits how often the gate may pulse (Ruling BG, known open)
# A gate train into an empty, unloaded MID (its capacitors at 0 V), VIN 29.4 V, with the trips as modelled and the
# blanking at the drawn sheet's least and most (158 and 317 ns, design section 4.4;
# test_the_blankings_are_the_drawn_sheets). Firmware's 200 kHz keeps the
# primary inside the 9 A trip's 10.3 A window; a wrong period of 1 MHz (500 ns on, 500 off), which nothing on the
# board stops, does not. The trips_input sheet's own test of the same item is
# test_hw_trips_input.py::test_no_gate_train_passes_more_than_the_200_khz_case.
WINDOW = 10.3           # A: the 9 A trip at its latest (trips_input sheet; Rulings AM and AR)
T1_POINT = 11.4         # A: T1's 0.32 T point (design section 4.3)
CLAMP_PART_W = 1.5      # W: each of the clamp's two SMCJ20A (parts.csv; design section 4.3); the worse takes CLAMP_SHARE
BLANKINGS = ["158n", "317n"]
RATE_RUN, RATE_FROM = 200e-6, 150e-6    # s: the run, and where its powers are averaged from
# 1 MHz, recorded 2026-12-29: (primary peak, A; the clamp's power, W) at each leakage and blanking. Simulated, so +-5%
FAST_RECORDED = {(LEAKAGE_FLOOR, "158n"): (15.18, 19.56), (LEAKAGE_FLOOR, "317n"): (26.83, 83.13),
                 (0.43, "158n"): (12.03, 18.17), (0.43, "317n"): (21.65, 73.60)}
# 200 kHz: the primary's peak, A, where it passes WINDOW. Simulated
TRAIN_RECORDED = {(LEAKAGE_FLOOR, "317n"): 10.62}
TRAIN_OPEN = (f"known open: at {LEAKAGE_FLOOR} µH, the modelled floor of T1's leakage (ideal turns at the least board "
              "tolerance), and the longest blanking, 317 ns, a 200 kHz train into an empty MID rings the primary's "
              "current to 10.62 A about 170 ns after turn-on (read from a waveform; no test holds the timing), over the "
              "window's 10.3 A and under T1's 11.4 A point. At 158 ns, and at 0.43 µH, it stays inside. A measured "
              "leakage of 0.41 µH or more would close it: in trial runs in steps of 0.01 µH, that no test holds, it "
              "read 10.31 A at 0.40 µH and 10.29 A at 0.41 µH")


def gate_rate(on: float, period: float, blanking: str, leakage: float) -> dict:
    return sim.run("gate_rate", None, dict(vin=29.4, width=repr(on - 5e-9), period=repr(period), mid0=0, rload=1e6,
                                           t1=t1_model(leakage), tblank=blanking, stop=repr(RATE_RUN),
                                           **{"from": repr(RATE_FROM)})).meas


def train_cases() -> list:
    """Every leakage and blanking; those in TRAIN_RECORDED are known open."""
    known = pytest.mark.xfail(strict=True, raises=KnownOpen, reason=TRAIN_OPEN)
    return [pytest.param(leakage, blanking, marks=[known] if (leakage, blanking) in TRAIN_RECORDED else [])
            for leakage in LEAKAGES for blanking in BLANKINGS]


@pytest.mark.parametrize("leakage,blanking", train_cases())
def test_at_200_khz_the_primary_stays_inside_the_trip_window(leakage, blanking):
    """Firmware's longest pulse, 4.25 µs in 5 µs, from an empty MID."""
    m = gate_rate(4.25e-6, 5e-6, blanking, leakage)
    part = m["p_clamp"] * CLAMP_SHARE
    sim.note("clamp_part_w", part)
    figures = f"primary peak {m['i_pk']:.3f} A against {WINDOW} A; the clamp {m['p_clamp']:.3f} W, at most " \
              f"{part:.3f} W in one SMCJ20A against {CLAMP_PART_W} W"
    assert part <= CLAMP_PART_W, figures
    if (leakage, blanking) in TRAIN_RECORDED:
        keep(m["i_pk"], TRAIN_RECORDED[leakage, blanking], 0.05, figures)
        if m["i_pk"] > WINDOW:
            raise KnownOpen(figures)
    assert m["i_pk"] <= WINDOW, figures


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason="C1 (Ruling BG): a 1 MHz gate train passes the 9 A trip's "
                                                         "window, T1's 0.32 T point and the clamp's rating")
@pytest.mark.parametrize("blanking", BLANKINGS)
@pytest.mark.parametrize("leakage", LEAKAGES)
def test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings(leakage, blanking):
    """The recorded figures must hold within 5%, so the test fails if the item is cured or gets worse."""
    m = gate_rate(500e-9, 1e-6, blanking, leakage)
    peak, clamp = FAST_RECORDED[leakage, blanking]
    part = m["p_clamp"] * CLAMP_SHARE
    figures = f"primary peak {m['i_pk']:.2f} A against {WINDOW} A and T1's {T1_POINT} A; clamp {m['p_clamp']:.1f} W, " \
              f"at most {part:.1f} W in one SMCJ20A against {CLAMP_PART_W} W; no trip latched " \
              f"({m['tripped_max']:.2f})"
    assert m["i_pk"] == pytest.approx(peak, rel=0.05) and m["p_clamp"] == pytest.approx(clamp, rel=0.05), figures
    if m["i_pk"] > WINDOW or part > CLAMP_PART_W:
        raise KnownOpen(figures)

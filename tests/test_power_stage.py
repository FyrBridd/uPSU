# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import pathlib
import re

import pytest

import sim
from test_hw_input import FET_HOT, FET_RDS_ON, FUSE_R, VAK_REG_MAX

INPUT_SHEET_W = 0.35    # W, the input sheet's loss at full load: design section 5.1's estimate at its most
SHIM = pathlib.Path(sim.__file__).parent / "cosim" / "fixed_duty_shim.c"
# s, (after, before): gate off to rectifier on, and rectifier off to gate on, at the MOSFETs. NOMINAL is the drawn
# interlock's pair with the models' own delays (the shim's default); WORST the longest of each by its hand sums
# (test_shim_dead_times_are_the_drawn_interlocks checks both)
NOMINAL = (271.7e-9, 210.7e-9)
WORST = (455.1e-9, 305.8e-9)
LIMITS = {20: .90, 28: .915}                    # the flyback stage's efficiency, design section 5.1
FLOORS = {NOMINAL: {20: .895, 28: .912}, WORST: {20: .892, 28: .909}}    # what it reads now, less a little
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
    nominal dead times: 0.897 at 20 V and 0.914 at 28 V against 0.90 and 0.915."""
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

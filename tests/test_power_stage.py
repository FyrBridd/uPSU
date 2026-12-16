# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import pytest

import sim


def test_t1_current_and_saturation():
    m = sim.run("t1_pulse", shim=None).meas
    assert m["i_5us"] == pytest.approx(4.9, rel=0.03)
    assert m["i_10us"] == pytest.approx(9.8, rel=0.03)
    assert m["i_12us"] > 20  # saturated


@pytest.mark.parametrize("vin,duty,vmid,iload", [
    (20, .490, 32, 1.5), (4.5, .810, 32, .19), (29.4, .395, 32, 1.5)])
def test_open_loop_flyback(vin, duty, vmid, iload):
    m = sim.run("flyback_open", "fixed_duty_shim", dict(vin=vin, duty=duty, iload=iload)).meas
    assert m["vmid"] == pytest.approx(vmid, rel=0.08)
    assert m["vds_pri_pk"] <= 80
    assert m["vds_sec_pk"] <= 120
    assert m["iin_min"] >= -0.001


def test_full_load_ripple_and_efficiency():
    m = sim.run("flyback_open", "fixed_duty_shim", dict(vin=20, duty=.490, iload=1.5)).meas
    assert m["ripple_mid"] <= 0.050
    assert m["efficiency"] >= 0.90  # leaves 2% for core and drive loss, which are not modelled


@pytest.mark.parametrize("vin,duty,iload", [(9, .690, .72), (20, .490, 1.5), (29.4, .395, 1.5)])
def test_stress_on_parts(vin, duty, iload):
    """RMS currents for the windings and capacitors, and heat in the clamp, at full power."""
    m = sim.run("flyback_open", "fixed_duty_shim", dict(vin=vin, duty=duty, iload=iload)).meas
    assert m["ipri_rms"] <= 5
    assert m["isec_rms"] <= 3.5
    assert m["ipoly_rms"] <= 2.5
    assert m["icer_rms"] <= 2.5
    assert m["p_clamp"] <= 1.5  # what a suppressor in an SMC package can lose on a board

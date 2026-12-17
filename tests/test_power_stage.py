# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open-loop checks of T1 and the flyback power stage."""
import pytest

import sim


def test_t1_current_and_saturation():
    m = sim.run("t1_pulse", shim=None).meas
    assert m["i_5us"] == pytest.approx(4.9, rel=0.03)
    assert m["i_10us"] == pytest.approx(9.8, rel=0.03)
    assert m["i_12us"] > 20  # saturated


def open_loop(vin, duty, iload):
    return sim.run("flyback_open", "fixed_duty_shim", dict(vin=vin, duty=duty, iload=iload)).meas


@pytest.mark.parametrize("vin,duty,vmid,iload", [
    (20, .5138, 32, 1.5), (4.5, .8273, 32, .19), (29.4, .4110, 32, 1.5)])
def test_open_loop_flyback(vin, duty, vmid, iload):
    m = open_loop(vin, duty, iload)
    assert m["vmid"] == pytest.approx(vmid, rel=0.08)
    assert m["vds_pri_pk"] <= 80
    assert m["vds_sec_pk"] <= 120
    assert m["iin_min"] >= -0.001


@pytest.mark.parametrize("vin,least", [(20, .90), (28, .915)])
def test_full_load_ripple_and_efficiency(vin, least):
    """What the models leave out should cost a further 1 to 2%. See section 5.1 of the board design."""
    m = open_loop(vin, {20: .5138, 28: .4235}[vin], 1.5)
    assert m["ripple_mid"] <= .050 and m["efficiency"] >= least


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

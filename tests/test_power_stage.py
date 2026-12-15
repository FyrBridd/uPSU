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

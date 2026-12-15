import pytest

from ctrl import Flyback

T = 5e-6


def fb_steady(vin, vmid, iload, vmid_set=None, steps=200):
    fb = Flyback(vmid)
    for _ in range(steps):
        out = fb.step(vin, vmid, iload, vmid if vmid_set is None else vmid_set)
    return out


def test_steady_duty_ccm():
    assert fb_steady(vin=20, vmid=32, iload=1.5).duty == pytest.approx(.490, abs=.01)


def test_duty_never_exceeds_limit():
    assert fb_steady(vin=4.5, vmid=10, vmid_set=32, iload=1.5).duty == pytest.approx(.85, abs=.001)


def test_inject_cannot_exceed_limit():
    fb = Flyback(32)
    assert fb.step(4.5, 10, 1.5, 32, inject=.5).duty <= .8501


def test_no_windup():
    fb = Flyback(10)
    for _ in range(1000):
        top = fb.step(4.5, 10, 1.5, 32).duty
    later = [fb.step(4.5, 33, 1.5, 32).duty for _ in range(3)]
    assert later[-1] < top - .01


def test_short_pulses_are_skipped():
    d = fb_steady(vin=28, vmid=2, iload=.008).duty
    assert d == 0 or d * T >= 100e-9


def test_low_voltage_raises_duty():
    assert fb_steady(20, 31.9, 1.5, vmid_set=32).duty > fb_steady(20, 32, 1.5).duty


def test_rectifier_stops_before_current_reverses():
    o = fb_steady(vin=20, vmid=32, iload=.05)  # discontinuous
    assert 0 < o.sr_on_s <= o.duty * T * 20 * 1.6667 / 32


def test_rectifier_and_gate_fit_in_one_cycle():
    o = fb_steady(vin=20, vmid=32, iload=1.5)
    assert o.duty * T + o.sr_on_s <= T - 90e-9


def test_bad_measurement_gives_no_pulse():
    assert fb_steady(float("nan"), 32, 1.5).duty == 0

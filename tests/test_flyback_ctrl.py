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


def test_one_adc_step_moves_light_load_duty_by_at_most_half():
    base = fb_steady(9, 14, .008).duty
    fb = Flyback(14)
    for _ in range(50):
        fb.step(9, 14, .008, 14)
    seen = [fb.step(9, 14 - 40 / 4096, .008, 14).duty_ctrl for _ in range(6)]
    assert max(seen) <= 1.55 * base


def test_rising_setting_allows_for_capacitor_current():
    """5 V/ms into 342 uF takes 1.71 A, far more than the 8 mA load."""
    ramping, steady = Flyback(10), Flyback(10)
    for n in range(1, 200):
        v = 10 + n * .025
        duty = ramping.step(20, v, .008, v).duty_ctrl
    for _ in range(200):
        want = steady.step(20, v, .008 + 1.71, v).duty_ctrl
    assert duty == pytest.approx(want, rel=.02)


def test_sudden_setting_change_is_not_taken_as_huge_current():
    jumped, steady = Flyback(5), Flyback(30)
    jumped.step(20, 5, .008, 5)
    assert jumped.step(20, 30, .008, 30).duty_ctrl == pytest.approx(steady.step(20, 30, .008, 30).duty_ctrl, rel=.02)

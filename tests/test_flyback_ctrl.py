# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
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
    """5 V/ms into 312 uF takes 1.56 A, far more than the 8 mA load."""
    ramping, steady = Flyback(10), Flyback(10)
    for n in range(1, 200):
        v = 10 + n * .025
        duty = ramping.step(20, v, .008, v).duty_ctrl
    for _ in range(200):
        want = steady.step(20, v, .008 + 1.56, v).duty_ctrl
    assert duty == pytest.approx(want, rel=.02)


def test_sudden_setting_change_is_not_taken_as_huge_current():
    jumped, steady = Flyback(5), Flyback(30)
    jumped.step(20, 5, .008, 5)
    assert jumped.step(20, 30, .008, 30).duty_ctrl == pytest.approx(steady.step(20, 30, .008, 30).duty_ctrl, rel=.02)


def test_mid_above_target_does_not_wind_up():
    """For example, the output is turned on again while MID is still charged."""
    used, fresh = Flyback(17), Flyback(17)
    for _ in range(2000):
        used.step(20, 25, .5, 17)
    for _ in range(40):
        got, want = used.step(20, 17, .5, 17).duty_ctrl, fresh.step(20, 17, .5, 17).duty_ctrl
    assert got == pytest.approx(want, rel=.05)


def test_large_error_at_light_load_asks_for_no_more_than_the_source_gives():
    """MID is 1.8 V low with almost no load. Without the limit, the duty reaches 85%."""
    fb = Flyback(19.5).limits(.5, 0)
    for _ in range(50):
        fb.step(20, 19.5, .008, 19.5)
    duty = max(fb.step(20, 17.7, .008, 19.5).duty for _ in range(50))
    full = fb_steady(20, 19.5, .5).duty
    assert .8 * full <= duty <= 1.2 * full


class WeakSource:
    """Averaged converter on a source that gives no more than its current limit."""

    def __init__(self, v, limit, vmid, lowest=None, ohms=.03, r_sec=.3, r_pri=0, i_max=100):
        self.fb = Flyback(vmid).limits(i_max, .85 * v if lowest is None else lowest)
        self.ohms, self.r_sec, self.r_pri = ohms, r_sec, r_pri
        self.v, self.limit, self.vin, self.set = v, limit, v, vmid
        self.il, self.vmid, self.low = 0.0, vmid, v

    def run(self, iload, ms):
        l2, sub = 55.6e-6, 10
        for n in range(round(ms * 1e-3 / T)):
            noise = .009 * ((n * 7) % 3 - 1)  # one ADC step
            d = self.fb.step(self.vin + noise, self.vmid, iload, self.set).duty
            for k in range(sub):  # the secondary winding, rectifier and wiring have a resistance
                on = k < d * sub
                part = min(max(d * sub - k, 0), 1)
                rise = part * (self.vin - self.r_pri * 1.6667 * self.il) * 1.6667 - (1 - part) * self.vmid - self.r_sec * self.il
                self.il = max(self.il + rise * T / sub / l2, 0)
                i_in = part * self.il * 1.6667
                source = (self.v - self.vin) / self.ohms
                if source > self.limit:
                    source = self.limit
                self.vin = max(self.vin + (max(source, 0) - i_in) * T / sub / 115e-6, .1)
                self.vmid += ((1 - part) * self.il - iload) * T / sub / 312e-6
            self.low = min(self.low, self.vin)
        return self


@pytest.mark.parametrize("v,limit,iload", [(5, 3, .295), (9, 3, .59), (20, 3, 1.35)])
def test_load_step_does_not_collapse_a_weak_source(v, limit, iload):
    """The load needs 90% of what the source can give, but recharging MID would take more."""
    s = WeakSource(v, limit, 32).run(.008, 3).run(iload, 20)
    assert s.low >= .90 * v
    assert s.vmid == pytest.approx(32, abs=.15)


@pytest.mark.parametrize("v,limit,iload", [(5, 1.5, .295), (9, 3, 1.2), (20, 3, 2.4)])
def test_source_limit_holds_the_input_up_under_overload(v, limit, iload):
    s = WeakSource(v, limit, 32).run(.008, 3).run(iload, 4)
    assert s.low >= .90 * v and s.vmid > 20  # still delivering power
    seen = [s.run(iload, .05).vin for _ in range(40)]
    assert max(seen) - min(seen) <= .01 * v and seen[-1] == pytest.approx(.94 * v, rel=.01)


@pytest.mark.parametrize("v,ohms", [(4.6, .03), (5, .25)])
def test_full_voltage_from_a_low_input(v, ohms):
    """A 5 V source at the bottom of its range, or at the end of a long cable. Holding
    VIN at a fixed 95% of 5 V would cut the power and let the output fall."""
    s = WeakSource(v, 3, 32, lowest=4.4, ohms=ohms).run(.008, 3).run(.14, 60)
    assert s.vin < 4.75 and s.vmid == pytest.approx(32, abs=.15)


def test_sustained_overload_does_not_drag_the_input_down():
    s = WeakSource(20, 1, 32).run(.008, 3).run(2.4, 400)
    assert s.vin >= .84 * 20


def test_old_low_reading_does_not_delay_a_restart():
    fb = Flyback(5).limits(1, 4.4)
    assert fb.step(4.2, 5, .1, 5, vin_fresh=False).duty > 0


def test_one_bad_input_reading_does_not_stop_the_converter():
    """VIN can only be read during a pulse. If a false low reading stopped the pulses,
    nothing would ever correct it."""
    fb = Flyback(12).limits(1.5, 19)
    for _ in range(100):
        before = fb.step(20, 12, 1, 12).duty
    vin, fresh, duties = 5, True, []
    for _ in range(600):
        duties.append(fb.step(vin, 12, 1, 12, vin_fresh=fresh).duty)
        fresh = duties[-1] * T >= 600e-9
        if fresh:
            vin = 20
    assert duties[0] < before and duties[-1] == pytest.approx(before, rel=.05)


@pytest.mark.parametrize("r_sec", [.18, .32])
@pytest.mark.parametrize("v", [4.5, 9, 20, 28])
def test_full_current_into_a_low_mid_reaches_its_target(v, r_sec):
    """Constant current into a shorted output: MID is 2 V and the load 1.5 A. The winding
    drops about 0.4 V, which feed-forward must allow for, or the duty stays at its limit
    and the integral never moves. The controller assumes 0.25 Ohm."""
    s = WeakSource(v, 99, 2, lowest=0, r_sec=r_sec).run(1.5, 40)
    assert s.vmid == pytest.approx(2, abs=.02)


@pytest.mark.parametrize("r_sec", [.18, .32])
@pytest.mark.parametrize("v", [4.5, 9, 20, 28])
def test_current_limit_does_not_hold_back_a_shorted_output(v, r_sec):
    """The same, with the limit the channel sets: just above the load current, which is
    all that a 20 V, 60 W source can give at 30 V. The primary side adds to the loss."""
    s = WeakSource(v, 99, 2, lowest=0, r_sec=r_sec, r_pri=.108, i_max=1.508).run(1.5, 40)
    assert s.vmid == pytest.approx(2, abs=.02)


def test_current_limit_does_not_freeze_the_integral():
    """Far more primary loss than the real one. The limit allows for some of it; what
    it does not allow for must still move the integral, so MID reaches its target."""
    s = WeakSource(4.5, 99, 2, lowest=0, r_sec=.32, r_pri=.25, i_max=1.508).run(1.5, 40)
    assert s.vmid == pytest.approx(2, abs=.02)


@pytest.mark.parametrize("bad", [float("nan"), -1.0, 0.0])
def test_bad_current_limit_gives_no_more_duty_than_a_limit_of_zero(bad):
    fb = Flyback(20).limits(bad, 0)
    assert all(fb.step(20, 20, 1.5, 32).duty == 0 for _ in range(50))


def test_unmodelled_loss_cannot_hold_the_duty_at_its_limit():
    """The primary side, which the controller does not know about, takes about a fifth of
    a 4.5 V input at full current (more than the real one does). With no current limit set, the duty must still be free to rise."""
    s = WeakSource(4.5, 99, 2, lowest=0, r_sec=.25, r_pri=.25)
    s.fb = Flyback(2)
    assert s.run(1.5, 40).vmid == pytest.approx(2, abs=.02)


def test_input_hold_has_no_effect_on_a_strong_source():
    a = WeakSource(20, 99, 32, lowest=0).run(.008, 2).run(1.5, 2)
    b = WeakSource(20, 99, 32).run(.008, 2).run(1.5, 2)
    assert b.vmid == pytest.approx(a.vmid, abs=.02)

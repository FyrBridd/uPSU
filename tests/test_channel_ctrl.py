# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Order of events in one channel, against a simple model of the hardware."""
import pytest

from ctrl import CH_FAULT, CH_OFF, CH_ON, CH_STARTING, Channel

STEP = 50e-6


class Bench:
    """MID follows its setting; OUT follows the DAC, limited by MID, or falls at 0.3 V/ms."""

    def __init__(self, load_ohm=None, battery=0.0, vin=20.0):
        self.ch = Channel()
        self.vmid, self.vout, self.iout = 0.0, battery, 0.0
        self.load, self.battery, self.vin, self.tripped = load_ohm, battery, vin, False
        self.vin_read, self.gate = vin, False  # VIN can only be read while the gate runs
        self.trace = []

    def set(self, v, i=1.5, available=1.5):
        self.ch.set(v, i, available)
        return self

    def on(self):
        self.ch.enable(True)
        return self

    def run(self, ms):
        for _ in range(round(ms * 1e-3 / STEP)):
            if self.gate:
                self.vin_read = self.vin
            o = self.ch.step(self.vin_read, self.vmid, self.vout, self.iout, self.tripped, vin_fresh=self.gate)
            self.gate = o.gate_enable
            if o.gate_enable and o.vmid_set > self.vmid:
                self.vmid = o.vmid_set
            else:  # bleed or light load
                self.vmid = max(o.vmid_set, self.vmid - (.1 if o.bleed else .001))
            top = max(min(o.dac_v, self.vmid - 1.25), 0)
            if self.load:
                top = min(top, max(o.dac_i - .008, 0) * self.load)
            self.vout = max(top, self.vout - .015, self.battery)
            self.iout = self.vout / self.load if self.load else 0.0
            self.trace.append((o, self.vmid, self.vout))
        return o

    def first_change(self, name, start):
        was = getattr(self.trace[start - 1][0], name)
        return next(n for n, (o, *_) in enumerate(self.trace[start:]) if abs(getattr(o, name) - was) > 1e-4)


def running(v, **kw):
    b = Bench(**kw).set(v).on()
    assert b.run(40).state == CH_ON
    return b


def test_starts_off_and_safe():
    o = Bench().set(5).run(1)
    assert o.state == CH_OFF and not o.gate_enable and o.dac_v == 0 and o.dac_i == 0


def test_reaches_setting():
    b = running(12)
    assert b.vout == pytest.approx(12, abs=1e-3) and b.vmid == pytest.approx(14, abs=.01)


def test_rising_step_moves_mid_first():
    b = running(5)
    n = len(b.trace)
    b.set(30).run(40)
    assert b.first_change("vmid_set", n) < b.first_change("dac_v", n)
    assert b.vout == pytest.approx(30, abs=1e-3)


def test_dac_never_above_mid_minus_dropout():
    b = running(5)
    before = b.vmid
    b.set(30).run(40)
    for o, vmid, _ in b.trace[-800:]:
        assert o.dac_v <= max(before, vmid) - 1.7 + 1e-4
        before = vmid


def test_falling_step_moves_dac_first():
    b = running(30)
    n = len(b.trace)
    b.set(5).run(150)
    assert b.first_change("dac_v", n) < b.first_change("vmid_set", n)
    assert b.vout == pytest.approx(5, abs=1e-3) and b.vmid == pytest.approx(7, abs=.5)


def test_mid_rises_no_faster_than_the_source_allows():
    b = Bench().set(30, available=.144).on()
    b.run(200)
    sets = [o.vmid_set for o, *_ in b.trace]
    slew = max(y - x for x, y in zip(sets, sets[1:])) / STEP
    assert slew * 420e-6 <= .145 and b.vout == pytest.approx(30, abs=1e-3)


def test_noise_on_mid_does_not_speed_up_the_rise():
    """The rise starts from the measured MID, but must not chase noise upwards afterwards."""
    b = Bench().set(30, available=.144).on()
    n = 0
    while not b.trace or b.trace[-1][0].vmid_set < 10:
        b.run(.05)
        b.vmid += .01 if n % 2 else -.01
        n += 1
    assert n * STEP >= .98 * 10 * 420e-6 / .144  # charging takes all of the 0.144 A


def test_mid_follows_output_in_current_limit():
    b = running(12, load_ohm=4)  # wants 3 A, limited to 1.5 A
    b.run(40)
    assert b.vout == pytest.approx(6, abs=.1)
    assert b.trace[-1][0].vmid_set == pytest.approx(b.vout + 2, abs=.2)


def test_minimum_load_is_added_to_the_limit():
    assert running(5).trace[-1][0].dac_i == pytest.approx(1.508)


def test_low_input_stops_gate():
    b = running(5)
    b.vin = 4.2
    assert not b.run(.5).gate_enable


def test_works_at_the_lowest_input():
    b = running(5, vin=4.5)
    b.vin = 4.4  # ripple, or a short dip
    assert b.run(5).state == CH_ON


def test_restarts_after_the_input_recovers():
    """With the gate off there are no new VIN readings, and the last one was low."""
    b = running(5)
    b.vin = 4.2
    assert b.run(1).state == CH_FAULT
    b.vin = 5
    b.ch.clear_fault()
    assert b.on().run(40).state == CH_ON


def test_old_input_reading_is_counted_once():
    b = running(5)
    for _ in range(20):
        assert b.ch.step(4.2, b.vmid, b.vout, 0, False, vin_fresh=False).state == CH_ON


def test_one_low_input_reading_is_ignored():
    b = running(5)
    b.vin = 4.2
    b.run(.05)
    b.vin = 5
    assert b.run(1).gate_enable


def test_trip_latches_until_cleared():
    b = running(5)
    b.tripped = True
    o = b.run(.05)
    assert o.state == CH_FAULT and not o.gate_enable and o.dac_v == 0
    b.tripped = False
    b.on()
    assert b.run(1).state == CH_FAULT
    b.ch.clear_fault()
    assert b.run(1).state == CH_OFF  # clearing does not turn the output on
    b.on()
    assert b.run(.05).state == CH_STARTING


def test_trip_is_ignored_while_off():
    b = Bench().set(5)
    b.tripped = True
    assert b.run(1).state == CH_OFF


def test_start_resets_the_trip_latch_then_checks_it():
    """If the latch trips again at once, something is holding OUT above the threshold."""
    b = Bench(battery=12).set(5).on()
    b.tripped = True
    assert b.run(.05).trip_reset
    assert b.run(1).state == CH_FAULT
    assert not any(o.gate_enable for o, *_ in b.trace)


def test_start_into_a_battery_does_not_pull_it_down():
    b = Bench(battery=12).set(15).on()
    b.run(40)
    assert b.vout == pytest.approx(15, abs=1e-3)
    for o, _, vout in b.trace[2:]:
        assert o.dac_v >= 11.5  # SET stays near OUT, so the LT3081's clamp diodes stay off


def test_new_setting_during_a_ramp_wins():
    b = running(5)
    b.set(30).run(1)
    b.set(12).run(60)
    assert b.vout == pytest.approx(12, abs=1e-3) and max(v for *_, v in b.trace) <= 12.001


def test_turning_off_drops_the_output_at_once():
    b = running(30)
    b.ch.enable(False)
    o = b.run(.05)
    assert o.state == CH_OFF and o.dac_v == 0 and o.dac_i == 0 and not o.gate_enable and o.bleed


def test_bad_reading_is_a_fault():
    b = running(5)
    b.vin = float("nan")
    assert b.run(.1).state == CH_FAULT

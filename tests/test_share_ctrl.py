# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Current sharing between two channels, against two ideal sources with lead resistance."""
import pytest

from ctrl import Share


class Pair:
    """Channel 2 reads its own voltage 20 mV low, and has longer leads."""

    def __init__(self, load=3.0, r1=.05, r2=.10, offset=.020, v_set=12.0):
        self.s, self.load, self.r1, self.r2, self.offset, self.v_set = Share(), load, r1, r2, offset, v_set
        self.v1, self.v2 = v_set, v_set
        self.solve()

    def solve(self):
        a, b = self.v1, self.v2 + self.offset
        self.v = (a / self.r1 + b / self.r2 - self.load) / (1 / self.r1 + 1 / self.r2)
        self.i1, self.i2 = (a - self.v) / self.r1, (b - self.v) / self.r2

    def step(self, n=1):
        for _ in range(n):
            self.v1, self.v2 = self.s.step(self.i1, self.i2, self.v_set, self.v)
            self.solve()
        return self


def test_share_settles():
    p, i2 = Pair(), []
    for _ in range(10):
        i2.append(p.step().i2)
    assert abs(p.i1 - p.i2) <= .200 and p.v == pytest.approx(12, abs=.030)
    assert max(i2) <= 1.6  # does not overshoot past an equal share


def test_stays_settled():
    p = Pair().step(50)
    assert abs(p.i1 - p.i2) <= .010 and p.v == pytest.approx(12, abs=.002)


def test_each_step_is_small():
    p = Pair()
    for _ in range(20):
        v1, v2 = p.v1, p.v2
        p.step()
        assert abs(p.v1 - v1) <= .0051 and abs(p.v2 - v2) <= .0101


def test_total_trim_is_limited():
    """A fault, such as a disconnected lead, must not move the settings far."""
    p = Pair(load=0.5, r2=1e6).step(500)
    assert abs(p.v1 - 12) <= .2001 and abs(p.v2 - 12) <= .2001


def test_new_setting_starts_without_trim_error():
    p = Pair().step(50)
    trim1, trim2 = p.v1 - 12, p.v2 - 12
    p.v_set = 5
    p.v1, p.v2 = 5 + trim1, 5 + trim2
    p.solve()
    p.step()
    assert p.v == pytest.approx(5, abs=.005)


def test_bad_reading_changes_nothing():
    p = Pair().step(20)
    before = p.v1, p.v2
    assert p.s.step(float("nan"), 1.0, 12, 12) == before


def test_trim_waits_while_both_channels_are_at_their_limit():
    """An overload pulls the output down. Raising the settings meanwhile would give
    too much voltage when it ends."""
    p = Pair(load=.5, v_set=1.0).step(50)
    before = p.v1, p.v2
    for _ in range(100):
        after = p.s.step(1.5, 1.5, 1.0, 0.4, overload=True)
    assert after == before

# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Adjustable output trip threshold."""
import pytest

from ctrl import Trip


def test_trip_target_is_above_setting():
    t = Trip()
    assert t.target(3.3) == pytest.approx(4.13)


def test_trip_target_stays_in_range():
    t = Trip()
    assert t.target(0) == 1.0 and t.target(30) == 33.0


def test_fixed_trip_ignores_setting():
    assert Trip(fixed=5.5).target(3.3) == pytest.approx(5.5)


def test_fixed_trip_refuses_higher_setting():
    t = Trip(fixed=5.5)
    assert t.allows(5) and not t.allows(12)


def test_threshold_rises_at_once():
    t = Trip()
    t.update(5, 5)
    assert t.update(30, 5) == 33.0


def test_threshold_falls_only_after_output():
    t = Trip()
    t.update(30, 30)
    assert t.update(5, 30) == 33.0
    assert t.update(5, 5.8) == 33.0  # still within 0.3 V of the new threshold
    assert t.update(5, 5.0) == pytest.approx(6.0)


def test_fixed_threshold_close_to_the_setting_is_applied():
    t = Trip(fixed=12.2)
    t.s.v_now = 33.0
    assert t.allows(12)
    assert t.update(12, 30) == 33.0  # the output is still falling
    assert t.update(12, 12.0) == pytest.approx(12.2)


def test_fixed_threshold_too_close_to_the_setting_is_refused():
    assert not Trip(fixed=12.1).allows(12)


def test_turning_on_uses_the_present_setting():
    """Something holds the output at 12 V after the setting was lowered from 24 to 5 V."""
    t = Trip()
    t.update(24, 24)
    assert t.update(5, 12) > 12
    assert t.start(5) == pytest.approx(6.0) and t.update(5, 12) == pytest.approx(6.0)

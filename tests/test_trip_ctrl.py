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

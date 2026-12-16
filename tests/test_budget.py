# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from ctrl import budget_current


@pytest.mark.parametrize("watts,eff,v,amps", [
    (7.5, .82, 30, .136), (15, .82, 30, .319), (27, .87, 30, .649), (45, .87, 30, 1.11), (60, .87, 30, 1.5),
    (7.5, .82, 24, .169), (15, .82, 24, .394), (27, .87, 24, .800), (45, .87, 24, 1.37)])
def test_budget_matches_spec_table(watts, eff, v, amps):
    assert budget_current(watts, 1.5, eff, 2.0, v, 1.5) == pytest.approx(amps, rel=.01)


def test_budget_never_negative():
    assert budget_current(1.0, 1.5, .82, 2.0, 30, 1.5) == 0.0


def test_budget_rejects_nan():
    assert budget_current(float("nan"), 1.5, .82, 2.0, 30, 1.5) == 0.0
    assert budget_current(60, 1.5, .87, 2.0, 30, float("nan")) == 0.0


def test_budget_is_zero_if_it_only_covers_part_of_the_minimum_load():
    assert budget_current(1.7, 1.5, .82, 2.0, 30, 1.5) == 0.0


def test_budget_rejects_a_negative_setting():
    assert budget_current(1.0, 1.5, .82, 2.0, -5, 1.5) == 0.0
    assert budget_current(60, 1.5, .87, 2.0, -5, 1.5) == 0.0

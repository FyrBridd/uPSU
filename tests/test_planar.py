# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Planar transformer estimates, against cases with known answers, and T1 itself."""
from math import log, pi

import pytest

import planar
from hw_common import LEAKAGE_FLOOR
from planar import MU0, Layer


def test_window_energy_matches_the_exact_result_for_full_width_layers():
    # One turn each way across the whole window: the field is one-dimensional.
    layers = [Layer("P", 1, 1.0, .1), Layer("S", 1, 1.6, .1)]
    exact = MU0 * (.5 + .1 / 3 + .1 / 3) / 9.0
    got = planar.window_inductance(layers, 1, 1, width=9.0, height=3.0, edge_p=0, edge_s=0)
    assert got == pytest.approx(exact, rel=.01)


def test_open_inductance_matches_two_round_wires():
    # A go and return pair, far apart compared with their size.
    bars = [(0, .1, 0, .1, 1.0), (20, 20.1, 0, .1, -1.0)]
    exact = MU0 / pi * log(20 / (.2235 * .2))
    assert planar.open_inductance(bars) == pytest.approx(exact, rel=.01)


def test_misplaced_layers_raise_leakage_little():
    t1 = planar.T1
    assert planar.leakage(t1._replace(shift=.1)) == pytest.approx(planar.leakage(t1), rel=.02)


def test_spacer_sets_the_inductance():
    t1 = planar.T1
    assert planar.inductance(t1, t1.spacer) == pytest.approx(20e-6, rel=.03)
    assert planar.inductance(t1, t1.spacer * 1.1) < planar.inductance(t1, t1.spacer)


def test_t1_meets_its_limits_at_the_worst_tolerances():
    worst = planar.worst_case(planar.T1)
    assert worst["leakage"] <= .4e-6
    assert worst["capacitance"] <= 100e-12
    assert worst["flux_at_10A"] <= .32        # least saturation at 100 C for 3C95 and 3C94


def test_the_leakage_floor_the_simulations_use_is_the_least_at_the_board_tolerances():
    assert planar.least_leakage(planar.T1) * 1e6 == pytest.approx(LEAKAGE_FLOOR, abs=.0005)


def test_t1_barrier_by_way_of_the_core():
    # Ferrite conducts, so the barrier is the primary's distance to it plus the secondary's.
    # Above the board a solid sheet holds the distance; the rest is air.
    primary, secondary = planar.core_distance(planar.T1)
    assert primary + secondary >= 1.5

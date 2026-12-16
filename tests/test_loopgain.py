# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
import cmath
import math

import pytest

from ctrl import lib, state

T = 5e-6


@pytest.mark.parametrize("freq", [1000, 2000, 4000])
def test_measures_known_integrator(freq):
    """Loop: duty_ctrl is the negative running sum of duty errors, around 0.45."""
    k, so, lg = 2 * math.pi * 2000 * T, lib(), state()
    so.lg_start(lg, freq, .005, 2000, 4000, T)
    acc, done, n = 0.0, False, 0
    while not done:
        ctrl = .45 + acc
        duty = ctrl + so.lg_inject(lg)
        done = so.lg_record(lg, ctrl, duty)
        acc -= k * (duty - .45)
        n += 1
        assert n < 10000
    got = so.lg_result(lg)
    z = cmath.exp(2j * math.pi * freq * T)
    want = k / (z - 1)
    assert got.freq_hz == pytest.approx(freq, rel=.01)
    assert 20 * math.log10(got.gain / abs(want)) == pytest.approx(0, abs=.5)
    assert got.phase_deg == pytest.approx(math.degrees(cmath.phase(want)), abs=3)

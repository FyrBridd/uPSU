# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Proves that compiled C code can close a converter loop in ngspice."""
import pytest

import sim


def test_buck_regulates_and_matches_hand_calculation():
    r = sim.run("buck", shim="buck_shim")
    assert r.meas["vout_light"] == pytest.approx(5.0, abs=0.02)
    assert r.meas["vout_heavy"] == pytest.approx(5.0, abs=0.02)
    assert r.meas["duty"] == pytest.approx((5 + 0.5) / (12 + 0.5), abs=0.03)  # 0.5 V diode
    assert r.meas["period"] == pytest.approx(5e-6, abs=2e-9)

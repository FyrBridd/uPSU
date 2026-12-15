import pytest

import sim


def test_parallel_sources_raise():
    with pytest.raises(sim.SimError):
        sim.run("bad_matrix", shim=None)


def test_failed_measurement_raises():
    with pytest.raises(sim.SimError):
        sim.run("bad_meas", shim=None)


def test_unfilled_placeholder_raises():
    with pytest.raises(sim.SimError, match="vin"):
        sim.run("needs_param", shim=None)


def test_good_run_returns_measurement():
    assert sim.run("rc", shim=None).meas["vend"] == pytest.approx(1.0, rel=1e-3)

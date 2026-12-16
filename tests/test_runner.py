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


def test_only_measured_signals_are_kept():
    """ngspice otherwise keeps every node at every step: gigabytes for a long run."""
    text = ".control\nrun\nlet d=v(a,b)+v(xp.c)\nmeas tran x avg i(Vl) from=0 to=1\n@quit\n.endc"
    assert sim.save_line(text).split() == ["save", "i(vl)", "v(a)", "v(b)", "v(xp.c)"]


def test_run_over_memory_limit_raises():
    with pytest.raises(sim.SimError):
        sim.run("rc", shim=None, memory_mb=20)

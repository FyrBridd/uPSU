# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import pathlib
import sys

import pytest

# One thread for numpy's linear algebra: its matrices here are small, and the test workers already share the cores.
# It counts only if it is set before numpy loads, which "import sim" below does, in each pytest-xdist worker too.
os.environ["OPENBLAS_NUM_THREADS"] = "1"

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulation"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "hardware" / "tools"))


import sim  # noqa: E402


@pytest.fixture(autouse=True)
def _notes(record_property, monkeypatch):
    """Measured values go into the JUnit file, which simulation/report.py reads."""
    monkeypatch.setattr(sim, "note", lambda name, value: record_property(name, float(value)))


def pytest_configure(config):
    config.addinivalue_line("markers", "sim: runs ngspice")
    config.addinivalue_line("markers", "kicad: runs KiCad, natively or in Docker; only make test-hardware runs these")


def pytest_collection_modifyitems(items):
    for item in items:
        if hasattr(item.module, "sim"):
            item.add_marker("sim")
        if any(hasattr(item.module, name) for name in ("kicad", "sheet", "netlist")):
            item.add_marker("kicad")
    # the slowest test goes first, so that it does not run alone at the end
    items.sort(key=lambda item: item.name != "test_parallel_load_step")

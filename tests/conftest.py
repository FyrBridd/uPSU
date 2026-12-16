# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulation"))
sys.path.insert(0, str(ROOT / "tests"))


import sim  # noqa: E402


@pytest.fixture(autouse=True)
def _notes(record_property, monkeypatch):
    """Measured values go into the JUnit file, which simulation/report.py reads."""
    monkeypatch.setattr(sim, "note", lambda name, value: record_property(name, float(value)))


def pytest_configure(config):
    config.addinivalue_line("markers", "sim: runs ngspice")


def pytest_collection_modifyitems(items):
    for item in items:
        if hasattr(item.module, "sim"):
            item.add_marker("sim")
    # the slowest test goes first, so that it does not run alone at the end
    items.sort(key=lambda item: item.name != "test_parallel_load_step")

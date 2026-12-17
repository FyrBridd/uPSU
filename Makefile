# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
PYTEST = .venv/bin/pytest -q
# Simulations at once. Each may use 2 GB, so raise this only with memory to spare.
JOBS = 4
SPREAD = -n $(JOBS) --dist worksteal

.PHONY: test test-unit test-sim test-hardware setup

setup: ## creates the Python environment; ngspice 45.2 or later must be installed
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt

# Tests marked kicad run only in test-hardware.
test:
	$(PYTEST) $(SPREAD) -m "not kicad" tests

test-unit:
	$(PYTEST) -m "not sim and not kicad" tests

test-sim:
	$(PYTEST) $(SPREAD) -m "sim and not kicad" tests

test-hardware: ## needs KiCad 10, or Docker with the kicad/kicad:10.0 image
	$(PYTEST) -n $(JOBS) --dist loadgroup -m kicad tests

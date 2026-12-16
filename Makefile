# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
PYTEST = .venv/bin/pytest -q
# Simulations at once. Each may use 2 GB, so raise this only with memory to spare.
JOBS = 4
SPREAD = -n $(JOBS) --dist worksteal

.PHONY: test test-unit test-sim setup

setup: ## creates the Python environment; ngspice 45.2 or later must be installed
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt

test:
	$(PYTEST) $(SPREAD) tests

test-unit:
	$(PYTEST) -m "not sim" tests

test-sim:
	$(PYTEST) $(SPREAD) -m sim tests

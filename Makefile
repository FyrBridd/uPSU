PYTEST = .venv/bin/pytest -q
# Simulations at once. Each may use 2 GB, so raise this only with memory to spare.
JOBS = 4

.PHONY: test test-unit test-sim setup

setup: ## creates the Python environment; ngspice 45.2 or later must be installed
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt

test:
	$(PYTEST) -n $(JOBS) tests

test-unit:
	$(PYTEST) -m "not sim" tests

test-sim:
	$(PYTEST) -n $(JOBS) -m sim tests

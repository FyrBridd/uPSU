PYTEST = .venv/bin/pytest -q

.PHONY: test test-unit test-sim setup

setup: ## creates the Python environment; ngspice 45.2 or later must be installed
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt

test:
	$(PYTEST) -n auto tests

test-unit:
	$(PYTEST) -m "not sim" tests

test-sim:
	$(PYTEST) -n auto -m sim tests

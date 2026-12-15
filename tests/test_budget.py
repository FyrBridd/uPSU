import pytest

from ctrl import budget_current


@pytest.mark.parametrize("watts,eff,v,amps", [
    (7.5, .82, 30, .144), (15, .82, 30, .327), (27, .87, 30, .657), (45, .87, 30, 1.12), (60, .87, 30, 1.5),
    (7.5, .82, 24, .177), (15, .82, 24, .402), (27, .87, 24, .808), (45, .87, 24, 1.38)])
def test_budget_matches_spec_table(watts, eff, v, amps):
    assert budget_current(watts, 1.5, eff, 2.0, v, 1.5) == pytest.approx(amps, rel=.01)


def test_budget_never_negative():
    assert budget_current(1.0, 1.5, .82, 2.0, 30, 1.5) == 0.0


def test_budget_rejects_nan():
    assert budget_current(float("nan"), 1.5, .82, 2.0, 30, 1.5) == 0.0
    assert budget_current(60, 1.5, .87, 2.0, 30, float("nan")) == 0.0

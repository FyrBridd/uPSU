# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module and the test carrier together: what neither netlist shows alone.

Set aside from tests/test_hw_board.py when the single-channel board became the module, as they stood: each entry still
has the old board's nets, references and sheets, where "bench" and "primary" are now on the carrier with other parts
(U1001 is U1201, an SN74AHCT125N; R1002 and R1003 are R1202 and R1203; BUTTON_N is read as BUTTON_READ; SDA, SCL and the
INA237 are parked in hardware/base/). They need the two netlists joined at J101-J1101 and J1001-J1201.
"""
import pytest

import netlist
import test_hw_board as board

JOINED = pytest.mark.skip(reason="needs the joined netlist")


@pytest.fixture(scope="module")
def nl() -> netlist.Netlist:
    raise NotImplementedError("the module's and the carrier's netlists, joined")


# ------------------------------------------------------------------------------------------------- supply budgets

# What the module's +5V and 3V3 feed past the outlet, as board.LOADS
LOADS = {"3V3": {"bench": (34e-6, "R1002 while LOAD_STEP is high")},
         "+5V": {"bench": (1.52e-3, "U1001 with its input at 3.4 V, R1003")}}


def total(rail: str) -> float:
    return board.total(rail) + sum(i for i, _ in LOADS.get(rail, {}).values())


@JOINED
@pytest.mark.parametrize("rail", ("3V3", "+5V", "-5V"))
def test_isolated_rails_are_inside_what_housekeeping_was_simulated_at(rail):
    """The sums here against the loads tests/test_hw_housekeeping_rails.py runs the rails at (BOARD), where it
    checks the regulators, the driver and T2; the raw rails' floor at those loads is known open there."""
    simulated = board.SIMULATED[rail]
    assert total(rail) <= simulated, f"{rail}: {total(rail) * 1e3:.2f} mA against {simulated * 1e3:.1f} mA"


@JOINED
@pytest.mark.parametrize("rail", ("+9V3", "-9V3"))
def test_raw_rails_carry_no_more_than_housekeeping_was_simulated_at(rail):
    """What T2 and its rectifiers see is the sum: straight, through the LT3032 and through the buck."""
    i = ("+9V3", "-9V3").index(rail)
    amps = board.raw_rails({r: total(r) for r in board.LOADS})[i]
    simulated = board.raw_rails({**board.SIMULATED, "-9V3": 0.0})[i]
    assert amps <= simulated, f"{rail}: {amps * 1e3:.1f} mA against {simulated * 1e3:.1f} mA"


# ----------------------------------------------------------------------------------------------- back-powering

# The controller's own supplies, as board.RAILS and board.SAME_SUPPLY: through D201; the Nucleo's 3V3 (UM2397 Table 6,
# p. 13), from which its pins run
RAILS = {"NUC_VIN": (0.0, 10.3), "NUC_3V3": (0.0, 3.6)}
SAME_SUPPLY = {"NUC_VIN": "NUC_3V3"}
# The signals between supplies that cross a connector, as board.CROSSINGS: (from, to, net)
CROSSINGS = {
    ("3V3", "+5V", "LOAD_STEP"): "U1001's input takes -0.5 to 7 V whatever VCC and leaks 1 µA (bench sheet)",
}
for net in ("BUTTON_N", "RUN", "RUN_OFF", "RX_P", "SDA", "TX_P"):
    CROSSINGS[("3V3P", "NUC_3V3", net)] = ("into the Nucleo: a fitted Nucleo runs whenever 10V is up, from its VIN "
                                          "(primary sheet)")
for net in ("BOOT0_P", "BUTTON_N", "RUN", "RUN_OFF", "RUN_SET", "RX_P", "TEST_FITTED", "TEST_PULSE", "TRIP_PWM_P"):
    CROSSINGS[("NUC_3V3", "3V3P", net)] = ("the Nucleo on its USB with the board unpowered: 243 µA at most into 3V3P, "
                                          "0.54 V (the old primary sheet's tests)")
for net in ("SCL", "SDA"):
    CROSSINGS[("NUC_3V3", "3V3P", net)] = "the INA237's bus pins take 6 V whatever VS (Ruling AW, input sheet)"
CROSSINGS[("NUC_3V3", "VCLK", "HK_OFF")] = ("into U607's D: an LVC input, 6.5 V whatever VCC and no current with VCC "
                                           "at 0 (Ioff; housekeeping sheet)")


@JOINED
def test_every_signal_between_supplies_is_accounted_for(nl, monkeypatch):
    for name, span in RAILS.items():
        monkeypatch.setitem(board.RAILS, name, span)
    for name, supply in SAME_SUPPLY.items():
        monkeypatch.setitem(board.SAME_SUPPLY, name, supply)
    found, listed = board.crossings(nl), {**board.CROSSINGS, **CROSSINGS}
    assert sorted(set(found) - set(listed)) == []
    assert sorted(set(listed) - set(found)) == [], "listed but no longer drawn"


# The parts past the outlet whose pins take a voltage above their unpowered supply, as board.FAIL_SAFE
FAIL_SAFE = {"SN74LV1T34": (None, 1e-6, "takes -0.5 to 7 V whatever VCC, 1 µA (bench sheet)")}


@JOINED
def test_kill_rises_with_5v_lost(nl, monkeypatch):
    """tests/test_hw_board.py's test_kill_rises_with_a_rail_lost for +5V, which the load step's gate driver runs
    from: with it lost, LOAD_STEP may feed it through the driver."""
    for name, rule in FAIL_SAFE.items():
        monkeypatch.setitem(board.FAIL_SAFE, name, rule)
    board.test_kill_rises_with_a_rail_lost(nl, "+5V")

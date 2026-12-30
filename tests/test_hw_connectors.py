# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The module's two connectors, connectors.csv, against the module design's section 5."""
import pathlib

import pytest

import connectors

CHANNEL = pathlib.Path(__file__).resolve().parent.parent / "hardware" / "channel"

# connector -> signal -> (pins, direction as the module sees it): design section 5
DESIGN = {
    "inlet": {
        "VIN": (4, "power"), "GNDP": (6, "power"), "10V": (2, "power"),
        "RUN_SET": (1, "in"), "RUN_OFF": (1, "in"), "HK_OFF": (1, "in"), "BOOT0_P": (1, "in"), "RX_P": (1, "in"),
        "TRIP_PWM_P": (1, "in"), "TEST_PULSE": (1, "in"), "BUTTON": (1, "in"),
        "RUN": (1, "out"), "TX_P": (1, "out"), "TEST_FITTED_IN": (1, "out"),
    },
    "outlet": {
        "OUT": (3, "power"), "OUT_RTN": (3, "power"), "COM": (2, "power"), "+5V": (1, "power"), "3V3": (1, "power"),
        "OUT_SENSE": (1, "in"), "SWCLK": (1, "in"), "NRST": (1, "in"),
        "SWDIO": (1, "both"), "LOAD_STEP": (1, "out"),
    },
}
SPARES = {"inlet": 3, "outlet": 1}
PINS = {"inlet": 26, "outlet": 16}
GROUND = {"inlet": "GNDP", "outlet": "COM"}
# A: the most each group of pins carries. GNDP returns VIN's and 10V's; OUT and OUT_RTN are CH3's. COM returns what the
# base takes from +5V and 3V3, a few milliamps by the design; here all that the module's budget gives the two rails (BOARD
# in tests/test_hw_housekeeping_rails.py), 5 and 105 mA. OUT's current returns by OUT_RTN.
CURRENT = {("inlet", "VIN"): 3.0, ("inlet", "GNDP"): 3.15, ("inlet", "10V"): 0.15,
           ("outlet", "OUT"): 3.0, ("outlet", "OUT_RTN"): 3.0, ("outlet", "COM"): 0.11}


def rows(connector: str) -> list[connectors.Pin]:
    return [p for p in connectors.read() if p.connector == connector]


def test_pin_counts_are_the_designs():
    assert {p.connector for p in connectors.read()} == set(DESIGN)
    for connector, design in DESIGN.items():
        assert sorted(p.pin for p in rows(connector)) == list(range(1, PINS[connector] + 1)), connector
        assert {s: len(pins) for s, pins in connectors.signals(connector).items()} \
            == {s: n for s, (n, _) in design.items()}, connector
        assert sum(p.direction == "spare" for p in rows(connector)) == SPARES[connector], connector


def test_each_ground_has_its_own_connector():
    for connector, ground in GROUND.items():
        assert {p.ground for p in rows(connector)} == {ground}, connector


def test_directions():
    """A spare has no signal name, so that no sheet can join two of them or give one a net."""
    for connector, design in DESIGN.items():
        for p in rows(connector):
            if p.direction == "spare":
                assert p.signal == "spare", p
            else:
                assert p.direction == design[p.signal][1], p


@pytest.mark.parametrize("connector, signal", CURRENT)
def test_power_pins_carry_at_most_half_their_rating(connector, signal):
    """Then with one pin of the group open, the rest stay inside their rating."""
    assert connectors.PIN_RATING == 3.0
    amps, pins = CURRENT[connector, signal], len(connectors.signals(connector)[signal])
    assert amps / pins <= connectors.PIN_RATING / 2
    assert pins > 1, "one open pin would cut the group off"
    assert amps / (pins - 1) <= connectors.PIN_RATING


@pytest.mark.parametrize("connector, power, ground", [("inlet", "VIN", "GNDP"), ("outlet", "OUT", "OUT_RTN")])
def test_power_and_ground_pins_are_not_all_at_one_end(connector, power, ground):
    """Odd pins are one row and even pins the other, so an odd pin faces the next number."""
    signals = connectors.signals(connector)
    near = {n for pin in signals[power] for n in (pin - 1, pin + 1)}
    assert near & set(signals[ground])


def test_connectors_md_states_the_numbering_rule():
    assert "Seen from above, pin 1 of the module's header is over pin 1 of the socket." \
        in (CHANNEL / "connectors.md").read_text()

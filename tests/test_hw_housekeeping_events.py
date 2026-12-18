# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping bridge through stops and starts, simulated from the drawn netlist one event at a time with the
circuit of tests/test_hw_housekeeping_rails.py: the clock stopping with the toggle flip-flop in either state, HK_OFF
high for 1 ms and for 100 ms, 10 V rising with its 4.7 ms soft start with either flip-flop state and the oscillator
early or late, and 10 V falling, to 0 V (the logic loses VCLK) or to 3.2 V (the driver stops, the logic keeps VCLK),
for 100 µs and for 1 ms.

Each asserts that T2's flux from zero stays inside 0.6 x 25.2 µVs at every instant, that every pulse stays inside
the driver's pulsed rating, and that the bridge either stops with both outputs low or recovers its rails.

The 3V3P cases of the review do not apply: the logic now runs from VCLK, its own regulator on 10V, and nothing on
the sheet uses 3V3P. The 10 V cases take their place.

A 100 ms stop is run as its first 2 ms: by then the bridge has stopped and the blocking capacitor's charge has rung
down through the series resistor (test_stop_leaves_no_charge_to_restart_with); the restart that follows 100 ms
later is the start from rest of every run in test_hw_housekeeping_rails.py.
"""
import pytest

from test_hw_housekeeping import V10
from test_hw_housekeeping_rails import RAIL_MIN, flux_limit, pulse_limit, run

# ngspice on the drawn sheet's netlist, through test_hw_housekeeping_rails.py: make test-hardware runs these
pytestmark = [pytest.mark.sim, pytest.mark.kicad]

OUT_LOW = 0.1               # V: an output that is off
SOFT_START = 4.7e-3         # the 10 V rail's soft start (tests/test_hw_input.py)
T_RUN = 3e-3                # each event comes once the bridge has run this long
FAST, SLOW = "fastest", "slowest"


def stall(q: int, corner: str = "high", edge: str = FAST) -> dict:
    """The clock stops for good just after a rise at 3 ms; q0 sets which way the toggle flip-flop is left."""
    return run(f"stall_q{q}", corner, edge, stop=T_RUN + 0.5e-3, clock_stop=T_RUN, q0=q,
               window=(T_RUN + 0.3e-3, T_RUN + 0.5e-3))


def hk_off(length: float, corner: str = "high", edge: str = FAST) -> dict:
    if length > 1e-3:
        return run("hk_off_100ms", corner, edge, stop=T_RUN + 2e-3, hk_off=((T_RUN, 1.0),),
                   window=(T_RUN + 1.5e-3, T_RUN + 2e-3))
    return run("hk_off_1ms", corner, edge, stop=T_RUN + 1e-3 + 2e-3, hk_off=((T_RUN, T_RUN + 1e-3),))


def power_up(q: int, late: bool) -> dict:
    """10 V from 0 in 4.7 ms. One run with the toggle flip-flop waking low, VCLK's regulator at its slowest and the
    oscillator at its earliest; the other the opposite way."""
    return run(f"power_up_q{q}", "high", FAST, stop=SOFT_START + 1.5e-3, release=1.0, q0=q,
               osc_delay=1.5e-3 if late else 50e-6, ldo_start=200e-6 if late else 600e-6,
               vdd=((0, 0), (SOFT_START, V10[1])))


def dip(level: float, length: float) -> dict:
    """10 V falls to level in 20 µs at 3 ms, stays for length, then rises at the soft start's rate."""
    v, t = V10[1], T_RUN
    back = t + 20e-6 + length
    up = back + (v - level) / (v / SOFT_START)
    return run(f"dip_{level}V_{length * 1e6:.0f}us", "high", FAST, stop=up + 1e-3,
               vdd=((0, v), (t, v), (t + 20e-6, level), (back, level), (up, v)))


EVENTS = {
    "stall_q0": lambda: stall(0), "stall_q1": lambda: stall(1), "stall_low": lambda: stall(1, "low", SLOW),
    "hk_off_1ms": lambda: hk_off(1e-3), "hk_off_1ms_low": lambda: hk_off(1e-3, "low", SLOW),
    "hk_off_100ms": lambda: hk_off(0.1),
    "power_up_early": lambda: power_up(0, False), "power_up_late": lambda: power_up(1, True),
    "dip_0V_100us": lambda: dip(0.0, 100e-6), "dip_0V_1ms": lambda: dip(0.0, 1e-3),
    "dip_3V2_100us": lambda: dip(3.2, 100e-6), "dip_3V2_1ms": lambda: dip(3.2, 1e-3),
}
STOPS = ("stall_q0", "stall_q1", "stall_low", "hk_off_100ms", "dip_0V_100us", "dip_0V_1ms")
RECOVERS = ("hk_off_1ms", "hk_off_1ms_low", "dip_3V2_100us", "dip_3V2_1ms")
SUPPLY = ("power_up_early", "power_up_late", "dip_0V_100us", "dip_0V_1ms", "dip_3V2_100us", "dip_3V2_1ms")


def group(event: str):
    return pytest.mark.xdist_group("housekeeping_supply" if event in SUPPLY else "housekeeping_stops")


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in EVENTS])
def test_t2_stays_inside_its_volt_seconds(event):
    m = EVENTS[event]()
    assert max(m["flux_hi"], -m["flux_lo"]) <= flux_limit(), m


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in EVENTS])
def test_driver_current_stays_inside_its_pulsed_rating(event):
    m = EVENTS[event]()
    assert max(m["ipri_max"], -m["ipri_min"]) <= pulse_limit(), m


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in STOPS])
def test_a_stopped_bridge_leaves_both_outputs_low(event):
    m = EVENTS[event]()
    assert max(m["outa_late"], m["outb_late"]) <= OUT_LOW, m


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in RECOVERS])
def test_rails_recover(event):
    m = EVENTS[event]()
    assert m["pos_min"] >= RAIL_MIN and m["neg_min"] >= RAIL_MIN, m


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in ("power_up_early", "power_up_late")])
def test_power_up_keeps_the_bridge_stopped_until_the_supervisor_lets_it_go(event):
    """10 V rising: the driver leaves UVLO while VCLK may still be rising and the oscillator not yet running, with
    either flip-flop state; the supervisor holds EN low throughout, past the end of the run, so nothing moves."""
    m = EVENTS[event]()
    assert max(m["flux_hi"], -m["flux_lo"]) <= 0.01 * flux_limit(), m
    assert max(m["outa_late"], m["outb_late"]) <= OUT_LOW, m
    assert max(m["ipri_max"], -m["ipri_min"]) <= 1e-3, m


@pytest.mark.parametrize("event", [pytest.param(e, marks=group(e)) for e in ("hk_off_100ms", "stall_q0", "stall_q1")])
def test_stop_leaves_no_charge_to_restart_with(event):
    """2 ms (or 0.5 ms for a stalled clock) after the stop, the blocking capacitor holds almost nothing: a restart
    starts from rest, as at power-up. Reported: the charge left."""
    m = EVENTS[event]()
    assert abs(m["block_late"]) <= 0.1, m

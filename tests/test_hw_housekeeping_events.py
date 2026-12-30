# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The housekeeping bridge through stops and starts, simulated from the drawn netlist one event at a time with the
circuit of tests/test_hw_housekeeping_rails.py: the clock stopping with the toggle flip-flop in either state, and
starting again at once or 117 µs later; HK_OFF high for 1 ms and for 100 ms; 10 V rising in 10 µs (a relay), 4.7 ms
(a converter's soft start) and 100 ms (a bench supply's ramp; module design, section 5), with either flip-flop state
and the oscillator early or late; and 10 V falling, to 0 V (the logic loses VCLK) or to 3.2 V (the driver stops, the
logic keeps VCLK), for 100 µs and for 1 ms, and rising again at each of the three rates.

Running, starting and commanded stops (HK_OFF, power-up, supply dips) must keep T2's flux from zero inside
0.6 x 25.2 µVs at every instant. A clock that stops while the bridge runs is a fault: there the limit is the whole
25.2 µVs, both less what the delays' spread could add (rulings of the review, fix round 2). Every pulse stays inside
the driver's pulsed rating, and the bridge either stops with both outputs low or recovers its rails.

The driver leaves UVLO with its outputs following INA and INB at once (SLUSBP4C §7.2.2.1), at whatever point of the
clock's cycle that falls. The 3.2 V dips are timed so that 10 V passes VON just after a rise of the clock: the first
pulse is then a whole one, the worst.

The 3V3P cases of the review do not apply: the logic now runs from VCLK, its own regulator on 10V, and nothing on
the sheet uses 3V3P. The 10 V cases take their place.

A 100 ms stop is run as its first 2 ms: by then the bridge has stopped and the blocking capacitor's charge has rung
down through the series resistor (test_stop_leaves_no_charge_to_restart_with); the restart that follows 100 ms
later is the start from rest of every run in test_hw_housekeeping_rails.py.

The events that leave 10 V alone (the clock's and HK_OFF's) begin with the bridge at rest and 10 V up, whichever way it
rose: the supervisor's delay outlasts each rise (check_starts_from_rest), and the power-up events show that the rise
leaves no flux, no current and no charge behind. So at the three rise times those events are one and the same run.

Both rest on the supervisor, U609, holding EN low from VCLK = 1.1 V. Its datasheet gives that for a rise of 15 µs/V or
slower, and a 10V step raises VCLK at 21.7 µs/V at the fastest (test_a_10v_step_cannot_outrun_the_clock_supervisor in
tests/test_hw_supplies.py). The power-up events take it that it holds (release past the end of the run) and take
VCLK's rise as its regulator's start-up time, 200-600 µs. test_an_unheld_power_up_stays_inside_the_limits runs
the 10 µs case without either, so nothing rests on the supervisor alone. With it the bridge starts at once, from rest, as it
does after the delay.
"""
import pytest

import netlist
from test_hw_housekeeping import SHEET, SUP_DELAY, SUP_VIT, UCC_VON, V10, V_CLK, fault_limit, oscillator, window
from test_hw_housekeeping_rails import RAIL_MIN, T_FF, flux_limit, pulse_limit, run
from test_hw_supplies import VCLK_RISE

# ngspice on the drawn sheet's netlist, through test_hw_housekeeping_rails.py: make test-hardware runs these
pytestmark = [pytest.mark.sim, pytest.mark.kicad]

OUT_LOW = 0.1               # V: an output that is off
SOFT_START = 4.7e-3         # the soft start of the 10 V converter (tests/test_hw_input.py)
RISES = {"10us": 10e-6, "4.7ms": SOFT_START, "100ms": 0.1}      # s, 0 to 10 V (module design, section 5)
T_RUN = 3e-3                # each event comes once the bridge has run this long
FAST, SLOW = "fastest", "slowest"


def stall(q: int, corner: str = "high", edge: str = FAST) -> dict:
    """The clock stops for good just after a rise at 3 ms; q0 sets which way the toggle flip-flop is left."""
    return run(f"stall_q{q}", corner, edge, stop=T_RUN + 0.5e-3, clock_stop=T_RUN, q0=q,
               window=(T_RUN + 0.3e-3, T_RUN + 0.5e-3))


def restart(after: float) -> dict:
    """The clock stops after a rise at 3 ms, the monostable runs out and the bridge stops, and the clock starts again
    `after` past the stop: just after the window, with the flux the stop left, or 117 µs on, while it rings with the
    blocking capacitor."""
    resume = T_RUN + max(after, window(netlist.read(SHEET))[1] + 0.2e-6)
    return run(f"restart_{after * 1e6:.0f}us", "high", FAST, stop=resume + 1.5e-3, clock_stop=T_RUN,
               clock_resume=resume, window=(resume + 1e-3, resume + 1.5e-3))


def hk_off(length: float, corner: str = "high", edge: str = FAST) -> dict:
    if length > 1e-3:
        return run("hk_off_100ms", corner, edge, stop=T_RUN + 2e-3, hk_off=((T_RUN, 1.0),),
                   window=(T_RUN + 1.5e-3, T_RUN + 2e-3))
    return run("hk_off_1ms", corner, edge, stop=T_RUN + 1e-3 + 2e-3, hk_off=((T_RUN, T_RUN + 1e-3),))


def check_starts_from_rest(rise: float) -> None:
    """The supervisor releases EN at least SUP_DELAY after VCLK, which is never above 10 V, passes its threshold: by
    then 10 V has finished rising. The datasheet gives the delay for a 10V step too: VCLK rises slowly enough
    (test_a_10v_step_cannot_outrun_the_clock_supervisor, tests/test_hw_supplies.py)."""
    assert rise * SUP_VIT[0] / V10[1] + SUP_DELAY > rise


def power_up(q: int, late: bool, rise: float) -> dict:
    """10 V from 0 in `rise`. One run with the toggle flip-flop waking low, VCLK's regulator at its slowest and the
    oscillator at its earliest; the other the opposite way."""
    slow = {"tmax": "400n"} if rise > SOFT_START else {}        # nothing switches but the clock
    return run(f"power_up_q{q}", "high", FAST, stop=max(rise, SOFT_START) + 1.5e-3, release=1.0, q0=q,
               osc_delay=1.5e-3 if late else 50e-6, ldo_start=200e-6 if late else 600e-6,
               vdd=((0, 0), (rise, V10[1])), **slow)


def dip(level: float, length: float, rise: float) -> dict:
    """10 V falls to level in 20 µs at 3 ms, stays for about length, then rises at the rate of 0 to 10 V in
    `rise`. If the driver stops, its length is stretched by less than a clock period, so that 10 V passes VON (3.7 V at
    the high corner) just after a rise of the clock."""
    v, t = V10[1], T_RUN
    rate = v / rise
    back = t + 20e-6 + length
    if level < UCC_VON[0]:
        period = 1 / oscillator(netlist.read(SHEET))[1]
        on = back + (UCC_VON[0] - level) / rate
        back += (T_FF + 20e-9 - on) % period
    up = back + (v - level) / rate
    return run(f"dip_{level}V_{length * 1e6:.0f}us", "high", FAST, stop=up + 1e-3,
               vdd=((0, v), (t, v), (t + 20e-6, level), (back, level), (up, v)))


EVENTS = {
    "stall_q0": lambda rise: stall(0), "stall_q1": lambda rise: stall(1),
    "stall_low": lambda rise: stall(1, "low", SLOW),
    "restart_at_once": lambda rise: restart(0.0), "restart_117us": lambda rise: restart(117e-6),
    "hk_off_1ms": lambda rise: hk_off(1e-3), "hk_off_1ms_low": lambda rise: hk_off(1e-3, "low", SLOW),
    "hk_off_100ms": lambda rise: hk_off(0.1),
    "power_up_early": lambda rise: power_up(0, False, rise),
    "power_up_late": lambda rise: power_up(1, True, rise),
    "dip_0V_100us": lambda rise: dip(0.0, 100e-6, rise),
    "dip_0V_1ms": lambda rise: dip(0.0, 1e-3, rise),
    "dip_3V2_100us": lambda rise: dip(3.2, 100e-6, rise),
    "dip_3V2_1ms": lambda rise: dip(3.2, 1e-3, rise),
}
STOPS = ("stall_q0", "stall_q1", "stall_low", "hk_off_100ms", "dip_0V_100us", "dip_0V_1ms")
RECOVERS = ("hk_off_1ms", "hk_off_1ms_low", "dip_3V2_100us", "dip_3V2_1ms", "restart_at_once", "restart_117us")
FAULTS = ("stall_q0", "stall_q1", "stall_low", "restart_at_once", "restart_117us")
SUPPLY = ("power_up_early", "power_up_late", "dip_0V_100us", "dip_0V_1ms", "dip_3V2_100us", "dip_3V2_1ms")
POWER_UPS = ("power_up_early", "power_up_late")


def cases(events):
    """Each event at each rise time of 10 V. Runs that are shared between tests go to one worker."""
    return pytest.mark.parametrize("event,rise", [
        pytest.param(e, r, id=f"{e}-{r}",
                     marks=pytest.mark.xdist_group(f"housekeeping_supply_{r}" if e in SUPPLY else "housekeeping_stops"))
        for r in RISES for e in events])


def measured(event: str, rise: str) -> dict:
    if event not in SUPPLY:
        check_starts_from_rest(RISES[rise])
    return EVENTS[event](RISES[rise])


@cases(EVENTS)
def test_t2_stays_inside_its_volt_seconds(event, rise):
    m = measured(event, rise)
    assert max(m["flux_hi"], -m["flux_lo"]) <= (fault_limit() if event in FAULTS else flux_limit()), m


@cases(EVENTS)
def test_driver_current_stays_inside_its_pulsed_rating(event, rise):
    m = measured(event, rise)
    assert max(m["ipri_max"], -m["ipri_min"]) <= pulse_limit(), m


@cases(STOPS)
def test_a_stopped_bridge_leaves_both_outputs_low(event, rise):
    m = measured(event, rise)
    assert max(m["outa_late"], m["outb_late"]) <= OUT_LOW, m


@cases(RECOVERS)
def test_rails_recover(event, rise):
    m = measured(event, rise)
    assert m["pos_min"] >= RAIL_MIN and m["neg_min"] >= RAIL_MIN, m


@cases(POWER_UPS)
def test_power_up_keeps_the_bridge_stopped_until_the_supervisor_lets_it_go(event, rise):
    """10 V rising: the driver leaves UVLO while VCLK may still be rising and the oscillator not yet running, with
    either flip-flop state; the supervisor, taken as working (see the top of this file), holds EN low past the end of
    the run, so nothing moves."""
    m = measured(event, rise)
    assert max(m["flux_hi"], -m["flux_lo"]) <= 0.01 * flux_limit(), m
    assert max(m["outa_late"], m["outb_late"]) <= OUT_LOW, m
    assert max(m["ipri_max"], -m["ipri_min"]) <= 1e-3, m


@cases(("hk_off_100ms", "stall_q0", "stall_q1", *POWER_UPS))
def test_stop_leaves_no_charge_to_restart_with(event, rise):
    """2 ms (or 0.5 ms for a stalled clock) after the stop, the blocking capacitor holds almost nothing: a restart
    starts from rest, as at power-up; and power-up itself leaves nothing on it at any of the three rises, while the
    supervisor holds EN low. Reported: the charge left."""
    m = measured(event, rise)
    assert abs(m["block_late"]) <= 0.1, m


@pytest.mark.parametrize("q", (0, 1))
@pytest.mark.xdist_group("housekeeping_supply_10us")
def test_an_unheld_power_up_stays_inside_the_limits(q):
    """If the supervisor failed at a step, though VCLK's rise is inside what it is given for: 10 V rises in 10 µs,
    VCLK at the fastest that test_a_10v_step_cannot_outrun_the_clock_supervisor finds, 21.7 µs/V, the oscillator runs
    as soon as VCLK reaches 2.7 V, and the supervisor holds nothing. The bridge starts at once, inside the same flux
    and current limits as every start."""
    m = run(f"power_up_unheld_q{q}", "high", FAST, stop=T_RUN, release=0.0, q0=q, osc_delay=0.0,
            ldo_start=V_CLK[1] * VCLK_RISE, vdd=((0, 0), (RISES["10us"], V10[1])))
    assert m["outa_late"] > V10[1] / 2, "the bridge runs"
    assert max(m["flux_hi"], -m["flux_lo"]) <= flux_limit(), m
    assert max(m["ipri_max"], -m["ipri_min"]) <= pulse_limit(), m

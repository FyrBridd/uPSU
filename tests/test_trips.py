# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Hardware trips: these must work with the firmware stopped or wrong.

Each test runs twice: on models/trips.inc ("model") and on the drawn trips_input and trips_output sheets
("drawn", which needs KiCad; tests/test_hw_trips_output.py wraps them with the model's ports and a 70 ns link).
Where the drawn case's timing differs, the test says why."""
import pytest

import sim

QUIET = dict(mid="32", out="3.3", thr="4.13", ipri="0", vsw="-32.05", gate="PULSE(0 1 1u 10n 10n 2.5u 5u)",
             sr="PULSE(0 1 3.6u 10n 10n 2.3u 5u)", reset="0")


class Model:
    name = "model"
    quiet = {}
    sr_share = .46
    delay = 0.0

    @staticmethod
    def run(measures, stop, inputs):
        return sim.run("trips_check", None, {**inputs, "measures": measures, "stop": stop}).meas


@pytest.fixture(scope="module", params=["model", pytest.param("drawn", marks=pytest.mark.kicad)])
def circuit(request):
    if request.param == "model":
        return Model()
    import test_hw_trips_output     # imports KiCad's tools, so only here
    return test_hw_trips_output.drawn_circuit()


def trips(circuit, measures, stop="400u", **inputs):
    return circuit.run(measures, stop, {**QUIET, **circuit.quiet, **inputs})


def at(circuit, t: float) -> str:
    """A time in a source, moved by the drawn case's delay from GATE_CMD to the gate drive, for a current that must
    meet the gate's edges as it does in the model."""
    return f"{t + circuit.delay!r}"


def test_normal_operation_passes_both_drives(circuit):
    m = trips(circuit, """
meas tran gate avg v(gate_out) from=100u to=200u
meas tran sr avg v(sr_out) from=100u to=200u
meas tran tripped max v(tripped) from=0 to=400u""", ipri="PULSE(0 6 1u 2.5u 10n 1n 5u)", vsw="PULSE(-32.05 33 1u 10n 10n 2.5u 5u)")
    # drawn: the rectifier's command is moved inside the interlock's dead times (test_hw_trips_output.Drawn)
    assert m["gate"] == pytest.approx(.5, abs=.01) and m["sr"] == pytest.approx(circuit.sr_share, abs=.02)
    assert m["tripped"] < .1


# Each fault ends at 300 us, and the latch must hold. The second value is when the limit is crossed.
FAULTS = {
    "mid_35": (dict(mid="PWL(0 32 200u 32 201u 36 300u 36 301u 30)"), "200.75u"),
    "out_33": (dict(out="PWL(0 30 200u 30 201u 34 300u 34 301u 0)", thr="40"), "200.75u"),
    "out_thr": (dict(out="PWL(0 3.3 200u 3.3 201u 5 300u 5 301u 0)"), "200.49u"),
}


@pytest.mark.parametrize("case", FAULTS)
def test_trip_latches_in_time(circuit, case):
    inputs, crossed = FAULTS[case]
    m = trips(circuit, f"""
meas tran t_gate when v(gate_out)=0.5 fall=last
meas tran t_kill_on when v(kill)=0.5 rise=1
meas tran still_tripped min v(tripped) from=210u to=400u
let t_gate_off=t_gate-{crossed}
let t_kill=t_kill_on-{crossed}
print t_gate_off
print t_kill""", **inputs)
    assert m["t_gate_off"] <= 5e-6 and 0 < m["t_kill"] <= 5e-6 and m["still_tripped"] > .9


def test_lost_threshold_signal_trips(circuit):
    """TRIP_PWM lost at 0.2 ms: KILL rises by 1.2 ms, the limit, and the gate stays off from there (by ruling the gate's
    window starts at the limit; it was 1 ms). Every part at nominal; tests/test_hw_trips_output.py has the drawn sheet
    at its slowest."""
    m = trips(circuit, """
meas tran t_kill_on when v(kill)=0.5 rise=1
meas tran t_gate when v(gate_out)=0.5 fall=last
meas tran gate_end max v(gate_out) from=1.2m to=2m""", thr="PWL(0 4.13 200u 4.13 201u 0)", stop="2m")
    assert 200e-6 < m["t_kill_on"] <= 1.2e-3 and m["gate_end"] < .1  # filter decays from 4.13 to 3.3 V


def test_reset_clears_the_latch(circuit):
    m = trips(circuit, """
meas tran during min v(tripped) from=210u to=250u
meas tran after max v(tripped) from=270u to=400u
meas tran gate avg v(gate_out) from=300u to=400u""",
              mid="PWL(0 32 200u 32 201u 36 220u 36 221u 30)", reset="PULSE(0 1 260u 10n 10n 5u 1)")
    assert m["during"] > .9 and m["after"] < .1 and m["gate"] == pytest.approx(.5, abs=.01)


def test_reset_cannot_hide_a_fault_that_is_still_there(circuit):
    m = trips(circuit, "meas tran tripped min v(tripped) from=270u to=400u",
              mid="PWL(0 32 200u 32 201u 36)", reset="PULSE(0 1 260u 10n 10n 5u 1)")
    assert m["tripped"] > .9


def test_stuck_reset_does_not_disable_the_trips(circuit):
    """The firmware drives reset, so it must not be able to hold the trips off."""
    m = trips(circuit, """
meas tran gate_before avg v(gate_out) from=100u to=200u
meas tran tripped min v(tripped) from=210u to=400u
meas tran gate_after max v(gate_out) from=210u to=400u""",
              out="PWL(0 3.3 200u 3.3 201u 5 300u 5 301u 0)", reset="1")
    assert m["gate_before"] > .4 and m["tripped"] > .9 and m["gate_after"] < .1


# the width of the last gate pulse
WIDTH = """
meas tran t_on when v(gate_out)=0.5 rise=20
meas tran t_off when v(gate_out)=0.5 fall=20
meas tran pulses avg v(gate_out) from=100u to=200u
meas tran tripped max v(tripped) from=0 to=400u
let width=t_off-t_on
print width"""


def test_peak_current_limit(circuit):
    """Each cycle, and not latched."""
    # drawn: the ramp starts with the gate drive, which the link and the logic delay from the command
    ramp = f"PULSE(0 20 {at(circuit, 1e-6)} 4u 10n 1n 5u)"  # 5 A/us
    m = trips(circuit, WIDTH, gate="PULSE(0 1 1u 10n 10n 4u 5u)", ipri=ramp)
    sim.note("peak_current", m["width"] * 5e6)
    assert 8.5 <= m["width"] * 5e6 <= 9.5 and m["pulses"] > .3 and m["tripped"] < .1


def test_turn_on_spike_does_not_end_the_pulse(circuit):
    """The current resistor's inductance adds up to 8 A for the first 100 ns."""
    # drawn: the spike follows the gate drive's edge, as above
    m = trips(circuit, WIDTH, gate="PULSE(0 1 1u 10n 10n 2.5u 5u)",
              ipri=f"PULSE(0 12 {at(circuit, 1.03e-6)} 5n 5n 100n 5u)")
    assert m["width"] == pytest.approx(2.5e-6, abs=.05e-6)


def test_current_already_high_at_turn_on_is_still_stopped(circuit):
    m = trips(circuit, WIDTH, gate="PULSE(0 1 1u 10n 10n 2.5u 5u)", ipri="12")
    assert 150e-9 <= m["width"] <= 300e-9


def test_turn_off_spikes_do_not_end_the_next_pulse(circuit):
    """After the gate falls the current resistor rings: +220 A, then -640 A, for 11 ns."""
    # drawn: the spikes follow the gate drive's edge, as above
    t0 = 3.53e-6 + circuit.delay
    spikes = (f"PWL(0 0 {t0!r} 0 {t0 + 1e-9!r} 220 {t0 + 6e-9!r} 220 {t0 + 7e-9!r} -640 {t0 + 12e-9!r} -640 "
              f"{t0 + 13e-9!r} 0 5u 0 r=0)")  # every 5 us
    m = trips(circuit, WIDTH, gate="PULSE(0 1 1u 10n 10n 2.5u 5u)", ipri=spikes)
    assert m["width"] == pytest.approx(2.5e-6, abs=.05e-6) and m["pulses"] > .3 and m["tripped"] < .1


def test_stuck_gate_gives_one_short_pulse(circuit):
    m = trips(circuit, """
meas tran t_on when v(gate_out)=0.5 rise=1
meas tran t_off when v(gate_out)=0.5 fall=1
meas tran later max v(gate_out) from=20u to=400u
let width=t_off-t_on
print width""", gate="PULSE(0 1 1u 10n 10n 1 2)", sr="0")
    assert m["width"] <= 4.7e-6 and m["later"] < .1


def test_stuck_rectifier_gives_one_short_pulse(circuit):
    m = trips(circuit, """
meas tran t_on when v(sr_out)=0.5 rise=1
meas tran t_off when v(sr_out)=0.5 fall=1
meas tran later max v(sr_out) from=20u to=400u
let width=t_off-t_on
print width""", gate="0", sr="PULSE(0 1 1u 10n 10n 1 2)", vsw="-32.05")
    assert m["width"] <= 5e-6 and m["later"] < .1


def test_rectifier_stops_at_zero_current(circuit):
    """The winding end rises from -50 mV to 0 V as the current falls to zero, 1 us after turn-on."""
    m = trips(circuit, """
meas tran t_on when v(sr_out)=0.5 rise=20
meas tran t_off when v(sr_out)=0.5 fall=20
let width=t_off-t_on
print width""", vsw="PULSE(-32.05 -31.95 4.1u 1u 10n 0.5u 5u)")
    assert .3e-6 <= m["width"] <= 1.2e-6


def test_gate_and_rectifier_never_overlap(circuit):
    m = trips(circuit, """
let both=v(gate_out)*v(sr_out)
meas tran overlap max both from=0 to=400u""", gate="PULSE(0 1 1u 10n 10n 3u 5u)", sr="PULSE(0 1 2u 10n 10n 4.9u 5u)",
              vsw="-32.05")
    assert m["overlap"] < .05

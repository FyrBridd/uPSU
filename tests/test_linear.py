# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""LT3081 model and the linear stage: filter, voltage loop, current loop.

The stage's cases run twice, through the circuit fixture: on simulation/models/linear.inc ("model") and on the
drawn linear sheet in its ports ("drawn", tests/test_hw_linear.py)."""
import pathlib
import re

import pytest

import sim

LOGS = pathlib.Path(__file__).parents[1] / "simulation/ltspice"


class Model:
    """The circuit fixture's model case: the circuits include simulation/models/linear.inc."""
    name = "model"
    params: dict = {}


@pytest.fixture(scope="module", params=["model", pytest.param("drawn", marks=pytest.mark.kicad)])
def circuit(request):
    if request.param == "model":
        return Model()
    import test_hw_linear     # here, so that only the drawn case needs KiCad
    return test_hw_linear.drawn_circuit()


def linear(circuit, measures, load="Rl out 0 1meg", v_set="30", i_set="1.6", mid=None, sense="0", stop="5m",
           step="200n", kill="0"):
    return sim.run("linear_check", None, dict(
        measures=measures, load=load, v_set=v_set, i_set=i_set, mid=mid or f"{float(v_set) + 2}",
        sense=sense, stop=stop, step=step, kill=kill, **circuit.params)).meas


# Resistive up to 0.75 A. With MID fixed, a constant-current load can hold the
# output near 0 V at start, because the LT3081 folds back at a high voltage drop.
STEP = "Rl out 0 40\nIl out 0 PWL(0 0 20m 0 20.001m 0.75)"


def load_step(circuit):
    m = linear(circuit, """
meas tran before avg vout from=19m to=20m
meas tran low min vout from=20m to=21m
meas tran t_back when vout='before-0.015' rise=last
let ls_dev=before-low
let ls_settle=t_back-20m
print ls_dev
print ls_settle
print before""", load=STEP, stop="22m")
    assert m["before"] == pytest.approx(30, abs=5e-3)
    return m


def test_lt3081_matches_datasheet():
    m = sim.run("lt3081_check", None).meas
    assert m["dropout_1a5"] == pytest.approx(1.23, abs=.05)
    assert m["ilim_2v"] == pytest.approx(1.86, rel=.05)  # DD-Pak curve
    assert m["ilim_18v"] == pytest.approx(1.28, rel=.10)
    assert m["ilim_30v"] == pytest.approx(.42, rel=.15)
    assert m["imon_1a5"] == pytest.approx(300e-6, rel=.01)
    assert m["reject_10k_db"] == pytest.approx(55, abs=5)  # 1.5 A curve, 2.2 uF
    assert m["reject_200k_db"] == pytest.approx(18, abs=4)
    # 0.5 to 1.5 A in 1 us. The real part dips less than it rises when the load is
    # removed; the model is symmetrical, so it should fall between the two.
    assert .17 <= m["step_dip"] <= .225  # 2.2 uF
    assert .20 <= m["bare_dip"] <= .35  # no output capacitor: 0.28 down, 0.35 up
    assert m["bare_dip_4us"] == pytest.approx(.08, abs=.03)  # recovering, 3 us after the step ends


@pytest.mark.parametrize("v_set", [0, 5, 30])
def test_output_accuracy(circuit, v_set):
    """No load, so the 8 mA sink alone must hold the output at 0 V."""
    m = linear(circuit, "meas tran vout avg vout from=19m to=20m", v_set=str(v_set), stop="20m")
    assert m["vout"] == pytest.approx(v_set, abs=5e-3)


def test_output_ripple(circuit):
    """50 mV p-p, 200 kHz triangle on MID at 1.5 A."""
    m = linear(circuit, """
meas tran filter_out_pp pp v(xlin.fin) from=19.9m to=20m
meas tran vout_pp pp vout from=19.9m to=20m
meas tran level avg vout from=19.9m to=20m""", load="Rl out 0 20", stop="20m",
               mid="PULSE(31.975 32.025 0 2.5u 2.49u 10n 5u)", step="100n")
    assert m["level"] == pytest.approx(30, abs=5e-3)
    assert m["filter_out_pp"] <= 5e-3 and m["vout_pp"] <= 1e-3


def test_load_step(circuit):
    m = load_step(circuit)
    assert m["ls_dev"] <= .100 and m["ls_settle"] <= 100e-6


def test_ballast_droops_when_sensing_before_it(circuit):
    m = linear(circuit, "meas tran vout avg vout from=19m to=20m", v_set="12", sense="1", load="Il out 0 1.5", stop="20m")
    assert m["vout"] == pytest.approx(12 - .075, abs=5e-3)


@pytest.mark.parametrize("ohms", [.01, 1, 6, 11])
def test_current_limit_is_stable(circuit, ohms):
    """12 V, 1 A limit: settles without oscillation after a kick, from a short up to almost full voltage.
    MID sits 2 V above the output, as the channel controller will keep it."""
    m = linear(circuit, """
meas tran i_settled avg i(Vl) from=35m to=40m
meas tran i_pp pp i(Vl) from=35m to=40m""", v_set="12", i_set="1.008", load=f"Vl out lo 0\nRl lo 0 {ohms}\nIkick out 0 PULSE(0 0.1 30m 1u 1u 10u)",
               mid=f"{max(ohms, .05) + 2.5}", stop="40m")
    assert m["i_settled"] == pytest.approx(1.0, rel=.02) and m["i_pp"] <= .02


def test_current_limit_holds_while_charging_a_capacitor(circuit):
    """1000 uF rising at about 1 V/ms. The loop must keep up with the moving output."""
    m = linear(circuit, "meas tran i_charge avg i(Vl) from=3m to=5m", v_set="24", i_set="1.008", stop="5m",
               mid="PWL(0 3.5 20m 23.5)", load="Vl out lo 0\nCl lo c 1000u ic=0\nRc c 0 50m")
    assert m["i_charge"] == pytest.approx(1.0, rel=.10)


def test_release_from_current_limit_does_not_overshoot(circuit):
    """Overloaded at 12 V, then the load is removed."""
    m = linear(circuit, """
meas tran peak max vout from=20m to=40m
meas tran final avg vout from=39m to=40m""", v_set="12", i_set="1.008",
               load="Bl out 0 I=V(out)/(time<20m ? 6 : 1000)", stop="40m")
    assert m["final"] == pytest.approx(12, abs=5e-3) and m["peak"] <= 12.25


@pytest.mark.parametrize("kill", ["0", "1"])
def test_external_voltage_does_not_overstress_the_set_pin(circuit, kill):
    """30 V held on the output with the channel off, as with a battery. The LT3081
    allows 25 mA in SET, and 10 V between SET and OUT."""
    m = linear(circuit, """
meas tran i_battery find i(Vb) at=5m
meas tran v_set find v(xlin.spin) at=5m""", v_set="0", i_set="0.008", mid="0.01", kill=kill, load="Vb b 0 30\nRb b out 0.1")
    diode_and_resistor = 30 - m["v_set"]
    assert diode_and_resistor <= 10
    assert (diode_and_resistor - .6) / 400 <= .025
    assert -m["i_battery"] <= .030  # 8 mA sink, 15 mA through SET, 3 mA clamp, divider


@pytest.mark.parametrize("ohms", ["1k", "1meg"])
def test_light_load_does_not_hunt(circuit, ohms):
    """The LT3081 cannot sink current, so after an overshoot OUT drifts down slowly. The
    voltage loop must not wind up meanwhile. Here a short is removed at 1 ms."""
    m = linear(circuit, """
meas tran peak max vout from=1m to=12m
meas tran high max vout from=3.5m to=12m
meas tran low min vout from=3.5m to=12m""", v_set="5", i_set="1.508", stop="12m", load=f"""Rl out 0 {ohms}
Vg g 0 PULSE(0 1 0.5m 1u 1u 0.5m)
Sh out 0 g 0 short
.model short sw vt=0.5 vh=0.1 ron=0.1 roff=1e9""")
    assert m["peak"] <= 5.25 and m["low"] >= 4.99 and m["high"] <= 5.01


# Which LTspice log, measurement and case each result comes from
LTSPICE = {"dropout": ("linear_ref", "dropout", 2), "isc": ("linear_ref", "isc", 3), "step": ("lt3081_check", "step_dip", None)}

# Typical values from the LT3081 datasheet: dropout at 1.5 A; current limit with 30 V
# across the part; 0.5 to 1.5 A step with 2.2 uF, the mean of the 0.17 V dip and the
# 0.22 V rise, because our model is symmetrical.
DATASHEET = {"dropout": 1.23, "isc": .42, "step": .195}


def read_log(text, name, case=None):
    """LTspice writes one line for each measurement, or a table if the run was stepped."""
    if case is None:
        found = re.search(rf"^{name}: .*=(\S+)", text, re.M | re.I)
        assert found, f"{name} is not in the log"
        return float(found[1])
    table = re.search(rf"^Measurement: {name}\s*\n.*\n((?:\s*\d+\s.*\n?)+)", text, re.M | re.I)
    assert table, f"{name} is not in the log"
    rows = {int(r.split()[0]): r.split()[1] for r in table[1].splitlines() if r.strip()}
    return float(rows[case])


def log_text(path):
    raw = path.read_bytes()
    return raw.decode("utf-16" if raw[:2] == b"\xff\xfe" else "latin-1")


def test_logs_hold_no_folder_paths():
    """LTspice writes the full path of each file, which can name a person or an employer."""
    for log in LOGS.glob("*.log"):
        assert ":\\" not in log_text(log), log.name


def test_read_log():
    text = """
Measurement: dropout
  step\tV(fin)-V(ro)\tat
     1\tfailed\t0
     2\t0.5\t0.0199

Measurement: isc
  step\tAVG(i(bload))\tFROM\tTO
     1\t1.5\t0.021\t0.0215
     3\t0.43\t0.021\t0.0215

step_dip: before4-low4=0.0397
"""
    assert read_log(text, "dropout", 2) == .5 and read_log(text, "isc", 3) == .43 and read_log(text, "step_dip") == .0397


def ours(circuit, name):
    if name != "isc":
        return sim.run("lt3081_check", None).meas[{"dropout": "dropout_1a5", "step": "step_dip"}[name]]
    return linear(circuit, "meas tran isc avg i(Vl) from=21m to=21.5m", v_set="30", i_set="2", mid="32", stop="21.6m",
                  load="Vl out lo 0\nVr r 0 PWL(0 0 20m 0 20.001m 1)\nBl lo 0 I=V(lo)*V(r)*100")["isc"]


@pytest.mark.parametrize("name", LTSPICE)
def test_matches_reference(circuit, name):
    """The specification takes LTspice as the reference, and the datasheet where the two
    disagree. They disagree on all three: LTspice's LT3081 is idealised, with 0.54 V of
    dropout, no foldback, and the same 40 mV dip with or without an output capacitor."""
    log, measurement, case = LTSPICE[name]
    want = read_log(log_text(LOGS / f"{log}.log"), measurement, case)
    if want != pytest.approx(DATASHEET[name], rel=.10):
        want = DATASHEET[name]
    got = ours(circuit, name)
    sim.note("ratio", got / want)
    assert got == pytest.approx(want, rel=.10)


def rails_lost(circuit, **kw):
    return sim.run("rails_lost", None, {"failsafe": 1, "iq": "5m", "vt": -1.4, "kill": 5, **kw, **circuit.params}).meas


@pytest.mark.parametrize("failsafe,ok", [(1, True), (0, False)])
def test_output_stays_off_when_the_isolated_rails_are_lost(circuit, failsafe, ok):
    """MID holds 32 V in 300 uF and nothing is connected to the output. The LT3081 passes its
    worst-case 5 mA. Without the fail-safe load the output would rise, so the test checks that too.
    ASSUMED: KILL comes up as the rails go and stays up, which a housekeeping stop does not guarantee
    (tests/test_hw_linear.py::test_output_stays_below_1v_with_rails_lost)."""
    m = rails_lost(circuit, failsafe=failsafe)
    assert (m["vout_pk"] < 1.0) == ok
    assert m["set_pk"] < .3  # the kill transistor holds SET; the dead amplifiers are open


@pytest.mark.parametrize("vt", [-2.1, -1.4, -1.0])
def test_fail_safe_load_over_the_threshold_range(circuit, vt):
    assert rails_lost(circuit, vt=vt)["vout_pk"] < 1.0


def test_kill_transistor_is_what_holds_set_when_the_rails_are_lost(circuit):
    """The dead amplifiers are open, so the LT3081's 50 uA reference raises SET unless kill holds it. On the drawn
    sheet a second depletion MOSFET, its gate on -5V, pulls SET back down once -5V has gone (design section 12), but
    until then SET still rises without kill."""
    m = rails_lost(circuit, kill=0)
    if circuit.name == "drawn":
        assert m["set_pk"] > .3 and m["set_end"] < .01 and m["vout_end"] < 1.0
    else:
        assert m["set_pk"] > 10 and m["vout_pk"] > 1.0


@pytest.mark.parametrize("vt", [-2.1, -1.4, -1.0])
def test_fail_safe_load_draws_nothing_with_the_rails_present(circuit, vt):
    m = sim.run("failsafe_leak", None, dict(vt=vt, **circuit.params)).meas
    assert m["ifs_max"] <= 100e-6

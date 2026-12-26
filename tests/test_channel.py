# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""One whole channel in normal use: source, flyback, trips, linear stage and C code."""
import numpy as np
import pytest

import sim
from known_open import KnownOpen, keep

CH_ON, CH_FAULT = 2, 3
READY = 24  # ms: 5 ms for the threshold, then 30 V rises


def channel(script, stop_ms, load, measures, vin=20, ilim=3, supply=None, watts=None):
    """script times are in ms. MID starts empty."""
    return sim.run("channel", "shim", dict(
        vin=vin, supply=supply or f"Xsrc in 0 source v={vin} ilim={ilim}", watts=watts or vin * ilim,
        load=load, stop=f"{stop_ms}m", measures=measures), [f"{t}m:{c}" for t, c in script], timeout_s=3600)


def start(v, i):
    return [(0, f"set={v}/{i}"), (0, "on")]


def tripped(r):
    return bool(np.any(r.log["state"] == CH_FAULT))


def switch(name, ohms, control):
    """A resistor that a 0/1 V source connects from the output to ground."""
    return f"V{name} g{name} 0 {control}\nS{name} lx 0 g{name} 0 sw{name}\n.model sw{name} sw vt=0.5 vh=0.1 ron={ohms} roff=1e8\n"


@pytest.mark.parametrize("v,i,amps,ready", [
    (5, 1.5, .136, 125),
    pytest.param(5, 3, .319, 60, marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "known open: with R102 in the model the firmware's input hold acts after the load step, "
        "MID sags and the output setting follows it down; firmware plan"))),
    (9, 3, .649, 36), (15, 3, 1.11, READY), (20, 3, 1.5, READY)])
def test_full_voltage_from_every_source(v, i, amps, ready):
    """The load takes 90% of the available current once 30 V is reached. A weak
    source needs longer (ready, ms) to charge MID to 32 V."""
    r = channel(start(30, 1.5), ready + 12, switch("load", 30 / (.9 * amps), f"PWL(0 0 {ready}m 0 {ready}.1m 1)"), f"""
meas tran before avg v(out) from={ready - 1}m to={ready}m
meas tran vout avg v(out) from={ready + 10}m to={ready + 12}m
meas tran vin_min min v(vin)
meas tran t_on when v(out)=29.9 rise=1
meas tran i_load avg i(vout) from={ready + 10}m to={ready + 12}m""", vin=v, ilim=i)
    assert r.meas["before"] == pytest.approx(30, abs=.05)
    assert r.meas["vout"] == pytest.approx(30, abs=.05)
    assert r.meas["i_load"] == pytest.approx(.9 * amps, rel=.01)
    assert r.meas["vin_min"] >= 4.5 * v / 5 and not tripped(r)


CABLE_RECORDED = 1.880      # V on the output 12 to 15 ms after the load arrives, as it falls after the fault. Simulated
CABLE_OPEN = ("known open: at T1's 0.43 µH, its highest modelled leakage, the firmware's low-input shutdown (4.3 V, read "
              "from the winding) acts within 0.4 ms of the load arriving, and the output falls. The input itself stays "
              "above 4.47 V; the reading is about 0.2 V lower. A small part of that, 0.15% (7 mV), is that the "
              "co-simulation's firmware corrects it for 0.4 µH (simulation/cosim/shim.c); the case is so near that with "
              "0.43 there it passed, in one trial run. Marginal: in trial runs that no test holds, one of three "
              "ADC noise seeds passed, and at 0.40 µH both seeds tried did; firmware plan")


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=CABLE_OPEN)
def test_full_voltage_through_a_long_cable():
    """5 V, 1.5 A through 0.25 Ohm. The input should sit near 4.6 V at full power."""
    r = channel(start(30, 1.5), 140, switch("load", 30 / (.9 * .136), "PWL(0 0 125m 0 125.1m 1)"), """
meas tran vout avg v(out) from=137m to=140m
meas tran vin_end avg v(vin) from=137m to=140m
meas tran vin_min min v(vin)""", vin=5, ilim=1.5, supply="Xsrc s 0 source v=5 ilim=1.6\nRcable s in 0.25")
    assert r.meas["vin_min"] >= 4.3
    figures = f"output {r.meas['vout']:.3f} V, input {r.meas['vin_end']:.3f} V at the end, {r.meas['vin_min']:.3f} V at " \
              f"the least; fault: {tripped(r)}"
    keep(r.meas["vout"], CABLE_RECORDED, .05, figures)
    # 95% of 5 V
    if not (r.meas["vin_end"] < 4.75 and r.meas["vout"] == pytest.approx(30, abs=.05)) or tripped(r):
        raise KnownOpen(figures)


def test_load_step():
    """30 V, 0.75 to 1.5 A, and back 1.5 ms later."""
    t = READY
    m = channel(start(30, 1.6), t + 3, "Rl lx 0 40\n" + switch("step", 40, f"PWL(0 0 {t}m 0 {t}.001m 1 {t + 1}.5m 1 {t + 1}.501m 0)"), f"""
meas tran before avg v(out) from={t - 1}m to={t}m
meas tran low min v(out) from={t}m to={t + 1}.5m
meas tran high max v(out) from={t}m to={t + 1}.5m
meas tran release_high max v(out) from={t + 1}.5m to={t + 3}m
let off=abs(vo-before)
meas tran t_back when off=0.015 fall=last from={t}m to={t + 1}.5m
let dev=max(before-low,high-before)
let dev_release=release_high-before
let t_15mv=t_back-{t}m
print dev
print dev_release
print t_15mv""").meas
    assert m["before"] == pytest.approx(30, abs=.01)
    assert m["dev"] <= .100 and 0 < m["t_15mv"] <= 100e-6
    assert m["dev_release"] <= .100


def test_fall_time():
    """30 to 0.5 V with no load."""
    t = READY
    r = channel([*start(30, 1.5), (t, "set=0.5/1.5")], t + 160, "Rl lx 0 1meg", f"""
meas tran t_half when v(out)=0.52 fall=1
meas tran end avg v(out) from={t + 155}m to={t + 160}m
meas tran vin_pk max v(vin) from={t}m to={t + 160}m
let t_fall=t_half-{t}m
print t_fall""")
    assert r.meas["t_fall"] <= .150 and r.meas["end"] == pytest.approx(.5, abs=.02)
    assert r.meas["vin_pk"] <= 20.5 and not tripped(r)


@pytest.mark.parametrize("amps", [1.0, 1.5])
def test_short_circuit(amps):
    """10 mOhm across a 30 V output for 20 ms, then removed."""
    t = READY
    r = channel(start(30, amps), t + 60, "Rl lx 0 1k\n" + switch("short", .01, f"PWL(0 0 {t}m 0 {t}.001m 1 {t + 20}m 1 {t + 20}.001m 0)"), f"""
meas tran i_settled avg i(vout) from={t + 15}m to={t + 19}m
meas tran vout_after avg v(out) from={t + 55}m to={t + 60}m
meas tran vout_pk max v(out) from={t + 20}m to={t + 60}m
meas tran vmid_pk max v(xch.mid)""")
    assert r.meas["i_settled"] == pytest.approx(amps, rel=.05)
    assert r.meas["vout_after"] == pytest.approx(30, abs=.05) and r.meas["vout_pk"] <= 30.3
    assert r.meas["vmid_pk"] < 35 and not tripped(r)


def test_source_overload():
    """30 V, 1.5 A requested into 20 Ohm from 5 V, 1.5 A: the current limit drops, not the input."""
    m = channel(start(30, 1.5), 40, "Rl lx 0 20", """
meas tran vin_min min v(vin)
meas tran iin_avg avg i(viin) from=35m to=40m
meas tran i_load avg i(vout) from=35m to=40m""", vin=5, ilim=1.5).meas
    assert m["vin_min"] >= 4.5 and m["iin_avg"] <= 1.5
    assert m["i_load"] == pytest.approx(.136, abs=.01)


def test_low_input_shutdown():
    """The input falls from 5 to 4 V at full available load."""
    t = READY
    r = channel(start(5, 1.5), t + 14, "Rl lx 0 6", f"""
meas tran t_low when v(vin)=4.2 fall=1
meas tran gate_after max v(xch.gatep) from={t + 12}m to={t + 14}m""",
                vin=5, ilim=3, supply=f"Vsrc s 0 PWL(0 5 {t}m 5 {t + 10}m 4)\nRsrc s in 30m")
    after = r.log["t"] > r.meas["t_low"] + 200e-6
    assert r.meas["gate_after"] < .1 and np.all(r.log["duty"][after] == 0)
    assert np.any(r.log["duty"][r.log["t"] > t * 1e-3] > 0)  # it was running before


def prebias(script):
    """12 V behind 10 Ohm is connected before the output turns on. vout reads current out of the channel."""
    r = channel(script, 25, "Rb lx b 10\nVb b 0 12", """
meas tran i_off min i(vout) from=3m to=5m
meas tran i_after min i(vout) from=6m to=25m
meas tran vout avg v(out) from=20m to=25m""")
    assert r.meas["i_off"] >= -.020  # the 8 mA sink, and 6 mA through the LT3081's SET pin
    return r


def test_prebiased_output():
    """Turning on does not pull the battery down."""
    r = prebias(start(15, 1.5))
    assert r.meas["i_after"] >= -.012 and not tripped(r)
    assert r.meas["vout"] == pytest.approx(15, abs=.05)


def test_prebias_above_threshold_refuses_start():
    """Even after a higher setting, which the threshold would otherwise stay at."""
    r = prebias([(0, "set=24/1.5"), (1, "set=5/1.5"), (1, "on")])
    assert np.all(r.log["duty"] == 0) and r.log["state"][-1] == CH_FAULT
    assert r.meas["i_after"] >= -.020


def test_setting_changed_mid_ramp():
    """5 V, then 30 V, then 12 V while still rising."""
    r = channel([*start(5, 1.5), (12, "set=30/1.5"), (21, "set=12/1.5")], 60, "Rl lx 0 100", """
meas tran high max v(out) from=12m to=25m
meas tran vout avg v(out) from=55m to=60m
meas tran low min v(out) from=25m to=60m""")
    assert r.meas["high"] > 13  # the change came after 12 V was passed
    assert r.meas["vout"] == pytest.approx(12, abs=.05) and r.meas["low"] >= 11.7 and not tripped(r)


def test_large_load_capacitor():
    """1000 uF, 24 V, 1 A limit."""
    r = channel(start(24, 1.0), 50, "Cl lx cl 1000u ic=0\nRc cl 0 50m", """
meas tran i_charge avg i(vout) from=15m to=25m
meas tran peak max v(out)
meas tran vout avg v(out) from=45m to=50m""")
    assert r.meas["i_charge"] == pytest.approx(1.0, rel=.10)  # the loop lags a moving output a little
    assert r.meas["peak"] <= 24.25 and r.meas["vout"] == pytest.approx(24, abs=.05) and not tripped(r)

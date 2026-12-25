# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Closed-loop MID regulation with the real control code."""
import math

import numpy as np
import pytest

import sim
from ctrl import budget_current
from test_hw_carrier import BULK_Z_MAX, HYBRID_TOL, PAIR_L, PIN_R, SIGNALS

SOURCE_W = {4.5: 7.5, 9: 27, 20: 60, 28: 140}
I_MIN = .008
CORNERS = [(vin, vout, load) for vin in (4.5, 9, 20, 28) for vout in (0, 5, 12, 24, 30) for load in ("min", "max")]

# The test carrier's bulk capacitor and its series resistor (hardware/carrier/draw/carrier.py: C1101, UHE1J221MPD,
# 220 µF ±20 %, at most 0.20 Ohm; R1101, 0.18 Ohm ±5 %). tests/test_hw_supplies.py checks them against the sheet.
CARRIER_BULK, CARRIER_DAMPING, CARRIER_DAMPING_TOL = 220e-6, 0.18, 0.05
CARRIER_CORNERS = {"small": (-1, 0.0), "large": (1, BULK_Z_MAX)}    # (way of the tolerances, the capacitor's own Ohm)


def carrier_input(corner: str) -> str:
    """power.inc's input network for the module on its test carrier: no filter inductor; the bulk capacitor and its
    resistor on the carrier; J101's pins at their largest resistance, four of VIN and six of GNDP, and their loop."""
    way, esr = CARRIER_CORNERS[corner]
    power, ground = len(SIGNALS["inlet"]["VIN"]), len(SIGNALS["inlet"]["GNDP"])
    values = {"mcin0": CARRIER_BULK * (1 + way * HYBRID_TOL) / 1.97e-6,     # a multiple of the model's capacitor
              "rin0": CARRIER_DAMPING * (1 + way * CARRIER_DAMPING_TOL) + esr,
              "r102": PIN_R / power, "rl101": PIN_R / ground, "ll101": PAIR_L / power, "cin1": 1e-12}
    return " ".join(f"{k}={v:.6g}" for k, v in values.items())


def load_current(vin, vout, load):
    if load == "min":
        return I_MIN
    return budget_current(SOURCE_W[vin], 1.5, .82 if vin < 9 else .87, 2.0, vout, 1.5)


def on_time(vin, vmid, iload):
    """Steady on-time in discontinuous conduction."""
    return math.sqrt(2 * 55.6e-6 * iload / (vmid * 5e-6)) * vmid / (vin * 1.6667) * 5e-6


def skips_pulses(vin, vout, load):
    return load == "min" and on_time(vin, vout + 2, I_MIN) < 100e-9


def closed(vin, mid0, script, iload="0.008", stop="10m", measures="", **params):
    return sim.run("flyback_closed", "shim", {
        "vin": vin, "mid0": mid0, "iload": iload, "stop": stop, "measures": measures,
        "cmid": "300u", "mid_lo": 0, "mid_fs": 40, "network": "", **params}, script)


def phase_margin(vin, vout, load, c_scale=1.0, network=""):
    """Reads MID over a 4 V range instead of 40 V. The response at light load is
    smaller than one step of the real converter, so its noise would hide it."""
    i, mid = load_current(vin, vout, load), vout + 2
    freqs = [150, 300, 500, 900, 1600] if load == "min" else [250, 500, 1000, 1500, 2000, 3000, 5000]
    if (vin, vout, load) == (4.5, 30, "max"):  # losses flatten the gain here, so it crosses lower
        freqs = [60, 120] + freqs
    if (vin, vout, load) == (4.5, 24, "min"):  # the converter's own gain is lower here
        freqs = [75] + freqs
    script = [f"0:mid={mid}"] + [f"6m:loopgain={f}" for f in freqs]
    ms = 6 + 2.5 + max(4, 2e3 / freqs[0])
    r = closed(vin, mid, script, iload=i, stop=f"{ms:.1f}m", cmid=f"{300 * c_scale:.0f}u", mid_lo=mid - 2, mid_fs=4,
               network=network)
    done = np.flatnonzero(np.diff(r.log["lg_freq"], prepend=0))
    f, g, p = (r.log[k][done] for k in ("lg_freq", "lg_gain", "lg_phase"))
    assert len(f) == len(freqs), "loop gain measurement did not finish"
    db, phase = 20 * np.log10(g), np.unwrap(p, period=360)
    phase -= 360 * round((phase[0] + 90) / 360)
    # the gain falls with frequency; if a reading rises, it was lost in the converter's noise
    assert np.all(np.diff(db) < 1.5), f"unreliable loop gain: {list(zip(f.round(), db.round(1)))}"
    crossings = np.flatnonzero((db[:-1] > 0) & (db[1:] <= 0))
    assert len(crossings), f"no crossover: {list(zip(f.round(), db.round(1)))}"
    k = crossings[-1]
    x = db[k] / (db[k] - db[k + 1])
    sim.note("crossover_hz", f[k] * (f[k + 1] / f[k]) ** x)
    margin = 180 + phase[k] + x * (phase[k + 1] - phase[k])
    sim.note("phase_margin", margin)
    return margin


@pytest.mark.parametrize("vin,vout,load", [c for c in CORNERS if not skips_pulses(*c)])
def test_phase_margin(vin, vout, load):
    assert phase_margin(vin, vout, load) >= 45


@pytest.mark.parametrize("vin,vout,load", [c for c in CORNERS if skips_pulses(*c)])
def test_pulse_skipping_regulates(vin, vout, load):
    mid = vout + 2
    m = closed(vin, mid, [f"0:mid={mid}"], stop="20m", measures="""
meas tran avg avg vm from=10m to=20m
meas tran ripple pp vm from=10m to=20m""").meas
    assert m["avg"] == pytest.approx(mid, abs=.05)
    assert m["ripple"] <= .050


@pytest.mark.parametrize("c_scale", [.77, 1.32])
def test_phase_margin_with_capacitor_tolerance(c_scale):
    """28 V in, 5 V out, full load: the lowest result in the paper check."""
    assert phase_margin(28, 5, "max", c_scale) >= 45


@pytest.mark.parametrize("corner", CARRIER_CORNERS)
@pytest.mark.parametrize("vin,vout,load", [c for c in CORNERS if c[0] == min(SOURCE_W) and c[2] == "max"])
def test_carrier_input_is_stable(vin, vout, load, corner):
    """The lowest input, where the flyback's input resistance is lowest, with the module on its test carrier: the margin
    of test_phase_margin, at each output's largest load, with the carrier's bulk branch at both ends of its tolerances.
    (At the least load the network moves a margin by about 1 degree at most, and all are over 80.)"""
    assert not skips_pulses(vin, vout, load)
    assert phase_margin(vin, vout, load, network=carrier_input(corner)) >= 45


def test_mid_droop():
    m = closed(20, 32, ["0:mid=32"], iload="PWL(0 0.75 8m 0.75 8.001m 1.5)", stop="12m", measures="""
meas tran before avg vm from=7m to=8m
meas tran low min vm from=8m to=12m
let droop=before-low
print droop""").meas
    assert m["droop"] <= .25


def test_soft_start():
    m = closed(20, 0, ["0:mid=32"], stop="40m", measures="""
meas tran peak max vm from=0 to=40m
meas tran low min vm from=10m to=40m
meas tran final avg vm from=38m to=40m
meas tran ipri_pk max i(v.xpow.vpri) from=0 to=40m""").meas
    assert m["final"] == pytest.approx(32, abs=.1)
    assert m["peak"] <= 32.5 and m["low"] >= 31.5
    assert m["ipri_pk"] <= 9.0


def test_downward_step_does_not_lift_input():
    m = closed(20, 32, ["0:mid=32", "5m:mid=2.5"], stop="70m", measures="""
meas tran v_before avg v(vin) from=4m to=5m
meas tran v_peak max v(vin) from=5m to=70m
meas tran final avg vm from=68m to=70m
let vin_rise=v_peak-v_before
print vin_rise""").meas
    assert m["final"] == pytest.approx(2.5, abs=.1)
    assert m["vin_rise"] <= .5

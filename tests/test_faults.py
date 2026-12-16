# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Firmware and drive faults. The hardware trips must protect the load and the supply."""
import numpy as np
import pytest

from test_channel import READY, channel, start, switch, tripped

pytestmark = pytest.mark.sim


# 1.43 A at 30 V, connected once the output is up
LOAD_ON = f"0 0 {READY - 4}m 0 {READY - 3.9}m 1"
FULL_LOAD = switch("load", 21, f"PWL({LOAD_ON})")


def fault(commands, v=30, at=READY, stop=5, then=(), load=FULL_LOAD, measures=""):
    """Runs at v and 1.5 A, gives the fault commands at a time in ms, then runs for stop more ms."""
    script = [*start(v, 1.5), *((at, c) for c in commands.split()), *((at + 4, c) for c in then)]
    return channel(script, at + stop, load, f"""
meas tran before avg v(out) from={at - 1}m to={at}m
meas tran vout_pk max v(out) from={at}m to={at + stop}m
meas tran vout_end avg v(out) from={at + stop - .5}m to={at + stop}m
meas tran vmid_pk max v(xch.mid) from={at}m to={at + stop}m
meas tran ipri_pk max v(xch.ipri) from={at}m to={at + stop}m
meas tran isr_rev max i(v.xch.xpow.vsr) from={at}m to={at + stop}m
meas tran vds_pk max v(xch.xpow.drain) from={at}m to={at + stop}m
{measures}""")


def test_firmware_forces_wrong_voltage():
    """3.3 V set, so the threshold is 4.13 V. The firmware then asks for 30 V."""
    r = fault("force=30", v=3.3, at=10, load="Rl lx 0 10")
    assert r.meas["before"] == pytest.approx(3.3, abs=.05)
    assert 4.0 <= r.meas["vout_pk"] <= 4.63  # it did try
    assert r.meas["vout_end"] < .5 and tripped(r)


def test_wrong_voltage_with_the_trip_reset_held():
    """The firmware also holds its trip reset output high."""
    r = fault("reset_high force=30", v=3.3, at=10, load="Rl lx 0 10")
    assert 4.0 <= r.meas["vout_pk"] <= 4.63 and r.meas["vout_end"] < .5


def test_firmware_freezes_then_load_removed():
    """Full load, and the duty stays as it was when the load goes."""
    t = READY + 1
    r = fault("freeze", stop=12, load=switch("load", 21, f"PWL({LOAD_ON} {t}m 1 {t}.001m 0)") + "Rl lx 0 2k")
    assert r.meas["before"] == pytest.approx(30, abs=.05)
    assert 34 <= r.meas["vmid_pk"] <= 36 and r.meas["vout_pk"] <= 33.5


@pytest.mark.parametrize("command", ["gate_high", "sr_high"])
def test_stuck_drive(command):
    """The firmware stops at full load with one drive high."""
    r = fault("freeze " + command)
    assert r.meas["before"] == pytest.approx(30, abs=.05)
    assert r.meas["ipri_pk"] <= 10 and r.meas["isr_rev"] <= 1 and r.meas["vds_pk"] <= 80


def test_threshold_signal_lost():
    r = fault("thr_stop", v=5, at=10, stop=15, load="Rl lx 0 10")
    assert r.meas["before"] == pytest.approx(5, abs=.05)
    assert r.meas["vout_end"] < .5 and tripped(r)


def test_trip_clears_and_restarts():
    r = fault("force=30", v=3.3, at=10, stop=16, load="Rl lx 0 10", then=["clear", "set=3.3/1.5", "on"])
    assert tripped(r) and r.meas["vout_end"] == pytest.approx(3.3, abs=.05)

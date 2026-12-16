# SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Two channels in parallel at 12 V, with the sharing trim."""
import re

import pytest

import sim
from test_channel import CH_FAULT, switch


def joint_controller():
    """channel.inc without its controller, and one controller wired to both channels."""
    text = (sim.MODELS / "channel.inc").read_text()
    actl = re.search(r"^Actl \[(.*?)\][\s+]*\[(.*?)\] null chmodel\n", text, re.M | re.S)
    def both(pins):
        names = pins.replace("+", " ").split()
        return "\n".join("+ " + " ".join(f"xch{n}.xctl.{pin}" for pin in names) for n in (1, 2))
    joint = f"Actl [\n{both(actl[1])}\n+ ] [\n{both(actl[2])}\n+ ] null chmodel"
    return dict(channel=text.replace(actl[0], ""), controller=joint)


def parallel(commands, stop_ms, load, measures):
    script = ["0m:set=12/1.6", "0m:on", "0m:ch2.set=12/1.6", "0m:ch2.on", *commands]
    return sim.run("parallel", "shim", dict(**joint_controller(), load=load, stop=f"{stop_ms}m", measures=measures), script, timeout_s=10000)


def test_parallel_load_step():
    """1.5 to 3 A in total. The trim moves 5 mV every 10 ms, so it needs
    most of the 100 ms to balance the currents."""
    t, end = 25, 125
    m = parallel([], end, "Rl lx 0 8\n" + switch("step", 8, f"PWL(0 0 {t}m 0 {t}.001m 1)"), f"""
meas tran before avg v(term) from={t - 1}m to={t}m
meas tran low min v(term) from={t}m to={end}m
meas tran high max v(term) from={t}m to={end}m
meas tran after avg v(term) from={end - 2}m to={end}m
meas tran i1 avg i(vout1) from={end - 2}m to={end}m
meas tran i2 avg i(vout2) from={end - 2}m to={end}m""").meas
    assert m["i1"] + m["i2"] == pytest.approx(3, rel=.02)
    deviation, imbalance = max(m["before"] - m["low"], m["high"] - m["before"]), abs(m["i1"] - m["i2"])
    sim.note("deviation", deviation)
    sim.note("imbalance", imbalance)
    assert deviation <= .200
    assert m["after"] == pytest.approx(12, abs=.030)
    assert imbalance <= .200  # each within 100 mA of an equal share


def test_parallel_one_channel_trips():
    """Channel 2 loses its threshold signal and trips. Channel 1 turns off too."""
    r = parallel(["15m:ch2.thr_stop"], 30, "Rl lx 0 8", """
meas tran before avg v(term) from=14m to=15m
meas tran vout_end avg v(term) from=29m to=30m""")
    assert r.meas["before"] == pytest.approx(12, abs=.1)
    assert r.meas["vout_end"] < .5 and r.log["state"][-1] != CH_FAULT

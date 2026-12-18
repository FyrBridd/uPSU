# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bleed's time limiter on the flyback sheet, simulated through spice.subckt from the drawn netlist.

The whole sheet runs, with MID held at 32 V by a source and the flyback stopped (its drivers' inputs low and
the T1 link open, as drawn). BLEED_CMD is the controller's request, 0 or 3V3. The bleed is on while the source
feeds 47 Ohm, 0.68 A; it is taken as on above 0.34 A.

Two corners take every tolerance the way that makes the pulse shortest or longest: the timer's resistor (1%,
±200 ppm/K over 65 K, so ±2.3%) and capacitors (5%, C0G ±30 ppm/K: ±5.2%), the threshold divider's three
resistors (±2.3% each), the comparator's offset (±4 mV over temperature, TI SBOS561C p. 5), 3V3 at either end
of its range and the request 20 mV below 3V3 on the long side
(the controller's output feeding R414's 0.33 mA: STM32G474, VOH at least VDD - 0.4 V at 8 mA, 50 Ohm, DS12288).
The comparators' input bias (at most 5 nA over temperature, p. 5) is not modelled: through 8.2 MOhm it moves
the timer's end point by 41 mV of 3.25 V, 1.3% on the pulse (sum in hardware/channel/draw/flyback.py).
"""
import re

import pytest

import netlist
import sim
import spice
from test_hw_flyback import SHEET
from test_hw_input import other

pytestmark = pytest.mark.xdist_group("flyback_bleed")

PORTS = ["VIN", "GNDP", "10V", "GATE_DRV", "ISENSE", "RECT_DRV", "VSW", "MID", "MID_F", "+9V3", "+5V", "3V3", "COM",
         "BLEED_CMD"]
ON = 0.34                   # A: half the bleed current
PULSE = (0.150, 0.250)      # s, one pulse (brief)
REST = 1.0                  # s at least between pulses (brief)
SHORT_REQUEST = 0.126       # s: a request this long is served whole (brief)
START = 0.1                 # s: requests start here

R_TOL, C_TOL, VOS = 0.023, 0.052, 4e-3
CORNERS = {
    # timer R and C, divider (to 3V3, to COM, feedback), offset, 3V3, request below 3V3
    "short": dict(timer=-1, upper=+1, lower=-1, feedback=+1, vos=+VOS, v3=3.377, drop=0.0),
    "long": dict(timer=+1, upper=-1, lower=+1, feedback=-1, vos=-VOS, v3=3.248, drop=0.020),
}


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def limiter(nl) -> dict:
    """The limiter's parts, found by their wiring: the comparator on 3V3 (the timer's) and its resistors."""
    timer_cmp = [u for u in nl.parts.values() if u.mpn.startswith("TLV3201") and nl.on(u, "VCC") == nl.name("3V3")]
    assert len(timer_cmp) == 1
    u = timer_cmp[0]
    plus, out = nl.on(u, "IN+"), nl.on(u, "OUT")
    res = lambda a, b: [p for p in nl.between(a, b) if p.ref.startswith("R")]
    # the timer: the resistor from BLEED_CMD to a node with capacitors to COM
    (timer_r,) = [p for p in nl.parts.values() if p.ref.startswith("R") and nl.name("BLEED_CMD") in p.pins.values()
                  and any(q.ref.startswith("C") for q in nl.between(other(nl, p, "BLEED_CMD"), "COM"))]
    caps = [p for p in nl.between(other(nl, timer_r, "BLEED_CMD"), "COM") if p.ref.startswith("C")]
    (upper,), (lower,), (feedback,) = res("3V3", plus), res(plus, "COM"), res(out, plus)
    return dict(u=u.ref, timer=[timer_r.ref], caps=[c.ref for c in caps], upper=[upper.ref], lower=[lower.ref],
                feedback=[feedback.ref], ok=out)


def subckt(nl, corner: str) -> str:
    """The sheet as a subcircuit, with the corner's values and the timer comparator's offset."""
    c, parts = CORNERS[corner], limiter(nl)
    text = spice.subckt(nl, "flyback", PORTS, {parts["u"]: f"vos={c['vos']}"})
    scale = {ref: 1 + c[key] * R_TOL for key in ("timer", "upper", "lower", "feedback") for ref in parts[key]}
    scale |= {ref: 1 + c["timer"] * C_TOL for ref in parts["caps"]}

    def fix(m):
        return f"{m[1]}{float(m[3]) * scale[m[2]]!r}" if m[2] in scale else m[0]
    return re.sub(r"^([RC]_(\w+) \S+ \S+ )(\S+)$", fix, text, flags=re.M), parts


def run(nl, corner: str, request: str, supplies: str = "", stop: float = 5.0, measures: str = "") -> dict:
    c = CORNERS[corner]
    text, parts = subckt(nl, corner)
    ok = "n_" + re.sub(r"\W", "_", parts["ok"])
    circuit = "\n".join([
        f"X1 vin 0 v10 gdrv isense rdrv vsw mid midf v9 v5 v3 0 req flyback",
        "Vvin vin 0 20", "Vmid mid 0 32", "Rsense isense 0 1meg", "Rvsw vsw 0 1meg", "Rmidf midf 0 1meg",
        "Rgdrv gdrv 0 1e9", "Rrdrv rdrv 0 1e9",
        supplies or f"V10 v10 0 10\nV9 v9 0 9.3\nV5 v5 0 5\nV3 v3 0 {c['v3']}",
        request.format(high=c["v3"] - c["drop"]),
    ])
    measures = measures.replace("@ok@", f"x1.{ok.lower()}")
    m = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": circuit, "step": "1m",
                                "stop": f"{stop}", "measures": measures}).meas
    return m


def held(nl, corner):
    """BLEED_CMD high from 0.1 s to 3.1 s, then low."""
    request = f"Vreq req 0 PWL(0 0 {START} 0 {START + 1e-5} {{high}} 3.1 {{high}} {3.1 + 1e-5} 0)"
    return run(nl, corner, request, measures="\n".join([
        f"meas tran t_on when i(Vmid)=-{ON} fall=1",
        f"meas tran t_off when i(Vmid)=-{ON} rise=1",
        f"meas tran i_later min i(Vmid) from={START + PULSE[1] + 0.01} to=5"]))


@pytest.mark.parametrize("corner", CORNERS)
def test_a_held_request_gives_one_pulse_then_rests(nl, corner):
    """One pulse of 150-250 ms; then off while the request stays high, and after it falls."""
    m = held(nl, corner)
    assert m["t_on"] - START < 1e-3
    assert PULSE[0] <= m["t_off"] - m["t_on"] <= PULSE[1]
    assert -m["i_later"] < 0.01


@pytest.mark.parametrize("corner", CORNERS)
def test_a_126_ms_request_is_served_whole(nl, corner):
    end = START + SHORT_REQUEST
    request = f"Vreq req 0 PWL(0 0 {START} 0 {START + 1e-5} {{high}} {end} {{high}} {end + 1e-5} 0)"
    m = run(nl, corner, request, stop=0.5, measures="\n".join([
        f"meas tran t_on when i(Vmid)=-{ON} fall=1",
        f"meas tran t_off when i(Vmid)=-{ON} rise=1"]))
    assert m["t_on"] - START < 1e-3
    assert 0 <= m["t_off"] - end < 1e-3


@pytest.mark.parametrize("corner", CORNERS)
def test_the_rest_lasts_a_second_even_if_the_request_falls_at_once(nl, corner):
    """The request falls as soon as the pulse ends (a latch on the bleed current), the worst case for the rest:
    the timer has charged least. The limiter allows a new pulse only 1 s or more after the last ended."""
    request = "\n".join([
        # lt rises once the bleed has been on and gone off; the request is high from START until then
        f"Blt 0 lt I=(time > {START + 0.05} && abs(i(Vmid)) < {ON}) ? 1m : 0",
        "Clt lt 0 1u", "Rlt lt 0 1e9",
        f"Breq req 0 V=(time > {START} && V(lt) < 0.5) ? {{high}} : 0",
    ])
    m = run(nl, corner, request, stop=4.0, measures="\n".join([
        f"meas tran t_off when i(Vmid)=-{ON} rise=1",
        "meas tran t_allow when v(@ok@)=1.6 rise=1",
        f"meas tran i_later min i(Vmid) from={START + PULSE[1] + 0.01} to=4"]))
    assert m["t_allow"] - m["t_off"] >= REST
    assert -m["i_later"] < 0.01


@pytest.mark.parametrize("corner", CORNERS)
def test_a_toggled_request_gets_no_second_pulse(nl, corner):
    """Firmware that drops the request for 10 ms every 136 ms, for 4 s: still one pulse."""
    request = f"Vreq req 0 PULSE(0 {{high}} {START} 1u 1u 0.126 0.136)"
    m = run(nl, corner, request, stop=4.1, measures="\n".join([
        f"meas tran t_on when i(Vmid)=-{ON} fall=1",
        f"meas tran i_later min i(Vmid) from={START + PULSE[1] + 0.01} to=4.1"]))
    assert m["t_on"] - START < 1e-3
    assert -m["i_later"] < 0.01


POWER = {
    # all supplies present throughout, the controller's pin open (as in its reset)
    "steady": "V10 v10 0 10\nV9 v9 0 9.3\nV5 v5 0 5\nV3 v3 0 {v3}",
    # +9V3, -/+5V rise together, 3V3 2 ms later (housekeeping); 10V first
    "up": "V10 v10 0 PWL(0 0 1m 10)\nV9 v9 0 PWL(0 0 20m 0 22m 9.3)\nV5 v5 0 PWL(0 0 21m 0 23m 5)\n"
          "V3 v3 0 PWL(0 0 23m 0 25m {v3})",
    # down, 3V3 first, then the others
    "down_3v3_first": "V10 v10 0 10\nV9 v9 0 PWL(0 9.3 30m 9.3 35m 0)\nV5 v5 0 PWL(0 5 30m 5 35m 0)\n"
                      "V3 v3 0 PWL(0 {v3} 20m {v3} 22m 0)",
    # down, +5V first, 3V3 last
    "down_5v_first": "V10 v10 0 10\nV9 v9 0 PWL(0 9.3 20m 9.3 25m 0)\nV5 v5 0 PWL(0 5 20m 5 22m 0)\n"
                     "V3 v3 0 PWL(0 {v3} 30m {v3} 35m 0)",
}


@pytest.mark.parametrize("corner", CORNERS)
@pytest.mark.parametrize("event", POWER)
def test_supplies_rising_or_falling_fire_no_pulse(nl, corner, event):
    """The controller's pin is open (BLEED_CMD held only by its pull-down), the drivers' inputs open: every gate
    stays below 0.5 V (the bleed switch's least threshold is 1.2 V, less 5 mV/K when hot: onsemi p. 2) and the
    bleed takes no current. The limiter's own output must not lift the open BLEED_CMD through the AND's summing
    resistors by more than 50 mV: that would charge the timer and shorten the next pulse."""
    supplies = POWER[event].format(v3=CORNERS[corner]["v3"])
    m = run(nl, corner, "Rreq req 0 1e9", supplies=supplies, stop=0.1, measures="\n".join([
        "meas tran i_bleed min i(Vmid) from=1m to=0.1",
        "meas tran gate_bleed max v(x1.n_bleed_gate) from=0 to=0.1",
        "meas tran gate_pri max v(x1.n_pri_gate) from=0 to=0.1",
        "meas tran gate_rect max v(x1.n_rect_gate) from=0 to=0.1",
        "meas tran v_request max v(req) from=0 to=0.1"]))
    assert -m["i_bleed"] < 1e-3
    assert max(m["gate_bleed"], m["gate_pri"], m["gate_rect"]) < 0.5
    assert m["v_request"] < 0.05


@pytest.mark.parametrize("corner", CORNERS)
def test_commands_without_their_drivers_rail_leave_the_gates_off(nl, corner):
    """BLEED_CMD high with +5V absent; GATE_DRV and RECT_DRV high with 10V and +9V3 absent."""
    supplies = f"V10 v10 0 0\nV9 v9 0 0\nV5 v5 0 0\nV3 v3 0 {CORNERS[corner]['v3']}"
    request = "Vreq req 0 {high}\nVg gd 0 3.3\nRg1 gd gdrv 1\nRg2 gd rdrv 1"
    m = run(nl, corner, request, supplies=supplies, stop=0.05, measures="\n".join([
        "meas tran i_bleed min i(Vmid) from=1m to=0.05",
        "meas tran gate_bleed max v(x1.n_bleed_gate) from=0 to=0.05",
        "meas tran gate_pri max v(x1.n_pri_gate) from=0 to=0.05",
        "meas tran gate_rect max v(x1.n_rect_gate) from=0 to=0.05"]))
    assert -m["i_bleed"] < 1e-3
    assert max(m["gate_bleed"], m["gate_pri"], m["gate_rect"]) < 0.5

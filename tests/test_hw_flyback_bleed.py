# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bleed's time limiter on the flyback sheet, simulated through spice.subckt from the drawn netlist.

The whole sheet runs, with MID held at 35.5 V (the highest the output trips allow) by a source and the flyback
stopped (its drivers' inputs low and the T1 link open, as drawn). BLEED_CMD is the controller's request, 0 or 3V3,
through 50 Ohm (STM32G474, VOH at least VDD - 0.4 V at 8 mA, DS12288), or open. The bleed resistance is taken at
its lowest, 1% and ±200 ppm/K over 65 K below its value, so that it takes the most power.

Three corners take every tolerance the way that makes the pulse shortest ("short"), longest ("long"), or the
bleed's share of time largest ("duty"): the timer's resistors (1%, ±200 ppm/K: ±2.3%) and capacitors (5%, C0G
±30 ppm/K: ±5.2%), the threshold divider's three resistors (±2.3% each), the comparator's offset (±4 mV over
temperature, TI SBOS561C p. 5), the input bias of every comparator input (±5 nA over temperature, p. 5), the
switch's leakage (±0.3 nA to 85 °C, TI ZHCSJG7B p. 5), 3V3 at its lowest and the request 20 mV below 3V3.

Each run integrates the bleed's power and its on-time, and the length of its longest pulse. The bleed's ratings
come from parts.csv: 2 W at 70 °C, and the pulse curves read from the TE CRGP datasheet. The repeated-pulse curve
is for one pulse every 10 s: any 10 s holds at most one such pulse, so the on-time in the worst 10 s of a run is
taken as one pulse of that length (energy gathered into one pulse heats the part most).
"""
import math
import re

import numpy as np
import pytest

import netlist
import sim
import spice
from netlist import kind, si
from test_hw_flyback import MID_MAX, PARTS, SHEET, allowed, bleed_chain, curves, hot_low
from test_hw_input import other

pytestmark = pytest.mark.xdist_group("flyback_bleed")

PORTS = ["VIN", "GNDP", "10V", "GATE_DRV", "ISENSE", "ISENSE_RTN", "RECT_DRV", "VSW", "MID", "MID_F", "+9V3", "+5V",
         "3V3", "COM", "BLEED_CMD"]
NODES = {"VIN": "vin", "GNDP": "0", "10V": "v10", "GATE_DRV": "gdrv", "ISENSE": "isense", "ISENSE_RTN": "0",
         "RECT_DRV": "rdrv", "VSW": "vsw", "MID": "mid", "MID_F": "midf", "+9V3": "v9", "+5V": "v5", "3V3": "v3",
         "COM": "0", "BLEED_CMD": "req"}
PULSE = (0.150, 0.250)      # s, one pulse (brief)
REST = 1.0                  # s at least between pulses (brief)
SHORT_REQUEST = 0.126       # s: a request this long is served whole (brief)
START = 0.1                 # s: requests start here
WINDOW = 10.0               # s: the period of the datasheet's repeated-pulse curve

R_TOL, C_TOL, VOS, IB, ILK = 0.023, 0.052, 4e-3, 5e-9, 0.3e-9
SEL_VTH = 1.18              # V, the switch's one SEL threshold in models.inc (TMUX1101)
ON_A = 1e-3                 # A: the bleed counts as on above this current
OFF_AFTER_A = 10e-3         # A: at most this after a pulse, while the limiter holds the bleed off
OFF_SUPPLY_A = 1e-3         # A: at most this while supplies rise or fall, or a command lacks its driver's rail
CORNERS = {
    # signs for the timer's resistor from the request (rq) and its charging resistor (rc), its capacitors (c) and
    # the threshold divider (to 3V3, to COM, feedback); offset; ib: bias out of every comparator input; ilk: the
    # switch's leakage into the timer's side; 3V3; how far the request sits below 3V3
    "short": dict(rq=+1, rc=-1, c=-1, upper=+1, lower=-1, feedback=+1, vos=+VOS, ib=-IB, ilk=+ILK, v3=3.248,
                  drop=0.0),
    "long": dict(rq=+1, rc=+1, c=+1, upper=-1, lower=+1, feedback=-1, vos=-VOS, ib=+IB, ilk=-ILK, v3=3.248,
                 drop=0.020),
    "duty": dict(rq=-1, rc=+1, c=+1, upper=-1, lower=+1, feedback=-1, vos=-VOS, ib=+IB, ilk=-ILK, v3=3.248,
                 drop=0.020),
}


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def node(net: str) -> str:
    """The ngspice node of a net inside X1, as spice.subckt names it."""
    return "x1.n_" + re.sub(r"\W", "_", net.replace("+", "p").replace("-", "m"), flags=re.ASCII).lower()


def limiter(nl) -> dict:
    """The limiter's parts, found by their wiring: the comparator on 3V3 (the timer's), the timer's resistor from
    BLEED_CMD and its capacitors, the charging resistor from the switch, and the threshold divider."""
    (u,) = [p for p in nl.parts.values() if p.mpn.startswith("TLV3201") and nl.on(p, "VCC") == nl.name("3V3")]
    plus, out = nl.on(u, "IN+"), nl.on(u, "OUT")
    res = lambda a, b: [p for p in nl.between(a, b) if kind(p) == "R"]
    (rq,) = [p for p in nl.parts.values() if kind(p) == "R" and nl.name("BLEED_CMD") in p.pins.values()
             and any(kind(q) == "C" for q in nl.between(other(nl, p, "BLEED_CMD"), "COM"))]
    timer = other(nl, rq, "BLEED_CMD")
    caps = [p for p in nl.between(timer, "COM") if kind(p) == "C"]
    switch = [p for p in nl.parts.values() if p.mpn.startswith("TMUX1101")]
    rc = [p for s in switch for p in res(timer, s.pins["1"])]
    (upper,), (lower,), (feedback,) = res("3V3", plus), res(plus, "COM"), res(out, plus)
    comparators = [p.ref for p in nl.parts.values() if p.mpn.startswith("TLV3201")]
    return dict(u=u, rq=[rq], rc=rc, caps=caps, upper=[upper], lower=[lower], feedback=[feedback], ok=out,
                timer=timer, switch=[s.ref for s in switch], comparators=comparators)


def subckt(nl, corner: str) -> tuple[str, dict]:
    """The sheet as a subcircuit with the corner's values, and the limiter's parts."""
    c, parts = CORNERS[corner], limiter(nl)
    params = {ref: f"ib={c['ib']}" for ref in parts["comparators"]}
    params[parts["u"].ref] += f" vos={c['vos']}"
    params |= {ref: f"ileak={c['ilk']}" for ref in parts["switch"]}
    text = spice.subckt(nl, "flyback", PORTS, params)
    scale = {p.ref: 1 + c[key] * R_TOL for key in ("rq", "rc", "upper", "lower", "feedback") for p in parts[key]}
    scale |= {p.ref: 1 + c["c"] * C_TOL for p in parts["caps"]}
    scale |= {p.ref: 1 - hot_low(p) for p in bleed_chain(nl)}

    def fix(m):
        return f"{m[1]}{float(m[3]) * scale[m[2]]!r}" if m[2] in scale else m[0]
    return re.sub(r"^([RC]_(\w+) \S+ \S+ )(\S+)$", fix, text, flags=re.M), parts


def bleed_ohms(nl) -> float:
    """The bleed resistance as simulated: every part at its lowest."""
    return sum(si(p.value, "Ω") * (1 - hot_low(p)) for p in bleed_chain(nl))


def request_source(start: str, wave: str) -> str:
    """BLEED_CMD from the controller through 50 Ohm, wave being its output. start "open": the pin is open (as in
    reset) until START, so the timer starts from where the open pin holds it; "low": driven from the start."""
    closed = f"PWL(0 0 {START} 0 {START + 1e-6} 1)" if start == "open" else "1"
    return "\n".join([f"Vrq rq 0 {wave}", f"Vsc sc 0 {closed}", "Sreq rq req sc 0 swreq",
                      ".model swreq sw(vt=0.5 vh=0.1 ron=50 roff=1e12)"])


def run(nl, corner: str, request: str, supplies: str = "", stop: float = 5.0, measures: str = "",
        step: float = 1e-3, tmax: float = 1e-3, interp: bool = False) -> sim.Result:
    """interp: keep only every step's point (ngspice's interp option), for long runs whose every time step would
    not fit in memory; the integrators and the peak hold below still see every time step."""
    c = CORNERS[corner]
    text, parts = subckt(nl, corner)
    drain = node(nl.on(nl.one("NTMFS5C628NL"), "D"))
    ohms = bleed_ohms(nl)
    sel = node(nl.parts[parts["switch"][0]].pins["4"]) if parts["switch"] else "0"
    circuit = "\n".join([
        f"X1 {' '.join(NODES[p] for p in PORTS)} flyback",
        "Vvin vin 0 20", f"Vmid mid 0 {MID_MAX}", "Rsense isense 0 1meg", "Rvsw vsw 0 1meg", "Rmidf midf 0 1meg",
        "Rgdrv gdrv 0 1e9", "Rrdrv rdrv 0 1e9",
        supplies or f"V10 v10 0 10\nV9 v9 0 9.3\nV5 v5 0 5\nV3 v3 0 {c['v3']}",
        request.format(high=c["v3"] - c["drop"]),
        # ibl: the bleed's current in A; onf: 1 while it conducts more than ON_A; en: the bleed's energy in J, the
        # integral of i^2 R over its parts (each part takes its share of R); efet: the MOSFET's, of v x i; tn: the
        # bleed's on-time in s; pl: how long the present pulse has lasted, pk its highest yet; tq: how long the
        # request has been high; ts: how long the switch has been on (its SEL above its threshold), charging the timer
        f"Bibl ibl 0 V=V(mid,{drain})/{ohms}",
        f"Bonf onf 0 V=0.5*(1+tanh((V(ibl)-{ON_A})*1e5))",
        f"Ben 0 en I=V(ibl)^2*{ohms}", "Cen en 0 1", "Ren en 0 1e12",
        f"Befet 0 efet I=V({drain})*V(ibl)", "Cefet efet 0 1", "Refet efet 0 1e12",
        "Btn 0 tn I=V(onf)", "Ctn tn 0 1", "Rtn tn 0 1e12",
        "Bpl 0 pl I=V(onf)-(1-V(onf))*V(pl)*1e6", "Cpl pl 0 1", "Rpl pl 0 1e12",
        "Bpk 0 pk I=max(V(pl)-V(pk),0)", "Cpk pk 0 1n", "Rpk pk 0 1e18",
        "Btq 0 tq I=0.5*(1+tanh(50*(V(req)-1.6)))", "Ctq tq 0 1", "Rtq tq 0 1e12",
        f"Bts 0 ts I=0.5*(1+tanh(50*(V({sel})-{SEL_VTH})))", "Cts ts 0 1", "Rts ts 0 1e12",
        # from zero: the operating point would otherwise leave the bleed's leakage times 1e12 Ohm on en, which
        # costs the energy its precision
        ".ic v(en)=0 v(efet)=0 v(tn)=0 v(pl)=0 v(pk)=0 v(tq)=0 v(ts)=0",
        ".options interp" if interp else "",
    ])
    measures = measures.replace("@ok@", node(parts["ok"])).replace("@t@", node(parts["timer"]))
    ok = node(parts["ok"])
    measures += f"\nmeas tran longest max v(pk)\nlinearize v(en) v(efet) v(tn) v(tq) v(ts) v({ok})\n" \
                f"set wr_vecnames\nset wr_singlescale\nwrdata waves.txt v(en) v(efet) v(tn) v(tq) v(ts) v({ok})"
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": circuit, "step": f"{step}",
                                   "stop": f"{stop} 0 {min(step, tmax)}", "measures": measures}, timeout_s=7000)


def windows(waves: dict, span: float) -> tuple[float, float, float]:
    """The most on-time (s), the most bleed energy (J) and the most MOSFET energy (J) in any span of the run; the
    whole run if it is shorter."""
    t, en, eq, tn = waves["time"], waves["v(en)"], waves["v(efet)"], waves["v(tn)"]
    n = int(round(span / (t[1] - t[0])))
    if n >= len(t):
        return tn[-1] - tn[0], en[-1] - en[0], eq[-1] - eq[0]
    most = lambda x: float(np.max(x[n:] - x[:-n]))
    return most(tn), most(en), most(eq)


def check_ratings(nl, result: sim.Result, label: str) -> dict:
    """Each bleed part against its ratings: the most average power in any 10 s, the longest pulse against the
    one-pulse curve, and the most on-time in any 10 s against the repeated-pulse curve. Returns the figures."""
    chain, ohms = bleed_chain(nl), bleed_ohms(nl)
    on, energy, fet = windows(result.waves, WINDOW)
    longest = result.meas["longest"]
    sim.note(f"{label}_mosfet_avg_w", fet / WINDOW)
    out = {}
    for p in chain:
        share = si(p.value, "Ω") * (1 - hot_low(p)) / ohms
        peak = MID_MAX ** 2 / ohms * share
        avg = energy / WINDOW * share
        curve = curves(p.mpn)
        out[p.ref] = dict(avg=avg, peak=peak, on=on, longest=longest)
        sim.note(f"{label}_{p.ref}_avg_w", avg)
        assert avg <= float(PARTS[p.mpn]["max_w"]), f"{p.ref}: {avg:.3f} W on average in the worst {WINDOW} s"
        if longest > 0:
            assert peak <= allowed(curve["one pulse"], longest), \
                f"{p.ref}: {peak:.1f} W for {longest * 1e3:.0f} ms, above the one-pulse curve"
        if on > 0:
            assert peak <= allowed(curve["repeated"], on), \
                f"{p.ref}: {peak:.1f} W for {on * 1e3:.0f} ms in {WINDOW} s, above the repeated-pulse curve"
    sim.note(f"{label}_on_in_10s", on)
    sim.note(f"{label}_longest", longest)
    return out


# ------------------------------------------------------------------------------- 1: held, short, rest, toggled


@pytest.mark.parametrize("start", ["low", "open"])
@pytest.mark.parametrize("corner", CORNERS)
def test_a_held_request_gives_one_pulse_then_rests(nl, corner, start):
    """One pulse of 150-250 ms; then off while the request stays high, and after it falls."""
    wave = f"PWL(0 0 {START} 0 {START + 1e-5} {{high}} 3.1 {{high}} {3.1 + 1e-5} 0)"
    r = run(nl, corner, request_source(start, wave), measures="\n".join([
        "meas tran t_on when v(onf)=0.5 rise=1",
        "meas tran t_off when v(onf)=0.5 fall=1",
        f"meas tran i_later max v(ibl) from={START + PULSE[1] + 0.01} to=5"]))
    m = r.meas
    assert m["t_on"] - START < 1e-3
    assert PULSE[0] <= m["t_off"] - m["t_on"] <= PULSE[1]
    assert m["i_later"] < OFF_AFTER_A
    check_ratings(nl, r, f"held_{corner}_{start}")


@pytest.mark.parametrize("corner", CORNERS)
def test_a_126_ms_request_is_served_whole(nl, corner):
    """From the open pin's level, the higher start."""
    end = START + SHORT_REQUEST
    wave = f"PWL(0 0 {START} 0 {START + 1e-5} {{high}} {end} {{high}} {end + 1e-5} 0)"
    m = run(nl, corner, request_source("open", wave), stop=0.5, measures="\n".join([
        "meas tran t_on when v(onf)=0.5 rise=1",
        "meas tran t_off when v(onf)=0.5 fall=1"])).meas
    assert m["t_on"] - START < 1e-3
    assert 0 <= m["t_off"] - end < 1e-3


@pytest.mark.parametrize("corner", CORNERS)
def test_the_rest_lasts_a_second_even_if_the_request_falls_at_once(nl, corner):
    """The request falls as soon as the pulse ends (a latch on the bleed), the worst case for the rest: the timer
    has charged least. The limiter allows a new pulse only 1 s or more after the last ended."""
    request = "\n".join([
        # lt rises once the bleed has been on and gone off; the request is high from START until then
        f"Blt 0 lt I=(time > {START + 0.05} && V(onf) < 0.5) ? 1m : 0",
        "Clt lt 0 1u", "Rlt lt 0 1e9",
        f"Brq rq 0 V=(time > {START} && V(lt) < 0.5) ? {{high}} : 0",
        "Sreq rq req one 0 swreq", "Vone one 0 1", ".model swreq sw(vt=0.5 vh=0.1 ron=50 roff=1e12)",
    ])
    r = run(nl, corner, request, stop=30.0, measures="\n".join([
        "meas tran t_off when v(onf)=0.5 fall=1",
        "meas tran t_allow when v(@ok@)=1.6 rise=1",
        f"meas tran i_later max v(ibl) from={START + PULSE[1] + 0.01} to=30"]))
    m = r.meas
    assert m["t_allow"] - m["t_off"] >= REST
    assert m["i_later"] < OFF_AFTER_A
    sim.note(f"rest_{corner}", m["t_allow"] - m["t_off"])
    check_ratings(nl, r, f"rest_{corner}")


@pytest.mark.parametrize("corner", CORNERS)
def test_a_toggled_request_gets_no_second_pulse(nl, corner):
    """Firmware that drops the request for 10 ms every 136 ms, for 8 s: still one pulse."""
    r = run(nl, corner, request_source("low", f"PULSE(0 {{high}} {START} 1u 1u 0.126 0.136)"), stop=8.1,
            measures="\n".join([
                "meas tran t_on when v(onf)=0.5 rise=1",
                f"meas tran i_later max v(ibl) from={START + PULSE[1] + 0.01} to=8.1"]))
    assert r.meas["t_on"] - START < 1e-3
    assert r.meas["i_later"] < OFF_AFTER_A
    check_ratings(nl, r, f"toggled_{corner}")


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
    m = run(nl, corner, "Rreq req 0 1e9", supplies=supplies, stop=0.1, step=1e-4, measures="\n".join([
        "meas tran i_max max v(ibl) from=1m to=0.1",
        "meas tran gate_bleed max v(x1.n_bleed_gate) from=0 to=0.1",
        "meas tran gate_pri max v(x1.n_pri_gate) from=0 to=0.1",
        "meas tran gate_rect max v(x1.n_rect_gate) from=0 to=0.1",
        "meas tran v_request max v(req) from=0 to=0.1"])).meas
    assert m["i_max"] < OFF_SUPPLY_A
    assert max(m["gate_bleed"], m["gate_pri"], m["gate_rect"]) < 0.5
    assert m["v_request"] < 0.05


@pytest.mark.parametrize("corner", CORNERS)
def test_commands_without_their_drivers_rail_leave_the_gates_off(nl, corner):
    """BLEED_CMD high with +5V absent; GATE_DRV and RECT_DRV high with 10V and +9V3 absent."""
    supplies = f"V10 v10 0 0\nV9 v9 0 0\nV5 v5 0 0\nV3 v3 0 {CORNERS[corner]['v3']}"
    request = "Vreq req 0 {high}\nVg gd 0 3.3\nRg1 gd gdrv 1\nRg2 gd rdrv 1"
    m = run(nl, corner, request, supplies=supplies, stop=0.05, step=1e-4, measures="\n".join([
        "meas tran i_max max v(ibl) from=1m to=0.05",
        "meas tran gate_bleed max v(x1.n_bleed_gate) from=0 to=0.05",
        "meas tran gate_pri max v(x1.n_pri_gate) from=0 to=0.05",
        "meas tran gate_rect max v(x1.n_rect_gate) from=0 to=0.05"])).meas
    assert m["i_max"] < OFF_SUPPLY_A
    assert max(m["gate_bleed"], m["gate_pri"], m["gate_rect"]) < 0.5


# ------------------------------------------------------------------------------- 2: pulse-width modulated requests


def thresholds(nl, corner: str, stretch: float = 1.0) -> dict:
    """From the drawn values at the corner: the timer's trip and release levels, and the request duties at which
    the timer's average reaches them. dstar: below it a modulated request is never stopped (the bleed follows it,
    charging the timer while the switch is on, stretch times as long as the request, the request's resistor
    discharging it while off). dlock: above it a stopped request holds the timer above its release level, so the
    bleed stays off."""
    c, parts = CORNERS[corner], limiter(nl)
    val = lambda key: [si(p.value, "Ω") * (1 + c[key] * R_TOL) for p in parts[key]]
    (rq,), (ru,), (rd,), (rf,) = val("rq"), val("upper"), val("lower"), val("feedback")
    rc = sum(val("rc")) or math.inf
    v3, vr = c["v3"], c["v3"] - c["drop"]
    g = 1 / ru + 1 / rd + 1 / rf
    hyst = 0.6e-3
    trip = v3 * (1 / ru + 1 / rf) / g - c["vos"] + hyst
    release = v3 * (1 / ru) / g - c["vos"] - hyst
    into = -c["ib"]          # bias into the timer through U403's IN-
    dstar = (trip / rq - into) / ((v3 - trip) / rc * stretch + vr / rq)
    dlock = (release - into * rq) / vr
    return dict(trip=trip, release=release, dstar=dstar, dlock=dlock)


PWM_STOP = 60.0             # s: from the empty timer to its first trip, the rest after it and the next start
# Run lengths by duty. Under dstar the bleed follows the request from the start, so two 10 s windows settle it;
# at 10 Hz, 8% trips at 3.3 s and is allowed again at 22-23 s; 0.95 dlock trips at 1 s and stays off until 50 s or
# later; 1.05 dstar trips at 22-24 s and is allowed again at 38-40 s.
DUTIES = {"0.9 dstar": 25.0, "0.98 dstar": 25.0, "1.05 dstar": PWM_STOP, "0.08": 30.0, "0.95 dlock": 30.0}


def _pwm_case(corner: str, freq: float, duty: str, stop: float):
    # each frequency has its own xdist group, so that make test-hardware spreads the long runs over its workers
    return pytest.param(corner, freq, duty, stop, marks=pytest.mark.xdist_group(f"bleed_{freq:g}Hz"),
                        id=f"{corner}-{freq:g}Hz-{duty.replace(' ', '_')}")


# At 20 kHz a run takes minutes of ngspice per simulated second, so it has one case: 8% at the duty corner, which
# trips the limiter, for 30 s, long enough for a whole cycle. There short pulses do not bring the bleed's gate to
# full drive, and the switch's share of the request moves by about 3% from one quarter second to the next, so a
# threshold found in short runs does not hold: 0.9 of it (2.46%) tripped the limiter after about 10 s, and 22 s
# then held neither a settled average nor a whole cycle. Duties just under the threshold are shown at 10 Hz and
# 1 kHz.
PWM_CASES = [_pwm_case(c, f, d, stop) for c in ("long", "duty") for f in (10.0, 1e3) for d, stop in DUTIES.items()] \
    + [_pwm_case("duty", 20e3, "0.08", 30.0)]


def modulated(nl, corner: str, freq: float, d: float, stop: float, step: float = 10e-3) -> sim.Result:
    period = 1 / freq
    wave = f"PULSE(0 {{high}} {START} 10n 10n {d * period - 1e-8} {period})"
    # ngspice steps over some of the source's edges by up to about a twentieth of its largest step: half the
    # pulse keeps the request within 1% (checked below); with the period as the largest step it lost whole pulses
    r = run(nl, corner, request_source("low", wave), stop=stop, step=step, tmax=min(1e-3, d * period / 2),
            interp=True)
    asked = r.waves["v(tq)"][-1]
    assert asked == pytest.approx(d * (stop - START), rel=0.01), "the request's pulses did not all happen"
    return r


def stretch(nl, corner: str, freq: float, d: float) -> float:
    """How much longer the switch is on than the request, over 40 periods at duty d: at 1 kHz the bleed's gate
    falls about 4 µs after the request; at 20 kHz short pulses do not bring the gate to full drive, and the
    switch counts less than the request."""
    r = modulated(nl, corner, freq, d, START + 40 / freq, step=0.5 / freq)
    return float(r.waves["v(ts)"][-1] / r.waves["v(tq)"][-1])


def threshold_duty(nl, corner: str, freq: float) -> tuple[float, float]:
    """The request duty at which the timer's average reaches its trip level, at this frequency: the duty d with
    d = dstar(stretch(d)), found by halving (to 1/128 of the range), and the stretch there."""
    lo, hi = 0.0, 2 * thresholds(nl, corner)["dstar"]
    for _ in range(7):
        mid = (lo + hi) / 2
        s = stretch(nl, corner, freq, mid)
        lo, hi = (mid, hi) if mid < thresholds(nl, corner, s)["dstar"] else (lo, mid)
    return lo, stretch(nl, corner, freq, lo)


def pwm(nl, corner: str, freq: float, duty: str, stop: float) -> tuple[sim.Result, float]:
    k, _, name = duty.partition(" ")
    if name == "dstar":
        base, s = threshold_duty(nl, corner, freq)
        sim.note(f"pwm_{corner}_{freq:g}_stretch", s)
        sim.note(f"pwm_{corner}_{freq:g}_dstar", base)
    else:
        base = thresholds(nl, corner)[name] if name else 1.0
    d = float(k) * base
    return modulated(nl, corner, freq, d, stop), d


def settled(nl, result: sim.Result) -> tuple[float, float, bool]:
    """Average power (W, whole bleed) over the last 10 s and the 10 s before, and whether the limiter went through
    a whole cycle (BLEED_OK fell and rose again). After a whole cycle the run has held its worst 10 s: each later
    stretch of bleeding starts from the release level, above the empty timer of the first, and so ends sooner."""
    t, en = result.waves["time"], result.waves["v(en)"]
    ok = result.waves[f"v({node(limiter(nl)['ok'])})"] > 1.6
    at = lambda x: float(np.interp(x, t, en))
    end = t[-1]
    falls = np.flatnonzero(ok[:-1] & ~ok[1:])
    cycled = bool(falls.size) and bool(np.any(~ok[falls[0] + 1:-1] & ok[falls[0] + 2:]))
    return (at(end) - at(end - WINDOW)) / WINDOW, (at(end - WINDOW) - at(end - 2 * WINDOW)) / WINDOW, cycled


def check_settled(nl, result: sim.Result, label: str) -> None:
    last, before, cycled = settled(nl, result)
    sim.note(f"{label}_avg_w", last)
    sim.note(f"{label}_cycled", cycled)
    assert abs(last - before) <= 0.1 or cycled, \
        f"not settled: {before:.3f} W then {last:.3f} W on average, and no whole cycle of the limiter"


@pytest.mark.parametrize("corner,freq,duty,stop", PWM_CASES)
def test_a_modulated_request_keeps_the_bleed_within_its_ratings(nl, corner, freq, duty, stop):
    """A request modulated at 10 Hz, 1 kHz and 20 kHz, at duties just under and over the timer's threshold, at 8%
    (4 ms in every 50 ms at 20 Hz was the review's case) and just under the duty that holds the bleed off. Each run
    lasts until the 10 s average has settled to within 0.1 W, or the limiter has gone through a whole cycle."""
    r, d = pwm(nl, corner, freq, duty, stop)
    label = f"pwm_{corner}_{freq:g}_{duty.replace(' ', '_')}"
    sim.note(f"{label}_duty", d)
    check_settled(nl, r, label)
    check_ratings(nl, r, label)


def test_the_reviews_case_keeps_the_bleed_within_its_ratings(nl):
    """4 ms in every 50 ms, long corner (review 1 of 3de8ae6: 54.3 mA on average at 32 V, 1.74 W)."""
    r = run(nl, "long", request_source("low", f"PULSE(0 {{high}} {START} 10n 10n 4m 50m)"), stop=PWM_STOP,
            step=10e-3, interp=True)
    assert r.waves["v(tq)"][-1] == pytest.approx(0.08 * (PWM_STOP - START), rel=0.01)
    check_settled(nl, r, "review_case")
    check_ratings(nl, r, "review_case")


# ------------------------------------------------------------------------------- 3: the fastest re-request


@pytest.mark.parametrize("corner", CORNERS)
def test_the_fastest_re_request_keeps_the_bleed_within_its_ratings(nl, corner):
    """The request falls the moment the pulse ends and rises the moment the limiter would accept it again
    (BLEED_OK high), for four pulses. Each pulse is held to the repeated-pulse curve at its real period."""
    request = "\n".join([
        f"Brq rq 0 V=(time > {START} ? 1 : 0)*{{high}}*0.5*(1+tanh(50*(V(@ok@)-1.6)))",
        "Sreq rq req one 0 swreq", "Vone one 0 1", ".model swreq sw(vt=0.5 vh=0.1 ron=50 roff=1e12)",
    ]).replace("@ok@", node(limiter(nl)["ok"]))
    stop = 80.0
    r = run(nl, corner, request, stop=stop, step=10e-3, measures="\n".join(
        [f"meas tran rise{k} when v(onf)=0.5 rise={k}" for k in (1, 2, 3, 4)]
        + [f"meas tran fall{k} when v(onf)=0.5 fall={k}" for k in (1, 2, 3, 4)]))
    m = r.meas
    widths = [m[f"fall{k}"] - m[f"rise{k}"] for k in (1, 2, 3, 4)]
    periods = [m[f"rise{k + 1}"] - m[f"rise{k}"] for k in (1, 2, 3)]
    for k, w in enumerate(widths, 1):
        sim.note(f"rerequest_{corner}_width{k}", w)
    for k, p in enumerate(periods, 1):
        sim.note(f"rerequest_{corner}_period{k}", p)
    assert min(periods) >= REST
    figures = check_ratings(nl, r, f"rerequest_{corner}")
    # at a period of 10 s or more each pulse is alone in its 10 s: the curve is read at the pulse's own length
    if min(periods) >= WINDOW:
        for p in bleed_chain(nl):
            assert figures[p.ref]["peak"] <= allowed(curves(p.mpn)["repeated"], max(widths))

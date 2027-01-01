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
switch's leakage (±0.9 nA to 125 °C, TI SCDS410D p. 6), 3V3 at its lowest and the request 20 mV below 3V3. The
switch's SEL threshold is taken sharp at whichever end of its range counts least (1.35 V or 0.8 V, p. 7), and the
bleed MOSFET's threshold at whichever end lets it conduct most (0.98 V, its 1.2 V least less 5 mV/K at 70 °C, or
2.0 V; onsemi NTMFS5C628NL/D Rev. 3 p. 2).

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
from test_hw_board import keep
from test_hw_flyback import (MID_MAX, PARTS, SHEET, TEMP_RISE, TLV_OUT, UCC_IN, V5, allowed,
                             bleed_chain, curves, hot_low)
from hw_common import Network, other

pytestmark = pytest.mark.xdist_group("flyback_bleed")

PORTS = ["VIN", "GNDP", "10V", "GATE_DRV", "ISENSE", "ISENSE_RTN", "RECT_DRV", "VSW", "MID", "MID_F", "+9V3", "+5V",
         "3V3", "COM", "BLEED_CMD", "V3_BAD"]
NODES = {"VIN": "vin", "GNDP": "0", "10V": "v10", "GATE_DRV": "gdrv", "ISENSE": "isense", "ISENSE_RTN": "0",
         "RECT_DRV": "rdrv", "VSW": "vsw", "MID": "mid", "MID_F": "midf", "+9V3": "v9", "+5V": "v5", "3V3": "v3",
         "COM": "0", "BLEED_CMD": "req", "V3_BAD": "0"}
PULSE = (0.150, 0.250)      # s, one pulse (brief)
REST = 1.0                  # s at least between pulses (brief)
SHORT_REQUEST = 0.126       # s: a request this long is served whole (brief)
START = 0.1                 # s: requests start here
WINDOW = 10.0               # s: the period of the datasheet's repeated-pulse curve

R_TOL, C_TOL, VOS, IB, ILK = 0.023, 0.052, 4e-3, 5e-9, 0.9e-9
SEL_VIH, SEL_VIL = 1.35, 0.8    # V: the switch's SEL is high above, low below (SCDS410D p. 7, VDD 3.3 V)
T_TRAN = 22e-9              # s: from SEL to the switch, at most, to 125 °C (TMUX1102, SCDS410D p. 7)
FET_VTH = (0.98, 2.0)       # V: the bleed MOSFET's threshold, least (hot) and most
ON_A = 1e-3                 # A: the bleed counts as on above this current
OFF_AFTER_A = 10e-3         # A: at most this after a pulse, while the limiter holds the bleed off
OFF_SUPPLY_A = 1e-3         # A: at most this while supplies rise or fall, or a command lacks its driver's rail
# The bleed's gate is driven only fully on or off, and the switch counts from the same drive (Ruling AG). From the
# sums in hardware/channel/draw/flyback.py: each time the bleed conducts it may go on at most MISMATCH longer than
# the switch counted (its gate falls through its driver and R410 after the drive has stopped); each turn-on or
# turn-off spends at most T_LIN with the MOSFET conducting and more than 1 V across it; the MOSFET takes at most FET_W on
# average.
MISMATCH = 2e-6             # s per start of conduction
T_LIN = 1e-6                # s per transition
FET_W = 0.25                # W in any 10 s, about 10 K above the board at its 40 K/W (onsemi p. 1)
CORNERS = {
    # signs for the timer's resistor from the request (rq) and its charging resistor (rc), its capacitors (c) and
    # the threshold divider (to 3V3, to COM, feedback); offset; ib: bias out of every comparator input; ilk: the
    # switch's leakage into the timer's side; 3V3; how far the request sits below 3V3
    "short": dict(rq=+1, rc=-1, c=-1, upper=+1, lower=-1, feedback=+1, vos=+VOS, ib=-IB, ilk=+ILK, v3=3.248,
                  drop=0.0, sel=SEL_VIL, fet=FET_VTH[1]),
    "long": dict(rq=+1, rc=+1, c=+1, upper=-1, lower=+1, feedback=-1, vos=-VOS, ib=+IB, ilk=-ILK, v3=3.248,
                 drop=0.020, sel=SEL_VIH, fet=FET_VTH[0]),
    "duty": dict(rq=-1, rc=+1, c=+1, upper=-1, lower=+1, feedback=-1, vos=-VOS, ib=+IB, ilk=-ILK, v3=3.248,
                 drop=0.020, sel=SEL_VIH, fet=FET_VTH[0]),
}
# sel: the switch's SEL threshold, at the short corner where it counts most (it closes early and opens late), at
# the others where it counts least; fet: the bleed MOSFET's threshold, at the short corner where it conducts least


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def node(net: str) -> str:
    """The ngspice node of a net inside X1, as spice.subckt names it."""
    return "x1.n_" + re.sub(r"\W", "_", net.replace("+", "p").replace("-", "m"), flags=re.ASCII).lower()


def limiter(nl) -> dict:
    """The limiter's parts, found by their wiring: the comparator on 3V3 (the timer's), the timer's resistor from
    BLEED_CMD and its capacitors, the charging resistor from the switch, and the threshold divider. Each resistor is a
    list of the parts that make it, in series."""
    (u,) = [p for p in nl.parts.values() if p.mpn.startswith("TLV3201") and nl.on(p, "VCC") == nl.name("3V3")]
    plus, out = nl.on(u, "IN+"), nl.on(u, "OUT")
    res = lambda a, b: [p for p in nl.between(a, b) if kind(p) == "R"]
    on_net = lambda net: [p for p in nl.parts.values() if net in p.pins.values()]

    def chain(part, net):
        """part and the resistors in series after it, away from net, and the net they end on."""
        parts, net = [part], other(nl, part, net)
        while len(on_net(net)) == 2 and all(kind(p) == "R" for p in on_net(net)):
            (part,) = [p for p in on_net(net) if p is not parts[-1]]
            parts, net = parts + [part], other(nl, part, net)
        return parts, net

    # the timer: the net the request reaches through resistors in series, with capacitors to COM and a resistor
    # to U403's IN-
    ((rq, timer),) = [(rs, end) for rs, end in (chain(p, "BLEED_CMD") for p in on_net(nl.name("BLEED_CMD"))
                                                if kind(p) == "R")
                      if end != nl.name("COM") and res(end, nl.on(u, "IN-"))
                      and any(kind(q) == "C" for q in nl.between(end, "COM"))]
    caps = [p for p in nl.between(timer, "COM") if kind(p) == "C"]
    switch = [p for p in nl.parts.values() if p.mpn.startswith("TMUX1102")]
    rc = [p for s in switch for p in res(timer, s.pins["1"])]
    upper, lower, feedback = (Network(nl, a, plus).parts for a in ("3V3", "COM", out))
    comparators = [p.ref for p in nl.parts.values() if p.mpn.startswith("TLV3201")]
    return dict(u=u, rq=rq, rc=rc, caps=caps, upper=upper, lower=lower, feedback=feedback, ok=out,
                timer=timer, switch=[s.ref for s in switch], comparators=comparators)


def the_and(nl):
    """U404: the comparator on +5V with BLEED_REF on its IN-."""
    (u,) = [p for p in nl.parts.values() if p.mpn.startswith("TLV3201") and nl.on(p, "VCC") == nl.name("+5V")
            and nl.on(p, "IN-") == nl.name("BLEED_REF")]
    return u


def gate_drive(nl) -> tuple:
    """(the part whose output drives the bleed MOSFET's gate, the resistor between them)."""
    gate = nl.on(nl.one("NTMFS5C628NL"), "G")
    found = [(u, r) for u in nl.parts.values() if u.mpn.startswith(("TLV3201", "UCC27517A"))
             for r in nl.between(nl.on(u, "OUT"), gate) if kind(r) == "R"]
    assert len(found) == 1, [u.ref for u, _ in found]
    return found[0]


def subckt(nl, corner: str) -> tuple[str, dict]:
    """The sheet as a subcircuit with the corner's values, and the limiter's parts."""
    c, parts = CORNERS[corner], limiter(nl)
    params = {ref: f"ib={c['ib']}" for ref in parts["comparators"]}
    params[parts["u"].ref] += f" vos={c['vos']}"
    # the switch follows its SEL after its slowest transition time. With the model's own 1 ns the solver stalled
    # ("timestep too small", at the switch's D as it closed) in four of these runs
    params |= {ref: f"ileak={c['ilk']} vth={c['sel']} tt={T_TRAN}" for ref in parts["switch"]}
    params[nl.one("NTMFS5C628NL").ref] = f"vth={c['fet']}"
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
        step: float = 1e-3, tmax: float = 1e-3, interp: bool = False, extra: tuple = ()) -> sim.Result:
    """interp: keep only every step's point (ngspice's interp option), for long runs whose every time step would
    not fit in memory; the integrators and the peak hold below still see every time step. extra: more vectors to
    write out."""
    c = CORNERS[corner]
    text, parts = subckt(nl, corner)
    drain = node(nl.on(nl.one("NTMFS5C628NL"), "D"))
    ohms = bleed_ohms(nl)
    switch_on = f"x1.x_{parts['switch'][0].lower()}.on"
    circuit = "\n".join([
        f"X1 {' '.join(NODES[p] for p in PORTS)} flyback",
        # VIN and MID through 1 mOhm: an ideal source straight across their 50 uF and 350 uF left the solver
        # nothing to settle at the drive's edges ("timestep too small" at vvin#branch)
        "Vvin vins 0 20", "Rvin vins vin 1m", f"Vmid mids 0 {MID_MAX}", "Rmid mids mid 1m",
        "Rsense isense 0 1meg", "Rvsw vsw 0 1meg", "Rmidf midf 0 1meg",
        "Rgdrv gdrv 0 1e9", "Rrdrv rdrv 0 1e9",
        supplies or f"V10 v10 0 10\nV9 v9 0 9.3\nV5 v5 0 5\nV3 v3 0 {c['v3']}",
        request.format(high=c["v3"] - c["drop"]),
        # ibl: the bleed's current in A; onf: 1 while it conducts more than ON_A; en: the bleed's energy in J, the
        # integral of i^2 R over its parts (each part takes its share of R); efet: the MOSFET's, of v x i; tn: the
        # bleed's on-time in s; pl: how long the present pulse has lasted, pk its highest yet; tq: how long the
        # request has been high; ts: how long the switch has been on, charging the timer (its own state, so a
        # partly closed switch counts in part); nb: how many times the switch has closed (each rise of its state,
        # less the same through 1 µs, integrated over 1 µs, counts one: the drive is never on for less than 17 µs);
        # lin: how long the MOSFET has conducted with more than 1 V across it, that is not fully on
        f"Bibl ibl 0 V=V(mid,{drain})/{ohms}",
        f"Bonf onf 0 V=0.5*(1+tanh((V(ibl)-{ON_A})*1e5))",
        f"Ben 0 en I=V(ibl)^2*{ohms}", "Cen en 0 1", "Ren en 0 1e12",
        f"Befet 0 efet I=V({drain})*V(ibl)", "Cefet efet 0 1", "Refet efet 0 1e12",
        "Btn 0 tn I=V(onf)", "Ctn tn 0 1", "Rtn tn 0 1e12",
        "Bpl 0 pl I=V(onf)-(1-V(onf))*V(pl)*1e6", "Cpl pl 0 1", "Rpl pl 0 1e12",
        "Bpk 0 pk I=max(V(pl)-V(pk),0)", "Cpk pk 0 1n", "Rpk pk 0 1e18",
        "Btq 0 tq I=0.5*(1+tanh(50*(V(req)-1.6)))", "Ctq tq 0 1", "Rtq tq 0 1e12",
        f"Bts 0 ts I=V({switch_on})", "Cts ts 0 1", "Rts ts 0 1e12",
        f"Rnd {switch_on} nd 1k", "Cnd nd 0 1n",
        f"Bnb 0 nb I=max(V({switch_on})-V(nd),0)/1u", "Cnb nb 0 1", "Rnb nb 0 1e12",
        f"Blin 0 lin I=V(onf)*0.5*(1+tanh((V({drain})-1)*20))", "Clin lin 0 1", "Rlin lin 0 1e12",
        # from zero: the operating point would otherwise leave the bleed's leakage times 1e12 Ohm on en, which
        # costs the energy its precision
        ".ic v(en)=0 v(efet)=0 v(tn)=0 v(pl)=0 v(pk)=0 v(tq)=0 v(ts)=0 v(nb)=0 v(lin)=0",
        ".options interp" if interp else "",
        # Gear integration: the drawn template sets no method, and trapezoidal integration stalled ("timestep too
        # small") at the switch's sharp edges with its 1 ns follow
        ".options method=gear",
    ])
    measures = measures.replace("@ok@", node(parts["ok"])).replace("@t@", node(parts["timer"]))
    ok = node(parts["ok"])
    vectors = " ".join(["v(en) v(efet) v(tn) v(tq) v(ts) v(nb) v(lin)", f"v({ok})", *extra])
    measures += f"\nmeas tran longest max v(pk)\nlinearize {vectors}\n" \
                f"set wr_vecnames\nset wr_singlescale\nwrdata waves.txt {vectors}"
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


def check_counted(result: sim.Result, label: str) -> None:
    """The switch counted at least all the time the bleed conducted, less MISMATCH each time it closed (once if it
    never did); the MOSFET was never left half on: at most T_LIN in each turn-on and turn-off of the drive, which
    closes and opens the switch."""
    end = lambda v: float(result.waves[v][-1])
    on, counted, linear = end("v(tn)"), end("v(ts)"), end("v(lin)")
    closed = max(round(end("v(nb)")), 1)
    sim.note(f"{label}_conducted_s", on)
    sim.note(f"{label}_counted_s", counted)
    sim.note(f"{label}_closings", end("v(nb)"))
    sim.note(f"{label}_linear_s", linear)
    assert on <= counted + closed * MISMATCH, \
        f"the bleed conducted {on * 1e3:.3f} ms, the switch counted {counted * 1e3:.3f} ms, closing {closed} times"
    assert linear <= 2 * closed * T_LIN, \
        f"the MOSFET spent {linear * 1e6:.1f} µs half on, the switch closing {closed} times"


def check_ratings(nl, result: sim.Result, label: str) -> dict:
    """Each bleed part against its ratings: the most average power in any 10 s, the longest pulse against the
    one-pulse curve, and the most on-time in any 10 s against the repeated-pulse curve. Returns the figures."""
    chain, ohms = bleed_chain(nl), bleed_ohms(nl)
    on, energy, fet = windows(result.waves, WINDOW)
    longest = result.meas["longest"]
    sim.note(f"{label}_mosfet_avg_w", fet / WINDOW)
    assert fet / WINDOW <= FET_W, f"MOSFET: {fet / WINDOW:.3f} W on average in the worst {WINDOW} s"
    check_counted(result, label)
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


# ------------------------------------------------------------------------------- 0: the timer switch's inverter

T_PD = 55e-9                # s: a TLV3201's tPD at most, -40 to 125 °C (SBOS561C p. 5)
# The bleed MOSFET's gate while it is on: 5.07 nF, the slope of its gate charge above the plateau (3 V at 16.5 nC to
# 10 V at 52 nC, onsemi p. 4 figure 8; typical), with 50% more for the part, as in the flyback sheet's sums
CHARGE_SPREAD = 1.5
C_GATE_ON = CHARGE_SPREAD * (52 - 16.5) * 1e-9 / 7
ON_LEAST = 61e-6            # s: the drive's shortest on-interval but for one per limiter cycle (flyback sheet)
V3 = (3.248, 3.377)         # V: 3V3 (flyback sheet)
STEP_MARGIN = 0.2           # V: how far beyond BLEED_REF each edge of the drive goes at once, at least


def test_the_timer_switch_follows_the_drive(nl):
    """The timer's switch is on while its SEL is low, and SEL is the drive inverted by a comparator on +5V against
    BLEED_REF. The drive is U404's output, and the MOSFET's gate is not on it: it meets only inputs and resistors, which
    take less than the 4 mA that U404's output limits are given at. So each edge is one step from near one rail to near
    the other, past BLEED_REF by STEP_MARGIN or more, and the switch follows within the comparator's and its own delay.
    As it opens it counts that much more than the drive, never less, the safe direction; at every closing that leaves
    the shortest pulse at 150 ms or more and a 126 ms request whole."""
    drive = the_and(nl)
    (sw,) = [p for p in nl.parts.values() if p.mpn.startswith("TMUX1102")]
    (inv,) = [p for p in nl.parts.values() if p.mpn.startswith("TLV3201") and nl.on(p, "OUT") == sw.pins["4"]]
    out = nl.on(drive, "OUT")
    assert (nl.on(inv, "IN-"), nl.on(inv, "IN+"), nl.on(inv, "VCC")) == (out, nl.name("BLEED_REF"), nl.name("+5V"))
    ohms = lambda a, b: Network(nl, a, b).ohms()
    up3, up5, down = ohms("3V3", "BLEED_REF"), ohms("+5V", "BLEED_REF"), ohms("BLEED_REF", "COM")
    fitted = [p for p in nl.parts.values() if not p.dnp and out in p.pins.values() and p.symbol != "Connector:TestPoint"]
    assert not [p.ref for p in fitted if kind(p) not in ("R", "") or p.symbol.startswith(("Device:D", "Transistor"))]
    assert gate_drive(nl)[0] is not drive, "the drive meets the MOSFET's gate"
    amps, short_of_5v, over_com = TLV_OUT
    load = sum(V5[1] / (si(p.value, "Ω") * (1 - R_TOL)) for p in fitted if kind(p) == "R")
    assert load < amps, f"{load * 1e3:.2f} mA on U404's output"

    def reference(sign, v3, v5):
        a, b, c = up3 * (1 - sign * R_TOL), up5 * (1 - sign * R_TOL), down * (1 + sign * R_TOL)
        return (v3 / a + v5 / b) / (1 / a + 1 / b + 1 / c)
    # BLEED_REF with the same +5V as the drive, and U406's offset
    low, high = lambda v5: reference(-1, V3[0], v5) - VOS, lambda v5: reference(+1, V3[1], v5) + VOS
    fall = min(low(v5) - over_com for v5 in V5)
    rise = min(v5 - short_of_5v - high(v5) for v5 in V5)
    late = T_PD + T_TRAN
    figures = f"rising step {rise:.3f} V past BLEED_REF; falling step {fall:.3f} V past it; the switch opens " \
              f"{late * 1e9:.0f} ns after the drive falls, at most"
    print(figures)
    sim.note("inverter_fall_margin_v", fall)
    sim.note("inverter_rise_margin_v", rise)
    assert min(rise, fall) >= STEP_MARGIN, figures
    assert late <= MISMATCH, figures
    pulse = first_pulse(nl, "short", 0.0) / (1 + late / ON_LEAST)
    assert pulse >= PULSE[0] and pulse >= SHORT_REQUEST, f"{figures}; the shortest pulse {pulse * 1e3:.1f} ms"
    # the drawn sheet: a 10 ms request
    d, on, sel = node(out), f"x1.x_{sw.ref.lower()}.on", node(sw.pins["4"])
    m = run(nl, "duty", request_source("low", f"PWL(0 0 {START} 0 {START + 1e-5} {{high}} {START + 0.01} {{high}} "
                                              f"{START + 0.01 + 1e-5} 0)"), stop=START + 0.02, step=1e-5, tmax=1e-6,
            measures="\n".join([
                f"meas tran on_late trig v({d}) val=1.5 rise=1 targ v({on}) val=0.5 rise=1",
                f"meas tran off_late trig v({d}) val=2.5 fall=1 targ v({on}) val=0.5 fall=1",
                f"meas tran sel_low max v({sel}) from={START + 1e-3} to={START + 9e-3}",
                f"meas tran sel_high min v({sel}) from={START + 0.012} to={START + 0.02}"])).meas
    for way in ("on", "off"):
        late = m[f"{way}_late"]
        sim.note(f"switch_{way}_late_s", late)
        assert 0 <= late <= T_PD + T_TRAN, f"the switch goes {way} {late * 1e9:.0f} ns after the drive"
    assert m["sel_low"] < SEL_VIL and m["sel_high"] > SEL_VIH


# How long the bleed conducts after its drive falls. The gate falls at C_GATE_ON's slope to the plateau, QGD crosses it,
# and Ciss takes it below conduction (onsemi pp. 2 and 4, all typical; no maximum is given)
QGD, C_ISS = 4.5e-9, 3.6e-9         # C at 48 V; F
# V above the MOSFET's threshold: the plateau at the bleed's 0.66 A, and where it conducts ON_A, by its model's law
PLATEAU, STOPS = 0.24, 0.046


# The MOSFET's temperature here, °C. No thermal figure of the project is Q403's own, so it is the board's hottest: 25 °C
# and the 65 K of every tolerance (TEMP_RISE, test_hw_flyback.py; test_hw_board.py calls 90 °C the board's hottest). Its
# own heating, FET_W's sums at 40 K/W, is about 1 K more and not counted. FET_VTH's 0.98 V, in the simulations, is
# at 70 °C and no source says that is Q403's
HOTTEST = 25 + TEMP_RISE
VTH_HOT = 1.2 - 5e-3 * (HOTTEST - 25)   # V: the least threshold, less 5 mV/K (onsemi p. 2)
# The MOSFET's safe area at the bleed's highest voltage: 1.2 A for 10 ms (onsemi p. 4 figure 11, case 25 °C, one
# pulse), taken down in a straight line to nothing at TJ 175 °C (p. 1)
SOA_A, SOA_S = 1.2 * (175 - HOTTEST) / (175 - 25), 10e-3


# UCC27517A, TI SLUSBQ0C: its output sinks through 1.2 Ohm at most (p. 6: ROL, VDD 4.5 V, 10 mA, -40 to 140 °C; the
# gate's 52 mA here is about a hundredth of its typical 4 A peak, so the same resistance is taken), and follows its
# input within 26 ns (p. 7: tD1 at most, VDD 4.5 V)
UCC_ROL, UCC_TD = 1.2, 26e-9
UCC_VON = 4.65              # V: its highest turn-on (p. 6, -40 to 140 °C)


def turns_off(driver, vcc: float, series: float, charge: float, vth: float = VTH_HOT) -> tuple[float, float]:
    """From the drive's fall until the bleed is off, and how much of that the MOSFET is half on (from the plateau's
    start), s: the driver at its weakest; the MOSFET at the threshold; `charge` times its typical gate charge."""
    assert driver.mpn.startswith("UCC27517A"), f"{driver.ref}, a {driver.mpn}: these figures are the UCC27517A's"
    amps = lambda gate: gate / (series + UCC_ROL)
    plateau, off = vth + PLATEAU, vth + STOPS

    def falls(start, end, farads, steps=200):
        edges = np.linspace(start, end, steps + 1)
        return sum(farads * (a - b) / amps((a + b) / 2) for a, b in zip(edges, edges[1:]))
    half_on = charge * (QGD / amps(plateau) + falls(plateau, off, C_ISS))
    return UCC_TD + charge * falls(vcc, plateau, C_GATE_ON / CHARGE_SPREAD) + half_on, half_on


@pytest.mark.parametrize("charge", [1.0, CHARGE_SPREAD], ids=["typical-charge", "50%-more-charge"])
def test_the_bleed_turns_off_within_what_its_sums_allow(nl, charge):
    """From the drive's fall until the bleed is off, against MISMATCH, and how long of it the MOSFET is half on, against
    T_LIN; at or under passes. The switch's own opening delay would shorten the first, but has no stated minimum, so
    none is credited. Turn-on is shorter: the gate then has over twice the voltage to drive it across the plateau.

    By hand, from datasheet figures. The driver's resistance and delay are datasheet limits, the resistance given at 10 mA
    and taken as the same at the gate's 52 mA. The MOSFET's gate charge has typical figures only, so the 50% more is an
    allowance. The MOSFET is at 90 °C, the board's hottest (HOTTEST).

    First, as ordinary checks in both cases, nothing exceeds a rating. The bleed resistors: with this much uncounted at
    every closing, 61 µs apart, the longest pulse and then the largest share of time the limiter allows. The MOSFET,
    which T_LIN protects: the bleed's current at the full voltage stays inside its safe area, whose 10 ms is far longer
    than a transition; one transition's energy is under that area's; and every transition of the worst 10 s, with its
    conduction, averages FET_W at most."""
    driver, r410 = gate_drive(nl)
    ends = [turns_off(driver, v5, si(r410.value, "Ω") * (1 + sign * R_TOL), charge) for v5 in V5 for sign in (-1, 1)]
    after, half_on = (max(times) for times in zip(*ends))
    longest = max(first_pulse(nl, c, 0.0, open_pin=0.0) for c in CORNERS) + after
    # the switch's share of time at the trip level if the request added nothing to the timer
    share = max(thresholds(nl, c, 1e6)["dstar"] * 1e6 for c in CORNERS) * (1 + after / ON_LEAST)
    on = longest + share * (WINDOW - longest)
    amps = MID_MAX / bleed_ohms(nl)
    # V I / 2: at most what a transition with one of them at full value and the other on a straight line takes
    energy = MID_MAX * amps / 2 * half_on
    fet = (2 * on / ON_LEAST * energy + amps ** 2 * 3.3e-3 * on) / WINDOW      # 3.3 mOhm at most, VGS 4.5 V (p. 2)
    figures = f"the bleed conducts {after * 1e6:.4f} µs after its drive falls, against {MISMATCH * 1e6:g} µs, the MOSFET " \
              f"half on for {half_on * 1e6:.4f} µs of it, against {T_LIN * 1e6:g} µs; then on {share:.2%} of the time, " \
              f"{on:.4f} s in any {WINDOW:g} s; MOSFET {energy * 1e6:.1f} µJ a transition of " \
              f"{MID_MAX * SOA_A * SOA_S * 1e3:.0f} mJ, {amps:.3f} A of {SOA_A:.3f} A, {fet * 1e3:.0f} mW on average"
    for p in bleed_chain(nl):
        peak = amps ** 2 * si(p.value, "Ω") * (1 - hot_low(p))
        curve = curves(p.mpn)
        limit, average = allowed(curve["repeated"], on), peak * on / WINDOW
        figures += f"; {p.ref} {peak:.2f} W of {limit:.2f} W, {average:.3f} W on average"
        assert peak <= limit and peak <= allowed(curve["one pulse"], longest), figures
        assert average <= float(PARTS[p.mpn]["max_w"]), figures
    assert amps <= SOA_A and half_on <= SOA_S and energy <= MID_MAX * SOA_A * SOA_S and fet <= FET_W, figures
    print(figures)
    assert after <= MISMATCH and half_on <= T_LIN, figures


V5_LOST = 0.111             # V: +5V at rest with its regulator lost and nothing else (test_hw_board.py's back-feed sum)
IGSS = 100e-9               # A: the MOSFET's gate leakage at most (onsemi p. 2, VGS 20 V, 25 °C; taken when hot too)
TLV_IB = 5e-9               # A: a TLV3201 input's bias at most, -40 to 125 °C (SBOS561C p. 5)


def test_the_bleeds_driver_is_supplied_and_rests_off(nl):
    """The bleed MOSFET's gate has a UCC27517A of its own, behind the AND's output. It works from U404's rail, +5V, whose
    least is over the driver's highest turn-on, with 100 nF of its own beside the other parts' there. Its spare input,
    IN-, is tied to COM: tied to nothing, the pull-up inside would turn the driver off for good.

    With its input open (U404's output lost, or U404 without a supply) the resistor from IN+ to COM holds it low against
    what still reaches the net, U404's hysteresis resistor and U406's bias. The driver's own pull-down is not counted: it
    has only a typical value (230 kOhm, p. 12), though the datasheet says a floating input leaves the output low (p. 13).

    With its supply absent the output cannot stand above VDD by any path the datasheet draws, and the gate's own resistor
    takes the MOSFET's leakage to COM. A lost +5V is not at 0 V: what other rails feed into it leaves V5_LOST. After a
    housekeeping stop U604 may go on feeding it, and it may rest near 1.4 V (test_hw_board.py, known open), over the
    MOSFET's least threshold: there only the datasheet's word holds the gate, that under its lockout the output is low
    whatever its inputs do (p. 12). No supply is given down to which that is true."""
    driver, _ = gate_drive(nl)
    gate = nl.on(nl.one("NTMFS5C628NL"), "G")
    drive = nl.on(the_and(nl), "OUT")
    com = nl.name("COM")
    assert driver.mpn.startswith("UCC27517A"), f"{driver.ref}, a {driver.mpn}, drives the gate itself"
    assert (nl.on(driver, "IN+"), nl.on(driver, "IN-")) == (drive, com)
    assert (nl.on(driver, "VDD"), nl.on(driver, "GND")) == (nl.name("+5V"), com)
    assert V5[0] >= UCC_VON, f"{V5[0]} V, {UCC_VON} V"
    on_5v = [p for p in nl.parts.values() if p.ref.startswith("U") and nl.name("+5V") in p.pins.values()]
    caps = [p for p in nl.between("+5V", "COM") if kind(p) == "C" and si(p.value, "F") >= 100e-9]
    assert len(caps) >= len(on_5v), f"{len(caps)} capacitors for {[p.ref for p in on_5v]}"
    # the input open
    down, up = Network(nl, drive, "COM"), Network(nl, drive, "BLEED_IN")
    assert down.parts, "nothing holds the driver's input low"
    rest = V3[1] * down.most / (down.most + up.least) + TLV_IB * down.most
    assert rest < UCC_IN[0], f"IN+ rests at {rest:.3f} V"
    # the supply absent, and the input open, whose output is low: the gate behind its own resistor
    off = Network(nl, gate, "COM")
    lost = V5_LOST + IGSS * off.most
    figures = f"IN+ open rests at {rest * 1e3:.0f} mV of {UCC_IN[0]} V; the gate at {lost * 1e3:.0f} mV at most with +5V " \
              f"lost, {IGSS * off.most * 1e3:.0f} mV with the output low, against {VTH_HOT:.3f} V"
    print(figures)
    assert lost < VTH_HOT, figures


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
    # +9V3 and -/+5V rise together, 3V3 2 ms later; 10V first. The order of +5V and 3V3 is not guaranteed, and 3V3 is
    # probably first (housekeeping sheet): test_5v_rising_after_3v3_fires_no_pulse runs that order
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
    check_no_pulse(nl, corner, POWER[event].format(v3=CORNERS[corner]["v3"]))


def check_no_pulse(nl, corner: str, supplies: str) -> None:
    """Nothing is asked for and the supplies move: every gate stays off, and the open BLEED_CMD low."""
    m = run(nl, corner, "Rreq req 0 1e9", supplies=supplies, stop=0.1, step=1e-4, measures="\n".join([
        "meas tran i_max max v(ibl) from=1m to=0.1",
        "meas tran gate_bleed max v(x1.n_bleed_gate) from=0 to=0.1",
        "meas tran gate_pri max v(x1.n_pri_gate) from=0 to=0.1",
        "meas tran gate_rect max v(x1.n_rect_gate) from=0 to=0.1",
        "meas tran v_request max v(req) from=0 to=0.1"])).meas
    assert m["i_max"] < OFF_SUPPLY_A
    assert max(m["gate_bleed"], m["gate_pri"], m["gate_rect"]) < 0.5
    assert m["v_request"] < 0.05


# 3V3 first, +5V late. The order is not guaranteed: 3V3 soft-starts in 1.8 ms typical (TPS560430X, SLVSE22B p. 6), and
# +5V (LT3032-5, 10 nF on BYP) takes about 15 ms typical. That is inferred from a sister part, the LT1761 (1761sff
# p. 15); the LT3032's datasheet gives no figure, and neither gives a maximum. +5V is taken as a straight ramp from the
# moment 3V3 starts, so it passes U406's 2.7 V after 2.7/5 of it.
LATE_5V = 15e-3             # s: +5V's ramp, typical
VALID_5V = 2.7              # V: U406's least supply (TLV3201, SBOS561C p. 4)
BELOW_VALID = LATE_5V * VALID_5V / 5    # s: 8.1 ms, U406 without a valid output
OPEN_PIN = 0.039            # V: the open BLEED_CMD, at most (flyback sheet)
FLOOR_LAG_RECORDED = 11.07e-3    # s: a sum, so exact


def late_5v(nl, corner: str, ramp: float) -> str:
    """The supplies: 3V3 up from 20 ms to 22 ms, +5V from 20 ms over `ramp`. U406 at its worst: its model drives SEL
    from 2.2 V up, and the datasheet promises nothing below 2.7 V, so a switch (0.1 Ohm) holds SEL at COM, which keeps
    the timer charging, until +5V reaches 2.7 V. Its control is COM less +5V, so it closes below that."""
    (switch,) = [p for p in nl.parts.values() if p.mpn.startswith("TMUX1102")]
    return "\n".join(["V10 v10 0 10", "V9 v9 0 PWL(0 0 19m 0 20m 9.3)", f"V5 v5 0 PWL(0 0 20m 0 {0.020 + ramp} 5)",
                      f"V3 v3 0 PWL(0 0 20m 0 22m {CORNERS[corner]['v3']})",
                      f"Shold {node(switch.pins['4'])} 0 0 v5 swhold",
                      f".model swhold sw(vt=-{VALID_5V} vh=0 ron=0.1 roff=1e12)"])


def first_pulse(nl, corner: str, lag: float, open_pin: float = OPEN_PIN) -> float:
    """The first pulse by hand, from the drawn values at the corner: the timer starts where the open pin and the bias
    and leakage through its resistor hold it, charges for `lag` with the bleed off, then from the request to its trip
    level. Nothing is allowed for the charge that leaks away before the request (15 s time constant)."""
    c, parts = CORNERS[corner], limiter(nl)
    ohms = lambda key: sum(si(p.value, "Ω") for p in parts[key]) * (1 + c[key] * R_TOL)
    rq, rc, v3 = ohms("rq"), ohms("rc"), c["v3"]
    tau = sum(si(p.value, "F") for p in parts["caps"]) * (1 + c["c"] * C_TOL) / (1 / rq + 1 / rc)
    ends = lambda request: ((v3 / rc + request / rq) - c["ib"]) / (1 / rq + 1 / rc)      # where the charging heads
    v = open_pin + (c["ilk"] - c["ib"]) * rq
    v = ends(open_pin) + (v - ends(open_pin)) * math.exp(-lag / tau)
    high = ends(v3 - c["drop"])
    return tau * math.log((high - v) / (high - thresholds(nl, corner)["trip"]))


@pytest.mark.parametrize("ramp", [LATE_5V, 2 * LATE_5V], ids=lambda v: f"{v * 1e3:.0f}ms")
def test_5v_rising_after_3v3_fires_no_pulse(nl, ramp):
    """As the test above, with 3V3 first, at the corner whose timer fills fastest."""
    check_no_pulse(nl, "short", late_5v(nl, "short", ramp))


def test_the_first_pulse_is_whole_with_5v_rising_after_3v3(nl):
    """At the typical lag, a request 65 ms after +5V is up gets a pulse of 150-250 ms, at the corner where the timer
    fills fastest and the pulse is shortest. first_pulse() must not promise more than the simulation gives."""
    wave = f"PWL(0 0 {START} 0 {START + 1e-5} {{high}})"
    m = run(nl, "short", request_source("open", wave), supplies=late_5v(nl, "short", LATE_5V), stop=0.5, step=1e-4,
            measures="\n".join(["meas tran t_on when v(onf)=0.5 rise=1", "meas tran t_off when v(onf)=0.5 fall=1",
                                "meas tran filled find v(@t@) at=0.099"])).meas
    pulse, summed = m["t_off"] - m["t_on"], first_pulse(nl, "short", BELOW_VALID)
    figures = f"{pulse * 1e3:.2f} ms, by hand {summed * 1e3:.2f} ms, the timer at {m['filled']:.3f} V before it"
    print(figures)
    assert PULSE[0] <= pulse <= PULSE[1], figures
    assert summed <= pulse, figures


def test_how_long_5v_may_lag_before_the_first_pulse_is_short(nl):
    """The margin: how long +5V may spend below 2.7 V with 3V3 up before the first pulse reaches the 150 ms floor, from
    the shortest pulse and the timer's fastest fill. No datasheet gives a maximum for this time. Typical is about
    8 ms, inferred from a sister part. Beyond the margin the first pulse is shorter than 150 ms, but a 126 ms request
    is still served whole until the lag is more than 20 ms longer."""
    lags = np.arange(0, 60e-3, 1e-5)
    pulses = np.array([first_pulse(nl, "short", lag) for lag in lags])
    margin, served = (float(lags[pulses >= least][-1]) for least in (PULSE[0], SHORT_REQUEST))
    figures = f"150 ms floor at {margin * 1e3:.2f} ms of lag, 126 ms at {served * 1e3:.2f} ms; typical " \
              f"{BELOW_VALID * 1e3:.1f} ms"
    print(figures)
    keep(margin, FLOOR_LAG_RECORDED, 2e-5, figures)
    assert BELOW_VALID < margin, figures
    assert served >= margin + 20e-3, figures


@pytest.mark.parametrize("corner", CORNERS)
def test_commands_without_their_drivers_rail_leave_the_gates_off(nl, corner):
    """BLEED_CMD high with +5V absent; GATE_DRV and RECT_DRV high with 10V and +9V3 absent.
    Absent is 0 V here. That is ASSUMED for a housekeeping stop: if U604 goes on conducting, +9V3 and +5V may rest at
    up to 1.39 V (tests/test_hw_board.py::test_kill_while_both_rails_fall_together), where only the drivers' lockout
    holds the gates (test_the_bleeds_driver_is_supplied_and_rests_off)."""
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
    val = lambda key: sum(si(p.value, "Ω") for p in parts[key]) * (1 + c[key] * R_TOL)
    rq, ru, rd, rf = (val(key) for key in ("rq", "upper", "lower", "feedback"))
    rc = val("rc") or math.inf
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


# From about 11 kHz up the low-pass before the AND leaves less ripple than its hysteresis, so the drive is held on
# or off as by a steady level: 20 kHz to 10 MHz are run for 10 ms each in group 4, and steady levels for 30 s.
PWM_CASES = [_pwm_case(c, f, d, stop) for c in ("long", "duty") for f in (10.0, 1e3) for d, stop in DUTIES.items()]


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
    d = dstar(stretch(d)), found by halving (to 1/1024 of the whole range), and the stretch there. Short pulses may
    not pass the low-pass at all (stretch 0), so the search spans every duty."""
    lo, hi = 0.0, 1.0
    for _ in range(10):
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


# ------------------------------------------------------------------------------- 4: any waveform (Ruling AG)


def decision(nl, corner: str) -> dict:
    """The request levels (V, as an average over a fast modulation) at which the AND turns the bleed's drive on
    from off and off from on, BLEED_OK high, from the drawn values at the corner's supplies: BLEED_SUM sums the
    request and BLEED_OK, and reaches U404's IN+ directly or through a resistor, with feedback from its output if
    drawn; IN- is BLEED_REF."""
    c, parts = CORNERS[corner], limiter(nl)
    u = the_and(nl)
    plus, minus, out = nl.on(u, "IN+"), nl.on(u, "IN-"), nl.on(u, "OUT")
    def res(a, b):
        found = Network(nl, a, b)
        return [found.ohms()] if found.parts else []
    (total,) = [other(nl, p, "BLEED_CMD") for p in nl.parts.values() if kind(p) == "R"
                and nl.name("BLEED_CMD") in p.pins.values() and res(other(nl, p, "BLEED_CMD"), parts["ok"])]
    (rc,), (rk,) = res("BLEED_CMD", total), res(total, parts["ok"])
    rin = res(total, plus)[0] if total != plus else 0.0
    rfb = (res(out, plus) or [math.inf])[0]
    v3, v5 = c["v3"], 5.0
    ref = (v3 / res("3V3", minus)[0] + v5 / res("+5V", minus)[0]) / sum(
        1 / r for r in (res("3V3", minus)[0], res("+5V", minus)[0], res(minus, "COM")[0]))

    def inp(vcmd, vout):
        g = 1 / rc + 1 / rk + (0 if math.isinf(rfb) else 1 / (rin + rfb))
        s = (vcmd / rc + v3 / rk + (0 if math.isinf(rfb) else vout / (rin + rfb))) / g
        return s + (0 if math.isinf(rfb) else (vout - s) * rin / (rin + rfb))

    level = lambda vout: (ref - inp(0, vout)) / (inp(1, vout) - inp(0, vout))
    return dict(on=level(0.0), off=level(v5), high=v3 - c["drop"])


FAST = (20e3, 100e3, 500e3, 2e6, 10e6)    # Hz
FAST_RUN = 10e-3                          # s of modulated request
NEAR = 0.02                               # duty, either side of a threshold


def _fast_case(freq: float, duty: str):
    return pytest.param(freq, duty, marks=pytest.mark.xdist_group(f"bleed_fast_{freq:g}Hz"), id=f"{freq:g}Hz-{duty}")


# "on-", "on+": from no request, a modulation whose average is just under or over the level that turns the drive
# on; "off-", "off+": from a held request (the drive on), just under or over the level that turns it off; and the
# review's three cases at 2 MHz (review 2 of 0f05e63: 22%, 25%, and 20% with the least threshold).
FAST_CASES = [_fast_case(f, d) for f in FAST for d in ("on-", "on+", "off-", "off+")] \
    + [_fast_case(2e6, d) for d in ("0.20", "0.22", "0.25")]


@pytest.mark.parametrize("freq,duty", FAST_CASES)
def test_a_fast_request_never_leaves_the_bleed_half_on_or_uncounted(nl, freq, duty):
    """At the duty corner (the switch's SEL threshold at 1.35 V, the MOSFET's at 0.98 V): for 10 ms of a request
    modulated at 20 kHz to 10 MHz, the switch counts all the bleed's conduction, the MOSFET is never left half on,
    and it takes at most FET_W."""
    levels = decision(nl, "duty")
    name, sign = duty[:-1], duty[-1:]
    held = name == "off"
    d = float(duty) if name not in ("on", "off") else levels[name] / levels["high"] + (NEAR if sign == "+" else -NEAR)
    period = 1 / freq
    first = START + (1e-3 if held else 0.0)
    request = "\n".join([
        f"Vpw pw 0 PULSE(0 1 {first} 1n 1n {d * period - 2e-9} {period})",
        f"Brq rq 0 V={{high}}*((time > {START} && time < {first}) ? 1 : V(pw))",
        "Sreq rq req one 0 swreq", "Vone one 0 1", ".model swreq sw(vt=0.5 vh=0.1 ron=50 roff=1e12)"])
    stop = first + FAST_RUN
    r = run(nl, "duty", request, stop=stop, step=1e-6, tmax=period / 8, interp=True)
    label = f"fast_{freq:g}_{duty}"
    sim.note(f"{label}_duty", d)
    fet_w = float(r.waves["v(efet)"][-1]) / (stop - START)
    sim.note(f"{label}_mosfet_avg_w", fet_w)
    sim.note(f"{label}_bleed_avg_w", float(r.waves["v(en)"][-1]) / (stop - START))
    check_counted(r, label)
    assert fet_w <= FET_W, f"MOSFET: {fet_w:.3f} W on average"


LEVEL_RUN = 30.0            # s: long enough for a pulse, its rest and the next pulse


def _level_case(corner: str, level: str):
    return pytest.param(corner, level, marks=pytest.mark.xdist_group("bleed_levels"), id=f"{corner}-{level}")


# Volts, or just under or over the level that turns the drive on (from no request) or off (from a held request)
LEVEL_CASES = [_level_case(c, v) for c in ("long", "duty") for v in ("0.5", "1.0", "on-", "on+", "off-", "off+", "2.5")]


@pytest.mark.parametrize("corner,level", LEVEL_CASES)
def test_a_steady_level_keeps_the_bleed_within_its_ratings(nl, corner, level):
    """BLEED_CMD held at a steady level for 30 s, as a pin left in analogue mode would hold it: the drive switches
    cleanly, the switch counts the bleed's conduction and the parts stay within their ratings. The "off" levels
    follow 0.1 s of a held request."""
    levels = decision(nl, corner)
    name, sign = level[:-1], level[-1:]
    v = float(level) if name not in ("on", "off") else levels[name] + (1 if sign == "+" else -1) * NEAR * levels["high"]
    held = f"{START + 1e-5} {{high}} {START + 0.1} {{high}} {START + 0.1 + 1e-5}" if name == "off" \
        else f"{START + 1e-5}"
    r = run(nl, corner, request_source("low", f"PWL(0 0 {START} 0 {held} {v})"), stop=START + LEVEL_RUN,
            step=10e-3, interp=True)
    label = f"level_{corner}_{level}"
    sim.note(f"{label}_v", v)
    check_ratings(nl, r, label)


RAMP_CASES = [pytest.param(c, s, marks=pytest.mark.xdist_group("bleed_levels"), id=f"{c}-{s:g}s")
              for c in ("long", "duty") for s in (10.0, 1.0)]


@pytest.mark.parametrize("corner,ramp", RAMP_CASES)
def test_a_slow_ramp_keeps_the_bleed_within_its_ratings(nl, corner, ramp):
    """BLEED_CMD ramped from 0 to 3V3 and back down, each way taking ramp seconds, then low until 15 s after."""
    up, down = START + ramp, START + 2 * ramp
    r = run(nl, corner, request_source("low", f"PWL(0 0 {START} 0 {up} {{high}} {down} 0)"), stop=down + 15.0,
            step=10e-3, interp=True)
    check_ratings(nl, r, f"ramp_{corner}_{ramp:g}")

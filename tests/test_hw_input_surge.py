# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The input sheet when a supply is switched onto the sockets through bench leads, the right way round and reversed.

ngspice runs a circuit written here from the sheet's netlist: each value is read from the fitted part, and what a
part does beyond its value comes from its datasheet, with the source given. Everything on the input nodes must stay
inside its absolute maximum ratings. These runs led to R101, the INA237 and the 30 V suppressor (design section 12).

For the few hundred microseconds simulated, the LM74700 and the LM51581 are both still off: the LM74700 turns its
MOSFET on only once its pump capacitor has charged past 5.8 V, at least 220 nF x 5.8 V / 600 µA = 2.1 ms (p. 7), and
the LM51581 waits for its soft start. So the MOSFET conducts through its body diode only, and SW is the LM51581's
switch, off, with its body diode to PGND. The pump capacitor is left out: VCAP has nothing else on it, so it rides
on ANODE through the capacitor and nothing appears across it.
"""
import pytest

import netlist
import sim
import spice
from netlist import kind, si
from test_hw_input import (CATHODE_ANODE, FLYBACK_CERAMIC_V, I_SURGE, I_SURGE_REVERSED, INA_DIFF, LM51581_SW_MAX, PARTS,
                           SHEET, TVS_IPP, TVS_RS, TVS_VBR, one, other, protection, rated, span)

pytestmark = pytest.mark.xdist_group("input_surge")

# Bench leads (coordinator's rulings): from a short twisted pair, 0.5 µH, to two metres held apart, 3 to 5 µH; each
# at 50 mOhm and at a low-resistance 20 mOhm.
LEAD_L, LEAD_R = (0.5e-6, 1.5e-6, 3e-6, 5e-6), (0.050, 0.020)
# The fuse at its nominal cold resistance, Littelfuse 453 p. 2: the least damping the datasheet supports.
FUSE_COLD = 0.0125
# Suppressor: largest breakdown and the slope to its clamp figure (test_hw_input), and about 1 nF, as an SMC part of
# this voltage has (Brightking SMCJ, p. 4, Fig. 4, read at 30 V stand-off, bidirectional).
TVS_C = 1e-9
# MOSFET: onsemi NTMFS5C628NL/D Rev. 1. p. 4, Fig. 7: Coss is about 4 nF at 0 V and falls to 1.7 nF at 25 V. Taken
# as 4 nF throughout, which couples the most charge from ANODE to the drain.
FET_COSS = 4e-9
# Hybrid capacitor C101: Panasonic ZA, at most 28 mOhm (parts.csv); it is taken at half that, as lower ESR damps
# less, and at both ends of its ±20%. Ceramics forwards are at half their value, as design section 4.1 takes the
# flyback's three 10 µF at 29.4 V (30 µF to 15 µF); reversed, the drain and VIN stay near 0 V and the ceramics keep
# their value. 2 mOhm each.
HYBRID_ESR_LOW, HYBRID_TOL, CERAMIC_DERATE, CERAMIC_ESR = 0.028 / 2, 0.20, 0.5, 0.002
FLYBACK_CERAMIC = 30e-6
# Output side: Panasonic ZC hybrid C111 at -20% and half of its 30 mOhm.
OUT_HYBRID_ESR_LOW = 0.030 / 2
# Coupled inductor: Bourns gives no leakage. Taken as k = 0.98.
K_COUPLED = 0.98
# PMEG6020ER, Nexperia, 1 January 2023, p. 1: 60 V reverse.
RECTIFIER_V = 60.0

MODELS = """
.model dbody D(IS=1e-9 N=1 RS=3m CJO=1n TT=20n BV=60 IBV=250u)
.model dpmeg D(IS=2e-6 N=1.05 RS=60m CJO=150p BV=60)
.model dsw D(IS=1e-12 RS=0.1 CJO=100p)
"""

STOP = 400e-6


def legs(nl, net):
    """Each capacitor from net to GNDP, with the resistor in series with it, or None."""
    gnd = nl.name("GNDP")
    found = []
    for part in nl.parts.values():
        if kind(part) == "C" and nl.name(net) in part.pins.values():
            far = other(nl, part, net)
            found.append((part, None if far == gnd else one(nl.between(far, gnd), "R")))
    return found


def capacitor(part, node: str, hybrid: float, ceramic: float, esr_hybrid: float) -> list[str]:
    """The part from node to its own node <ref>_e, at its value with the factors given, and its ESR from there."""
    if part.symbol == "Device:C_Polarized":
        return [f"C{part.ref} {node} {part.ref}_e {si(part.value, 'F') * hybrid}",
                f"R{part.ref} {part.ref}_e {part.ref}_r {esr_hybrid}"]
    return [f"C{part.ref} {node} {part.ref}_e {span(part)[0] * ceramic}",
            f"R{part.ref} {part.ref}_e {part.ref}_r {CERAMIC_ESR}"]


def circuit(nl, volts: float, lead_l: float, lead_r: float, hybrid_tol: float) -> str:
    fet, ideal, source, drain = protection(nl)
    gnd = nl.name("GNDP")
    shunt, filt = nl.one("ERJ-8BWFR010V"), nl.one("SPM6530T-R47M170")
    c_in = one(nl.between(source, gnd), "C")
    c_out = one(nl.between(drain, gnd), "C")
    ceramic = CERAMIC_DERATE if volts > 0 else 1.0
    lines = [MODELS,
             f"Vs src 0 PWL(0 0 1u 0 1.1u {volts})",
             f"Rlead src a1 {lead_r}", f"Llead a1 plus {lead_l}",
             f"Rfuse plus anode {FUSE_COLD}",
             f"C{c_in.ref} anode 0 {span(c_in)[0]}",
             f"Ctvs anode 0 {TVS_C}", "Vtvs anode tvs 0",
             # the suppressor both ways: (V - VBR) / RS above its largest breakdown, smoothed over 50 mV
             f"Btvs tvs 0 I = {0.05 / TVS_RS} * (uramp((v(tvs) - {TVS_VBR[1]}) / 0.05)"
             f" + ln(1 + exp(-abs((v(tvs) - {TVS_VBR[1]}) / 0.05)))"
             f" - uramp((-v(tvs) - {TVS_VBR[1]}) / 0.05) - ln(1 + exp(-abs((-v(tvs) - {TVS_VBR[1]}) / 0.05))))",
             "Dbody anode drain dbody", f"Coss drain anode {FET_COSS}"]
    lines += capacitor(c_out, "drain", 1, ceramic, 0) + [f"V{c_out.ref} {c_out.ref}_r 0 0"]
    lines += [f"Rshunt drain meas {span(shunt)[0]}", f"Lfilt meas vin {si(filt.value, 'H')}"]
    # everything from VIN to GNDP on this sheet; the damping resistor at its smallest, through Vdamp
    damping = [r for _, r in legs(nl, "VIN") if r is not None]
    assert len(damping) <= 1
    for part, r in legs(nl, "VIN"):
        lines += capacitor(part, "vin", 1 + hybrid_tol, ceramic, HYBRID_ESR_LOW)
        lines += [f"Vdamp {part.ref}_r {part.ref}_d 0", f"R{r.ref} {part.ref}_d 0 {span(r)[0]}"] if r \
            else [f"V{part.ref} {part.ref}_r 0 0"]
    # left out as too small to matter: the UVLO divider's 63 kOhm and the chips' bias currents
    lines += [f"Cflyback vin fb_e {FLYBACK_CERAMIC * ceramic}", f"Rflyback fb_e 0 {CERAMIC_ESR}"]
    # the SEPIC, off: winding 1-3 from VIN to SW, C110 to winding 2-4 and the rectifier; dots at 1 and 2
    u, lc = nl.one("LM51581"), nl.one("SRF1280-470M")
    l = si(lc.value, "H")
    c_cpl = one(nl.between(nl.on(u, "SW"), lc.pins["4"]), "C")
    lines += [f"La vin sw_r {l}", "Ra sw_r sw 0.07", f"Lb 0 x_r {l}", "Rb x_r x 0.07", f"K1 La Lb {K_COUPLED}",
              f"Ccpl sw x {span(c_cpl)[0] * ceramic}", "Dsw 0 sw dsw", "Drect x out dpmeg"]
    for part, r in legs(nl, "10V"):
        assert r is None
        if part.symbol == "Device:C_Polarized":
            lines += [f"C{part.ref} out {part.ref}_e {si(part.value, 'F') * (1 - HYBRID_TOL)}",
                      f"R{part.ref} {part.ref}_e 0 {OUT_HYBRID_ESR_LOW}"]
        else:
            lines += [f"C{part.ref} out {part.ref}_e {span(part)[0]}", f"R{part.ref} {part.ref}_e 0 {CERAMIC_ESR}"]
    # the feedback and EN dividers as loads on 10V: R110 + R111 and R112 + R113
    lines += ["Rfb out 0 30k", "Ren out 0 200k"]
    return "\n".join(lines)


MEASURES = """
meas tran anode_max max v(anode)
meas tran anode_min min v(anode)
meas tran drain_max max v(drain)
meas tran drain_min min v(drain)
meas tran meas_max max v(meas)
meas tran meas_min min v(meas)
meas tran vin_max max v(vin)
meas tran vin_min min v(vin)
meas tran sw_max max v(sw)
let vcpl = v(sw) - v(x)
meas tran cpl_max max vcpl
meas tran cpl_min min vcpl
meas tran out_max max v(out)
let vrect = v(out) - v(x)
meas tran rect_max max vrect
let vds = v(drain) - v(anode)
meas tran vds_max max vds
meas tran vds_min min vds
meas tran tvs_i_max max i(vtvs)
meas tran tvs_i_min min i(vtvs)
let ilead = abs(i(vs))
meas tran lead_i_max max ilead
let i2 = i(vs) * i(vs)
meas tran lead_i2t integ i2
let ishunt = abs(v(drain) - v(meas)) / @rshunt@
meas tran shunt_i_max max ishunt
let pshunt = (v(drain) - v(meas)) * (v(drain) - v(meas)) / @rshunt@
meas tran shunt_e integ pshunt
let idamp = abs(i(vdamp))
meas tran damp_i_max max idamp
let pdamp = i(vdamp) * i(vdamp) * @rdamp@
meas tran damp_e integ pdamp
"""


def run(volts: float, lead_l: float, lead_r: float, hybrid_tol: float = -HYBRID_TOL):
    nl = netlist.read(SHEET)
    damping = [r for _, r in legs(nl, "VIN") if r is not None]
    assert len(damping) == 1, "C101 is damped by a resistor in series with it"
    measures = (MEASURES.replace("@rshunt@", str(span(nl.one("ERJ-8BWFR010V"))[0]))
                .replace("@rdamp@", str(span(damping[0])[0])))
    drawn = circuit(nl, volts, lead_l, lead_r, hybrid_tol)
    result = sim.run("drawn", None, {"lib": spice.MODELS, "subckt": "", "circuit": drawn,
                                     "step": "10n", "stop": f"{STOP} 0 20n", "measures": measures})
    m = result.meas
    print({k: round(v, 3) for k, v in m.items()})
    for name in ("anode_max", "anode_min", "drain_max", "drain_min", "meas_max", "meas_min", "vin_max", "sw_max",
                 "vds_max", "vds_min", "tvs_i_max", "tvs_i_min", "lead_i_max", "lead_i2t", "damp_e", "shunt_e"):
        sim.note(name, m[name])
    return m, nl


def inside_every_rating(m, nl):
    """Every part with a pin on the four input nodes stays inside its range at the node's peaks."""
    _, _, source, drain = protection(nl)
    measured = other(nl, nl.one("ERJ-8BWFR010V"), drain)
    peaks = {source: (m["anode_min"], m["anode_max"]), drain: (m["drain_min"], m["drain_max"]),
             measured: (m["meas_min"], m["meas_max"]), nl.name("VIN"): (m["vin_min"], m["vin_max"])}
    found, unknown = rated(nl, set(peaks))
    assert unknown == []
    for ref, pin, (lo, hi) in found:
        low, high = peaks[nl.parts[ref].pins[pin]]
        assert lo <= low and high <= hi, (ref, pin, (low, high), (lo, hi))
    fet = nl.one("NTMFS5C628NL")
    assert max(-m["vds_min"], m["vds_max"]) <= float(PARTS[fet.mpn]["max_v"])
    assert CATHODE_ANODE[0] <= m["vds_min"] and m["vds_max"] <= CATHODE_ANODE[1]
    assert max(-m["tvs_i_min"], m["tvs_i_max"]) <= TVS_IPP
    # the monitor's inputs never see more than ±40 V across them
    assert m["shunt_i_max"] * span(nl.one("ERJ-8BWFR010V"))[1] <= INA_DIFF


@pytest.mark.parametrize("hybrid_tol", (-HYBRID_TOL, HYBRID_TOL))
@pytest.mark.parametrize("lead_r", LEAD_R)
@pytest.mark.parametrize("lead_l", LEAD_L)
def test_switching_29v4_onto_the_sockets_stays_inside_every_rating(lead_l, lead_r, hybrid_tol):
    m, nl = run(29.4, lead_l, lead_r, hybrid_tol)
    inside_every_rating(m, nl)
    # the datasheet check in test_hw_input.py takes at least this current through the suppressor
    assert m["tvs_i_max"] <= I_SURGE
    # VIN's other parts: the flyback's ceramics, the LM51581's SW and the coupling capacitor
    assert m["vin_max"] <= FLYBACK_CERAMIC_V
    assert m["sw_max"] <= LM51581_SW_MAX
    u, lc = nl.one("LM51581"), nl.one("SRF1280-470M")
    c_cpl = one(nl.between(nl.on(u, "SW"), lc.pins["4"]), "C")
    assert max(m["cpl_max"], -m["cpl_min"]) <= float(PARTS[c_cpl.mpn]["max_v"])
    # the 10 V side, charged through C110 and the rectifier while the converter is off
    for part, _ in legs(nl, "10V"):
        assert m["out_max"] <= float(PARTS[part.mpn]["max_v"]), part.ref
    assert m["rect_max"] <= RECTIFIER_V


@pytest.mark.parametrize("lead_l", LEAD_L)
def test_reversed_leads_leave_the_mosfet_monitor_and_suppressor_inside_their_ratings(lead_l):
    m, nl = run(-29.4, lead_l, LEAD_R[1])
    assert m["anode_min"] < -29.4, "the leads are reversed"
    inside_every_rating(m, nl)
    assert -m["tvs_i_min"] <= I_SURGE_REVERSED

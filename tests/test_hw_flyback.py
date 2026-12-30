# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The flyback sheet: T1, the primary MOSFET and its driver, the rectifier and its driver, the clamp, the snubber,
the MID capacitors, the bleed and the ripple filter (design section 4.3).

Every check reads the fitted parts from the sheet's netlist. Datasheet figures carry their source and page.
tests/test_hw_flyback_bleed.py simulates the bleed's time limiter.
"""
import math
import pathlib
import re

import pytest

import erc
import kicad
import netlist
from netlist import kind, si
from hw_common import PARTS, Network, other, span

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "flyback.kicad_sch"
PORTS = ["GATE_DRV", "ISENSE", "ISENSE_RTN", "RECT_DRV", "VSW", "MID", "MID_F", "+9V3", "+5V", "3V3", "COM",
         "BLEED_CMD", "V3_BAD"]

VIN_MIN, VIN_MAX = 4.5, 29.4    # V (design section 2)
N = 10 / 6                      # T1's turns ratio, secondary to primary (design section 4.3)
# Rails, worst case: 10V (input sheet), +9V3 as the rectifier's driver must take it (housekeeping, brief), +5V and
# 3V3 (housekeeping.py: LT3032-5 4.83-5.17 V, TPS560430X 3.248-3.377 V).
V10 = (9.7, 10.3)
V9V3 = (7.5, 10.2)
V5 = (4.83, 5.17)
V3V3 = (3.248, 3.377)
# Highest voltages the power stage reaches, the limits of tests/test_power_stage.py: drain 80 V, VSW 120 V.
DRAIN_PEAK, VSW_PEAK = 80.0, 120.0
MID_MAX = 35.5                  # V, the highest MID the output trips allow (Task 13: MID 34.5-35.5 V)

# Ceramic capacitors' DC bias: Samsung CL32A106KBJNNNE, product page data (typical, 25 °C): 42.81% of the value
# left at 29.4 V and 38.78% at 32 V. X5R: ±15% from -55 to 85 °C (Samsung specification p. 2). Tolerance 10%.
DC_BIAS = {"CL32A106KBJNNNE": {29.4: 0.4281, 32.0: 0.3878}}
X5R_TEMP = 0.85
# What design sections 4.1 and 4.3 ask the ceramics to leave
CERAMIC_LEFT = {"VIN": (29.4, 15e-6), "MID": (32.0, 12e-6), "MID_F": (32.0, 22e-6)}

# BSC093N15NS5, Infineon Rev 2.2, p. 3: RDS(on) at most 9.3 mOhm at VGS 10 V and 10.5 mOhm at 8 V, 25 °C; no
# maximum is given below 8 V. p. 3: VGS(th) at most 4.6 V.
SR_RDS_MAX = {10.0: 9.3e-3, 8.0: 10.5e-3}
SR_VTH_MAX = 4.6
SR_GATE_SHORT = 0.63            # V below 8 V at +9V3's least: recorded in flyback.py and the task report
# UCC27517A, TI SLUSBQ0C p. 6: VOH at most 130 mV below VDD at 10 mA with VDD 4.5 V (90 mV at 12 V)
UCC_VOH_DROP = 0.13
# Its inputs, p. 6, -40 to 140 °C, whatever VDD is: IN- is read as high from 2.4 V at most and as low to 1.0 V at least
UCC_IN = (1.0, 2.4)
# IN-'s own pull-up to VDD, Ohm. The datasheet draws it as 200 kOhm (p. 12) and gives no limit. The strongest it can be
# follows from the supply current under the lockout (p. 6, VDD 3.4 V, -40 to 140 °C): 145 µA at most with both inputs at
# GND, which holds the pull-up's 3.4 V / R; the part's own share of that is 20 µA at least, the least current with IN+
# at GND and IN- at VDD, where no pull resistor carries any. The pull-up is taken as a plain resistor.
UCC_PULL_UP = 200e3
UCC_PULL_UP_LEAST = 3.4 / (145e-6 - 20e-6)
# TLV3201, TI SBOS561C, -40 to 125 °C, each at 4 mA: the output is at most 0.35 V under VCC (p. 6, at VCC 2.7 V; 0.17 V
# at 5 V, p. 5) and at most 0.225 V over GND (p. 5, at VCC 5 V; 0.325 V at 2.7 V, p. 6)
TLV_OUT = (4e-3, 0.35, 0.325)

BLEED_OHMS = 54.0               # two 27 Ohm parts in series (design section 4.3)
BLEED_LONGEST = 0.25            # s, the longest pulse the brief allows
TEMP_RISE = 65.0                # K over which a resistor's temperature coefficient counts
SNUB_LOSS = 0.9                 # W in the snubber resistor at 29.4 V in (brief; tests/test_power_stage.py)

# Absolute or recommended maxima: UCC27517A VDD 18 V recommended (SLUSBQ0C p. 5); TLV3201 5.5 V (SBOS561C p. 4);
# gate to source ±20 V for all three MOSFETs (BSC070N10NS5 p. 3, BSC093N15NS5 p. 3, NTMFS5C628NL/D p. 1).
UCC_VDD_MAX, TLV_VCC_MAX, VGS_MAX = 18.0, 5.5, 20.0
PULL_DOWN_MAX = 100e3           # pins.md: BLEED_CMD needs a pull-down of 100 kOhm at most


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def resistors(nl, a: str, b: str) -> list:
    return [p for p in nl.between(a, b) if kind(p) == "R"]


def pins_on(nl, net: str) -> list[tuple[str, str]]:
    """(reference, pin number) of every pin on the net."""
    return sorted((p.ref, n) for p in nl.parts.values() for n, on in p.pins.items() if on == nl.name(net))


def bleed_chain(nl) -> list:
    """The resistors in series from MID to the bleed switch's drain, in order."""
    drain, mid = nl.on(nl.one("NTMFS5C628NL"), "D"), nl.name("MID")

    def walk(net, chain):
        if net == drain:
            return chain
        for p in nl.parts.values():
            if kind(p) == "R" and p not in chain and net in p.pins.values():
                far = other(nl, p, net)
                if far == drain or (far != mid and len(pins_on(nl, far)) == 2):
                    found = walk(far, chain + [p])
                    if found:
                        return found
        return None
    chain = walk(mid, [])
    assert chain, "no resistors from MID to the bleed switch"
    return chain


def hot_low(part) -> float:
    """How far below its value a resistor may sit: its tolerance and its temperature coefficient over 65 K, both
    from its description in parts.csv."""
    d = PARTS[part.mpn]["description"]
    return float(re.search(r"([\d.]+)%", d)[1]) / 100 + float(re.search(r"±(\d+) ppm/K", d)[1]) * 1e-6 * TEMP_RISE


def curves(mpn: str) -> dict[str, list[tuple[float, float]]]:
    """The pulse curves in a part's parts.csv description, as (seconds, watts) points: "one pulse (...) W@s ..."
    and "repeated (...) W@s ..."."""
    found = {}
    for name, points in re.findall(r"(one pulse|repeated) \([^)]*\) W@s ((?:[\d.]+@[\d.]+[ ,]*)+)",
                                   PARTS[mpn]["description"]):
        found[name] = sorted((float(s), float(w)) for w, s in re.findall(r"([\d.]+)@([\d.]+)", points))
    assert set(found) == {"one pulse", "repeated"}, f"{mpn}: pulse curves not found in parts.csv"
    return found


def allowed(points: list[tuple[float, float]], seconds: float) -> float:
    """The power a curve allows for a pulse this long: straight between its points on log scales, and its first
    point's power for anything shorter. Longer than its last point it allows nothing."""
    if seconds <= points[0][0]:
        return points[0][1]
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        if seconds <= t1:
            return p0 * (seconds / t0) ** (math.log(p1 / p0) / math.log(t1 / t0))
    return 0.0


def drivers(nl) -> list:
    """(driver, MOSFET) for the primary, the rectifier and the bleed: each driver's output reaches its MOSFET's gate."""
    pairs = []
    for fet in (nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5"), nl.one("NTMFS5C628NL")):
        gate = nl.on(fet, "G")
        found = [u for u in nl.parts.values() if u.mpn.startswith("UCC27517A")
                 and any(kind(r) == "R" for r in nl.between(nl.on(u, "OUT"), gate))]
        assert len(found) == 1, f"{fet.ref}: drivers {[u.ref for u in found]}"
        pairs.append((found[0], fet))
    return pairs


def v3_bad_levels(nl) -> tuple[float, float, float]:
    """V3_BAD at U402's IN-, V: (the least it is when the comparator drives it high on +5V at its least, the most when
    it drives it low, the most with nothing driving it at all). The pull-down is what is drawn; the driver's own pull-up
    is left out of the first and at its strongest, from +9V3 at its most, in the others. High: the comparator's output
    is within 0.35 V of +5V, or it gives 4 mA or more into the pull-down, since an output gives no less current the
    further it is pulled from its rail."""
    amps, drop, rise = TLV_OUT
    down = Network(nl, "V3_BAD", "COM")
    high = min(V5[0] - drop, amps * down.least)
    alone = V9V3[1] * down.most / (UCC_PULL_UP_LEAST + down.most)
    assert V9V3[1] / UCC_PULL_UP_LEAST <= amps
    return high, min(rise, alone), alone


def test_references_are_4xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+4\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports; KiCad reports nothing else, except that the ports of ISENSE and
    ISENSE_RTN each meet only R401 here. T1's footprint is drawn by hardware/tools/t1_footprint.py.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl)
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == sorted(PORTS)
    known = [(v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m]
    assert sorted(known) == [("isolated_pin_label", "/: Hierarchical Label 'ISENSE'"),
                             ("isolated_pin_label", "/: Hierarchical Label 'ISENSE_RTN'")]


def clamp_diode(nl):
    """The clamp's ES1D: the one with its anode on the primary MOSFET's drain. The sheet's other is on the gate."""
    drain = nl.on(nl.one("BSC070N10NS5"), "D")
    (d,) = [p for p in nl.parts.values() if p.mpn.startswith("ES1D") and p.pins["2"] == drain]
    return d


def test_values_are_those_of_section_4_3(nl):
    t1, prim, rect = nl.one("T1"), nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5")
    assert nl.on(t1, "P2") == nl.on(prim, "D")
    assert nl.on(t1, "S1") == nl.on(rect, "D") == nl.name("VSW")
    assert nl.on(rect, "S") == nl.name("COM")
    # 10 mOhm in the source, 3 W, with separate sense pads: 1 and 4 carry the current, 2 is ISENSE, 3 ISENSE_RTN
    shunt = nl.one("RLP25FEGR010")
    assert si(shunt.value) == pytest.approx(10e-3) and float(PARTS[shunt.mpn]["max_w"]) >= 3
    assert shunt.pins["1"] == nl.on(prim, "S") and shunt.pins["4"] == nl.name("GNDP")
    assert shunt.pins["2"] == nl.name("ISENSE") and shunt.pins["3"] == nl.name("ISENSE_RTN")
    # clamp: drain, ES1D, SMCJ20A, SMCJ20A, VIN, all forward from the drain
    es1d = clamp_diode(nl)
    tvs = [p for p in nl.parts.values() if p.mpn == "SMCJ20A" and not p.dnp]
    assert len(tvs) == 2
    first = [p for p in tvs if p.pins["1"] == es1d.pins["1"]]
    assert len(first) == 1
    second = [p for p in tvs if p is not first[0]][0]
    assert second.pins["1"] == first[0].pins["2"] and second.pins["2"] == nl.name("VIN")
    # snubber: 68 Ohm and 680 pF in series from VSW to COM
    cap = [p for p in nl.parts.values() if kind(p) == "C" and nl.name("VSW") in p.pins.values()]
    assert len(cap) == 1 and si(cap[0].value, "F") == pytest.approx(680e-12)
    middle = other(nl, cap[0], "VSW")
    assert [si(r.value, "Ω") for r in resistors(nl, middle, "COM")] == [68]
    # MID: three EEHZA1H101P, + on MID
    hybrid = [p for p in nl.parts.values() if p.mpn == "EEHZA1H101P"]
    assert len(hybrid) == 3
    assert all(p.pins["1"] == nl.name("MID") and p.pins["2"] == nl.name("COM") for p in hybrid)
    # bleed: two 27 Ohm pulse resistors in series from MID through the switch to COM
    chain, switch = bleed_chain(nl), nl.one("NTMFS5C628NL")
    assert [(p.mpn, si(p.value, "Ω")) for p in chain] == [("CRGP2512F27R", 27)] * 2
    assert sum(si(p.value, "Ω") for p in chain) == BLEED_OHMS
    assert nl.on(switch, "S") == nl.name("COM")
    # ripple filter: 1 µH with 100 Ohm across, MID to MID_F; 47 µF in series with 0.2 Ohm on MID_F
    coil = nl.one("FNR5020S1R0MT")
    assert si(coil.value, "H") == pytest.approx(1e-6)
    assert sorted(coil.pins.values()) == sorted([nl.name("MID"), nl.name("MID_F")])
    assert [si(r.value, "Ω") for r in resistors(nl, "MID", "MID_F")] == [100]
    damped = nl.one("EEHZC1H470P")
    assert damped.pins["1"] == nl.name("MID_F")
    assert [si(r.value, "Ω") for r in resistors(nl, damped.pins["2"], "COM")] == [pytest.approx(0.2)]


def test_r401_sense_pads_have_their_own_nets(nl):
    """Pad 2 is ISENSE and pad 3 ISENSE_RTN, each alone on its net apart from its port; pad 3 is not GNDP: the
    trips sheet decides where the sense return meets GNDP (Ruling AD)."""
    shunt = nl.one("RLP25FEGR010")
    assert shunt.pins["3"] != nl.name("GNDP")
    assert pins_on(nl, "ISENSE") == [(shunt.ref, "2")]
    assert pins_on(nl, "ISENSE_RTN") == [(shunt.ref, "3")]


def test_r401_sense_pads_take_no_paste(nl):
    """The land (TA-I TRLP-250S008F p. 3) has only a sensing trace at pads 2 and 3: no paste there, only on the
    current pads 1 and 4."""
    footprint = nl.one("RLP25FEGR010").footprint.split(":")[1]
    text = (ROOT / "hardware" / "lib" / "upsu.pretty" / f"{footprint}.kicad_mod").read_text()
    pads = dict(re.findall(r'\(pad "(\d)" smd \w+\n(?:.*\n)*?\t\t\(layers ([^)]*)\)', text))
    assert sorted(pads) == ["1", "2", "3", "4"]
    assert ["F.Paste" in pads[n] for n in "1234"] == [True, False, False, True]


def test_t1_polarity_blocks_the_rectifier_while_the_primary_conducts(nl):
    """T1's dots are at P1 and S1: while P1 is above P2, S1 is n times that above S2 (simulation/models/t1.inc).
    With the primary on, P1 is at VIN and P2 near 0, so S1, the rectifier's drain, sits at MID + n x VIN above COM,
    its source: the body diode, from source to drain, is reversed and the rectifier blocks."""
    assert "On-time: V(s1,s2) = n * V(p1,p2)." in (ROOT / "simulation" / "models" / "t1.inc").read_text()
    t1, rect, link = nl.one("T1"), nl.one("BSC093N15NS5"), nl.one("SolderJumper-2_Open")
    assert sorted(link.pins.values()) == sorted([nl.name("VIN"), nl.on(t1, "P1")])
    assert nl.on(t1, "S2") == nl.name("MID") and nl.on(t1, "S1") == nl.on(rect, "D")
    assert nl.on(rect, "S") == nl.name("COM")
    # while blocking it holds MID + n x VIN, at most 35.5 + 1.667 x 29.4 = 84.5 V, inside its rating
    assert MID_MAX + N * VIN_MAX <= float(PARTS[rect.mpn]["max_v"])


def test_t1_primary_link_is_an_open_solder_jumper(nl):
    link = nl.one("SolderJumper-2_Open")
    assert link.symbol == "Jumper:SolderJumper_2_Open" and "_Open_" in link.footprint and not link.dnp


def test_capacitor_ratings(nl):
    """On VIN, MID and MID_F: 50 V. On T1's drains (the primary drain and VSW): C0G, 200 V or more."""
    for net in ("VIN", "MID", "MID_F"):
        caps = [p for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()]
        assert caps
        for p in caps:
            assert float(PARTS[p.mpn]["max_v"]) >= 50, f"{p.ref} on {net}"
    prim = nl.one("BSC070N10NS5")
    for net in (nl.on(prim, "D"), nl.name("VSW")):
        caps = [p for p in nl.parts.values() if kind(p) == "C" and net in p.pins.values()]
        if net == nl.name("VSW"):
            assert caps, "no snubber capacitor on VSW"
        for p in caps:
            d = PARTS[p.mpn]["description"]
            assert re.search(r"\b(C0G|NP0)\b", d) and float(PARTS[p.mpn]["max_v"]) >= 200, p.ref


def ceramic_left(nl, net: str, volts: float) -> float:
    """The ceramics from net to COM or GNDP: their least value, left at volts and at the worst temperature."""
    total = 0.0
    for p in nl.parts.values():
        if kind(p) == "C" and nl.name(net) in p.pins.values() and p.mpn in DC_BIAS:
            assert other(nl, p, net) in (nl.name("COM"), nl.name("GNDP"))
            total += span(p)[0] * DC_BIAS[p.mpn][volts] * X5R_TEMP
    return total


@pytest.mark.parametrize("net", CERAMIC_LEFT)
def test_ceramics_leave_what_the_design_asks(nl, net):
    volts, least = CERAMIC_LEFT[net]
    assert ceramic_left(nl, net, volts) >= least


def test_snubber_resistor_is_rated_2_w(nl):
    cap = [p for p in nl.parts.values() if kind(p) == "C" and nl.name("VSW") in p.pins.values()][0]
    (r,) = resistors(nl, other(nl, cap, "VSW"), "COM")
    rating = float(PARTS[r.mpn]["max_w"])
    assert rating >= 2 and rating >= 2 * SNUB_LOSS


def test_drivers_inputs_and_gates_have_their_resistors(nl):
    """Each driver's input has a resistor to the driver's ground, its output reaches the gate through a gate resistor,
    and each MOSFET's gate has a resistor to its own source. So with a supply absent or rising every gate sits off. The
    primary driver's IN- is at its ground, and the bleed's; the rectifier's is V3_BAD, with resistors to ground."""
    for driver, fet in drivers(nl):
        ground = nl.on(driver, "GND")
        if fet.mpn == "BSC093N15NS5":
            assert nl.on(driver, "IN-") == nl.name("V3_BAD")
            assert Network(nl, nl.on(driver, "IN-"), ground).parts, f"{driver.ref} IN-"
        else:
            assert nl.on(driver, "IN-") == ground
        assert resistors(nl, nl.on(driver, "IN+"), ground), f"{driver.ref} IN+"
        assert len(resistors(nl, nl.on(driver, "OUT"), nl.on(fet, "G"))) == 1
        assert resistors(nl, nl.on(fet, "G"), nl.on(fet, "S")), f"{fet.ref} gate"


def test_the_rectifiers_driver_reads_v3_bad(nl, record_property):
    """V3_BAD (trips_output's comparator on +5V) at U402's inverting input: high, on +5V at its least, it is over the
    2.4 V the input needs at most, so the rectifier's gate is low whatever RECT_DRV does. Low, or with +5V lost and
    nothing driving it, it is under the 1.0 V the input reads as low at least, against the input's own pull-up at its
    strongest: in normal use the driver follows RECT_DRV."""
    (rect,) = [d for d, f in drivers(nl) if f.mpn == "BSC093N15NS5"]
    assert nl.on(rect, "IN-") == nl.name("V3_BAD") and nl.on(rect, "IN+") == nl.name("RECT_DRV")
    high, low, alone = v3_bad_levels(nl)
    for name, volts in (("v3_bad_high", high), ("v3_bad_low", low), ("v3_bad_undriven", alone)):
        record_property(name, volts)
    assert high >= UCC_IN[1], f"{high:.3f} V"
    assert max(low, alone) <= UCC_IN[0], f"{low:.3f} V, {alone:.3f} V undriven"


def test_drivers_run_from_their_rails_with_decoupling(nl):
    """Primary driver on 10V and GNDP, the rectifier's on +9V3 and COM; each with 100 nF and 1 µF
    (SLUSBQ0C p. 20: a 0.1 µF ceramic close to VDD and a larger one beside it). The bleed's is on +5V and COM with 100
    nF alone: it switches at most every 43 µs, and its 100 Ohm gate resistor holds its peak to 52 mA."""
    supplies = {"BSC070N10NS5": ("10V", "GNDP"), "BSC093N15NS5": ("+9V3", "COM"), "NTMFS5C628NLT1G": ("+5V", "COM")}
    for driver, fet in drivers(nl):
        vdd, gnd = supplies[fet.mpn]
        assert nl.on(driver, "VDD") == nl.name(vdd) and nl.on(driver, "GND") == nl.name(gnd)
        caps = sorted(si(p.value, "F") for p in nl.between(vdd, gnd) if kind(p) == "C")
        assert 100e-9 in caps, f"{driver.ref}: {caps}"
        if fet.mpn == "NTMFS5C628NLT1G":
            (gate_r,) = resistors(nl, nl.on(driver, "OUT"), nl.on(fet, "G"))
            assert V5[1] / span(gate_r)[0] <= 60e-3
        else:
            assert any(c >= 1e-6 for c in caps), f"{driver.ref}: {caps}"


def test_bleed_cmd_has_its_pull_down(nl):
    found = resistors(nl, "BLEED_CMD", "COM")
    assert len(found) == 1 and span(found[0])[1] <= PULL_DOWN_MAX * 1.01


def test_rectifier_gate_drive_against_its_datasheet(nl, record_property):
    """+9V3 at its least, 7.5 V, less the driver's drop: 7.37 V on the gate, well above its 4.6 V threshold. The
    datasheet gives RDS(on) at 8 V at the lowest (p. 3): the gate falls 0.63 V short of that, recorded here and
    in flyback.py as a known gap."""
    (driver, fet), = [(d, f) for d, f in drivers(nl) if f.mpn == "BSC093N15NS5"]
    assert nl.on(driver, "VDD") == nl.name("+9V3")
    gate = V9V3[0] - UCC_VOH_DROP
    assert gate > SR_VTH_MAX
    short = max(0.0, min(SR_RDS_MAX) - gate)
    record_property("rectifier_gate_short_v", short)
    assert short == pytest.approx(SR_GATE_SHORT, abs=0.005)


def test_bleed_parts_take_the_longest_pulse_at_the_highest_mid(nl):
    """Each part, at its lowest value, at 35.5 V (the highest MID the output trips allow), for the longest pulse
    the brief allows: inside its one-pulse curve (parts.csv). tests/test_hw_flyback_bleed.py checks every pattern
    the limiter lets through."""
    chain = bleed_chain(nl)
    ohms = sum(si(p.value, "Ω") * (1 - hot_low(p)) for p in chain)
    for p in chain:
        power = MID_MAX ** 2 / ohms * si(p.value, "Ω") * (1 - hot_low(p)) / ohms
        assert power <= allowed(curves(p.mpn)["one pulse"], BLEED_LONGEST), f"{p.ref}: {power:.1f} W"


def test_voltage_ratings(nl):
    prim, rect, switch = nl.one("BSC070N10NS5"), nl.one("BSC093N15NS5"), nl.one("NTMFS5C628NL")
    assert float(PARTS[prim.mpn]["max_v"]) >= DRAIN_PEAK
    assert float(PARTS[rect.mpn]["max_v"]) >= VSW_PEAK
    assert float(PARTS[switch.mpn]["max_v"]) >= MID_MAX
    assert float(PARTS[clamp_diode(nl).mpn]["max_v"]) >= DRAIN_PEAK
    # gates: the driver's or comparator's supply at most
    assert max(V10[1], V9V3[1], V5[1]) <= VGS_MAX
    assert max(V10[1], V9V3[1]) <= UCC_VDD_MAX
    for u in (p for p in nl.parts.values() if p.mpn.startswith("TLV3201")):
        assert nl.on(u, "VCC") in (nl.name("+5V"), nl.name("3V3")) and V5[1] <= TLV_VCC_MAX
    # every capacitor on a rail of this sheet is rated for it
    for net, volts in (("10V", V10[1]), ("+9V3", V9V3[1]), ("+5V", V5[1]), ("3V3", V3V3[1])):
        for p in (p for p in nl.parts.values() if kind(p) == "C" and nl.name(net) in p.pins.values()):
            assert float(PARTS[p.mpn]["max_v"]) >= volts, p.ref

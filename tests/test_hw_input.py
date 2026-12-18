# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The input sheet: sockets, fuse, reverse protection, input current, the 10 V rail and 3V3P.

Every check reads the fitted parts from the sheet's netlist and takes the worst case of all their tolerances
together. Datasheet figures carry their source and page.
"""
import cmath
import csv
import itertools
import math
import pathlib
import re

import pytest

import kicad
import netlist
from netlist import kind, si

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEET = ROOT / "hardware" / "channel" / "input.kicad_sch"
with open(ROOT / "hardware" / "lib" / "parts.csv", newline="") as f:
    PARTS = {row["mpn"]: row for row in csv.DictReader(f)}

VIN_MIN, VIN_MAX = 4.5, 29.4    # V at the sockets (design section 2)
I_BOARD = 2.6                   # A, the board's input current at full load (brief)
I_10V = 0.3                     # A, what the 10 V rail must supply (brief)
FUSE_RATING = 5.0               # A, design section 4.1

# Fuse: Littelfuse 453 series, revised 06/15/17, p. 2: 5 A is 0.0125 Ohm, nominal, cold, at 10% of rated current.
# The datasheet gives no maximum. Assumed: 1.5 times that covers spread, the holder's contacts and heating at 2.6 A.
FUSE_R = 0.0125 * 1.5
# P-channel MOSFET: Infineon IPD90P04P4L-04 Rev. 1.2. p. 1: VGS +5/-16 V. p. 2: RDS(on) at most 6.6 mOhm at
# VGS = -4.5 V, 25 °C. p. 5, Fig. 8: 3.6 mOhm at 25 °C and 4.5 mOhm at 100 °C, typical, so 1.25 times when hot.
FET_RDS_ON, FET_HOT, FET_VGS_RATED, FET_VGS_MAX = 6.6e-3, 1.25, 4.5, 16.0
# Gate clamp: onsemi MMSZ5242B, Rev. 14, p. 3: 11.40-12.60 V at 20 mA; p. 2: 500 mW on FR-5.
VZ_MIN, VZ_MAX, ZENER_W = 11.4, 12.6, 0.5
# Input filter: TDK SPM6530T-R47M170, 20230214, p. 1: 3.63 mOhm at most.
FILTER_DCR = 3.63e-3
COPPER_HOT = 1 + 0.00393 * 75   # copper from 25 to 100 °C
# Current resistor: Panasonic ERJ-8BW, 29-Jan-20, p. 2: 10 mOhm has TCR 0 to +200 ppm/K.
SHUNT_TCR, HOT_RISE = 200e-6, 75
# INA226, TI SBOS547C p. 5: shunt input ±81.92 mV, bus 0-36 V.
INA_SHUNT_MAX, INA_BUS_MAX = 81.92e-3, 36.0

# LM51581, TI SNVSBZ7 (October 2021).
VREF = (0.99, 1.01)                     # p. 8
ILIM_MIN = 1.63                         # A, p. 8
RDS_SW = 0.300                          # Ohm at most, VBIAS = 3.5 V, p. 8
I_BIAS = 850e-6                         # A at most, p. 7
F_SPREAD = 0.118                        # fsw2 at RT = 49.3 kOhm is 388-492 kHz, ±11.8%, p. 8
T_OFF_MAX = (1 - 0.80) / 2.2e6          # DMAX1 is at least 80% at 2.2 MHz, p. 8
D_MAX_LOW_F = 0.90                      # DMAX2 is at least 90% at 220 kOhm, p. 8
T_ON_MIN = 80e-9                        # typical, p. 8
SW_MAX = 83.0                           # V, boost output, p. 6
OVP = 1.13                              # FB rising, at most, p. 8
UVLO_RISE, UVLO_FALL, I_UVLO = (1.425, 1.575), (1.370, 1.520), (4e-6, 6e-6)   # p. 7
BIAS_MIN = 3.2                          # V, recommended, p. 6
GM, ACS = 2e-3, 0.19                    # p. 8, typical only: taken as ±20%
TYP_ONLY = 0.20
# From TI's quick-start calculator for the LM5157/58 SEPIC (SNVR512, which the datasheet points to on p. 27):
# rise plus fall time 2 x 15 ns, gate charge 7 nC, slope compensation 10 µA into 50 kOhm each cycle.
T_SWITCH, Q_GATE, SLOPE = 30e-9, 7e-9, 10e-6 * 50e3
# Coupled inductor: Bourns SRF1280-470M, REV. 04/21, p. 1: 47 µH ±20% and 0.0898 Ohm at most with the windings in
# parallel, so each winding is 47 µH and 0.1796 Ohm.
WINDING_DCR, L_TOL = 2 * 0.0898, 0.20
# Rectifier: Nexperia PMEG6020ER, 1 January 2023, p. 4: 530 mV at most at 2 A, 25 °C.
VF = 0.53
# Output capacitors: Panasonic ZC series, 2022-04-01, p. 2: ±20%, ESR at most 30 mOhm at 100 kHz.
# Ceramics anywhere from nothing (DC bias) to 10% over.
HYBRID_TOL, HYBRID_ESR, CERAMIC = 0.20, 0.030, (0.0, 1.1)

# TPS70933, TI SBVS186G: EN must stay below 6.5 V (p. 4); on above 0.9 V (p. 6).
EN_MAX, EN_ON = 6.5, 0.9


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def tol(part) -> float:
    """The tolerance in parts.csv's description, such as "1%"."""
    m = re.search(r"(\d+(?:\.\d+)?) ?%", PARTS[part.mpn]["description"])
    assert m, f"{part.ref} ({part.mpn}): no tolerance in parts.csv"
    return float(m[1]) / 100


def span(part) -> tuple[float, float]:
    """Smallest and largest value of a resistor or capacitor."""
    value, t = si(part.value, netlist.UNITS[kind(part)]), tol(part)
    return value * (1 - t), value * (1 + t)


def one(parts: list, letter: str):
    found = [p for p in parts if kind(p) == letter]
    assert len(found) == 1, f"{len(found)} of kind {letter}: {[p.ref for p in parts]}"
    return found[0]


def other(nl, part, net: str) -> str:
    """The net on a two-pin part's other pin."""
    nets = list(part.pins.values())
    assert len(nets) == 2 and nl.name(net) in nets, f"{part.ref} is not on {net}"
    nets.remove(nl.name(net))
    return nets[0]


def refs(nl, net: str) -> set[str]:
    return {ref for ref, _ in nl.net(net)}


def path_resistance(nl) -> float:
    """Fuse, MOSFET, current resistor and filter, hot and at their largest."""
    nl.one("0154005"), nl.one("IPD90P04P4L"), nl.one("SPM6530T-R47M170")
    shunt = nl.one("ERJ-8BWFR010V")
    shunt_max = span(shunt)[1] * (1 + SHUNT_TCR * HOT_RISE)
    return FUSE_R + FET_RDS_ON * FET_HOT + shunt_max + FILTER_DCR * COPPER_HOT


# ---------------------------------------------------------------------------------------------------------- input


def test_socket_fuse_mosfet_filter_in_order(nl):
    red, black = nl.one("FCR7350R"), nl.one("FCR7350B")
    fuse, fet, tvs = nl.one("0154005"), nl.one("IPD90P04P4L"), nl.one("SMBJ33CA")
    shunt, filt = nl.one("ERJ-8BWFR010V"), nl.one("SPM6530T-R47M170")
    assert nl.on(black, "1") == nl.name("GNDP")
    plus = nl.on(red, "1")
    assert refs(nl, plus) == {red.ref, fuse.ref}, "nothing may bypass the fuse"
    fused = other(nl, fuse, plus)
    assert nl.on(fet, "D") == fused
    # the suppressor sits after the fuse, so the fuse opens if it shorts
    assert sorted(tvs.pins.values()) == sorted([fused, nl.name("GNDP")])
    assert refs(nl, fused) == {fuse.ref, fet.ref, tvs.ref}
    source = nl.on(fet, "S")
    measured = other(nl, shunt, source)
    assert other(nl, filt, measured) == nl.name("VIN")


def test_mosfet_rating_and_gate_clamp(nl):
    fet, zener = nl.one("IPD90P04P4L"), nl.one("MMSZ5242B")
    assert float(PARTS[fet.mpn]["max_v"]) >= 40
    gate, source = nl.on(fet, "G"), nl.on(fet, "S")
    assert (nl.on(zener, "K"), nl.on(zener, "A")) == (source, gate)
    pull = one(nl.between(gate, "GNDP"), "R")
    assert refs(nl, gate) == {fet.ref, zener.ref, pull.ref}
    # At 29.4 V the gate is held at GNDP and the zener takes the rest: |VGS| is at most its highest voltage.
    assert min(VIN_MAX, VZ_MAX) <= FET_VGS_MAX
    current = (VIN_MAX - VZ_MIN) / span(pull)[0]
    assert current * VZ_MAX <= ZENER_W
    assert current ** 2 * span(pull)[1] <= 0.1     # 0603, 100 mW


@pytest.mark.xfail(strict=True, reason="any current through fuse and MOSFET leaves |VGS| below the 4.5 V its "
                                        "RDS(on) is specified at: 4.43 V at 2.6 A. See the task 9 report.")
def test_mosfet_gate_drive_at_4v5(nl):
    """The gate sits at GNDP; the source is below the red socket by the fuse's and the MOSFET's own drop."""
    nl.one("IPD90P04P4L")
    vgs = VIN_MIN - I_BOARD * (FUSE_R + FET_RDS_ON * FET_HOT)
    assert vgs >= FET_VGS_RATED


def test_input_path_loses_at_most_0w35(nl):
    assert I_BOARD ** 2 * path_resistance(nl) <= 0.35


def test_ina226_measures_after_fuse_and_mosfet(nl):
    ina, fet, shunt = nl.one("INA226"), nl.one("IPD90P04P4L"), nl.one("ERJ-8BWFR010V")
    # pins by number, SBOS547C p. 3: 8 VBUS, 9 IN-, 10 IN+ (KiCad names them Vbus, Vin- and Vin+)
    source = nl.on(fet, "S")
    assert nl.on(ina, "10") == source
    assert nl.on(ina, "9") == other(nl, shunt, source)
    assert nl.on(ina, "8") in (nl.on(ina, "9"), nl.on(ina, "10"))
    for pin in ("A0", "A1", "GND"):
        assert nl.on(ina, pin) == nl.name("GNDP")
    assert nl.on(ina, "VS") == nl.name("3V3P")
    assert any(kind(p) == "C" for p in nl.between("3V3P", "GNDP")), "VS needs its 0.1 µF (SBOS547C p. 1)"
    for bus in ("SDA", "SCL"):
        assert nl.on(ina, bus) == nl.name(bus)
        pull = one(nl.between(bus, "3V3P"), "R")
        assert si(pull.value, "Ω") <= 4.7e3, "pins.md: at most 4.7 kOhm against the loader's pull-downs"
    assert VIN_MAX <= INA_BUS_MAX
    assert FUSE_RATING * span(shunt)[1] * (1 + SHUNT_TCR * HOT_RISE) <= INA_SHUNT_MAX


# --------------------------------------------------------------------------------------------------- 10 V rail


class Rail:
    """The SEPIC's fitted values, read from the netlist."""

    def __init__(self, nl):
        u = self.u = nl.one("LM51581")
        gnd = nl.name("GNDP")
        assert nl.on(u, "BIAS") == nl.name("VIN")
        for pin in ("AGND", "PGND", "MODE"):     # MODE at 0 V: no hiccup, no spread spectrum (p. 4)
            assert nl.on(u, pin) == gnd
        fb = nl.on(u, "FB")
        self.top, self.bottom = one(nl.between("10V", fb), "R"), one(nl.between(fb, gnd), "R")
        self.rt = one(nl.between(nl.on(u, "RT"), gnd), "R")
        comp = nl.on(u, "COMP")
        self.chf = one(nl.between(comp, gnd), "C")
        series = [p for p in nl.parts.values() if kind(p) == "R" and comp in p.pins.values()]
        assert len(series) == 1
        self.rcomp = series[0]
        self.ccomp = one(nl.between(other(nl, self.rcomp, comp), gnd), "C")
        uvlo = nl.on(u, "EN/UVLO/SYNC")
        self.ruvlot, self.ruvlob = one(nl.between("VIN", uvlo), "R"), one(nl.between(uvlo, gnd), "R")
        assert one(nl.between(uvlo, gnd), "C")
        # SEPIC: winding 1-3 from VIN to SW, winding 2-4 from GNDP to the rectifier, dots at 1 and 2
        lc = self.lc = nl.one("SRF1280-470M")
        assert (lc.pins["1"], lc.pins["3"], lc.pins["2"]) == (nl.name("VIN"), nl.on(u, "SW"), gnd)
        diode = nl.one("PMEG6020ER")
        assert (nl.on(diode, "A"), nl.on(diode, "K")) == (lc.pins["4"], nl.name("10V"))
        assert one(nl.between(nl.on(u, "SW"), lc.pins["4"]), "C")
        out = nl.between("10V", gnd)
        self.hybrid = [p for p in out if p.symbol == "Device:C_Polarized"]
        self.ceramic = [p for p in out if p.symbol == "Device:C"]
        assert self.hybrid and all(p.mpn.startswith("EEHZC") for p in self.hybrid)
        self.l = si(lc.value, "H")

    def vout(self) -> tuple[float, float]:
        """Equation 9, p. 24."""
        (t0, t1), (b0, b1) = span(self.top), span(self.bottom)
        return VREF[0] * (1 + t0 / b1), VREF[1] * (1 + t1 / b0)

    def fsw(self) -> tuple[float, float]:
        """Equation 5, p. 18: RT = 2.21e10 / f - 955."""
        lo, hi = span(self.rt)
        return 2.21e10 / (hi + 955) * (1 - F_SPREAD), 2.21e10 / (lo + 955) * (1 + F_SPREAD)

    def c_out(self) -> list[tuple[float, float]]:
        """(capacitance, ESR) at the corners: hybrids ±20% with 0 or 30 mOhm, ceramics from nothing to 10% over."""
        hybrid = sum(si(p.value, "F") for p in self.hybrid)
        ceramic = sum(si(p.value, "F") for p in self.ceramic)
        return [(hybrid * (1 + h) + ceramic * c, esr / len(self.hybrid))
                for h in (-HYBRID_TOL, HYBRID_TOL) for c in CERAMIC for esr in (0.0, HYBRID_ESR)]


def operating_point(vin, vout, iout, l, dcr, f):
    """Steady state in continuous conduction, with the losses that raise the input current.
    Duty from the volt-seconds on the windings (equation 10, p. 25, with the drops added); switch current is input
    plus output current, and its ripple is that of two separate windings, which covers any coupling (SNVR512)."""
    iin = iout * vout / vin
    for _ in range(60):
        isw = iin + iout
        d = (vout + VF + iout * dcr) / (vin - isw * RDS_SW - iin * dcr + vout + VF + iout * dcr)
        ripple = vin * d / (l * f)
        loss = (d * (isw ** 2 + ripple ** 2 / 12) * RDS_SW + 0.5 * (vin + vout + VF) * isw * T_SWITCH * f
                + iout * VF + (iin ** 2 + iout ** 2) * dcr + vin * (I_BIAS + Q_GATE * f))
        iin = (vout * iout + loss) / vin
    return {"d": d, "iin": iin, "peak": iin + iout + ripple, "ripple": ripple}


def test_10v_within_3_percent(nl):
    lo, hi = Rail(nl).vout()
    assert 9.7 <= lo and hi <= 10.3, (lo, hi)


def test_10v_peak_switch_current_and_duty(nl):
    rail = Rail(nl)
    drop = I_BOARD * path_resistance(nl)
    vout = rail.vout()[1]
    d_max = min(D_MAX_LOW_F, 1 - T_OFF_MAX * rail.fsw()[1])       # equations 12 and 13, p. 25
    worst = 0.0
    for vin, kl, f in itertools.product((VIN_MIN - drop, VIN_MIN), (1 - L_TOL, 1 + L_TOL), rail.fsw()):
        op = operating_point(vin, vout, I_10V, rail.l * kl, WINDING_DCR * COPPER_HOT, f)
        assert op["d"] <= d_max, (vin, op)
        worst = max(worst, op["peak"])
    assert worst <= 0.85 * ILIM_MIN, worst


def test_10v_switch_voltage_and_on_time(nl):
    rail = Rail(nl)
    _, vout = rail.vout()
    assert VIN_MAX + vout * OVP + VF <= 0.8 * SW_MAX
    fhi = rail.fsw()[1]
    op = operating_point(VIN_MAX, rail.vout()[0], I_10V, rail.l * (1 + L_TOL), WINDING_DCR, fhi)
    assert op["d"] / fhi >= T_ON_MIN


def loop(vin, vout, iout, l, f, c, esr, h, rcomp, ccomp, chf, gm, acs, d):
    """Crossover and phase margin by the current-mode SEPIC model of TI's calculator (SNVR512, sheet Loop_Modeling),
    in continuous conduction: plant with load pole, ESR zero, right-half-plane zero and the sampling double pole
    at half the switching frequency; transconductance amplifier with RCOMP, CCOMP and CHF."""
    r = vout / iout
    adc = r * (1 - d) / (acs * (1 + d))
    wp = (1 + d) / (c * r)
    wz = 1 / (c * esr) if esr else math.inf
    wr = r * (1 - d) ** 2 / (l * d)
    se, sn = SLOPE * f, acs * vin / l
    q = 1 / (math.pi * ((1 - d) * (1 + se / sn) - 0.5))
    wn = math.pi * f
    wp1 = (ccomp + chf) / (rcomp * chf * ccomp)

    def gain(freq):
        s = 2j * math.pi * freq
        plant = adc * (1 + s / wz) * (1 - s / wr) / ((1 + s / wp) * (1 + s / (q * wn) + (s / wn) ** 2))
        return plant * h * gm * (1 + s * rcomp * ccomp) / (s * ccomp * (1 + s / wp1))

    lo, hi = 1.0, f / 2
    assert abs(gain(hi)) < 1, "no crossover below half the switching frequency"
    for _ in range(60):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if abs(gain(mid)) > 1 else (lo, mid)
    return mid, 180 + math.degrees(cmath.phase(gain(mid)))


def test_10v_phase_margin_at_4v5_and_29v4(nl):
    rail = Rail(nl)
    drop = I_BOARD * path_resistance(nl)
    vout = 1.0 * (1 + si(rail.top.value, "Ω") / si(rail.bottom.value, "Ω"))
    h = (span(rail.bottom), span(rail.top))
    typ = (1 - TYP_ONLY, 1 + TYP_ONLY)
    worst = (180.0, None)
    for vin, kl, f in itertools.product((VIN_MIN - drop, VIN_MIN, VIN_MAX - drop, VIN_MAX), (1 - L_TOL, 1 + L_TOL),
                                        rail.fsw()):
        l = rail.l * kl
        op = operating_point(vin, vout, I_10V, l, WINDING_DCR, f)
        assert op["iin"] + I_10V > op["ripple"], "the model holds in continuous conduction only"
        for (c, esr), bottom, top, rcomp, ccomp, chf, kg, ka in itertools.product(
                rail.c_out(), h[0], h[1], span(rail.rcomp), span(rail.ccomp), span(rail.chf), typ, typ):
            fc, pm = loop(vin, vout, I_10V, l, f, c, esr, bottom / (bottom + top), rcomp, ccomp, chf,
                          GM * kg, ACS * ka, op["d"])
            if pm < worst[0]:
                worst = (pm, (vin, kl, f, c, esr, fc))
    assert worst[0] >= 45, worst


def test_10v_starts_below_the_lowest_input(nl):
    """Equations 1 and 2, p. 15: on at VUVLO(rising) on the divider; off at VUVLO(falling), less the 5 µA the pin
    sources while running."""
    rail = Rail(nl)
    (t0, t1), (b0, b1) = span(rail.ruvlot), span(rail.ruvlob)
    on_max = UVLO_RISE[1] * (1 + t1 / b0)
    off_min = UVLO_FALL[0] * (1 + t0 / b1) - I_UVLO[1] * t1
    assert on_max <= VIN_MIN - I_BOARD * path_resistance(nl)
    assert off_min >= BIAS_MIN


# ------------------------------------------------------------------------------------------------------- 3V3P


def test_3v3p_regulator_runs_from_10v_alone(nl):
    ldo = nl.one("TPS70933")
    assert nl.on(ldo, "IN") == nl.name("10V")
    assert nl.on(ldo, "OUT") == nl.name("3V3P")
    assert nl.on(ldo, "GND") == nl.name("GNDP")
    en = nl.on(ldo, "EN")
    assert en.startswith("Net-("), f"EN is on a labelled net, {en}, which could reach another sheet"
    top, bottom = one(nl.between("10V", en), "R"), one(nl.between(en, "GNDP"), "R")
    assert refs(nl, en) == {ldo.ref, top.ref, bottom.ref}
    rail = Rail(nl)
    lo, hi = rail.vout()
    (t0, t1), (b0, b1) = span(top), span(bottom)
    assert hi * OVP * b1 / (b1 + t0) <= EN_MAX
    assert lo * b0 / (b0 + t1) >= EN_ON


# ------------------------------------------------------------------------------------------------------ sheet


def test_references_are_1xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+1\d\d", part.ref), part.ref
        assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports():
    """Alone, the sheet has no parent for its ports SDA and SCL; KiCad reports nothing else."""
    found = kicad.erc(SHEET)
    ports = [re.fullmatch(r"Hierarchical label '(\w+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert sorted(m[1] for m in ports if m) == ["SCL", "SDA"]
    assert [v for v, m in zip(found, ports) if not m] == []

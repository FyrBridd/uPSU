# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The control sheet: the channel's STM32G474, the DAC80502, the AD7124-4 and the REF5025 (design section 4.6), on
the isolated side.

The netlist checks find each block by its wiring and do every sum from the drawn values, with every tolerance at
its worst: resistors at their tolerance and their drift over 65 K, the references and regulators at their limits,
3V3 at 3.248-3.377 V (housekeeping.py). Datasheets: STM32G474 DS12288 Rev 6; DAC80502 SBAS793A; AD7124-4 Rev. D;
REF5025 SBOS410O (and ZHCSKU6J); TLV767 SLVSE84D; MCP9700A DS20001942G; BAT54S (onsemi BAT54SLT1G); BAS116
(Nexperia, 5 August 2020); BSP129 Rev 1.42; LT3081 (3081fc).
"""
import cmath
import csv
import math
import re

import pytest

import erc
import kicad
import netlist
from netlist import kind, si
from hw_common import PARTS, ROOT
from test_hw_pins import PINS

SHEET = ROOT / "hardware" / "channel" / "control.kicad_sch"
PORTS = ["COM", "3V3", "+5V", "-5V", "+9V3", "-9V3", "MID", "VSW", "OUT", "OUT_SENSE", "IMON", "REG_TEMP", "THR",
         "DAC_V", "DAC_I", "GATE_CMD", "RECT_CMD", "TRIP_RESET", "TRIPPED", "BLEED_CMD", "SENSE_SEL", "LOAD_STEP",
         "TX", "RX", "BOOT0", "SWDIO", "SWCLK", "NRST"]
LIB = ROOT / "hardware" / "lib" / "pinouts.csv"
DT = 65.0                               # K: 25 to 90 °C on the board
DECOUPLING = 100e-9
PULL_MAX, PULL_OPPOSED = 100e3, 4.7e3   # pins.md

V3V3 = (3.248, 3.377)                   # housekeeping.py: TPS560430X with 0.1% resistors
P5V = (4.83, 5.17)                      # housekeeping.py: LT3032-5
N5V = (-5.17, -4.83)
P9V3 = (7.5, 10.2)                      # the raw rails (housekeeping)
N9V3 = (-10.2, -7.5)
MINUS_5V_LOST = 0.35                    # V: D809 holds a lost -5V at most this (linear sheet)

# STM32G474, DS12288 Rev 6. p. 82 (Table 14): TT pins -0.3 to 4.0 V. p. 83 (Table 15): no positive injection on
# TT, FT and RST pins, at most -5 mA negative. p. 85: BOR0 1.60 V at least falling, 1.62 V rising. p. 133: pull-ups
# 25-55 kOhm. p. 141 (Table 67), fast channels at 12 bits: RAIN at most 1.5 kOhm at 24.5 cycles, 4.7 kOhm at 92.5.
TT_MAX, BOR0_LOW, R_PULL_MIN = 4.0, 1.60, 25e3
RAIN_24, RAIN_92 = 1.5e3, 4.7e3
FULL_SCALE = (0.80, 0.95)               # the brief: 80-95% of full scale, VREF+ = VDDA = 3V3
# The cases: MID at the THR trip (35 V), OUT at the OUT trip (33 V), VSW while the switch is on at 29.4 V in: MID
# plus 29.4 V times T1's 10:6 (design section 5: 2 x 3 turns primary, 2 x 5 secondary).
MID_CASE, OUT_CASE, VSW_CASE = 35.0, 33.0, 35.0 + 29.4 * 10 / 6
VSW_PEAK = 120.0                        # V: the rectifier's drain at its ringing's peak (flyback sheet)
# BAT54SLT1G (onsemi, Rev 15): 30 V; VF 0.32 V at 1 mA, 0.40 V at 10 mA, 25 °C (p. 2); taken 0.45 V at 3 mA cold,
# and 0.15 V hot at low current (the BAT54S's curves give about 0.15 V at 1 mA and 85 °C). Reverse current at most
# 2 µA at 25 V, 25 °C (p. 2), with no hot maximum: so not on IMON, whose clamps are BAS116s.
CLAMP_VF_HOT_LOW, CLAMP_VF_COLD = 0.15, 0.45
# BAS116 (Nexperia, 5 August 2020, p. 3): VF at most 0.9 V at 1 mA, 25 °C, taken 0.95 V at 0 °C; IR at most 80 nA
# at 75 V, 150 °C.
BAS116_VF_COLD, BAS116_IR = 0.95, 80e-9
# DAC80502, SBAS793A. p. 4: VOUT and VREFIO -0.3 to VDD + 0.3 V, at most 10 mA into any pin; VDD 2.7-5.5 V;
# VREFIO at most VDD / 2 with REF-DIV 0. p. 6: gain 2, output to within 0.3 V of VDD at 10 mA. p. 21: VREFIO
# needs 150 nF at least. p. 22: POR needs VDD below 0.7 V for 1 ms.
DAC_VDD_MAX, DAC_HEADROOM, DAC_VREFIO_C = 5.5, 0.3, 150e-9
# REF5025 SBOS410O: VOUT 2.5 V ±0.05% (high grade), CL 1-50 µF, VIN bypass 1 µF at least, NR 1 µF.
VREF = (2.5 * 0.9995, 2.5 * 1.0005)
# TLV767, SLVSE84D: VIN 2.5-16 V (p. 5, abs 18 V), VFB 0.8 V ±1% over load and temperature (p. 6), COUT 1-220 µF
# with 0.5 µF effective at least (p. 5), divider current 5 µA at least or a CFF (p. 5).
VFB = (0.8 * 0.99, 0.8 * 1.01)
LDO_VIN_MAX = 16.0
# What the linear sheet needs from the DAC (linear.py): DAC_V up to 30 V x 10 / 66 = 4.55 V, DAC_I 3.75 V at 1.5 A.
DAC_V_NEEDED = 30.0 * 10 / 66
# The linear sheet's back-feed into DAC_V with a battery holding OUT at 33 V and the channel off: Q806 through
# R826 (22k) and D803 into VSET, then R820 (10k) to DAC_V: (33 - 0.6) / (0.99 x 32k).
DAC_V_FED = (33.0 - 0.6) / (0.99 * 32e3)
# BSP129 Rev 1.42 p. 2: VGS(th) -2.1 to -1.0 V; RDS(on) at VGS 0 at most 20 Ohm at 25 °C, 35 Ohm at 150 °C (p. 6)
BSP129_VTH_MOST_NEGATIVE, BSP129_RDS_HOT = -2.1, 35.0
# AD7124-4 Rev. D. p. 7: analog inputs with gain above 1 from AVSS - 0.05 to AVDD + 0.05 V; gain 1 buffered from
# AVSS + 0.1 to AVDD - 0.1 V. Full scale ±VREF / gain. p. 14: AVDD at most 3.96 V; inputs -0.3 to AVDD + 0.3 V.
# p. 72: AVDD and IOVDD 1 µF and 0.1 µF each; REGCAPA and REGCAPD 0.1 µF (pp. 15-17); REFOUT 0.1 µF (p. 47).
AIN_ABS = 0.3
# LT3081 IMON 0.2 V/A into R809 at the most of its spread (290-330 µA at 1.5 A, 3081fc p. 3); REG_TEMP at most
# 0.27 V at 125 °C (linear.py, taken 0.32 V); MCP9700A 0.1-1.75 V over its range (DS20001942G p. 7).
IMON_2A = 2.0 * 330e-6 / 1.5 * 1e3 * 1.001
REG_TEMP_MAX, BOARD_TEMP_RANGE = 0.32, (0.1, 1.75)


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def val(part) -> float:
    return si(part.value, "Ω" if kind(part) == "R" else "F")


def tol(part) -> float:
    """A resistor's tolerance with its drift over DT, from its order code (parts.csv)."""
    if part.mpn.startswith("RT0603BRB"):
        return 0.001 + 10e-6 * DT
    if part.mpn.startswith("RT0603BRD"):
        return 0.001 + 25e-6 * DT
    return 0.01 + 100e-6 * DT


def one(nl, a, b, which="R"):
    found = [p for p in nl.between(a, b) if kind(p) == which]
    assert len(found) == 1, f"{a}-{b}: {[p.ref for p in found]}"
    return found[0]


def caps(nl, a, b) -> list[float]:
    return [val(p) for p in nl.between(a, b) if kind(p) == "C"]


def stm32_pins() -> dict[str, str]:
    """pins.csv's pin names to LQFP-48 numbers (pinouts.csv)."""
    with open(LIB, newline="") as f:
        return {r["name"]: r["pin"] for r in csv.DictReader(f) if r["mpn"] == "STM32G474CBT6"}


def channel_rows() -> list[dict]:
    with open(PINS, newline="") as f:
        return [r for r in csv.DictReader(f) if r["board"] == "channel"]


def divider(nl, top_net: str, tap: str, bottom: str) -> tuple[float, float, float]:
    """The ratio tap / top at its least and most, and the Thevenin resistance at the tap, for resistors in series
    from top_net to tap and one from tap to bottom."""
    chain, net = [], top_net
    while net != nl.name(tap):
        step = [p for p in nl.parts.values() if kind(p) == "R" and not p.dnp and net in p.pins.values()
                and p not in chain and nl.name(bottom) not in p.pins.values()]
        assert len(step) == 1, f"{top_net} to {tap}: {[p.ref for p in step]}"
        chain.append(step[0])
        net = next(n for n in step[0].pins.values() if n != net)
    low = one(nl, tap, bottom)
    top = [(val(p) * (1 - tol(p)), val(p) * (1 + tol(p))) for p in chain]
    bot = (val(low) * (1 - tol(low)), val(low) * (1 + tol(low)))
    least = bot[0] / (bot[0] + sum(t[1] for t in top))
    most = bot[1] / (bot[1] + sum(t[0] for t in top))
    r_top = sum(val(p) for p in chain)
    return least, most, r_top * val(low) / (r_top + val(low))


def clamped(nl, net: str, low: str, high: str):
    """A BAT54S across the net: A1 to low, the middle (K1/A2, pin 3) on the net, K2 to high."""
    found = [p for p in nl.parts.values() if p.mpn.startswith("BAT54S") and p.pins.get("3") == nl.name(net)]
    assert len(found) == 1, f"{net}: {[p.ref for p in found]}"
    assert (found[0].pins["1"], found[0].pins["2"]) == (nl.name(low), nl.name(high)), found[0].pins
    return found[0]


# ----------------------------------------------------------------------------------------------- the sheet


def test_references_are_9xx_and_parts_are_listed(nl):
    for part in nl.parts.values():
        assert re.fullmatch(r"[A-Z]+9\d\d", part.ref), part.ref
        if part.symbol != "Connector:TestPoint":
            assert part.mpn in PARTS, f"{part.ref}: {part.mpn!r} is not in parts.csv"


def test_erc_reports_only_the_ports(nl):
    """Alone, the sheet has no parent for its ports; KiCad reports nothing else, beyond a port that meets a single
    pin here, which it calls isolated, and an input pin that only a port drives. PB2 reads VREF through a resistor
    now, so the REF5025's output no longer meets a bidirectional pin.
    Power pins on a supply that another sheet drives are not driven here (tests/erc.py)."""
    found = erc.alone(kicad.erc(SHEET), nl, own=("3V3",))
    ports = [re.fullmatch(r"Hierarchical label '(\S+)' in root sheet cannot be connected to non-existent parent sheet",
                          v.description) for v in found]
    assert {m[1] for m in ports if m} <= set(PORTS)
    known = sorted((v.type, re.sub(r" at \(.*\)$", "", v.where)) for v, m in zip(found, ports) if not m)
    assert [k for k in known if k[0] not in ("isolated_pin_label", "pin_not_driven")] == []
    assert {k[1] for k in known if k[0] == "isolated_pin_label"} <= {f"/: Hierarchical Label '{n}'" for n in PORTS}


def test_only_ports_and_no_global_labels(nl):
    text = SHEET.read_text()
    assert "(global_label" not in text
    assert set(re.findall(r'\(lib_id "power:(\w+)"', text)) <= {"PWR_FLAG"}
    for net in ("GNDP", "VIN", "10V", "3V3P"):
        with pytest.raises(KeyError):
            nl.net(net)


# ----------------------------------------------------------------------------------------------- STM32


DIVIDED = {"VSW": "VSW_ADC", "MID": "MID_ADC", "OUT": "OUT_ADC", "IMON": "IMON_ADC", "ADC_RDY_N": "ADC_RDY_N",
           "REG_TEMP": "REG_TEMP_ADC", "BOARD_TEMP": "BOARD_TEMP_ADC", "VREF": "VREF_ADC", "RX": "RX_IN",
           "TRIPPED": "TRIPPED_IN", "BOOT0": "BOOT0_IN"}


def test_every_stm32_pin_is_on_its_pins_csv_net(nl):
    """Each row of pins.csv: the pin is on the signal's net, or, for those measured through a resistor, ADC_RDY_N
    (Ruling S) and those that meet another part's output (review round 1), on a net a resistor joins to the
    signal. SPI_MISO keeps its name at PB4; the AD7124's DOUT/RDY is ADC_DOUT, 1 kOhm away. IMON goes through two:
    R908 to IMON_RC, its capacitor and clamps, and R932 from there to PB15."""
    u, numbers = nl.one("STM32G474"), stm32_pins()
    for row in channel_rows():
        pin = numbers[row["pin"]]
        if row["signal"] in DIVIDED:
            assert nl.on(u, pin) == nl.name(DIVIDED[row["signal"]]), row
        else:
            assert nl.on(u, pin) == nl.name(row["signal"]), row
    assert one(nl, "VSW_MID", "VSW") and one(nl, "VSW_MID", "VSW_ADC")
    for signal, pin_net in DIVIDED.items():
        if signal not in ("VSW", "ADC_RDY_N", "IMON"):
            one(nl, signal, pin_net)
    assert one(nl, "IMON", "IMON_RC") and one(nl, "IMON_RC", "IMON_ADC")
    assert val(one(nl, "ADC_DOUT", "ADC_RDY_N")) == 1e3, "Ruling S: 1 kOhm from DOUT/RDY to PC13"


def test_crystal_pins_are_free_and_pa10_is_pulled_down(nl):
    u, numbers = nl.one("STM32G474"), stm32_pins()
    for name in ("PF0-OSC_IN", "PF1-OSC_OUT", "PC14-OSC32_IN", "PC15-OSC32_OUT"):
        assert nl.on(u, numbers[name]).startswith("unconnected-"), name
    pa10 = nl.on(u, numbers["PA10"])
    assert val(one(nl, pa10, "COM")) <= PULL_OPPOSED, "pins.md: PA10 pulled down, at most 4.7 kOhm"


def test_supplies_are_decoupled(nl):
    """DS12288 Fig. 16 (p. 81): 100 nF on each VDD with 4.7 µF; VDDA 1 µF and 10 nF; VREF+ 1 µF and 100 nF.
    VDDA comes from 3V3 through a ferrite bead; VREF+ is VDDA; VBAT is VDD; NRST has 100 nF."""
    u = nl.one("STM32G474")
    for pin in ("1", "24", "36", "48"):
        assert nl.on(u, pin) == nl.name("3V3"), pin
    for pin in ("19", "23", "35", "47"):
        assert nl.on(u, pin) == nl.name("COM"), pin
    assert len([c for c in caps(nl, "3V3", "COM") if c >= DECOUPLING]) >= 4
    assert any(c >= 4.7e-6 * 0.9 for c in caps(nl, "3V3", "COM"))
    vdda = nl.on(u, "21")
    assert nl.on(u, "20") == vdda != nl.name("3V3")
    bead = [p for p in nl.between("3V3", vdda) if p.symbol == "Device:FerriteBead"]
    assert len(bead) == 1
    assert len([c for c in caps(nl, vdda, "COM") if c >= DECOUPLING]) >= 2
    assert any(c >= 1e-6 for c in caps(nl, vdda, "COM"))
    assert caps(nl, "NRST", "COM") == [DECOUPLING]


def test_safe_levels_received_here(nl):
    """pins.csv: the two chip selects rest high, here where they are received."""
    for net in ("DAC_CS_N", "ADC_CS_N"):
        assert val(one(nl, net, "3V3")) <= PULL_MAX, net


def test_fast_inputs_reach_80_to_95_percent_of_full_scale(nl):
    """VREF+ is VDDA, 3V3 through the bead: full scale 3.248-3.377 V. MID and VSW are sampled within 24.5 cycles
    (VSW 250 ns before the gate falls, pulses of 600 ns at least), so their source is at most 1.5 kOhm; OUT, read
    more slowly, at most 4.7 kOhm (92.5 cycles). No capacitor on the three."""
    for top, tap, case, rain in (("MID", "MID_ADC", MID_CASE, RAIN_24), ("OUT", "OUT_ADC", OUT_CASE, RAIN_92),
                                 ("VSW", "VSW_ADC", VSW_CASE, RAIN_24)):
        least, most, rth = divider(nl, top, tap, "COM")
        assert FULL_SCALE[0] <= case * least / V3V3[1] and case * most / V3V3[0] <= FULL_SCALE[1], \
            f"{top}: {case * least / V3V3[1]:.3f}-{case * most / V3V3[0]:.3f}"
        assert rth <= rain, f"{top}: {rth:.0f} Ohm"
        assert not caps(nl, tap, "COM")


def test_adc_inputs_are_clamped_inside_their_ratings(nl):
    """A BAT54S at each fast input, to COM and 3V3: the pin stays inside -0.3 to 4.0 V with VSW's 120 V peak.
    IMON's own clamps, which must not leak, are in test_imon_feedback_node_is_not_loaded."""
    for tap in ("VSW_ADC", "MID_ADC", "OUT_ADC"):
        clamped(nl, tap, "COM", "3V3")
    assert V3V3[1] + CLAMP_VF_COLD <= TT_MAX
    least, most, rth = divider(nl, "VSW", "VSW_ADC", "COM")
    top = sum(val(p) for p in nl.between("VSW", "VSW_MID") + nl.between("VSW_MID", "VSW_ADC"))
    assert (VSW_PEAK - V3V3[1]) / top <= 3e-3, "the clamp's current at VSW's peak"
    assert any(c >= 10e-9 for c in caps(nl, "IMON_RC", "COM"))


def test_3v3_is_not_lifted_by_the_clamps(nl):
    """With 3V3 at 0 the clamps' upper diodes feed it. R9xx, the bleed, keeps it under 0.7 V with a battery holding
    OUT at 33 V (a steady state), and under BOR0's 1.60 V while MID's capacitors still hold 35 V as well (VSW then
    sits at MID). Each source is its divider's open voltage less the diode's 0.25 V, through its Thevenin."""
    bleed = [p for p in nl.between("3V3", "COM") if kind(p) == "R"]
    assert len(bleed) == 1
    rb = val(bleed[0]) * (1 + tol(bleed[0]))

    def lift(cases):
        # solve V = rb x sum((v_open - vf - V) / rth)
        g = sum(1 / rth for _, rth in cases)
        i = sum((v - CLAMP_VF_HOT_LOW) / rth for v, rth in cases)
        return rb * i / (1 + rb * g)

    def source(top, tap, volts):
        least, most, rth = divider(nl, top, tap, "COM")
        return volts * most, rth

    battery = [source("OUT", "OUT_ADC", OUT_CASE)]
    assert lift(battery) <= 0.7
    held = battery + [source("MID", "MID_ADC", MID_CASE), source("VSW", "VSW_ADC", MID_CASE)]
    assert lift(held) <= BOR0_LOW
    assert V3V3[1] ** 2 / (val(bleed[0]) * (1 - tol(bleed[0]))) <= 0.05


# ----------------------------------------------------------------------------------------------- DAC, reference


def test_dac_rail_holds_vrefio_under_half_vdd(nl):
    """The DAC80502 needs VDD at least twice VREFIO (SBAS793A p. 4, REF-DIV 0) and at most 5.5 V; its output must
    reach 4.55 V within 0.3 V of VDD. +5V (4.83 V) cannot: VDAC comes from +9V3 through a TLV767 (design section 12)."""
    ldo, dac, ref = nl.one("TLV767"), nl.one("DAC80502"), nl.one("REF5025")
    assert nl.on(ldo, "IN") == nl.name("+9V3") == nl.on(ldo, "EN")
    # DGN package, SLVSE84D pp. 3-4: every ground pin and the pad to ground, 3 and 7 not connected
    assert [nl.name("COM") == ldo.pins[n] for n in "469"] == [True] * 3
    assert all(len(nl.net(ldo.pins[n])) == 1 for n in "37")
    vdac = nl.on(ldo, "OUT")
    assert nl.on(dac, "VDD") == vdac == nl.on(ref, "Vin") == nl.name("VDAC")
    fb = nl.on(ldo, "FB")
    least, most, _ = divider(nl, "VDAC", fb, "COM")
    lo, hi = VFB[0] / most, VFB[1] / least
    assert 2 * VREF[1] <= lo and hi <= DAC_VDD_MAX, f"VDAC {lo:.3f}-{hi:.3f} V"
    assert DAC_V_NEEDED <= lo - DAC_HEADROOM
    assert P9V3[1] <= LDO_VIN_MAX
    r_total = sum(val(p) for p in nl.between("VDAC", fb) + nl.between(fb, "COM"))
    assert lo / r_total >= 5e-6, "the divider's current, or a CFF (SLVSE84D p. 5)"
    assert any(c >= 2.2e-6 for c in caps(nl, "VDAC", "COM"))
    assert any(c >= 1e-6 for c in caps(nl, "+9V3", "COM"))


def test_dac_is_strapped_to_start_at_zero_with_an_external_reference(nl):
    """RSTSEL to AGND: zero code at power-up (SBAS793A p. 22); SPI2C to AGND: SPI. VOUTA is DAC_V, VOUTB DAC_I.
    VREFIO from VREF through at most 10 Ohm, which bounds the current while the internal reference is still on
    after power-up (it is on until firmware turns it off, p. 21, p. 37) to (2.5025 - 2.49875) / 10 = 0.38 mA, and
    costs 25 µA x 10 Ohm = 0.01% of gain; 150 nF at least at VREFIO (p. 21)."""
    dac = nl.one("DAC80502")
    agnd = nl.on(dac, "AGND")
    assert agnd == nl.name("QGND")
    assert nl.on(dac, "RSTSEL") == agnd == nl.on(dac, "SPI2C")
    assert nl.on(dac, "VOUTA") == nl.name("DAC_V") and nl.on(dac, "VOUTB") == nl.name("DAC_I")
    vrefio = nl.on(dac, "VREFIO")
    assert val(one(nl, "VREF", vrefio)) <= 10
    assert any(c >= DAC_VREFIO_C for c in caps(nl, vrefio, "QGND"))
    assert len([c for c in caps(nl, "VDAC", "QGND") + caps(nl, "VDAC", "COM") if c >= DECOUPLING]) >= 2


def test_dac_spi_reaches_it_through_resistors(nl):
    """While VDAC is down and 3V3 up, each line feeds VDAC through the DAC's clamp: 10 kOhm each bounds that to
    0.31 mA a line."""
    dac = nl.one("DAC80502")
    for pin, net in (("SCLK/SCL", "SPI_SCK"), ("SDIN/SDA", "SPI_MOSI"), ("~{SYNC}/A0", "DAC_CS_N")):
        assert val(one(nl, net, nl.on(dac, pin))) >= 10e3, pin


def test_dac_v_is_shunted_while_the_rails_are_lost(nl):
    """A battery on OUT with the channel off feeds DAC_V (linear sheet, about 1 mA). Unpowered, the DAC's VOUTA
    takes only VDD + 0.3 V (SBAS793A p. 4), so Q9xx, a BSP129 with its gate on -9V3, takes that current to COM: at
    most 35 Ohm hot, so DAC_V stays under 0.04 V and VDAC is not lifted. With -9V3 there its gate is at -7.5 V or
    lower, past VGS(th)'s -2.1 V: off. It does not depend on -5V."""
    q = [p for p in nl.parts.values() if p.mpn.startswith("BSP129")]
    assert len(q) == 1
    assert nl.on(q[0], "D") == nl.name("DAC_V") and nl.on(q[0], "S") == nl.name("COM")
    assert nl.on(q[0], "G") == nl.name("-9V3")
    assert DAC_V_FED * BSP129_RDS_HOT <= DAC_HEADROOM
    assert N9V3[1] <= BSP129_VTH_MOST_NEGATIVE - 2


def test_reference_feeds_the_dac_and_the_adc(nl):
    ref, adc = nl.one("REF5025"), nl.one("AD7124")
    assert nl.on(ref, "Vout") == nl.name("VREF") and nl.on(ref, "GND") == nl.name("QGND")
    assert 1e-6 <= max(caps(nl, "VREF", "QGND")) <= 50e-6
    assert any(c >= 1e-6 for c in caps(nl, nl.on(ref, "Trim/NR"), "QGND"))
    assert any(c >= 1e-6 for c in caps(nl, "VDAC", "QGND") + caps(nl, "VDAC", "COM"))
    refp = nl.on(adc, "REFIN1(+)")
    assert val(one(nl, "VREF", refp)) <= 10e3
    assert any(c >= DECOUPLING for c in caps(nl, refp, "QGND"))
    assert nl.on(adc, "REFIN1(-)") == nl.name("QGND")
    u = nl.one("STM32G474")
    assert nl.on(u, stm32_pins()["PB2"]) == nl.name("VREF_ADC")
    one(nl, "VREF", "VREF_ADC")


def test_dac_and_reference_do_not_need_minus_5v(nl):
    """The linear sheet: with only -5V lost the DAC keeps its setting. Nothing of the DAC, the reference or VDAC's
    regulator is on -5V; the -5V reading's divider meets VREF only through its resistors."""
    for mpn in ("DAC80502", "REF5025", "TLV767"):
        part = nl.one(mpn)
        assert nl.name("-5V") not in part.pins.values() and nl.name("-9V3") not in part.pins.values(), mpn


# ----------------------------------------------------------------------------------------------- AD7124


AIN = {"AIN0/IOUT/VBIAS": "OUT_SENSE", "AIN1/IOUT/VBIAS": "IMON", "AIN2/IOUT/VBIAS/P1": "REG_TEMP",
       "AIN3/IOUT/VBIAS/P2": "BOARD_TEMP", "AIN4/IOUT/VBIAS": "+5V", "AIN5/IOUT/VBIAS": "-5V"}


def test_adc_is_wired_and_decoupled(nl):
    adc = nl.one("AD7124")
    assert nl.on(adc, "AVSS") == nl.on(adc, "DGND") == nl.name("QGND")
    avdd = nl.on(adc, "AVDD")
    assert avdd != nl.name("3V3") and kind(one(nl, "3V3", avdd)) == "R", "AVDD filtered from 3V3"
    assert nl.on(adc, "IOVDD") == nl.name("3V3")
    for rail in (avdd, "3V3"):
        found = caps(nl, rail, "QGND")
        assert any(c >= 1e-6 for c in found) and any(c == DECOUPLING for c in found), rail
    for pin in ("REGCAPA", "REGCAPD", "REFOUT"):
        assert caps(nl, nl.on(adc, pin), "QGND") == [DECOUPLING], pin
    assert nl.on(adc, "~{SYNC}") == nl.name("3V3")
    assert nl.on(adc, "~{CS}") == nl.name("ADC_CS_N")
    assert nl.on(adc, "DIN") == nl.name("SPI_MOSI") and nl.on(adc, "SCLK") == nl.name("SPI_SCK")
    assert nl.on(adc, "DOUT/~{RDY}") == nl.name("ADC_DOUT")
    assert val(one(nl, "ADC_DOUT", "SPI_MISO")) == 1e3
    for pin, source in AIN.items():
        node = nl.on(adc, pin)
        assert any(c >= 10e-9 for c in caps(nl, node, "QGND")), pin
        reached = {n for p in nl.parts.values() if kind(p) == "R" and node in p.pins.values() for n in p.pins.values()}
        if source != "-5V":
            assert nl.name(source) in reached, f"{pin} from {source}"


def test_adc_inputs_are_inside_its_limits_at_33v_and_2a(nl):
    """Gain 2 for OUT, IMON and REG_TEMP: inside ±VREF / 2 and AVSS - 0.05 V. Gain 1, buffered, for the board's
    temperature and the rails: inside AVSS + 0.1 V to AVDD - 0.1 V and VREF. Firmware: AINM = AVSS."""
    adc = nl.one("AD7124")
    full2 = VREF[0] / 2
    least, most, _ = divider(nl, "OUT_SENSE", nl.on(adc, "AIN0/IOUT/VBIAS"), "QGND")
    assert OUT_CASE * most <= full2
    assert IMON_2A <= full2 and REG_TEMP_MAX <= full2
    least, most, _ = divider(nl, "+5V", nl.on(adc, "AIN4/IOUT/VBIAS"), "QGND")
    assert 0.1 <= P5V[0] * least and P5V[1] * most <= min(V3V3[0] - 0.1, VREF[0])
    assert 0.1 <= BOARD_TEMP_RANGE[0] and BOARD_TEMP_RANGE[1] <= V3V3[0] - 0.1
    # -5V: Rt from VREF to the tap, Rb from the tap to -5V; then a series resistor and the clamp at the pin
    tap = "N5_TAP"
    rt, rb = val(one(nl, "VREF", tap)), val(one(nl, tap, "-5V"))
    v = lambda vref, n5: vref - (vref - n5) * rt / (rt + rb)
    lowest = v(VREF[0], N5V[0]) * (1 - 0.03)
    highest = v(VREF[1], MINUS_5V_LOST) * 1.03
    assert 0.1 <= lowest and highest <= V3V3[0] - 0.1
    pin = nl.on(adc, "AIN5/IOUT/VBIAS")
    assert val(one(nl, tap, pin)) >= 10e3
    clamped(nl, pin, "QGND", "3V3")
    # VREF still down, -5V up: the tap would go to -1.29 V; the clamp holds the pin at -0.25 V through 17.5 kOhm
    assert (abs(v(0, N5V[0])) - CLAMP_VF_HOT_LOW) / (rt * rb / (rt + rb) + 10e3) <= 0.1e-3


def test_board_temperature_sensor(nl):
    s = nl.one("MCP9700")
    assert nl.on(s, "V_{DD}") == nl.name("3V3") and nl.on(s, "V_{OUT}") == nl.name("BOARD_TEMP")
    assert any(c == DECOUPLING for c in caps(nl, "3V3", nl.on(s, "GND")))
    u = nl.one("STM32G474")
    assert nl.on(u, stm32_pins()["PA4"]) == nl.name("BOARD_TEMP_ADC")
    assert nl.on(u, stm32_pins()["PA5"]) == nl.name("REG_TEMP_ADC")


def test_quiet_ground_joins_com_at_one_net_tie(nl):
    ties = [p for p in nl.parts.values() if p.symbol == "Device:NetTie_2"]
    assert len(ties) == 1 and set(ties[0].pins.values()) == {nl.name("QGND"), nl.name("COM")}
    both = {nl.name("QGND"), nl.name("COM")}
    joined = [p for p in nl.parts.values() if len(p.pins) == 2 and set(p.pins.values()) == both]
    assert joined == ties


def test_supply_loads(nl):
    """What this sheet draws, for the report and Task 16: +9V3 feeds VDAC (DAC 1.9 mA with an external reference,
    SBAS793A p. 8; REF5025 1.2 mA hot and its load; the divider); +5V and -5V only their readings' dividers."""
    rb = sum(val(p) for p in nl.between("+5V", "P5_AD")) + val(one(nl, "P5_AD", "QGND"))
    assert P5V[1] / rb <= 0.2e-3
    rn = val(one(nl, "VREF", "N5_TAP")) + val(one(nl, "N5_TAP", "-5V"))
    assert (VREF[1] - N5V[0]) / rn <= 0.2e-3
    assert (VREF[1] - MINUS_5V_LOST) / rn <= 0.1e-3, "what it pushes through D809 with -5V lost"


TEST_POINTS = ["3V3", "GATE_CMD", "RECT_CMD", "TRIP_RESET", "BLEED_CMD", "SENSE_SEL", "TRIPPED", "COM", "QGND",
               "VDAC", "VREF", "DAC_V", "DAC_I", "VSW_ADC", "MID_ADC", "OUT_ADC", "IMON_ADC", "BOARD_TEMP",
               "SPI_SCK", "SPI_MOSI", "SPI_MISO", "DAC_CS_N", "ADC_CS_N", "ADC_CLK"]


def test_every_command_and_reading_has_a_test_point(nl):
    """Design 7.1: the tests that need no firmware use jumpers, so each gate command and trip input has a test
    point, in a row that starts at a 3V3 one."""
    for net in TEST_POINTS:
        assert any(nl.parts[ref].symbol == "Connector:TestPoint" for ref, _ in nl.net(net)), net


# ----------------------------------------------------------------------------------------------- what firmware drives


# The sheets that the control sheet's ports reach: the module's, and the test carrier past the outlet, whose nets have
# the names of the connector's signals (tests/test_hw_carrier.py)
OTHER_SHEETS = ("channel/linear", "channel/link", "channel/trips_output", "channel/flyback", "channel/outlet",
                "carrier/carrier")
# Pins of other parts that an STM32 pin may meet directly: inputs, which no firmware state can fight.
INPUTS = {("ISO7762F", "10"): "INF (TX)", ("SN74LVC1G74", "1"): "C (TRIP_RESET)", ("SN74LVC1G04", "2"): "A (GATE_CMD)",
          ("SN74LVC1G11", "1"): "A (GATE_CMD, RECT_CMD)", ("TMUX7219", "6"): "SEL (SENSE_SEL)",
          ("AD7124", "1"): "DIN", ("AD7124", "2"): "SCLK", ("AD7124", "4"): "CS",
          ("SN74AHCT125N", "2"): "1A (LOAD_STEP's gate driver, on the carrier)"}
# Also allowed directly: resistors, capacitors, clamp diodes, test points, the pin header and socket between the boards,
# and the ST-LINK's header, whose SWD lines and NRST belong to the probe while it is plugged in (carrier).
CLAMPS, PROBE = ("BAT54S", "BAS116"), "DC3-2.54-20PAS"
BETWEEN_BOARDS = ("PZ254-2-08", "PM254-2-08")
# A pin set as an output against a logic output, through its resistor: at most 5 mA, inside the STM32's 20 mA a pin
# (DS12288 Table 14, p. 82), the ISO7762F's 15 mA (SLLSER1H p. 6) and the AD7124's 10 mA (Rev. D p. 14).
CONTENTION_MAX = 5e-3
TT_LEAK = 150e-9                        # DS12288 Table 54 (p. 128): TT pins, 0 to VDD
RAIN_SLOW_640 = 33e3                    # Table 67 (p. 141): slow channels, 12 bits, 640.5 cycles
# LT3081 (3081fc): TEMP and IMON at most OUT + 1 V (p. 2), OUT taken at 0 V, the output off. TEMP sources 1 µA/°C
# ±10 µA (p. 4): 175 µA at 165 °C, past the thermal limit.
LT3081_ABOVE_OUT, TEMP_I_MAX = 1.0, 175e-6
# REF5025 (ZHCSKU6J p. 5): load regulation at most 50 ppm/mA, -40 to 125 °C, sourcing or sinking up to 10 mA.
REF_PPM_PER_MA, REF_SHIFT_MAX_PPM = 50.0, 50.0      # a tenth of its 0.05% initial accuracy
MCP9700_IOUT_MAX = 1e-3                 # far inside its ±30 mA absolute maximum (DS20001942G p. 2)
AD7124_AIN_I = 3.3e-9 + 25e-12 * DT     # Rev. D p. 7: ±3.3 nA in full power mode, 25 pA/°C
AD7124_AIN_ABS = 10e-3                  # Rev. D p. 14: AINx current
IMON_ERROR_MAX = 0.4e-3                 # V on Rimon at DC: 2 mA of output current at 0.2 V/A
IMON_GAIN_MIN, IMON_PHASE_MAX = 0.97, 1.0           # |Z| / Rimon at any frequency, and degrees
TT_A_MAX = 3.6                          # pins.md: the TT_a pins take at most 3.6 V


@pytest.fixture(scope="module")
def others():
    return {n.split("/")[1]: netlist.read(ROOT / "hardware" / f"{n}.kicad_sch") for n in OTHER_SHEETS}


def short(net: str) -> str:
    return net.rsplit("/", 1)[-1]


def test_firmware_cannot_set_a_pin_against_another_part(nl, others):
    """Design section 1: no firmware state may damage the board. Any STM32 pin may be set as an output, high or low,
    so each pin's net, on this sheet and through its port on the others, may hold only inputs, passives, clamps,
    test points, the connector between the boards and the debug header. Another part's output, or an analog node it
    drives, is reached through a resistor (the sums in test_a_pin_set_wrongly_harms_nothing)."""
    u = nl.one("STM32G474")
    rails = {nl.name("3V3"), nl.name("COM"), nl.on(u, "21")}
    for pin, net in sorted(u.pins.items()):
        if net in rails or short(net).startswith("unconnected-"):
            continue
        members = [(nl, ref, p) for ref, p in nl.net(short(net)) if ref != u.ref]
        for sheet in others.values():
            try:
                members += [(sheet, ref, p) for ref, p in sheet.net(short(net))]
            except KeyError:
                pass
        for sheet, ref, p in members:
            part = sheet.parts[ref]
            passive = kind(part) in ("R", "C") or part.symbol == "Connector:TestPoint"
            if passive or part.mpn.startswith(CLAMPS + BETWEEN_BOARDS + (PROBE,)):
                continue
            assert any(part.mpn.startswith(m) and p == n for m, n in INPUTS), \
                f"pin {pin} ({short(net)}) meets {ref} pin {p} ({part.mpn}) directly"


def test_a_pin_set_wrongly_harms_nothing(nl, others):
    """Each pin that reaches another part's output, or an analog node, through a resistor, set as an output at 3V3's
    3.377 V or at 0 V. Logic outputs (RX from the isolator, TRIPPED from the trip latch, BOOT0 from the isolator,
    DOUT from the AD7124): at most 5 mA. REG_TEMP and IMON: the LT3081's pins stay under OUT + 1 V with OUT at 0 V.
    VREF: PB2 through its resistor, and PB15 through R932 and the clamp to VREF (its forward drop taken as 0), in
    each of their four states together: the REF5025 sources or sinks at most 0.25 mA, which moves VREF, as the DAC
    and the AD7124 see it, by at most 13 ppm. BOARD_TEMP: the MCP9700A sinks at most 0.34 mA. BOOT0 still rests low
    at the pin."""
    hi = V3V3[1]
    for pin_net, far in (("RX_IN", "RX"), ("TRIPPED_IN", "TRIPPED"), ("BOOT0_IN", "BOOT0"), ("SPI_MISO", "ADC_DOUT")):
        r = one(nl, pin_net, far)
        assert hi / (val(r) * (1 - tol(r))) <= CONTENTION_MAX, pin_net
    assert val(one(nl, "BOOT0_IN", "COM")) <= PULL_MAX, "BOOT0 rests low (pins.csv), received here"
    lin = others["linear"]

    def least(*rs):
        return sum(val(r) * (1 - tol(r)) for r in rs)

    def node(net, source, *chain):
        low = one(lin, net, "COM")
        rs, rl = least(*chain), val(low) * (1 + tol(low))
        return (hi / rs + source) * rs * rl / (rs + rl)

    assert node("REG_TEMP", TEMP_I_MAX, one(nl, "REG_TEMP_ADC", "REG_TEMP")) <= LT3081_ABOVE_OUT
    rimon = one(lin, "IMON", "COM")
    imon = node("IMON", IMON_2A / val(rimon), one(nl, "IMON_ADC", "IMON_RC"), one(nl, "IMON_RC", "IMON"))
    assert imon <= LT3081_ABOVE_OUT
    pb2, pb15 = least(one(nl, "VREF_ADC", "VREF")), least(one(nl, "IMON_ADC", "IMON_RC"))
    # current into VREF: PB2 high or low; PB15 only high, through the clamp (low, the clamp is reversed)
    worst = max(abs(a + b) for a in ((hi - VREF[0]) / pb2, -VREF[1] / pb2) for b in ((hi - VREF[0]) / pb15, 0.0))
    assert worst * 1e3 * REF_PPM_PER_MA <= REF_SHIFT_MAX_PPM, f"{worst * 1e3 * REF_PPM_PER_MA:.1f} ppm"
    r = one(nl, "BOARD_TEMP_ADC", "BOARD_TEMP")
    assert hi / (val(r) * (1 - tol(r))) <= MCP9700_IOUT_MAX


def test_reg_temp_stays_inside_80_percent_with_pa5_and_ain2_high(nl, others):
    """Firmware may set PA5 high while a mis-set AD7124 drives AIN2 (IOUT or VBIAS) to AVDD, 3V3 at most, with
    TEMP's own current at its most: REG_TEMP, with OUT at 0 V, must stay inside 80% of TEMP's 1 V above OUT (Ruling
    BA; task 16 ruling 1). Each feed at its least, R811 at its most."""
    adc = nl.one("AD7124")
    feeds = [one(nl, "REG_TEMP_ADC", "REG_TEMP"), one(nl, nl.on(adc, "AIN2/IOUT/VBIAS/P1"), "REG_TEMP")]
    low = one(others["linear"], "REG_TEMP", "COM")
    g = sum(1 / (val(r) * (1 - tol(r))) for r in feeds)
    volts = (V3V3[1] * g + TEMP_I_MAX) / (g + 1 / (val(low) * (1 + tol(low))))
    assert volts <= 0.8 * LT3081_ABOVE_OUT, f"{volts:.3f} V"


def test_adc_reads_reg_temp_through_its_filter(nl):
    """The AD7124 reads REG_TEMP through R925 into C924 (100 nF): its input current (Rev. D p. 7) across R925
    within 2 °C (2 mV/°C with R811), as the STM32's reading of it. R925 = 100k (task 16 ruling 1): 0.5 mV, 0.25 °C;
    the filter's time constant is 10 ms (1 ms with 10k)."""
    pin = nl.on(nl.one("AD7124"), "AIN2/IOUT/VBIAS/P1")
    assert caps(nl, pin, "QGND") == [DECOUPLING]
    r = one(nl, pin, "REG_TEMP")
    assert AD7124_AIN_I * val(r) * (1 + tol(r)) <= 2 * 2e-3


def test_series_resistors_keep_the_readings(nl):
    """REG_TEMP, BOARD_TEMP and VREF are slow channels, read over 640.5 cycles: 33 kOhm at most (Table 67). Each
    node has a capacitor (C821, 100 nF, on the linear sheet; VREF's 10 µF) or a stiff source (the MCP9700A), so the
    series resistor is the source. The pin's 150 nA of leakage across it: REG_TEMP within 2 °C (2 mV/°C with R811),
    BOARD_TEMP within 0.2 °C (10 mV/°C), VREF within 0.1%."""
    for net, pin_net, error in (("REG_TEMP", "REG_TEMP_ADC", 2 * 2e-3), ("BOARD_TEMP", "BOARD_TEMP_ADC", 0.2 * 10e-3),
                                ("VREF", "VREF_ADC", 2.5e-3)):
        r = one(nl, net, pin_net)
        most = val(r) * (1 + tol(r))
        assert most <= RAIN_SLOW_640 and TT_LEAK * most <= error, net


def test_imon_feedback_node_is_not_loaded(nl, others):
    """IMON is the current loop's feedback: the LT3081's IMON current into R809 (1 kOhm, Rimon in linear.inc, the
    approved loop). This sheet hangs two branches on it, to PB15 and to the AD7124's AIN1, each a resistor into a
    capacitor; above its corner each is its resistor alone. Together they may move the node's impedance by at most 3%
    and 1° at any frequency, 1 Hz to 10 MHz, and so the loop's gain and phase at its crossover, wherever the load
    puts it. At DC the capacitors block them, and only leakage flows into R809: the two BAS116 clamps' 80 nA each
    (their 150 °C maximum), PB15's 150 nA and the AD7124's 5 nA, at most 0.4 mV, 2 mA of output current.
    The clamps: BAS116s from COM to IMON_RC and from IMON_RC to VREF, so PB15, which draws no current from it but
    its leakage, stays under VREF + 0.95 V, inside 3.6 V; with R809 open IMON could reach MID's 35 V, and R908 keeps
    the clamp's current into VREF under 1 mA, its VF's condition, and R924 the AD7124's under its 10 mA. R932 between
    IMON_RC and PB15 keeps a pin set high from driving the clamp straight into VREF."""
    rimon = val(one(others["linear"], "IMON", "COM"))
    branches = []
    for p in nl.parts.values():
        if kind(p) == "R" and nl.name("IMON") in p.pins.values():
            far = next(n for n in p.pins.values() if n != nl.name("IMON"))
            c = sum(val(q) for q in nl.parts.values() if kind(q) == "C" and far in q.pins.values())
            assert c > 0, f"{p.ref} ends in no capacitor, so it would load IMON at DC"
            branches.append((p, val(p) * (1 - tol(p)), c))
    assert len(branches) == 2
    gain, phase = 1.0, 0.0
    for k in range(701):
        w = 2 * math.pi * 10 ** (k / 100)
        z = 1 / (rimon * (1 / rimon + sum(1 / (r + 1 / (1j * w * c)) for _, r, c in branches)))
        gain, phase = min(gain, abs(z)), max(phase, abs(math.degrees(cmath.phase(z))))
    assert gain >= IMON_GAIN_MIN and phase <= IMON_PHASE_MAX, f"{gain:.4f}, {phase:.2f}°"
    assert (2 * BAS116_IR + TT_LEAK + AD7124_AIN_I) * rimon <= IMON_ERROR_MAX
    pairs = {(p.pins["1"], p.pins["3"]) for p in nl.parts.values() if p.mpn.startswith("BAS116")}
    assert (nl.name("COM"), nl.name("IMON_RC")) in pairs and (nl.name("IMON_RC"), nl.name("VREF")) in pairs
    near = (nl.name("IMON_RC"), nl.name("IMON_ADC"))
    assert not [p for p in nl.parts.values() if p.mpn.startswith("BAT54S") and set(near) & set(p.pins.values())]
    assert VREF[1] + BAS116_VF_COLD + TT_LEAK * val(one(nl, *near)) * 1.02 <= TT_A_MAX
    for p, r, _ in branches:
        if nl.name("IMON_RC") in p.pins.values():
            assert (MID_CASE - VREF[0]) / r <= 1e-3
        else:
            assert MID_CASE / r <= AD7124_AIN_ABS

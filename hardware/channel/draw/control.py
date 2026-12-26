# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/control.kicad_sch: the channel's controller (STM32G474), the DAC80502 that sets the
output, the AD7124-4 that measures it and the REF5025 they share (design section 4.6). Everything is on the
isolated side; COM is its ground and QGND the quiet ground of the DAC, the reference and the ADC, joined to COM at
NT901. Run with the project's Python; tests in tests/test_hw_control.py.

    .venv/bin/python hardware/channel/draw/control.py

STM32G474CBT6 (DS12288 Rev 6), every pin as pins.csv gives it
    VDD (24, 36, 48) and VBAT (1) on 3V3, each with 100 nF, and 4.7 µF (Fig. 16, p. 81). VDDA (21) from 3V3 through
    FB901 (BLM18PG221, 220 Ohm at 100 MHz), with 1 µF and 100 nF; VREF+ (20) is VDDA, with its own 1 µF and 100 nF.
    NRST has 100 nF (C917) and goes to the debug header on the bench sheet; BOOT0 to the link sheet, whose R504
    holds it low; at the pin, R940 = 100k holds BOOT0_IN low as well. PF0, PF1, PC14 and PC15 are free for
    crystals (pins.md). PA10 has R912 = 4.7k to COM: against the dead-battery pull-down and the loader's 25 kOhm
    pull-up it reads 0.54 V at most (pins.md). The spares PA6, PA7, PA8, PA11, PA12 and PB14 are left open;
    firmware sets them analog.
    Safe levels received here: DAC_CS_N and ADC_CS_N pulled up to 3V3 by 10k (pins.csv: high; nothing opposes).
    ADC_RDY_N: R909 = 1k from ADC_DOUT (the AD7124's DOUT/RDY) to PC13 (Ruling S); R933 = 1k from ADC_DOUT to
    PB4, SPI_MISO.

Fast ADC inputs: full scale is VREF+ = VDDA = 3V3, 3.248-3.377 V. Resistors 1% and 100 ppm/K over 65 K: ±1.65%;
    0.1% and 25 ppm/K: ±0.26%.
    MID (PA1): R904 16.5k (1206) over R905 2.2k beside R942 4.7k (1.499k). k = 0.08077-0.08581; at 35 V 2.827-3.003
    V: 83.7-92.5% of full scale. Source 1.374 kOhm, 1.396 at most, inside 1.5 kOhm for 24.5 cycles (Table 67, p. 141):
    MID is read every 5 µs cycle. 16.5k takes 35^2 / 18k = 68 mW at most, so 1206 (0.25 W).
    OUT (PB1): R906 100k beside R943 107k (0.1%) and R944 1M (49.15k), over R907 4.7k. k = 0.08518-0.08942; at 33 V
    2.811-2.951 V: 83.2-90.9%. Source 4.29 kOhm, 4.36 at most, inside 4.7 kOhm for 92.5 cycles. The larger values
    keep a battery on OUT from lifting 3V3 (below).
    VSW (PA0): R901 + R902, 2 x 21k (1206, 200 V each), over R903 2.2k beside R941 4.7k. VSW is read while the switch
    is on, 250 ns before it opens: MID plus 29.4 V x 10 / 6 (T1, 6:10) = 84.0 V at MID 35 V. k = 0.03337-0.03557:
    2.803-2.987 V, 83.0-92.0%. Source 1.447 kOhm, 1.471 at most (24.5 cycles). At the drain's 120 V peak each 21k takes
    60 V; the clamp takes (120 - 3.38) / 42k = 2.8 mA. On average about 0.1 W in the pair. Each has a BAT54S
    (D901-D903) to COM and 3V3 at the pin, no capacitor: at most 3.377 + 0.45 = 3.83 V, inside the TT pins' 4.0 V
    (Table 14, p. 82); no positive injection on these pins (Table 15, p. 83).
IMON (PB15), the current loop's feedback node (R809, Rimon = 1 kOhm, on the linear sheet; linear.inc unchanged):
    R908 = 100k into IMON_RC with C918 = 10 nF, then R932 = 10k to the pin. Above its 160 Hz corner the branch is
    100k across Rimon, and the AD7124's (R924 = 100k into 100 nF) another: |Z| / Rimon at least 0.980 and its
    phase within 0.36°, at any frequency (the 10k branches they replace gave 0.831 and 3.34°). The loop's gain at
    its crossover moves by 2.0% (0.17 dB) at most and its phase by 0.36°. Clamps: D904 BAS116 from COM to IMON_RC and
    D906 BAS116 from IMON_RC to VREF, so PB15 stays under 2.50125 + 0.95 V = 3.45 V, inside the TT_a pins' 3.6 V;
    with R809 open IMON could reach MID, 35 V, and pushes 0.33 mA into VREF. Leakage into Rimon at DC: the two
    BAS116s 80 nA each (150 °C, p. 3), PB15 150 nA (Table 54, p. 128) and AIN1's 5 nA: 0.32 mV, 1.6 mA of output
    current. PB15's reading: its 150 nA through 110k is 16.5 mV, 75 mA; enough for the headroom control that reads
    it; the AD7124 (5 nA through 100k, 0.5 mV, 2.3 mA) reads the current that is shown. The loader's pull-down at
    its worst, 25 kOhm, now loads Rimon with 135 kOhm: 0.74%.
    PB15 set high pushes (3.377 - 2.49875) / 9.9k = 89 µA into VREF through R932 and D906 at most; set low, nothing.
Series resistors at the pins that meet another part's output or an analog node (review round 1): firmware may set
    any pin as an output, at 3.377 V or 0 V.
    REG_TEMP (PA5): R934 = 22k. Set high, the LT3081's TEMP pin (R811 and R845, 1k each, to COM, 175 µA at most) rises
    to (3.377 / 21.6k + 175 µA) x (21.6k || 2.01k) = 0.61 V; with the AD7124 also driving AIN2 (IOUT or VBIAS) to
    3.377 V through R925 (98.4k at least), 0.66 V: inside 80% of OUT + 1 V with OUT at 0 (3081fc p. 2; Ruling
    BA). With R925 at 10k it was 1.05 V (task 16 ruling 1). Read over 640.5 cycles (22.4k at most, under 33k,
    Table 67); 150 nA x 22.4k = 3.4 mV, 1.7 °C.
    BOARD_TEMP (PA4): R935 = 10k; the MCP9700A sinks or sources 0.34 mA at most. 1.5 mV, 0.15 °C.
    VREF (PB2): R936 = 10k; the REF5025 sources 0.254 mA (pin low) or sinks 0.089 mA (pin high), 0.179 mA with
    PB15 high as well (through R932 and D906): 0.254 mA at most, and 50 ppm/mA (ZHCSKU6J p. 5) gives 12.7 ppm,
    32 µV, at the DAC and the AD7124. The reading: 150 nA x 10.2k = 1.5 mV.
    RX (PA3) and BOOT0 (PB8) meet the ISO7762F's outputs, TRIPPED (PB11) the trip latch's Q, SPI_MISO (PB4) the
    AD7124's DOUT: 1k each (R937, R939, R938, R933), 3.39 mA at most against a driven output, inside the STM32's
    20 mA, the ISO7762F's 15 mA and the AD7124's 10 mA. Their edges: 1k with 5 pF is 5 ns.
    Read the slow channels (REG_TEMP, BOARD_TEMP, VREF) at 640.5 cycles. A sample's 5 pF from 3.377 V moves
    REG_TEMP's 100 nF by 0.17 mV at most.
THR (PB0) meets only R703 and C706 on the trips_output sheet, passives: straight to its pin. VREF on PB2 tells
    firmware VDDA, and so 3V3 (Ruling R).

3V3 lifted through the clamps, with 3V3 at 0: R913 = 1k bleeds it (3.4 mA, 11 mW, when 3V3 is up)
    Each clamp's upper diode feeds 3V3 with (the divider's open voltage - 0.15 V hot - V3V3) / its source; R913 at
    1.0026 kOhm and each source at its least. A battery holding OUT at 33 V, a steady state: 2.95 V through 4.22k:
    3V3 at 0.54 V. While MID's capacitors also hold 35 V (VSW then sits at MID): MID 3.00 V through 1.351k, VSW 1.24 V
    through 1.423k, with OUT: 1.32 V, under BOR0's 1.60 V (p. 85), so the STM32 stays in reset and drives nothing.

DAC80502 (TI SBAS793A) on its own rail, VDAC
    With an external 2.5 V reference and gain 2, VREFIO must be at most VDD / 2 (p. 4, REF-DIV 0), so VDD at least
    5.0025 V; +5V is 4.83-5.17 V. Otherwise the reference alarm turns both outputs off (p. 21). The linear sheet
    needs DAC_V up to 30 V x 10 / 66 = 4.55 V and DAC_I 3.75 V, within 0.3 V of VDD (p. 6).
    VDAC: U905, TLV76701 (SLVSE84D) from +9V3 (7.5-10.2 V, inside 2.5-16 V, p. 5), EN to IN. VOUT = 0.8 x (1 +
    56k / 10k) = 5.28 V (R918, R919). VFB 0.8 V ±1% over load and temperature (p. 6); the resistors 0.1% and
    10 ppm/K, ±0.165% over 65 K: 0.792 / 0.15194 to 0.808 / 0.15109, 5.213-5.348 V, inside 5.0025-5.5 V. (1%
    resistors would give 5.10-5.50 V: too wide.) Divider 80 µA, over 5 µA, so no CFF (p. 5). C901 4.7 µF out
    (1-220 µF, 0.5 µF effective at least, p. 5; 3.1 µF at its least), C902 1 µF in. Dropout, 1.5 V at most at 1 A in
    this package (p. 6), is under the 2.15 V between 7.5 V and 5.35 V. TLV76701DGNR, the HVSSOP-8 (pins pp. 3-4),
    60.1 K/W (p. 6): at 3.6 mA from 10.2 V, 18 mW, it runs 1.1 K over the board.
    VDAC also feeds the REF5025 (VIN 2.7-18 V): the two rise and fall together, so VREFIO never sits above an
    unpowered VDD, and neither depends on -5V or on +5V, which KILL watches.
    Straps: RSTSEL and SPI2C to AGND: zero code at power-up and SPI (p. 22). VOUTA is DAC_V, VOUTB DAC_I.
    VREFIO from VREF through R917 = 10 Ohm with C921 = 1 µF (at least 150 nF, p. 21; no most is given): 645 nF at its
    least. 220 nF was a type of its own, and two 100 nF could leave 138 nF. The internal reference is
    on at power-up until firmware turns it off, its first step (p. 37); meanwhile 10 Ohm bounds the current
    between it (2.4975-2.5025 V, p. 6) and the REF5025 (2.49875-2.50125 V) to 0.38 mA. Its 25 µA input current
    (p. 8) costs 0.25 mV, 0.01% of gain.
    SPI through 10k each (R914-R916): with VDAC down and 3V3 up, at most 0.31 mA a line into VDD's clamp.
    Power-down: as +9V3 falls VDAC follows below about 5.4 V; under 2 x VREFIO the alarm turns both outputs to 0 V
    (p. 21), so DAC_V cannot rise; KILL (on +5V) and the trip on +9V3 act first. POR needs VDD under 0.7 V for 1 ms
    (p. 22): VDAC's loads (DAC, REF5025, the divider) take it there; a brown-out above 0.7 V may keep the codes, but
    the trip latch is then set and only firmware, which writes the DAC first, clears it.
    Back-feed: a battery on OUT with the channel off pushes up to 1.02 mA into DAC_V (the linear sheet's Q806,
    R826, D803, R820). VOUTA takes only VDD + 0.3 V (p. 4), so Q901 (BSP129, depletion, gate on -9V3) shorts
    DAC_V to COM while the rails are down: 35 Ohm at most hot, 36 mV. With -9V3 at -7.5 V or lower it is off
    (VGS(th) -2.1 V at most, Rev 1.42 p. 2), leaking 0.1 µA. Its gate is on -9V3, not -5V: with only -5V lost the
    DAC keeps its setting, as the linear sheet assumes.

REF5025 (SBOS410O, high grade): VREF 2.5 V ±0.05%, 3 ppm/K. VIN from VDAC with 1 µF and 100 nF; VOUT 10 µF (1-50
    µF: 7.3 µF at its least) and 100 nF; TRIM/NR 1 µF. TEMP, DNC and NC open. Loads: DAC 25 µA, AD7124 REFIN through 10k (nA with its
    buffer on), PB2, the -5V reading's divider 0.20 mA: 0.23 mA, against 10 mA.

AD7124-4 (Analog Devices Rev. D)
    AVDD from 3V3 through R920 = 10 Ohm, IOVDD from 3V3, each with 1 µF and 100 nF (p. 72): 3.24 V at least, inside
    2.9-3.6 V for full power. AVSS and DGND on QGND. REGCAPA, REGCAPD and REFOUT 100 nF each (pp. 15-17, p. 47).
    SYNC to IOVDD; CLK to a test point (internal clock); PSW open. CS is ADC_CS_N; DOUT/RDY is ADC_DOUT.
    REFIN1(+) from VREF through R921 = 10k with 100 nF; REFIN1(-) on QGND. Firmware turns REFIN1(+)'s buffer on
    (3 nA x 10k = 30 µV) and leaves REFIN1(-)'s off (it sits at AVSS). The 10k keeps VREF from feeding an
    unpowered AVDD with more than 0.22 mA.
    Inputs, AINM = AVSS:
        AIN0, OUT_SENSE (the output at the sockets): R922 300k over R923 10k, 0.1%, 10 ppm/K. k = 0.032258 ±0.17%;
        33 V gives 1.066 V at most, inside ±1.25 V at gain 2 (full scale 38.75 V). 0.11 mA. C 100 nF.
        AIN1, IMON: 100k and 100 nF (above); 2 A gives 0.44 V at most; gain 2. 35 V on IMON: 0.35 mA.
        AIN2, REG_TEMP: 100k and 100 nF (tau 10 ms); 0.32 V at most; gain 2. 4.9 nA x 101.7k = 0.5 mV, 0.25 °C.
        AIN3, BOARD_TEMP: 10k and 100 nF; U906 MCP9700A, 0.5 V + 10 mV/K, 0.1-1.75 V; gain 1, buffered.
        AIN4, +5V: 10k + 10k over 10k: 1.58-1.76 V; gain 1, buffered. 0.17 mA.
        AIN5, -5V: 10k from VREF and 15k + 15k (0.1%) to -5V: 0.55-0.69 V with -5V there, 1.97 V with -5V lost at +0.35
        V; through 10k to the pin, clamped by D905 to QGND and 3V3: with VREF still down the tap would reach -1.31 V,
        and the clamp takes 66 µA. Gain 1, buffered. It draws 0.20 mA from VREF into -5V, and with -5V lost
        pushes 54 µA through D809.
    Gain 1 buffered inputs stay inside AVSS + 0.1 V to AVDD - 0.1 V; gain 2 inside AVSS - 0.05 V (p. 7).
    AIN6 and AIN7 open.

Loads
    3V3: STM32 up to about 100 mA at 170 MHz with its peripherals; AD7124 1.1 mA; MCP9700A 15 µA; R913 3.4 mA;
    pull-ups 0.34 mA each while their line is low; R940 0.034 mA while BOOT0 is high. +9V3: VDAC 3.6 mA (DAC
    1.9 mA, REF5025 1.2 mA hot and 0.23 mA of load, divider 0.08 mA, TLV767 ground current). +5V: 0.17 mA.
    -5V: 0.20 mA. -9V3: Q901's gate only. 3V3P, 10V: nothing.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Control: STM32G474, DAC80502, AD7124-4, REF5025", paper="A2")
flags = iter(range(1, 20))
tps = iter(range(901, 960))

SHAPES = {"COM": "passive", "3V3": "passive", "+5V": "passive", "-5V": "passive", "+9V3": "passive",
          "-9V3": "passive", "MID": "input", "VSW": "input", "OUT": "input", "OUT_SENSE": "input", "IMON": "input",
          "REG_TEMP": "input", "THR": "input", "DAC_V": "output", "DAC_I": "output", "GATE_CMD": "output",
          "RECT_CMD": "output", "TRIP_RESET": "output", "TRIPPED": "input", "BLEED_CMD": "output",
          "SENSE_SEL": "output", "LOAD_STEP": "output", "TX": "output", "RX": "input", "BOOT0": "input",
          "SWDIO": "bidirectional", "SWCLK": "input", "NRST": "bidirectional"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    """A port for a net that leaves the sheet, a local label otherwise; its text runs in direction d."""
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    else:
        s.local(net, at, rot=ROT[d])


def stub(pin, net, d, length=2.54):
    """The pin's wire in direction d to its net's label."""
    end = mv(pin, STEP[d][0] * length, STEP[d][1] * length)
    s.wire(pin, end)
    label(net, end, d)
    return end


def path(*points, dots=()):
    """A wire through the points, broken and given a junction at each of dots, which must lie on it."""
    points = [mv(p) for p in points]
    dots = [mv(p) for p in dots]
    for at in dots:
        for i, (a, b) in enumerate(zip(points, points[1:])):
            if at not in (a, b) and min(a[0], b[0]) <= at[0] <= max(a[0], b[0]) \
                    and min(a[1], b[1]) <= at[1] <= max(a[1], b[1]):
                points.insert(i + 1, at)
                break
        else:
            assert at in points, f"{at} is not on the wire"
    s.wire(*points)
    for at in dots:
        s.junction(at)


def two(ref, value, key, p1, d="d"):
    """A resistor, capacitor or ferrite bead with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib = {"R": "Device:R", "C": "Device:C", "F": "Device:FerriteBead"}[ref[0]]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81), rot={"d": 0, "u": 180, "r": 90, "l": 270}[d],
               part=key)
    assert p["1"] == mv(p1), (ref, p["1"], p1)
    return p


def to_ground(ref, value, key, p1, ground="COM"):
    """A capacitor or resistor hanging from p1 down to a ground."""
    p = two(ref, value, key, p1)
    stub(p["2"], ground, "d")
    return p


def clamp(ref, at, low, high):
    """A BAT54S standing upright: K to high at the top, A to low at the bottom, the middle (pin 3) on its left."""
    d = s.part("Diode:BAT54S", ref, "BAT54S", at, rot=90, mirror="y", part="bat54s")
    assert d["3"] == mv(at, -5.08, 0), d["3"]
    stub(d["2"], high, "u")
    stub(d["1"], low, "d")
    return d


def flag(net, at):
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG09{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Control (design 4.6): the channel's STM32G474, the DAC80502 that sets the output, the AD7124-4 that measures "
       "it, and the REF5025 they share. Every net that leaves is a port; COM is the isolated side's ground, QGND the "
       "quiet ground, joined to COM only at NT901. Sums in control.py.", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- VDAC
X5, Y5 = 63.5, 63.5
s.note("VDAC: U905 (TLV76701) from +9V3, 0.8 V x (1 + 56k / 10k) = 5.28 V\n(5.21-5.35 V): the DAC needs VDD at "
       "least twice VREFIO, 5.0025 V.\nIt feeds the DAC and the REF5025 only.", (25.4, 35.56))
u = s.part("upsu:TLV76701DGN", "U905", "TLV76701", (X5, Y5), part="tlv76701")
vin, en, out, fb = u["8"], u["5"], u["1"], u["2"]
path((X5 - 27.94, vin[1]), vin, dots=[(X5 - 20.32, vin[1]), (X5 - 10.16, vin[1])])
label("+9V3", (X5 - 27.94, vin[1]), "l")
path(en, (X5 - 10.16, en[1]), (X5 - 10.16, vin[1]))
to_ground("C902", "1u", "c1u_0603", (X5 - 20.32, vin[1]))
gnd, gnd2, pad = u["4"], u["6"], u["9"]
j = mv(gnd, 0, 2.54)
path(pad, mv(pad, 0, 2.54), mv(gnd2, 0, 2.54), gnd2, dots=[j])
s.wire(gnd, j)
s.wire(j, mv(gnd, 0, 5.08))
for n in ("3", "7"):
    s.no_connect(u[n])
label("COM", mv(gnd, 0, 5.08), "d")
path(out, (X5 + 38.1, out[1]), dots=[(X5 + 20.32, out[1]), (X5 + 30.48, out[1])])
label("VDAC", (X5 + 38.1, out[1]), "r")
r = two("R918", "56k", "r56k_01b_0603", (X5 + 20.32, out[1]))
to_ground("R919", "10k", "r10k_01b_0603", r["2"])
corner = (X5 + 10.16, r["2"][1])
path(fb, (X5 + 10.16, fb[1]), corner, r["2"])
s.junction(r["2"])
s.local("DAC_FB", corner)
to_ground("C901", "4.7u", "c4u7_1206", (X5 + 30.48, out[1]))

# ------------------------------------------------------------------------------------------- VREF
X4, Y4 = 167.64, 66.04
s.note("VREF: U904 (REF5025) from VDAC, on QGND.\nFeeds the DAC (R917), the ADC (R921), PB2\nand the -5V reading.",
       (114.3, 35.56))
u = s.part("Reference_Voltage:REF5025IDGK", "U904", "REF5025", (X4, Y4), part="ref5025")
for n in ("3", "1", "7", "8"):
    s.no_connect(u[n])
top = mv(u["2"], 0, -5.08)
path(u["2"], top, (X4 - 38.1, top[1]), dots=[(X4 - 17.78, top[1]), (X4 - 30.48, top[1])])
label("VDAC", (X4 - 38.1, top[1]), "l")
to_ground("C904", "100n", "c100n_0603", (X4 - 17.78, top[1]), "QGND")
to_ground("C903", "1u", "c1u_0603", (X4 - 30.48, top[1]), "QGND")
stub(u["4"], "QGND", "d")
vo = u["6"]
path(vo, (X4 + 45.72, vo[1]), dots=[(X4 + 25.4, vo[1]), (X4 + 38.1, vo[1])])
label("VREF", (X4 + 45.72, vo[1]), "r")
to_ground("C905", "10u", "c10u_1210", (X4 + 25.4, vo[1]), "QGND")
to_ground("C906", "100n", "c100n_0603", (X4 + 38.1, vo[1]), "QGND")
nr = u["5"]
path(nr, (X4 + 17.78, nr[1]))
s.local("REF_NR", nr)
to_ground("C907", "1u", "c1u_0603", (X4 + 17.78, nr[1]), "QGND")

# ------------------------------------------------------------------------------------------- quiet ground
s.note("Quiet ground: QGND joins COM\nonly at NT901, under the ADC.", (226.06, 35.56))
nt = s.part("Device:NetTie_2", "NT901", "NetTie", (238.76, 55.88), part="nettie")
for pin, net, dx in (("1", "QGND", -2.54), ("2", "COM", 2.54)):
    corner = mv(nt[pin], dx, 0)
    s.wire(nt[pin], corner)
    stub(corner, net, "d")

# ------------------------------------------------------------------------------------------- board temperature
s.note("BOARD_TEMP: U906 (MCP9700A) near the MOSFETs and T1,\n0.5 V + 10 mV/K, to PA4 (through R935) and AIN3.",
       (274.32, 35.56))
u = s.part("Sensor_Temperature:MCP9700Ax-ETT", "U906", "MCP9700A", (304.8, 66.04), part="mcp9700a")
vdd = u["1"]
j = mv(vdd, 0, -5.08)
path(mv(vdd, 0, -7.62), vdd, dots=[j])
label("3V3", mv(vdd, 0, -7.62), "u")
path(j, (279.4, j[1]))
to_ground("C936", "100n", "c100n_0603", (279.4, j[1]))
stub(u["3"], "COM", "d")
stub(u["2"], "BOARD_TEMP", "r", 7.62)

# ------------------------------------------------------------------------------------------- power flags
# VDAC is driven by U905's OUT, a power output: no flag there. COM, +9V3 and -9V3 are flagged on the housekeeping
# sheet, and +5V and -5V are driven there by U604: on the whole board a second flag would be a second driver.
for i, net in enumerate(("QGND", "3V3", "VDDA", "ADC_AVDD")):
    flag(net, (365.76 + 20.32 * i, 45.72))

# ------------------------------------------------------------------------------------------- STM32
X, Y = 134.62, 196.85
L, R = X - 17.78, X + 17.78
s.note("STM32 supplies (DS12288 Fig. 16): 100 nF at VBAT and each VDD, 4.7 µF on 3V3;\nVDDA through FB901 with 1 µF "
       "and 100 nF, VREF+ = VDDA with its own; NRST 100 nF.\nR913 bleeds 3V3 so the clamps cannot lift it (sums in "
       "control.py).", (X - 66.04, Y - 86.36))
s.note("STM32G474CBT6: every pin as pins.csv gives it. PF0, PF1, PC14, PC15 free for crystals;\nspares PA6-PA8, "
       "PA11, PA12, PB14 open. MID, OUT, VSW and IMON through the dividers at right.", (X - 66.04, Y - 101.6))
s.note("A resistor wherever a pin meets\nanother part's output or an analog\nnode: firmware may set any pin as\n"
       "an output (sums in control.py).", (R + 38.1, Y + 2.54))
u = s.part("MCU_ST_STM32G4:STM32G474CBTx", "U901", "STM32G474CBT6", (X, Y), part="stm32g474")
# supplies: VBAT and the VDDs on 3V3, decoupled in a row beside them; VDDA through FB901
YS = Y - 63.5
vdds = [u[n] for n in ("1", "24", "36", "48")]
caps = [("C908", "100n", "c100n_0603"), ("C909", "100n", "c100n_0603"), ("C910", "100n", "c100n_0603"),
        ("C911", "100n", "c100n_0603"), ("C912", "4.7u", "c4u7_1206"), ("R913", "1k", "r1k_01_0603")]
xs = [X - 12.7 - 12.7 * i for i in range(len(caps))]
path((X - 81.28, YS), (X + 10.16, YS), dots=[(p[0], YS) for p in vdds] + [(x, YS) for x in xs])
label("3V3", (X - 81.28, YS), "l")
for p in vdds:
    s.wire(p, (p[0], YS))
for x, (ref, value, key) in zip(xs, caps):
    to_ground(ref, value, key, (x, YS))
two("FB901", "220R", "blm18pg221", (X + 10.16, YS), "r")
vdda = [(X + 27.94, "C913", "1u", "c1u_0603"), (X + 40.64, "C914", "100n", "c100n_0603"),
        (X + 53.34, "C915", "1u", "c1u_0603"), (X + 66.04, "C916", "100n", "c100n_0603")]
path((X + 17.78, YS), (X + 73.66, YS), dots=[(X + 22.86, YS)] + [(x, YS) for x, *_ in vdda])
label("VDDA", (X + 73.66, YS), "r")
for x, ref, value, key in vdda:
    to_ground(ref, value, key, (x, YS))
path(u["21"], mv(u["21"], 0, -10.16), (X + 22.86, Y - 50.8), (X + 22.86, YS))
stub(u["20"], "VDDA", "l")
# NRST up and out of the way of the pins below it, with its capacitor
n = u["7"]
path(n, (L - 10.16, n[1]), (L - 10.16, Y - 38.1), (L - 33.02, Y - 38.1), dots=[(L - 20.32, Y - 38.1)])
label("NRST", (L - 33.02, Y - 38.1), "l")
to_ground("C917", "100n", "c100n_0603", (L - 20.32, Y - 38.1))
# grounds
j = mv(u["23"], 0, 2.54)
path(u["19"], mv(u["19"], 0, 2.54), j, mv(u["23"], 0, 5.08), dots=[j])
s.wire(u["23"], j)
label("COM", mv(u["23"], 0, 5.08), "d")
for n in ("5", "6", "3", "4", "28", "14", "15", "30", "33", "34"):
    s.no_connect(u[n])
# a local label under a port runs out past the port's text
for n, net in (("16", "THR"), ("17", "OUT_ADC"), ("40", "SPI_SCK"), ("42", "SPI_MOSI"), ("43", "BLEED_CMD"),
               ("44", "ADC_CS_N"), ("46", "TRIP_RESET"), ("22", "LOAD_STEP"), ("26", "GATE_CMD"),
               ("27", "RECT_CMD"), ("29", "IMON_ADC")):
    stub(u[n], net, "l", 17.78 if net in ("OUT_ADC", "ADC_CS_N") else 5.08)
for n, net in (("8", "VSW_ADC"), ("9", "MID_ADC"), ("10", "TX"), ("31", "SENSE_SEL"), ("37", "SWDIO"),
               ("38", "SWCLK"), ("39", "DAC_CS_N")):
    stub(u[n], net, "r", 17.78 if net == "DAC_CS_N" else 5.08)
# left: series resistors in the lines, ADC_DOUT to PC13 (RDY) and PB4 (MISO)
p = u["2"]
path(p, (L - 25.4, p[1]), (L - 30.48, p[1]))
s.local("ADC_RDY_N", (L - 25.4, p[1]))
r = two("R909", "1k", "r1k_01_0603", (L - 38.1, p[1]), "r")
bus = L - 55.88
p = u["41"]
path(p, (L - 27.94, p[1]), (L - 43.18, p[1]))
s.local("SPI_MISO", (L - 27.94, p[1]))
r2 = two("R933", "1k", "r1k_01_0603", (L - 50.8, p[1]), "r")
path(r["1"], (bus, r["1"][1]), (bus, r2["1"][1]), r2["1"])
label("ADC_DOUT", (bus, r["1"][1]), "l")
p = u["18"]
path(p, (L - 20.32, p[1]), (L - 27.94, p[1]))
s.local("VREF_ADC", (L - 20.32, p[1]))
r = two("R936", "10k", "r10k_0603", (L - 35.56, p[1]), "r")
stub(r["1"], "VREF", "l")
p = u["45"]
path(p, (L - 25.4, p[1]), (L - 63.5, p[1]), dots=[(L - 60.96, p[1])])
s.local("BOOT0_IN", (L - 25.4, p[1]))
to_ground("R940", "100k", "r100k_0603", (L - 60.96, p[1]))
r = two("R939", "1k", "r1k_01_0603", (L - 71.12, p[1]), "r")
stub(r["1"], "BOOT0", "l")
p = u["25"]
path(p, (L - 27.94, p[1]), (L - 30.48, p[1]))
s.local("TRIPPED_IN", (L - 27.94, p[1]))
r = two("R938", "1k", "r1k_01_0603", (L - 38.1, p[1]), "r")
stub(r["1"], "TRIPPED", "l")
# right: series resistors, fanned out so that their values have room
p = u["11"]
path(p, (R + 20.32, p[1]), (R + 20.32, Y - 40.64), (R + 33.02, Y - 40.64))
s.local("RX_IN", (R + 20.32, Y - 40.64))
r = two("R937", "1k", "r1k_01_0603", (R + 40.64, Y - 40.64), "l")
stub(r["1"], "RX", "r")
p = u["12"]
path(p, (R + 22.86, p[1]), (R + 40.64, p[1]))
s.local("BOARD_TEMP_ADC", (R + 22.86, p[1]))
r = two("R935", "10k", "r10k_0603", (R + 48.26, p[1]), "l")
stub(r["1"], "BOARD_TEMP", "r", 5.08)
p = u["13"]
path(p, (R + 5.08, p[1]), (R + 5.08, Y - 15.24), (R + 30.48, Y - 15.24))
s.local("REG_TEMP_ADC", (R + 5.08, Y - 15.24))
r = two("R934", "22k", "r22k_0603", (R + 38.1, Y - 15.24), "l")
stub(r["1"], "REG_TEMP", "r")
p = u["32"]
path(p, (R + 21.59, p[1]), (R + 30.48, p[1]))
s.local("PA10", (R + 21.59, p[1]))
to_ground("R912", "4.7k", "r4k7_0603", (R + 30.48, p[1]))

# ------------------------------------------------------------------------------------------- fast inputs
xf = 236.22
s.note("Fast ADC inputs, VREF+ = 3V3: MID and VSW 1.5 kOhm at most (24.5 cycles),\nOUT 4.7 kOhm (92.5 cycles); "
       "80-95% of full scale at MID 35 V, OUT 33 V, VSW 84 V.\nBAT54S clamps at the pins. IMON: 100k into 10 nF, "
       "BAS116\nclamps to COM and VREF, and 10k to PB15. The BAT54S pin named COM is its middle pin,\n"
       "not the net COM.", (xf - 10.16, Y - 99.06))


def divider(y, net, tops, bottom, tap_net, d, beside_top=(), beside_bottom=()):
    """net into resistors down the column at xf + 12.7 to the tap, then bottom to COM; the tap runs right to its
    clamp d. tops: (ref, value, key) from the top; a named node between two of them gets a short labelled stub.
    beside_top, beside_bottom: resistors in parallel with the one top or with bottom, on its left, then its right."""
    xa = xf + 12.7
    s.wire((xf, y), (xa, y))
    label(net, (xf, y), "l")
    at = (xa, y)
    for i, (ref, value, key, node) in enumerate(tops):
        r = two(ref, value, key, at)
        at = r["2"]
        if node and i < len(tops) - 1:
            j = mv(at, 0, 1.27)
            nxt = mv(at, 0, 2.54)
            path(at, nxt, dots=[j])
            s.wire(j, mv(j, -2.54, 0))
            s.local(node, mv(j, -2.54, 0), rot=180)
            at = nxt
    for part, dx in zip(beside_top, (-10.16, 10.16)):
        r = two(*part, (xa + dx, y))
        if dx > 0:
            s.wire((xa, y), r["1"])
        path(r["2"], at)
        s.junction((xa if dx > 0 else xa + dx, y))
        s.junction(at)
    tap = mv(at, 0, 2.54)
    s.wire(at, tap)
    to_ground(*bottom, tap)
    s.junction(tap)
    for part, dx in zip(beside_bottom, (-10.16, 10.16)):
        s.wire(tap, mv(tap, dx))
        to_ground(*part, mv(tap, dx))
    c = clamp(d, (xa + 25.4, tap[1]), "COM", "3V3")
    path(tap, (xa + 2.54, tap[1]), c["3"])
    s.local(tap_net, (xa + 2.54, tap[1]))


divider(Y - 66.04, "VSW", [("R901", "21k", "r21k_1206", "VSW_MID"), ("R902", "21k", "r21k_1206", None)],
        ("R903", "2.2k", "r2k2_0603"), "VSW_ADC", "D901", beside_bottom=[("R941", "4.7k", "r4k7_0603")])
divider(Y - 20.32, "MID", [("R904", "16.5k", "r16k5_1206", None)], ("R905", "2.2k", "r2k2_0603"), "MID_ADC", "D902",
        beside_bottom=[("R942", "4.7k", "r4k7_0603")])
divider(Y + 15.24, "OUT", [("R906", "100k", "r100k_0603", None)], ("R907", "4.7k", "r4k7_0603"), "OUT_ADC", "D903",
        beside_top=[("R943", "107k", "r107k_01_0603"), ("R944", "1M", "r1m_0603")])
# IMON: 100k into IMON_RC, its 10 nF and clamps, then 10k to PB15
yi = Y + 58.42
s.wire((xf, yi), (xf + 7.62, yi))
label("IMON", (xf, yi), "l")
two("R908", "100k", "r100k_0603", (xf + 7.62, yi), "r")
xs = xf + 20.32
path((xf + 15.24, yi), (xf + 35.56, yi), (xf + 45.72, yi), dots=[(xs, yi), (xf + 33.02, yi)])
s.local("IMON_RC", (xf + 35.56, yi))
d = s.part("Diode:BAS21", "D906", "BAS116", (xs, yi - 3.81), rot=270, part="bas116")
assert d["1"] == mv((xs, yi))
s.no_connect(d["2"])
stub(d["3"], "VREF", "u")
d = s.part("Diode:BAS21", "D904", "BAS116", (xs, yi + 3.81), rot=270, part="bas116")
assert d["3"] == mv((xs, yi))
s.no_connect(d["2"])
stub(d["1"], "COM", "d")
to_ground("C918", "10n", "c10n_np0_0603", (xf + 33.02, yi))
r = two("R932", "10k", "r10k_0603", (xf + 45.72, yi), "r")
stub(r["2"], "IMON_ADC", "r", 5.08)

# ------------------------------------------------------------------------------------------- DAC
Xd, Yd = 101.6, 340.36
s.note("DAC80502: RSTSEL and SPI2C to AGND (zero code at power-up, SPI).\nVREFIO from VREF through R917 (10 Ohm), "
       "220 nF. SPI through 10k each.\nQ901 shorts DAC_V to COM while -9V3 is down (a battery on OUT).",
       (Xd - 66.04, Yd - 43.18))
u = s.part("Analog_DAC:DAC80502", "U902", "DAC80502", (Xd, Yd), part="dac80502")
ys = Yd - 25.4
path(u["1"], (Xd, ys), (Xd - 38.1, ys), dots=[(Xd - 20.32, ys), (Xd - 33.02, ys)])
label("VDAC", (Xd - 38.1, ys), "l")
to_ground("C919", "100n", "c100n_0603", (Xd - 20.32, ys), "QGND")
to_ground("C920", "1u", "c1u_0603", (Xd - 33.02, ys), "QGND")
stub(u["4"], "QGND", "d")
# straps
path(u["5"], (Xd - 17.78, u["5"][1]), (Xd - 17.78, u["3"][1]))
path(u["3"], (Xd - 20.32, u["3"][1]), dots=[(Xd - 17.78, u["3"][1])])
label("QGND", (Xd - 20.32, u["3"][1]), "l")
# SPI, each through its 10k
p = u["8"]
s.wire(p, (Xd - 27.94, p[1]))
s.local("DAC_SDIN", (Xd - 27.94, p[1]))
r = two("R915", "10k", "r10k_0603", (Xd - 35.56, p[1]), "r")
stub(r["1"], "SPI_MOSI", "l")
p = u["6"]
path(p, (Xd - 17.78, p[1]), (Xd - 17.78, Yd + 12.7), (Xd - 27.94, Yd + 12.7))
s.local("DAC_SCLK", (Xd - 27.94, Yd + 12.7))
r = two("R914", "10k", "r10k_0603", (Xd - 35.56, Yd + 12.7), "r")
stub(r["1"], "SPI_SCK", "l")
p = u["7"]
path(p, (Xd - 15.24, p[1]), (Xd - 15.24, Yd + 22.86), (Xd - 27.94, Yd + 22.86))
s.local("DAC_SYNC", (Xd - 27.94, Yd + 22.86))
r = two("R916", "10k", "r10k_0603", (Xd - 35.56, Yd + 22.86), "r")
path(r["1"], (Xd - 55.88, Yd + 22.86), dots=[(Xd - 50.8, Yd + 22.86)])
label("DAC_CS_N", (Xd - 55.88, Yd + 22.86), "l")
r = two("R910", "10k", "r10k_0603", (Xd - 50.8, Yd + 22.86), "u")
stub(r["2"], "3V3", "u")
# VREFIO from VREF through R917, with C921
p = u["10"]
path(p, (Xd + 20.32, p[1]), (Xd + 20.32, Yd - 20.32), (Xd + 35.56, Yd - 20.32), dots=[(Xd + 30.48, Yd - 20.32)])
s.local("VREF_DAC", (Xd + 20.32, Yd - 20.32))
to_ground("C921", "1u", "c1u_0603", (Xd + 30.48, Yd - 20.32), "QGND")
r = two("R917", "10", "r10r_0603", (Xd + 43.18, Yd - 20.32), "l")
stub(r["1"], "VREF", "r")
# outputs; Q901 shorts DAC_V while -9V3 is down
stub(u["9"], "DAC_I", "r", 7.62)
p = u["2"]
path(p, (Xd + 45.72, p[1]), dots=[(Xd + 38.1, p[1])])
label("DAC_V", (Xd + 45.72, p[1]), "r")
q = s.part("upsu:BSP129", "Q901", "BSP129", (Xd + 35.56, Yd + 12.7), part="bsp129")
s.wire(q["2"], (Xd + 38.1, p[1]))
g = q["1"]
path(g, (Xd + 27.94, g[1]), (Xd + 27.94, g[1] + 2.54))
label("-9V3", (Xd + 27.94, g[1] + 2.54), "d")
stub(q["3"], "COM", "d")

# ------------------------------------------------------------------------------------------- AD7124
Xa, Ya = 449.58, 220.98
PL, PR = Xa - 35.56, Xa + 35.56
s.note("AD7124-4: AINM = AVSS. AIN0 OUT_SENSE / 31 (gain 2), AIN1 IMON (gain 2), AIN2 REG_TEMP (gain 2),\nAIN3 "
       "BOARD_TEMP, AIN4 +5V / 3, AIN5 -5V from VREF (gain 1, buffered). REFIN1(+) from VREF, buffer on.",
       (Xa - 124.46, Ya - 121.92))
u = s.part("upsu:AD7124-4", "U903", "AD7124-4", (Xa, Ya), part="ad7124_4")
# supplies: AVDD through R920, IOVDD straight from 3V3, each with 1 µF and 100 nF
av = u["22"]
ys = Ya - 35.56
path(av, (Xa, ys), (Xa - 25.4, ys), dots=[(Xa - 12.7, ys), (Xa - 25.4, ys)])
s.local("ADC_AVDD", (Xa, ys), rot=90)
to_ground("C929", "1u", "c1u_0603", (Xa - 12.7, ys), "QGND")
to_ground("C930", "100n", "c100n_0603", (Xa - 25.4, ys), "QGND")
r = two("R920", "10", "r10r_0603", (Xa - 33.02, ys), "r")
stub(r["1"], "3V3", "l")
io = u["6"]
path(io, (io[0], ys), (Xa + 33.02, ys), dots=[(Xa + 12.7, ys), (Xa + 25.4, ys)])
label("3V3", (Xa + 33.02, ys), "r")
to_ground("C931", "1u", "c1u_0603", (Xa + 12.7, ys), "QGND")
to_ground("C932", "100n", "c100n_0603", (Xa + 25.4, ys), "QGND")
j = mv(u["19"], 0, 2.54)
path(u["7"], mv(u["7"], 0, 2.54), j, mv(u["19"], 0, 5.08), dots=[j])
s.wire(u["19"], j)
label("QGND", mv(u["19"], 0, 5.08), "d")
# digital side
for n, net in (("1", "SPI_MOSI"), ("24", "ADC_DOUT"), ("2", "SPI_SCK"), ("23", "3V3"), ("3", "ADC_CLK")):
    stub(u[n], net, "r", 5.08)
p = u["4"]
path(p, (PR + 5.08, p[1]), (PR + 20.32, p[1]))
s.local("ADC_CS_N", (PR + 5.08, p[1]))
r = two("R911", "10k", "r10k_0603", (PR + 20.32, p[1]), "u")
stub(r["2"], "3V3", "u")
s.no_connect(u["21"])
for n, net, ref, x in (("18", "ADC_REFOUT", "C933", PR + 38.1), ("20", "ADC_REGCAPA", "C934", PR + 27.94),
                       ("5", "ADC_REGCAPD", "C935", PR + 17.78)):
    p = u[n]
    path(p, (PR + 2.54, p[1]), (x, p[1]))
    s.local(net, (PR + 2.54, p[1]))
    to_ground(ref, "100n", "c100n_0603", (x, p[1]), "QGND")
# analog inputs: each filter to the left, its line fanned in to its pin
for n in ("16", "17"):
    s.no_connect(u[n])
p = u["13"]
path(p, (PL - 2.54, p[1]), (PL - 2.54, p[1] + 2.54))
label("QGND", (PL - 2.54, p[1] + 2.54), "d")
xA, xC = PL - 66.04, PL - 27.94


def fan(start, x, pin):
    """From start right to x, then up or down to the pin's height and right into the pin."""
    path(start, (x, start[1]), (x, pin[1]), pin)


def rc(y, src, ref, value, key, node, cref, x, pin, src_label="l"):
    """src through ref into node, cref from node to QGND, then into the pin."""
    s.wire((xA, y), (xA + 7.62, y))
    label(src, (xA, y), src_label)
    r = two(ref, value, key, (xA + 7.62, y), "r")
    path(r["2"], (xA + 17.78, y), (xC, y))
    s.local(node, (xA + 17.78, y))
    s.junction((xC, y))
    to_ground(cref, "100n", "c100n_0603", (xC, y), "QGND")
    fan((xC, y), x, pin)


def ad_divider(y, top, rtop, rbot, node, cref, x, pin, top_from_left=False, series=None):
    """A divider down the column at xA, top from top, its tap at y running right through node to the pin. series: a
    second resistor between top, then at the left, and rtop."""
    rt = two(*rtop, (xA, y - 7.62))
    if series:
        r = two(*series, (xA - 12.7, y - 10.16), "r")
        path(r["2"], (xA, y - 10.16), rt["1"])
        stub(r["1"], top, "l")
    elif top_from_left:
        path((xA - 10.16, y - 10.16), (xA, y - 10.16), rt["1"])
        label(top, (xA - 10.16, y - 10.16), "l")
    else:
        stub(rt["1"], top, "u")
    to_ground(*rbot, (xA, y), "QGND")
    path((xA, y), (xA + 7.62, y), (xC, y))
    s.junction((xA, y))
    s.local(node, (xA + 7.62, y))
    s.junction((xC, y))
    to_ground(cref, "100n", "c100n_0603", (xC, y), "QGND")
    fan((xC, y), x, pin)


ad_divider(Ya - 93.98, "OUT_SENSE", ("R922", "300k", "r300k_01b_0603"), ("R923", "10k", "r10k_01b_0603"), "OUT_AD",
           "C922", PL - 7.62, u["8"], top_from_left=True)
rc(Ya - 73.66, "IMON", "R924", "100k", "r100k_0603", "IMON_AD", "C923", PL - 10.16, u["9"])
rc(Ya - 53.34, "REG_TEMP", "R925", "100k", "r100k_0603", "TEMP_AD", "C924", PL - 12.7, u["10"])
rc(Ya - 33.02, "BOARD_TEMP", "R926", "10k", "r10k_0603", "BTEMP_AD", "C925", PL - 15.24, u["11"])
ad_divider(Ya - 12.7, "+5V", ("R927", "10k", "r10k_0603"), ("R928", "10k", "r10k_0603"), "P5_AD", "C926",
           PL - 17.78, u["14"], series=("R945", "10k", "r10k_0603"))
# AIN5: VREF over R929 and R930 with R946 to -5V; the tap through R931, clamped by D905 on its way up to the pin
y5 = Ya + 33.02
rt = two("R929", "10k", "r10k_0603", (xA, y5 - 7.62))
stub(rt["1"], "VREF", "u")
rb = two("R930", "15k", "r15k_01_0603", (xA, y5))
r = two("R946", "15k", "r15k_01_0603", (xA - 5.08, y5 + 10.16), "l")
path(rb["2"], (xA, y5 + 10.16), r["1"])
stub(r["2"], "-5V", "l")
s.junction((xA, y5))
path((xA, y5), (xA + 7.62, y5), (xA + 17.78, y5))
s.local("N5_TAP", (xA + 7.62, y5))
r = two("R931", "10k", "r10k_0603", (xA + 17.78, y5), "r")
path(r["2"], (xA + 27.94, y5), (xC, y5))
s.local("N5_AD", (xA + 27.94, y5))
s.junction((xC, y5))
to_ground("C927", "100n", "c100n_0603", (xC, y5), "QGND")
yc = Ya + 12.7
path((xC, y5), (PL - 10.16, y5), (PL - 10.16, u["15"][1]), u["15"], dots=[(PL - 10.16, yc)])
d = s.part("Diode:BAT54S", "D905", "BAT54S", (PL - 15.24, yc), rot=90, part="bat54s")
assert d["3"] == mv((PL - 10.16, yc))
stub(d["2"], "3V3", "u")
stub(d["1"], "QGND", "d")
# REFIN1(+): VREF through R921 with 100 nF
rc(Ya + 53.34, "VREF", "R921", "10k", "r10k_0603", "ADC_REFP", "C928", PL - 5.08, u["12"])

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["3V3", "GATE_CMD", "RECT_CMD", "TRIP_RESET", "BLEED_CMD", "SENSE_SEL", "TRIPPED", "COM", "QGND",
               "VDAC", "VREF", "DAC_V", "DAC_I", "VSW_ADC", "MID_ADC", "OUT_ADC", "IMON_ADC", "BOARD_TEMP",
               "SPI_SCK", "SPI_MOSI", "SPI_MISO", "DAC_CS_N", "ADC_CS_N", "ADC_CLK"]
s.note("Test points. The commands sit beside 3V3, so each can be jumpered high with the STM32 held in reset "
       "(design 7.1).", (175.26, 325.12))
for i, net in enumerate(TEST_POINTS):
    tp(net, (180.34 + 10.16 * i, 337.82))

s.save(ROOT / "hardware" / "channel" / "control.kicad_sch")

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

Fast ADC inputs: full scale is VREF+ = VDDA = 3V3, 3.248-3.377 V. Resistors 1% and 100 ppm/K over 65 K: ±1.65%.
    MID (PA1): R904 16.5k (1206) over R905 1.5k. k = 0.08085-0.08589; at 35 V 2.830-3.006 V: 83.8-92.5% of full
    scale. Source 1.375 kOhm, inside 1.5 kOhm for 24.5 cycles (Table 67, p. 141): MID is read every 5 µs cycle.
    16.5k takes 35^2 / 18k = 68 mW at most, so 1206 (0.25 W).
    OUT (PB1): R906 47.5k over R907 4.53k. k = 0.08448-0.08972; at 33 V 2.788-2.961 V: 82.6-91.2%. Source
    4.14 kOhm, inside 4.7 kOhm for 92.5 cycles. The larger values keep a battery on OUT from lifting 3V3 (below).
    VSW (PA0): R901 + R902, 2 x 21k (1206, 200 V each), over R903 1.5k. VSW is read while the switch is on, 250 ns
    before it opens: MID plus 29.4 V x 10 / 6 (T1, 6:10) = 84.0 V at MID 35 V. k = 0.03340-0.03560: 2.806-2.990 V,
    83.1-92.1%. Source 1.448 kOhm (24.5 cycles). At the drain's 120 V peak each 21k takes 60 V; the clamp takes
    (120 - 3.38) / 42k = 2.8 mA. On average about 0.1 W in the pair.
    Each has a BAT54S (D901-D903) to COM and 3V3 at the pin, no capacitor: at most 3.377 + 0.45 = 3.83 V, inside
    the TT pins' 4.0 V (Table 14, p. 82); no positive injection on these pins (Table 15, p. 83).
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
    REG_TEMP (PA5): R934 = 22k. Set high, the LT3081's TEMP pin (R811 2k to COM, 175 µA at most) rises to
    (3.377 / 21.6k + 175 µA) x (21.6k || 2.03k) = 0.61 V, under OUT + 1 V with OUT at 0 (3081fc p. 2). Read over
    640.5 cycles (22.4k at most, under 33k, Table 67); 150 nA x 22.4k = 3.4 mV, 1.7 °C.
    BOARD_TEMP (PA4): R935 = 10k; the MCP9700A sinks or sources 0.34 mA at most. 1.5 mV, 0.15 °C.
    VREF (PB2): R936 = 10k; the REF5025 sources 0.254 mA (pin low) or sinks 0.089 mA (pin high), 0.179 mA with
    PB15 high as well (through R932 and D906): 0.254 mA at most, and 50 ppm/mA (ZHCSKU6J p. 5) gives 12.7 ppm,
    32 µV, at the DAC and the AD7124. The reading: 150 nA x 10.2k = 1.5 mV.
    RX (PA3) and BOOT0 (PB8) meet the ISO7762F's outputs, TRIPPED (PB11) the trip latch's Q, SPI_MISO (PB4) the
    AD7124's DOUT: 1k each (R937, R939, R938, R933), 3.43 mA at most against a driven output, inside the STM32's
    20 mA, the ISO7762F's 15 mA and the AD7124's 10 mA. Their edges: 1k with 5 pF is 5 ns.
    Read the slow channels (REG_TEMP, BOARD_TEMP, VREF) at 640.5 cycles. A sample's 5 pF from 3.377 V moves
    REG_TEMP's 100 nF by 0.17 mV at most.
THR (PB0) meets only R703 and C706 on the trips_output sheet, passives: straight to its pin. VREF on PB2 tells
    firmware VDDA, and so 3V3 (Ruling R).

3V3 lifted through the clamps, with 3V3 at 0: R913 = 1k bleeds it (3.4 mA, 11 mW, when 3V3 is up)
    Each clamp's upper diode feeds 3V3 with (the divider's open voltage - 0.15 V hot - V3V3) / its source; R913 at
    1.0165 kOhm. A battery holding OUT at 33 V, a steady state: 2.96 V through 4.14k: 3V3 at 0.55 V. While MID's
    capacitors also hold 35 V (VSW then sits at MID): MID 3.01 V through 1.375k, VSW 1.25 V through 1.448k, with
    OUT: 1.33 V, under BOR0's 1.60 V (p. 85), so the STM32 stays in reset and drives nothing.

DAC80502 (TI SBAS793A) on its own rail, VDAC
    With an external 2.5 V reference and gain 2, VREFIO must be at most VDD / 2 (p. 4, REF-DIV 0), so VDD at least
    5.0025 V; +5V is 4.83-5.17 V. Otherwise the reference alarm turns both outputs off (p. 21). The linear sheet
    needs DAC_V up to 30 V x 10 / 66 = 4.55 V and DAC_I 3.75 V, within 0.3 V of VDD (p. 6).
    VDAC: U905, TLV76701 (SLVSE84D) from +9V3 (7.5-10.2 V, inside 2.5-16 V, p. 5), EN to IN. VOUT = 0.8 x (1 +
    56k / 10k) = 5.28 V (R918, R919). VFB 0.8 V ±1% over load and temperature (p. 6); the resistors 0.1% and
    10 ppm/K, ±0.165% over 65 K: 0.792 / 0.15194 to 0.808 / 0.15109, 5.213-5.348 V, inside 5.0025-5.5 V. (1%
    resistors would give 5.10-5.50 V: too wide.) Divider 80 µA, over 5 µA, so no CFF (p. 5). C901 4.7 µF out
    (1-220 µF, 0.5 µF effective at least, p. 5), C902 1 µF in. Dropout at 4 mA is far under the 2.15 V between
    7.5 V and 5.35 V.
    VDAC also feeds the REF5025 (VIN 2.7-18 V): the two rise and fall together, so VREFIO never sits above an
    unpowered VDD, and neither depends on -5V or on +5V, which KILL watches.
    Straps: RSTSEL and SPI2C to AGND: zero code at power-up and SPI (p. 22). VOUTA is DAC_V, VOUTB DAC_I.
    VREFIO from VREF through R917 = 10 Ohm with C921 = 220 nF (at least 150 nF, p. 21). The internal reference is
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
    µF) and 100 nF; TRIM/NR 1 µF. TEMP, DNC and NC open. Loads: DAC 25 µA, AD7124 REFIN through 10k (nA with its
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
        AIN2, REG_TEMP: 10k and 100 nF; 0.32 V at most; gain 2.
        AIN3, BOARD_TEMP: 10k and 100 nF; U906 MCP9700A, 0.5 V + 10 mV/K, 0.1-1.75 V; gain 1, buffered.
        AIN4, +5V: 20k over 10k: 1.58-1.76 V; gain 1, buffered. 0.17 mA.
        AIN5, -5V: 10k from VREF and 30k to -5V: 0.58-0.67 V with -5V there, 1.96 V with -5V lost at +0.35 V;
        through 10k to the pin, clamped by D905 to QGND and 3V3: with VREF still down the tap would reach -1.29 V,
        and the clamp takes 60 µA. Gain 1, buffered. It draws 0.20 mA from VREF into -5V, and with -5V lost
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
SUPPLIES = {"COM", "QGND", "3V3", "VDDA", "VDAC", "+9V3", "-9V3", "+5V", "-5V", "ADC_AVDD"}


def label(net, at, d):
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    else:
        s.local(net, at, rot=ROT[d])


def stub(pin, net, d, length=2.54):
    dx, dy = STEP[d]
    end = (round(pin[0] + dx * length, 2), round(pin[1] + dy * length, 2))
    s.wire(pin, end)
    label(net, end, d)


def side(pin, at):
    dx, dy = pin[0] - at[0], pin[1] - at[1]
    if abs(dx) >= abs(dy):
        return "r" if dx > 0 else "l"
    return "d" if dy > 0 else "u"


def bent(pin, net, d, at, reach=5.08):
    dx, dy = STEP[d]
    corner = (pin[0], round(pin[1] + dy * 2.54, 2))
    way = "l" if pin[0] <= at[0] else "r"
    end = (round(corner[0] + STEP[way][0] * reach, 2), corner[1])
    s.wire(pin, corner, end)
    label(net, end, way)


def place(lib, ref, value, at, key, nets, rot=0, mirror=None, dnp=False, length=2.54, local_length=None):
    """Each pin in nets runs a short wire away from the body to its net's label; None: unconnected. Pins stacked at
    one point are wired once. local_length: a longer wire to a local label, clear of a port's text on the pin
    beside it (a port's text is centred on its wire, a local label's sits above it)."""
    p = s.part(lib, ref, value, at, rot=rot, mirror=mirror, part=key, dnp=dnp)
    where = {pin: p[pin] for pin in nets}
    xs, ys = [c[0] for c in where.values()], [c[1] for c in where.values()]
    done = set()
    for pin, net in nets.items():
        c = where[pin]
        if c in done:
            continue
        done.add(c)
        # the body's edge the pin is on: an extreme of the pins' extent, the larger offset if it is on two
        edges = [e for e, on in (("l", c[0] == min(xs)), ("r", c[0] == max(xs)), ("u", c[1] == min(ys)),
                                 ("d", c[1] == max(ys))) if on]
        d = side(c, at) if len(edges) != 1 else edges[0]
        if net is None:
            s.no_connect(c)
        elif d in "ud" and net not in SUPPLIES:
            bent(c, net, d, at)
        else:
            far = local_length if local_length and net not in SHAPES else length
            stub(c, net, d, far)
    return p


def passives(x, y, items, step=10.16):
    """Two-pin parts across a column at x, one under another from y: (ref, value, key, left net, right net).
    Device:R, Device:C or Device:FerriteBead by the reference."""
    for i, (ref, value, key, a, b) in enumerate(items):
        lib = {"R": "Device:R", "C": "Device:C", "F": "Device:FerriteBead"}[ref[0]]
        place(lib, ref, value, (x, round(y + step * i, 2)), key, {"1": a, "2": b}, rot=90)


def clamp(ref, at, net, low="COM", high="3V3"):
    place("Diode:BAT54S", ref, "BAT54S", at, "bat54s", {"1": low, "2": high, "3": net})


def flag(net, at):
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG09{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


def note(text, at, size=1.27):
    s.note(text, at, size=size)


note("Control (design 4.6): the channel's STM32G474, the DAC80502 that sets the output, the AD7124-4 that measures "
     "it, and the REF5025 they share. Every net that leaves is a port; COM is the isolated side's ground, QGND the "
     "quiet ground, joined to COM only at NT901. Sums in control.py.", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- VDAC and VREF
note("VDAC: U905 (TLV76701) from +9V3, 0.8 V x (1 + 56k / 10k) = 5.28 V\n(5.21-5.35 V): the DAC needs VDD at "
     "least twice VREFIO, 5.0025 V.\nIt feeds the DAC and the REF5025 only.", (25.4, 35.56))
place("Regulator_Linear:TLV76701DRVx", "U905", "TLV76701", (50.8, 63.5), "tlv76701",
      {"6": "+9V3", "4": "+9V3", "1": "VDAC", "2": "DAC_FB", "3": "COM", "5": "COM", "7": "COM"})
passives(78.74, 55.88, [("R918", "56k", "r56k_01b_0603", "VDAC", "DAC_FB"),
                        ("R919", "10k", "r10k_01b_0603", "DAC_FB", "COM"), ("C901", "4.7u", "c4u7_0805", "VDAC", "COM"),
                        ("C902", "1u", "c1u_0603", "+9V3", "COM")])
note("VREF: U904 (REF5025) from VDAC, on QGND.\nFeeds the DAC (R917), the ADC (R921), PB2\nand the -5V reading.",
     (114.3, 35.56))
place("Reference_Voltage:REF5025IDGK", "U904", "REF5025", (129.54, 63.5), "ref5025",
      {"2": "VDAC", "4": "QGND", "6": "VREF", "5": "REF_NR", "3": None, "1": None, "7": None, "8": None})
passives(160.02, 50.8, [("C903", "1u", "c1u_0603", "VDAC", "QGND"), ("C904", "100n", "c100n_0603", "VDAC", "QGND"),
                        ("C905", "10u", "c10u_1206", "VREF", "QGND"), ("C906", "100n", "c100n_0603", "VREF", "QGND"),
                        ("C907", "1u", "c1u_0603", "REF_NR", "QGND")])
note("Quiet ground: QGND joins COM\nonly at NT901, under the ADC.", (190.5, 35.56))
place("Device:NetTie_2", "NT901", "NetTie", (203.2, 55.88), "nettie", {"1": "QGND", "2": "COM"})

# ------------------------------------------------------------------------------------------- STM32 supplies
note("STM32 supplies (DS12288 Fig. 16): 100 nF at VBAT and each VDD, 4.7 µF on 3V3;\nVDDA through FB901 with 1 µF "
     "and 100 nF, VREF+ = VDDA with its own; NRST 100 nF.\nR913 bleeds 3V3 so the clamps cannot lift it (sums in "
     "control.py).", (233.68, 35.56))
passives(243.84, 55.88, [("C908", "100n", "c100n_0603", "3V3", "COM"), ("C909", "100n", "c100n_0603", "3V3", "COM"),
                         ("C910", "100n", "c100n_0603", "3V3", "COM"), ("C911", "100n", "c100n_0603", "3V3", "COM")])
passives(281.94, 55.88, [("C912", "4.7u", "c4u7_0805", "3V3", "COM"), ("R913", "1k", "r1k_0603", "3V3", "COM"),
                         ("FB901", "220R", "blm18pg221", "3V3", "VDDA"), ("C913", "1u", "c1u_0603", "VDDA", "COM")])
passives(320.04, 55.88, [("C914", "100n", "c100n_0603", "VDDA", "COM"), ("C915", "1u", "c1u_0603", "VDDA", "COM"),
                         ("C916", "100n", "c100n_0603", "VDDA", "COM"), ("C917", "100n", "c100n_0603", "NRST", "COM")])
# VDAC is driven by U905's OUT, a power output: no flag there
for i, net in enumerate(("COM", "QGND", "3V3", "VDDA", "ADC_AVDD", "+9V3", "-9V3", "+5V", "-5V")):
    flag(net, (360.68 + 20.32 * i, 50.8))

# ------------------------------------------------------------------------------------------- STM32
note("STM32G474CBT6: every pin as pins.csv gives it. PF0, PF1, PC14, PC15 free for crystals;\nspares PA6-PA8, "
     "PA11, PA12, PB14 open. MID, OUT, VSW and IMON through the dividers at right.", (35.56, 101.6))
STM = {"1": "3V3", "24": "3V3", "36": "3V3", "48": "3V3", "21": "VDDA", "20": "VDDA", "23": "COM", "35": "COM",
       "47": "COM", "19": "COM", "7": "NRST", "5": None, "6": None, "3": None, "4": None, "2": "ADC_RDY_N",
       "16": "THR", "17": "OUT_ADC", "18": "VREF_ADC", "40": "SPI_SCK", "41": "SPI_MISO", "42": "SPI_MOSI",
       "43": "BLEED_CMD", "44": "ADC_CS_N", "45": "BOOT0_IN", "46": "TRIP_RESET", "22": "LOAD_STEP",
       "25": "TRIPPED_IN",
       "26": "GATE_CMD", "27": "RECT_CMD", "28": None, "29": "IMON_ADC", "8": "VSW_ADC", "9": "MID_ADC", "10": "TX",
       "11": "RX_IN", "12": "BOARD_TEMP_ADC", "13": "REG_TEMP_ADC", "14": None, "15": None, "30": None,
       "31": "SENSE_SEL",
       "32": "PA10", "33": None, "34": None, "37": "SWDIO", "38": "SWCLK", "39": "DAC_CS_N"}
place("MCU_ST_STM32G4:STM32G474CBTx", "U901", "STM32G474CBT6", (88.9, 165.1), "stm32g474", STM, local_length=15.24)
note("A resistor wherever a pin meets\nanother part's output or an analog\nnode: firmware may set any pin as\n"
     "an output (sums in control.py).", (139.7, 106.68))
passives(154.94, 124.46, [("R912", "4.7k", "r4k7_0603", "PA10", "COM"),
                          ("R909", "1k", "r1k_0603", "ADC_DOUT", "ADC_RDY_N"),
                          ("R910", "10k", "r10k_0603", "DAC_CS_N", "3V3"),
                          ("R911", "10k", "r10k_0603", "ADC_CS_N", "3V3"),
                          ("R933", "1k", "r1k_0603", "ADC_DOUT", "SPI_MISO"),
                          ("R934", "22k", "r22k_0603", "REG_TEMP", "REG_TEMP_ADC"),
                          ("R935", "10k", "r10k_0603", "BOARD_TEMP", "BOARD_TEMP_ADC"),
                          ("R936", "10k", "r10k_0603", "VREF", "VREF_ADC"),
                          ("R937", "1k", "r1k_0603", "RX", "RX_IN"),
                          ("R938", "1k", "r1k_0603", "TRIPPED", "TRIPPED_IN"),
                          ("R939", "1k", "r1k_0603", "BOOT0", "BOOT0_IN"),
                          ("R940", "100k", "r100k_0603", "BOOT0_IN", "COM")], step=7.62)

# ------------------------------------------------------------------------------------------- fast inputs
note("Fast ADC inputs, VREF+ = 3V3: MID and VSW 1.5 kOhm at most (24.5 cycles),\nOUT 4.7 kOhm (92.5 cycles); "
     "80-95% of full scale at MID 35 V, OUT 33 V, VSW 84 V.\nBAT54S clamps at the pins. IMON: 100k into 10 nF, "
     "BAS116\nclamps to COM and VREF, and 10k to PB15.",
     (182.88, 101.6))
passives(193.04, 119.38, [("R901", "21k", "r21k_1206", "VSW", "VSW_MID"),
                          ("R902", "21k", "r21k_1206", "VSW_MID", "VSW_ADC"),
                          ("R903", "1.5k", "r1k5_0603", "VSW_ADC", "COM"),
                          ("R904", "16.5k", "r16k5_1206", "MID", "MID_ADC"),
                          ("R905", "1.5k", "r1k5_0603", "MID_ADC", "COM"),
                          ("R906", "47.5k", "r47k5_0603", "OUT", "OUT_ADC"),
                          ("R907", "4.53k", "r4k53_0603", "OUT_ADC", "COM"),
                          ("R908", "100k", "r100k_0603", "IMON", "IMON_RC"),
                          ("C918", "10n", "c10n_0603", "IMON_RC", "COM"),
                          ("R932", "10k", "r10k_0603", "IMON_RC", "IMON_ADC")])
for i, net in enumerate(("VSW_ADC", "MID_ADC", "OUT_ADC")):
    clamp(f"D90{i + 1}", (243.84, 124.46 + 20.32 * i), net)
for ref, at, a, k in (("D904", (243.84, 185.42), "COM", "IMON_RC"), ("D906", (243.84, 200.66), "IMON_RC", "VREF")):
    place("Diode:BAS21", ref, "BAS116", at, "bas116", {"1": a, "3": k, "2": None})

# ------------------------------------------------------------------------------------------- DAC
note("DAC80502: RSTSEL and SPI2C to AGND (zero code at power-up, SPI).\nVREFIO from VREF through R917 (10 Ohm), "
     "220 nF. SPI through 10k each.\nQ901 shorts DAC_V to COM while -9V3 is down (a battery on OUT).",
     (284.48, 101.6))
place("Analog_DAC:DAC80502", "U902", "DAC80502", (335.28, 147.32), "dac80502",
      {"1": "VDAC", "4": "QGND", "3": "QGND", "5": "QGND", "6": "DAC_SCLK", "7": "DAC_SYNC", "8": "DAC_SDIN",
       "2": "DAC_V", "9": "DAC_I", "10": "VREF_DAC"})
passives(289.56, 124.46, [("R914", "10k", "r10k_0603", "SPI_SCK", "DAC_SCLK"),
                          ("R915", "10k", "r10k_0603", "SPI_MOSI", "DAC_SDIN"),
                          ("R916", "10k", "r10k_0603", "DAC_CS_N", "DAC_SYNC"),
                          ("C919", "100n", "c100n_0603", "VDAC", "QGND"), ("C920", "1u", "c1u_0603", "VDAC", "QGND")])
passives(381.0, 124.46, [("R917", "10", "r10r_0603", "VREF", "VREF_DAC"),
                         ("C921", "220n", "c220n_0603", "VREF_DAC", "QGND")])
place("upsu:BSP129", "Q901", "BSP129", (381.0, 160.02), "bsp129",
      {"1": "-9V3", "2": "DAC_V", "4": "DAC_V", "3": "COM"})

# ------------------------------------------------------------------------------------------- AD7124
note("AD7124-4: AINM = AVSS. AIN0 OUT_SENSE / 31 (gain 2), AIN1 IMON (gain 2), AIN2 REG_TEMP (gain 2),\nAIN3 "
     "BOARD_TEMP, AIN4 +5V / 3, AIN5 -5V from VREF (gain 1, buffered). REFIN1(+) from VREF, buffer on.",
     (35.56, 228.6))
passives(53.34, 251.46, [("R922", "300k", "r300k_01b_0603", "OUT_SENSE", "OUT_AD"),
                         ("R923", "10k", "r10k_01b_0603", "OUT_AD", "QGND"),
                         ("C922", "100n", "c100n_0603", "OUT_AD", "QGND"),
                         ("R924", "100k", "r100k_0603", "IMON", "IMON_AD"),
                         ("C923", "100n", "c100n_0603", "IMON_AD", "QGND"),
                         ("R925", "10k", "r10k_0603", "REG_TEMP", "TEMP_AD"),
                         ("C924", "100n", "c100n_0603", "TEMP_AD", "QGND"),
                         ("R926", "10k", "r10k_0603", "BOARD_TEMP", "BTEMP_AD"),
                         ("C925", "100n", "c100n_0603", "BTEMP_AD", "QGND")])
passives(116.84, 251.46, [("R927", "20k", "r20k_0603", "+5V", "P5_AD"), ("R928", "10k", "r10k_0603", "P5_AD", "QGND"),
                          ("C926", "100n", "c100n_0603", "P5_AD", "QGND"),
                          ("R929", "10k", "r10k_0603", "VREF", "N5_TAP"), ("R930", "30k", "r30k_0603", "N5_TAP", "-5V"),
                          ("R931", "10k", "r10k_0603", "N5_TAP", "N5_AD"),
                          ("C927", "100n", "c100n_0603", "N5_AD", "QGND"),
                          ("R921", "10k", "r10k_0603", "VREF", "ADC_REFP"),
                          ("C928", "100n", "c100n_0603", "ADC_REFP", "QGND")])
clamp("D905", (162.56, 254.0), "N5_AD", low="QGND")
place("upsu:AD7124-4", "U903", "AD7124-4", (238.76, 284.48), "ad7124_4",
      {"8": "OUT_AD", "9": "IMON_AD", "10": "TEMP_AD", "11": "BTEMP_AD", "14": "P5_AD", "15": "N5_AD", "16": None,
       "17": None, "12": "ADC_REFP", "13": "QGND", "22": "ADC_AVDD", "6": "3V3", "19": "QGND", "7": "QGND",
       "1": "SPI_MOSI", "24": "ADC_DOUT", "2": "SPI_SCK", "4": "ADC_CS_N", "23": "3V3", "3": "ADC_CLK",
       "18": "ADC_REFOUT", "21": None, "20": "ADC_REGCAPA", "5": "ADC_REGCAPD"})
passives(309.88, 251.46, [("R920", "10", "r10r_0603", "3V3", "ADC_AVDD"),
                          ("C929", "1u", "c1u_0603", "ADC_AVDD", "QGND"),
                          ("C930", "100n", "c100n_0603", "ADC_AVDD", "QGND"), ("C931", "1u", "c1u_0603", "3V3", "QGND"),
                          ("C932", "100n", "c100n_0603", "3V3", "QGND"),
                          ("C933", "100n", "c100n_0603", "ADC_REFOUT", "QGND"),
                          ("C934", "100n", "c100n_0603", "ADC_REGCAPA", "QGND"),
                          ("C935", "100n", "c100n_0603", "ADC_REGCAPD", "QGND")])

# ------------------------------------------------------------------------------------------- board temperature
note("BOARD_TEMP: U906 (MCP9700A) near the MOSFETs and T1,\n0.5 V + 10 mV/K, to PA4 (through R935) and AIN3.",
     (355.6, 228.6))
place("Sensor_Temperature:MCP9700Ax-ETT", "U906", "MCP9700A", (368.3, 256.54), "mcp9700a",
      {"1": "3V3", "2": "BOARD_TEMP", "3": "COM"})
passives(419.1, 256.54, [("C936", "100n", "c100n_0603", "3V3", "COM")])

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["3V3", "GATE_CMD", "RECT_CMD", "TRIP_RESET", "BLEED_CMD", "SENSE_SEL", "TRIPPED", "COM", "QGND",
               "VDAC", "VREF", "DAC_V", "DAC_I", "VSW_ADC", "MID_ADC", "OUT_ADC", "IMON_ADC", "BOARD_TEMP",
               "SPI_SCK", "SPI_MOSI", "SPI_MISO", "DAC_CS_N", "ADC_CS_N", "ADC_CLK"]
note("Test points. The commands sit beside 3V3, so each can be jumpered high with the STM32 held in reset "
     "(design 7.1).", (35.56, 345.44))
for i, net in enumerate(TEST_POINTS):
    tp(net, (40.64 + 10.16 * i, 358.14))

s.save(ROOT / "hardware" / "channel" / "control.kicad_sch")

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/link.kicad_sch: the ISO7762F that carries every signal across the barrier (design section
4.2), and the MID watcher's isolated side and optocoupler (protection gaps design,
section 6). Run with the project's Python; it needs KiCad 10 or Docker.

Isolator: ISO7762F, TI SLLSER1H. Pins on p. 5: INA-IND go from side 1 (VCC1, GND1) to OUTA-OUTD on side 2, INE and
INF from side 2 to OUTE and OUTF on side 1. Side 1 is the input side, 3V3P and GNDP; side 2 the channel, 3V3 and COM.
    Channels (section 4.2's table): A RX_P to RX, B TRIP_PWM_P to TRIP_PWM, C OUTPUT_ENABLE_P to OUTPUT_ENABLE,
    D BOOT0_P to BOOT0; E GATE_OUT to GATE_P, F TX to TX_P.
    Supplies 2.25-5.5 V (p. 7); 0.1 µF at each (p. 31): C501 on VCC1, C502 on VCC2. 3.3 V current, all channels
    static, F version: VCC1 at most 9.4 mA, VCC2 at most 7.5 mA (p. 16).
    Default low (F): an output goes low when its input side is unpowered (VCCI below the UVLO, 1.7-2.25 V, p. 7)
    or its input is open, within 0.3 µs of VCCI falling below 1.7 V (pp. 20, 29). With its own side unpowered an
    output is undetermined (p. 29), so each output has 100 kOhm to its ground: GATE_P (R501) to GNDP; TRIP_PWM,
    OUTPUT_ENABLE and BOOT0 (R502-R504) to COM, their safe level (pins.csv). RX and TX_P rest where the receiving
    controller's own pull-up puts them (pins.csv: any). 100 kOhm against the 3.3 V outputs' -2 mA (VOH at least
    VCCO - 0.3 V, p. 15) takes 33 µA.
    Delay 6-17 ns (p. 20).

Back-powering. A strongly driven input can power an unpowered VCCI through the input's clamp (p. 29, note 2). The
primary controller (the Nucleo) may run from its own USB while the board is unpowered, so its three pins (RX_P,
TRIP_PWM_P, BOOT0_P) reach the isolator only through U502, an SN74LVC3G17 on 3V3P (TI SCES470F): its inputs take
up to 6.5 V with VCC at 0 (p. 4) and pass at most 10 µA (Ioff, p. 5); its outputs are then high-impedance, and
the isolator's inputs default low (p. 29). OUTPUT_ENABLE_P comes from the trip logic on 3V3P itself. On side 2,
GATE_OUT and TX come from parts on 3V3, VCC2's own rail.
The other way, TX_P goes to the Nucleo's PA10, on which its loader holds a pull-up (pins.csv; 25-55 kOhm, DS12288
p. 128). Straight from OUTF, that pull-up would hold OUTF above VCC1 + 0.5 V while 3V3P is off (absolute maximum,
p. 6) and feed 3V3P through its clamp. So OUTF reaches TX_P through U503, an SN74LVC1G11 on 3V3P with its three
inputs joined (Y = A, SCES487J p. 3): its output takes up to 6.5 V with VCC at 0 and passes at most 10 µA (Ioff,
pp. 4-5). With 3V3P up and the Nucleo off, U503 drives PA10 at 3.3 V: an STM32G431 pin takes up to 4 V with its
VDD at 0 (TT pins, DS12589 Table 14, p. 69) and no current is injected below that (Table 15, p. 70), so that case needs
no resistor. GATE_P only meets the trip logic on 3V3P. The current that does reach 3V3P
while it is off (pull-ups and Ioff) is added up from both sheets' netlists by
tests/test_hw_trips_input.py::test_controller_pins_cannot_power_3v3p (sums in hardware/channel/draw/trips_input.py).
    TX_P leaves through R516 = 470 Ohm (protection gaps design, section 5.5), for firmware that sets PA10 as an output by
    mistake: 7.8 mA at most (3.6 V in 462 Ohm), against 20 mA for the pin (DS12589 Table 15, p. 70) and 50 mA for U503
    (SCES487J p. 4). Against the loader's pull-up, 25 kOhm at least, it leaves TX_P 0.07 V over U503's low. Into 50 pF,
    assumed, an edge takes 39 ns to PA10's threshold, 0.4% of a bit at 115200 baud; no document names the rate yet
    (tests/test_hw_join.py).
    U503: VCC 1.65-5.5 V, 100 nF (C505); at most 10 µA (p. 5). Delay 1.3-6.2 ns at 3.3 V to 125 C (p. 6).
    U502: VCC 1.65-5.5 V, 100 nF (C503); at most 10 µA (p. 5). Schmitt inputs, rising 1.5-1.87 V and falling
    0.84-1.14 V at 3 V (p. 5), against the Nucleo's 2.4 V high and 0.4 V low. Delay 1.2-5.4 ns at 3.3 V (p. 6).
    Its inputs are held when the Nucleo is absent or in reset: TRIP_PWM_P and BOOT0_P to GNDP (R506, R507, 100 kOhm,
    their safe level low, pins.md: at most 100 kOhm on the side that receives it), RX_P to 3V3P (R505, the UART's idle
    level; any, pins.csv). 100 kOhm against the Nucleo's 150 nA of leakage (DS12288 p. 128) is 15 mV.
    So a signal takes at most 5.4 + 17 = 22.4 ns to cross, TX 17 + 6.2 = 23.2 ns to U503's output; Task 13 allows 70 ns for the
    link.

Barrier capacitor: C504, 1 nF 2 kV X7R 1206 (FH 1206B102K202NT), from GNDP to COM, drawn but not fitted (section 4.2;
fitted only if the board's EMC asks for it). Its pads are 1.8 mm apart (C_1206_3216Metric), above the 1.5 mm surface
spacing the board needs; 2 kV against the 500 V test.

MID watcher: it clears RUN when MID passes its level, whatever the isolated side's trips and firmware do. Everything on
the isolated side is fed from MID, so it works with every isolated rail lost.
    U505 (ATL431LI shunt reference, TI SLVSDU6D) has MID's divider on its REF: R513 + R514 (44.2k + 3.16k) over R515
    (3.4k), 0.1%. While REF is under 2.5 V it takes 80 µA at most at 25 °C (p. 5). Over it, it pulls current from MID through
    R508-R511 (four 3.16k, two strings of two: 3.16k), U504's LED and D501, D502 (two BZT52C10).
    U504 (TLP2361, Toshiba Rev 5.0) pulls MID_OVER_N low while its LED is lit. Its supply is 3V3P, with 0.1 µF (C506,
    p. 3: within 1 cm of pins 6 and 4). The inlet sheet has MID_OVER_N's pull-up, the filter and the buffer.
    Level: 37.3 V nominal, 35.70-38.29 V (sums in tests/test_hw_watcher.py). It rests on datasheet limits for the
    reference, 2.460-2.539 V over temperature (p. 5), the resistors, and up to 4 µA into REF (p. 15), which is why the
    divider is only 50k. What the low end takes for the cathode's voltage, 2.7 and 2 mV less on REF for each volt (p. 5),
    for the dynamic impedance and for the 80 µA are limits at 25 °C only: each is taken 1.3 times as large, an allowance
    from a typical plot (Figure 6, p. 6).
    Speed: the reference's datasheet gives no limit, only a typical plot (Figure 24, p. 15). Up to the LED's threshold the
    cathode carries 0.07-1.9 mA and falls 8.3 V at the most, and REF is over the reference by only what MID's rise
    brings, 0.6 mV each µs: 0.11 V, 4.5%, by the end, where p. 14 advises over 10% for speed. Scaled from the plot's slow
    curve that takes 192 µs, an estimate and no bound. With it the sum passes 40 V: known open. The first board
    must show 83 µs (78 with the test jumper) for the sum to hold; simulated, 180 (190) µs are enough at
    every corner.
    R512 (5.76k) across the LED carries the reference's own 0.105 mA at 0.61 V, so the LED is dark below the level (0.8 V,
    U504 p. 4). It takes 0.29 mA from the LED when lit.
    LED: 3.38 mA at the least at the highest level, twice its 1.6 mA threshold (p. 4), and 5.9 mA at the most; 9.6 mA at
    the most with MID at 50 V (10 mA absolute, p. 3).
    D501 and D502 take 20 V of MID: without them the reference's cathode would stand over its 36 V (37 V absolute, p. 4)
    before it acts.
    From MID: 0.81 mA at most at 35.3 V, 0.74 mA at 32 V.
    U504's barrier: 5 mm of creepage (p. 2), 3750 V RMS for 60 s (p. 3), 20 kV/µs at the least at 25 °C (p. 5).

Loads: 3V3P 9.4 mA (U501) + 1.0 mA (U504, p. 4) + 2 x 10 µA (U502, U503) + 33 µA (R505, while RX_P is low) = 10.5 mA at
most. 3V3 7.5 mA (U501) and up to 0.1 mA in R502-R504. MID as above. Nothing from 10V.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Link: ISO7762F across the barrier, and the MID watcher", paper="A3")


def gnd(at, rot=0):
    s.power("GNDP", at, rot=rot)


def path(*points, dots=()):
    """A wire through the points, broken and given a junction at each of dots, which must lie on it."""
    points = list(points)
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


s.note("Link: one ISO7762F carries every signal (design 4.2)", (25.4, 22.86), size=2)
s.note("Input side: 3V3P, GNDP", (25.4, 30.48))
s.note("Isolated side: 3V3, COM", (215.9, 30.48))

# the isolator, side 1 on the left
iso = s.part("Isolator:ISO7762FDBQ", "U501", "ISO7762F", (203.2, 114.3), part="iso7762f")
PORT_L, PORT_R = 88.9, 254.0

# side 1 inputs, each from above: a row from the left, then down its column, then into its pin. The topmost row
# takes the rightmost column and the topmost pin, so that no wires cross.
BUF_X = 139.7
rows = [  # (net, isolator pin, row y, column x, buffer unit or None, pull to)
    ("RX_P", "INA", 40.64, 185.42, 1, "3V3P"),
    ("TRIP_PWM_P", "INB", 60.96, 180.34, 3, "GNDP"),
    ("OUTPUT_ENABLE_P", "INC", 81.28, 175.26, None, None),
    ("BOOT0_P", "IND", 101.6, 170.18, 2, "GNDP"),
]
pulls = iter(["R505", "R506", "R507"])
for net, pin, y, x, unit, pull in rows:
    s.port(net, (PORT_L, y), rot=180, shape="input")
    if unit is None:
        path((PORT_L, y), (x, y), (x, iso[pin][1]), iso[pin])
        continue
    buf = s.part("74xGxx:74LVC3G17", "U502", "SN74LVC3G17", (BUF_X, y), unit=unit, part="sn74lvc3g17")
    a, out = {1: ("1", "7"), 2: ("6", "2"), 3: ("3", "5")}[unit]
    path((PORT_L, y), (106.68, y), buf[a], dots=[(106.68, y)])
    path(buf[out], (x, y), (x, iso[pin][1]), iso[pin])
    if pull == "3V3P":
        r = s.part("Device:R", next(pulls), "100k", (106.68, y - 3.81), part="r100k_0603")
        s.power("3V3P", r["1"], rot=90)
    else:
        r = s.part("Device:R", next(pulls), "100k", (106.68, y + 3.81), part="r100k_0603")
        gnd(r["2"])

# side 1 outputs: GATE_P straight to the left with its pull-down; TX_P below it
path(iso["OUTE"], (PORT_L, iso["OUTE"][1]), dots=[(101.6, iso["OUTE"][1])])
s.port("GATE_P", (PORT_L, iso["OUTE"][1]), rot=180, shape="output")
r = s.part("Device:R", "R501", "100k", (101.6, iso["OUTE"][1] + 3.81), part="r100k_0603")
gnd(r["2"])
# TX_P through U503 (SN74LVC1G11, its three inputs joined: Y = A), whose output has Ioff, so that the Nucleo's
# pull-up on TX_P cannot reach OUTF while 3V3P is off
tx = s.part("74xGxx:74LVC1G11", "U503", "SN74LVC1G11", (167.64, 137.16), mirror="y", part="sn74lvc1g11")
path(iso["OUTF"], (187.96, iso["OUTF"][1]), (187.96, tx["1"][1]), tx["1"], dots=[(185.42, tx["1"][1])])
path(tx["6"], (185.42, tx["6"][1]), (185.42, tx["1"][1]))
path((185.42, tx["1"][1]), (185.42, tx["3"][1]), tx["3"])
# R516 keeps U503 and the Nucleo's pin inside their ratings if firmware sets that pin as an output by mistake
r = s.part("Device:R", "R516", "470", (113.03, tx["4"][1]), rot=90, part="r470r_0603")
ends = sorted((r["1"], r["2"]))
path(tx["4"], ends[1])
s.local("TX_P_OUT", (124.46, tx["4"][1]))
path(ends[0], (PORT_L, tx["4"][1]))
s.port("TX_P", (PORT_L, tx["4"][1]), rot=180, shape="output")
path(tx["VCC"], (tx["VCC"][0], 124.46))
path((165.1, 124.46), (170.18, 124.46), dots=[(tx["VCC"][0], 124.46)])
s.power("3V3P", (170.18, 124.46), rot=0)
c = s.part("Device:C", "C505", "100n", (161.29, 124.46), rot=90, part="c100n_0603")
gnd(c["1"] if c["1"][0] < c["2"][0] else c["2"], rot=180)
gnd(tx["GND"], rot=270)

# supplies of side 1: VCC1 up to 3V3P with C501; GND1 down to GNDP
v1, g1 = iso["1"], iso["8"]
path(v1, (v1[0], 76.2), dots=[(v1[0], 80.01)])
s.power("3V3P", (v1[0], 76.2), rot=90)
c = s.part("Device:C", "C501", "100n", (193.04, 83.82), part="c100n_0603")
path((v1[0], 80.01), c["1"])
gnd(c["2"], rot=270)
path(g1, (g1[0], 147.32), dots=[(g1[0], 137.16)])
gnd((g1[0], 137.16), rot=180)

# supplies of side 2: VCC2 up to 3V3 with C502; GND2 down to COM
v2, g2 = iso["16"], iso["9"]
path(v2, (v2[0], 76.2), dots=[(v2[0], 80.01)])
s.port("3V3", (v2[0], 76.2), rot=90, shape="input")
c = s.part("Device:C", "C502", "100n", (213.36, 83.82), part="c100n_0603")
path((v2[0], 80.01), c["1"])
s.port("COM", c["2"], rot=270, shape="passive")
path(g2, (g2[0], 147.32), dots=[(g2[0], 137.16)])
s.port("COM", (g2[0], 137.16), shape="passive")

# the barrier capacitor, not fitted
cb = s.part("Device:C", "C504", "1n", (203.2, 147.32), rot=90, part="c1n_2kv_1206", dnp=True)
path((g1[0], 147.32), cb["1"])
path(cb["2"], (g2[0], 147.32))
s.note("C504: not fitted; across the barrier", (175.26, 157.48))

# side 2 outputs, each down its own column to a row with its pull-down; the topmost pin takes the rightmost column
outs = [("RX", "OUTA", None, None), ("TRIP_PWM", "OUTB", 233.68, 129.54), ("OUTPUT_ENABLE", "OUTC", 228.6, 142.24),
        ("BOOT0", "OUTD", 223.52, 154.94)]
pulls = iter(["R502", "R503", "R504"])
for net, pin, x, y in outs:
    if x is None:
        path(iso[pin], (PORT_R, iso[pin][1]))
        s.port(net, (PORT_R, iso[pin][1]), shape="output")
        continue
    path(iso[pin], (x, iso[pin][1]), (x, y), (PORT_R, y), dots=[(241.3, y)])
    s.port(net, (PORT_R, y), shape="output")
    r = s.part("Device:R", next(pulls), "100k", (241.3, y + 3.81), part="r100k_0603")
    s.port("COM", r["2"], shape="passive")

# side 2 inputs, from below
for net, pin, x, y in (("GATE_OUT", "INE", 218.44, 167.64), ("TX", "INF", 215.9, 172.72)):
    path(iso[pin], (x, iso[pin][1]), (x, y), (PORT_R, y))
    s.port(net, (PORT_R, y), shape="input")

# U502's supply
pw = s.part("74xGxx:74LVC3G17", "U502", "SN74LVC3G17", (BUF_X, 162.56), unit=4, part="sn74lvc3g17")
path(pw["VCC"], (BUF_X, 147.32), (149.86, 147.32))
path((BUF_X - 12.7, 147.32), (BUF_X, 147.32))
s.junction((BUF_X, 147.32))
s.power("3V3P", (BUF_X - 12.7, 147.32), rot=180)
c = s.part("Device:C", "C503", "100n", (149.86, 151.13), part="c100n_0603")
gnd(c["2"])
path(pw["GND"], (BUF_X, 177.8))
gnd((BUF_X, 177.8), rot=270)
s.note("U502: the Nucleo's pins reach the isolator only through it,\n"
       "so that they cannot power 3V3P through the isolator's inputs.\n"
       "U503: likewise TX_P, which the Nucleo's loader pulls up.", (96.52, 190.5))

# ------------------------------------------------------------------------------------------- the MID watcher
s.note("MID watcher (protection gaps design 6): over about 37 V on MID, U505 lights U504's LED and\n"
       "MID_OVER_N falls, which clears RUN. It needs no isolated rail. Sums in link.py.", (271.78, 30.48))
X, XR = 330.2, 350.52       # the LED's chain and the divider
opto = s.part("Isolator:TLP2361", "U504", "TLP2361", (302.26, 83.82), mirror="y", part="tlp2361")
s.port("MID", (X, 45.72), rot=90, shape="input")
path((X, 45.72), (X, 50.8))
path((X - 5.08, 50.8), (X + 5.08, 50.8), dots=[(X, 50.8)])
for x, first, second in ((X - 5.08, "R508", "R509"), (X + 5.08, "R510", "R511")):
    a = s.part("Device:R", first, "3.16k", (x, 57.15), part="r3k16_01_0603")
    b = s.part("Device:R", second, "3.16k", (x, 67.31), part="r3k16_01_0603")
    path((x, 50.8), a["1"])
    path(a["2"], b["1"])
    path(b["2"], (x, 73.66))
path((X - 5.08, 73.66), (X + 5.08, 73.66), dots=[(X, 73.66)])
r = s.part("Device:R", "R512", "5.76k", (320.04, 83.82), part="r5k76_01_0603")
path((X, 73.66), (X, opto["1"][1]), opto["1"], dots=[(320.04, opto["1"][1])])
path((320.04, opto["1"][1]), r["1"])
z1 = s.part("Device:D_Zener", "D501", "BZT52C10", (X, 97.79), rot=270, part="bzt52c10")
z2 = s.part("Device:D_Zener", "D502", "BZT52C10", (X, 107.95), rot=270, part="bzt52c10")
path(opto["3"], (X, opto["3"][1]), z1["K"], dots=[(320.04, opto["3"][1])])
path(r["2"], (320.04, opto["3"][1]))
path(z1["A"], z2["K"])
shunt = s.part("Reference_Voltage:TL431DBZ", "U505", "ATL431LI", (X, 121.92), rot=90, mirror="y", part="atl431li")
path(z2["A"], shunt["1"])
path(shunt["3"], (X, 129.54))
s.port("COM", (X, 129.54), rot=270, shape="passive")
YR = shunt["2"][1]
top, low, foot = (s.part("Device:R", ref_, value, (XR, YR + dy), part=key) for ref_, value, dy, key in (
    ("R513", "44.2k", -19.05, "r44k2_01_0603"), ("R514", "3.16k", -8.89, "r3k16_01_0603"),
    ("R515", "3.4k", 6.35, "r3k4_01_0603")))
s.port("MID", (XR, YR - 27.94), rot=90, shape="input")
path((XR, YR - 27.94), top["1"])
path(top["2"], low["1"])
path(low["2"], (XR, YR), foot["1"], dots=[(XR, YR)])
path(shunt["2"], (XR, YR))
path(foot["2"], (XR, YR + 12.7))
s.port("COM", (XR, YR + 12.7), rot=270, shape="passive")
path(opto["5"], (276.86, opto["5"][1]))
s.port("MID_OVER_N", (276.86, opto["5"][1]), rot=180, shape="output")
v = opto["6"]
path(v, (v[0], 66.04), dots=[(v[0], 68.58)])
s.power("3V3P", (v[0], 66.04), rot=90)
c = s.part("Device:C", "C506", "100n", (289.56, 72.39), part="c100n_0603")
path((v[0], 68.58), c["1"])
gnd(c["2"], rot=270)
gnd(opto["4"], rot=270)
s.note("U504: the LED's side is isolated (MID, COM),\nthe output's side is the input side (3V3P, GNDP).", (271.78, 106.68))

s.save(ROOT / "hardware" / "channel" / "link.kicad_sch")

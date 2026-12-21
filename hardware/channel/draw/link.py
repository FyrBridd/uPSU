# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/link.kicad_sch: the ISO7762F that carries every signal across the barrier (design section
4.2). Run with the project's Python; it needs KiCad 10 or Docker.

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
VDD at 0 (TT pins, DS12589 Table 14, p. 69) and no current is injected below that (Table 15, p. 70), so it needs
no resistor; the same holds for GATE_P, which only meets the trip logic on 3V3P. The current that does reach 3V3P
while it is off (pull-ups and Ioff) is added up from both sheets' netlists by
tests/test_hw_trips_input.py::test_controller_pins_cannot_power_3v3p (sums in hardware/channel/draw/trips_input.py).
    U503: VCC 1.65-5.5 V, 100 nF (C505); at most 10 µA (p. 5). Delay 1.3-6.2 ns at 3.3 V to 125 C (p. 6).
    U502: VCC 1.65-5.5 V, 100 nF (C503); at most 10 µA (p. 5). Schmitt inputs, rising 1.5-1.87 V and falling
    0.84-1.14 V at 3 V (p. 5), against the Nucleo's 2.4 V high and 0.4 V low. Delay 1.2-5.4 ns at 3.3 V (p. 6).
    Its inputs are held when the Nucleo is absent or in reset: TRIP_PWM_P and BOOT0_P to GNDP (R506, R507, 100 kOhm,
    their safe level low, pins.md: at most 100 kOhm on the side that receives it), RX_P to 3V3P (R505, the UART's idle
    level; any, pins.csv). 100 kOhm against the Nucleo's 150 nA of leakage (DS12288 p. 128) is 15 mV.
    So a signal takes at most 5.4 + 17 = 22.4 ns to cross, TX 17 + 6.2 = 23.2 ns; Task 13 allows 70 ns for the
    link.

Barrier capacitor: C504, 1 nF 2 kV X7R 1206 (FH 1206B102K202NT), from GNDP to COM, drawn but not fitted (section 4.2;
fitted only if the board's EMC asks for it). Its pads are 1.8 mm apart (C_1206_3216Metric), above the 1.5 mm surface
spacing the board needs; 2 kV against the 500 V test.

Loads: 3V3P 9.4 mA (U501) + 2 x 10 µA (U502, U503) + 33 µA (R505, while RX_P is low) = 9.5 mA at most. 3V3
7.5 mA (U501) and up to 0.1 mA in R502-R504. Nothing from 10V.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Link: ISO7762F across the barrier")
flags = iter(range(1, 10))


def gnd(at, rot=0):
    s.power("GNDP", at, rot=rot)


def flag(at):
    s.part("power:PWR_FLAG", f"#FLG05{next(flags):02d}", "PWR_FLAG", at)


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
path(tx["4"], (PORT_L, tx["4"][1]))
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
path(v2, (v2[0], 76.2), dots=[(v2[0], 80.01), (v2[0], 78.74)])
s.port("3V3", (v2[0], 76.2), rot=90, shape="input")
flag((v2[0], 78.74))
c = s.part("Device:C", "C502", "100n", (213.36, 83.82), part="c100n_0603")
path((v2[0], 80.01), c["1"])
s.port("COM", c["2"], rot=270, shape="passive")
path(g2, (g2[0], 147.32), dots=[(g2[0], 137.16), (g2[0], 142.24)])
s.port("COM", (g2[0], 137.16), shape="passive")
flag((g2[0], 142.24))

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
path((BUF_X - 12.7, 147.32), (BUF_X, 147.32), dots=[(BUF_X - 5.08, 147.32)])
s.junction((BUF_X, 147.32))
s.power("3V3P", (BUF_X - 12.7, 147.32), rot=180)
flag((BUF_X - 5.08, 147.32))
c = s.part("Device:C", "C503", "100n", (149.86, 151.13), part="c100n_0603")
gnd(c["2"])
path(pw["GND"], (BUF_X, 177.8), dots=[(BUF_X, 175.26)])
gnd((BUF_X, 177.8), rot=270)
path((BUF_X, 175.26), (BUF_X + 5.08, 175.26))
flag((BUF_X + 5.08, 175.26))
s.note("U502: the Nucleo's pins reach the isolator only through it,\n"
       "so that they cannot power 3V3P through the isolator's inputs.\n"
       "U503: likewise TX_P, which the Nucleo's loader pulls up.", (96.52, 190.5))

s.save(ROOT / "hardware" / "channel" / "link.kicad_sch")

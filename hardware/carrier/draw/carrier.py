# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/carrier/carrier.kicad_sch: the hand-soldered, through-hole test board that the channel module plugs
into (module design, section 7). Run with the project's Python; tests in tests/test_hw_carrier.py.

    .venv/bin/python hardware/carrier/draw/carrier.py

One sheet, local labels only. References 11xx are on the input side (GNDP), 12xx on the isolated side (COM). A net that
goes through a socket has the signal's name in connectors.csv; every other net's name is one the module does not use.

Sockets: J1101 (2 x 13, HCTL PM254-2-13-Z-8.5) and J1201 (2 x 8, PM254-2-08-Z-8.5), wired from connectors.csv. Drawing
    PM254-2-N-Z-8.5-XX rev A: 3.0 A a pin, 20 mOhm at most, 1000 V, 8.5 ±0.15 mm high; boards 11.0 mm apart.

Main input: J1102 (red) and J1103 (black), 4 mm sockets; F1101 = 5 A, 5 x 20 mm fast (Littelfuse 235, 12/19/13, p. 2:
    125 V, 0.0184 Ohm cold, melting I²t 27.4 A²s; p. 1: 200% opens within 5 s) in a Schurter OGN 0031.8201 holder (10 A,
    22.5 mm). 5 A as on the old input sheet.
  D1101 = 1.5KE36A (Vishay 88301, 09-Aug-2022), one-way. p. 3: stand-off 30.8 V, breakdown 34.2-37.8 V at 1 mA, 49.9 V
    at 30.1 A, 0.099%/K. The 1.5KE33A stands off only 28.2 V. At 0 °C it breaks down at 33.4 V at least, above 29.4 V.
    At 15 A and 90 °C: 37.8 x 1.064 + 15 x 0.402 = 46.3 V, under the ceramics' 50 V.
    Reversed leads: it conducts, and F1101 opens. p. 1: 200 A for 8.3 ms, 166 A²s, against the fuse's 27.4 A²s; p. 4
    Fig. 6: 60 A peaks for 100 cycles, 1500 A²s, against 10 A for 5 s, 500 A²s. LIMIT: a reversed supply whose current
    limit is about 2 to 10 A opens the fuse late or never, and D1101, at 75 °C/W (p. 5, Fig. 12), overheats in some
    ten seconds. It usually fails short, so the module stays protected, but D1101 must then be replaced.
  C1101 = 220 µF 63 V (Nichicon UHE1J221MPD, CAT.8100M p. 5: ±20%, 10 x 25 mm, 0.20 Ohm at most at 20 °C, 595 mA at
    105 °C) in series with R1101 = 0.18 Ohm (Vishay AC03, 28730, 05-Dec-2024: 5%, 3 W at 40 °C, 2.5 W at 70 °C, 13 x
    4.8 mm, p. 10). They damp the leads against the module's ceramics. 29.4 V switched on through 0.5-5 µH and 20-50 mOhm
    (tests/test_hw_carrier.py, simulated): VIN reaches 37.6 V at most, with D1101 at its largest breakdown, where it
    passes about 1 mA. At its lowest, 33.4 V at 0 °C, it passes an estimated 28.6 A and takes 39 mJ. That is an estimate,
    not a bound: its slope there, 1.0 V at 24 A, is read from a typical curve (Fig. 7). The margin is in the time: these
    are pulses of microseconds, and the 30.1 A and 1.5 J of its rating are for a 10/1000 µs pulse. F1101 sees 0.97 A²s,
    and VIN rises at 5.1 V/µs at most. Ripple: all of the flyback's 2.69 A RMS through R1101 would lose 1.37 W, 55%
    of 2.5 W. In fact the module's ceramics, 19 µF at 29.4 V (41 mOhm at 200 kHz), take most of it: C1101 carries 0.57 A
    if its own resistance is 0.02 Ohm. That is an assumption, a tenth of its largest impedance; the datasheet gives no
    least. With no resistance it would be 0.63 A, over its 0.595 A; it needs about 0.012 Ohm.

10 V input: J1104 (KF301 terminal, 1 is +); F1102 = 0.5 A (Littelfuse 235, p. 2: 0.4265 Ohm cold). At 0.3 A it drops
    0.13 V: set the supply at the 10V test point. Loads: the module 0.15 A, the Nucleo, and a fan of 0.1 A at most.
  Clamp: 10V must stay under 13.8 V: there U103 (inlet) and U606 (housekeeping) reach EN's absolute maximum, 7 V (TPS709,
    SBVS186G p. 4), through their 100k/100k dividers at the wrong ends of tolerance. Next are U401 and U603 at 20 V. No
    single suppressor does it: a 1.5KE13A breaks down at up to 13.7 V cold, and 13.7 W for 5 s takes it past 13.8 V.
    So D1102 (BZX55B10) from 10V to the gate of Q1101 (IRLZ44N), drain on 10V, and R1102 = 1k from gate to source.
    BZX55B10 (Vishay 85604 Rev 2.0, 07-Nov-2024, p. 2): 9.8-10.2 V at 5 mA, 70 Ohm at most at 1 mA, 0.03-0.1%/K; p. 1:
    300 K/W. IRLZ44NPbF (Infineon Rev. 2.1, 2026-08-12, p. 2): VGS(th) 1.0-2.0 V at 250 µA, gfs 21 S at least at 25 A,
    so I = 4.4 (VGS - VGS(th))² at least.
    At 1 A, which opens F1102 within 5 s: VGS 2.48 V, the zener at 2.5 mA at most 10.6 V hot: 13.1 V. At 3 A: 13.4 V.
    At 10.3 V: for Q1101 to start, D1102 would have to pass 1 mA at 9.52 V, 10.52 V in all, so it is off; 0 and 55 °C
    leave 10.44 and 10.41 V. 1.4 mA at most from 10V. Reversed leads: Q1101's body diode (47 A, p. 2) opens F1102.
    LIMIT: 13 W for up to 5 s is within reach of a bare TO-220 only because it is short; the datasheet gives no transient
    figure in air. A supply set too high whose limit is under 1 A does not open the fuse and overheats Q1101 (62 K/W):
    switch it off, or fit a clip-on heat sink.
    Switched on through 5 µH: 0.45 Ohm (fuse and lead) against the module's 57 µF: damping 0.75, 3% overshoot.

Nucleo: U1101, a NUCLEO-G431KB in two 15-pin socket strips (HCTL PM254-1-15-Z-8.5), every pin as pins.csv gives it. VIN
    from 10V through D1103 = 1N3595 (onsemi Rev. A p. 2: VF 1.00 V at most at 200 mA; IR 1 nA at 125 V, 25 °C, 0.5 µA at
    125 °C): 8.7 V at least, inside UM2397's 7-12 V (Table 5, p. 13). With the Nucleo on its USB alone it leaks 57 nA at
    most into 10V: 6 mV on the module's EN dividers. Its 3V3 (NUC_3V3) feeds nothing here.

Button: SW1101 (TS665CJ), R1103 = 1k, C1102 = 100 nF (Vishay K104K15X7RF53H5, 45171, ±10%) make BUTTON; the pull-up R114,
    100k, and the Schmitt buffer U105 are on the module. Pressed 35 mV; released, 5.1-11.5 ms to VT+.
    The Nucleo reads it on BUTTON_READ through R1104 = 10k. That pin set as an output by mistake: at 3.6 V with the button
    pressed BUTTON is 0.37 V, under VT- (0.84 V at least, SCES470F p. 5); at 0 V with it released, 0.32 V: reads pressed.

Indicators: D1104 green WP710A10SGD (DSAL0544 V.7B: 2.5 V at most at 20 mA, 25 mA), D1105 yellow for amber WP710A10YD
    (DSAL0564 V.11B: 2.4 V at 10 mA, 30 mA), D1106 red WP710A10ID (DSAL0505 V.12A: 2.3 V at 10 mA, 30 mA), 470 Ohm each:
    1.05 mA at least, 7.8 mA at most. LED_GREEN rests low (pins.csv): R1108 = 10k.

Fan: J1105 on 10V, always on. Nothing switches it.

Output: J1202 (red) OUT, J1203 (black) OUT_RTN, J1204 (SMA) for noise. OUT_SENSE joins OUT at NT1201 only, which the
    layout puts at J1202's pad.
Load step: Q1201 (IRLZ44N) between LS_D and OUT_RTN, an external resistor on J1205 between OUT and LS_D. p. 2: 35 mOhm at
    most at VGS 4.0 V; 55 V (80%: 44 V) against OUT's 35 V. 3V3 does not reach 4.0 V, so U1201 (SN74AHCT125N, TI SCLS264R)
    on +5V with C1201 = 100 nF drives the gate through R1201 = 220 Ohm. p. 5: VIH 2 V, inputs -0.5 to 7 V whatever VCC is,
    ±25 mA; p. 6: VOH is VCC - 0.1 V at -50 µA: 4.73 V at least. R1203 = 220k, the gate's pull-down, draws 24 µA. The gate
    charges at 5.17 V / (220 x 0.9835) = 23.9 mA at most. R1202 = 100k rests LOAD_STEP low: with 1 µA of input
    current 0.10 V, under VIL's 0.8 V. With +5V gone R1203 holds the gate at 22 mV (IGSS 100 nA). Spare gates: inputs on COM.
    R1204 = 220 Ohm from COM to OUT_RTN. The module has one COM pin and three of OUT_RTN, which joins COM there through
    R805 (0 Ohm). With the COM pin open, U1201's ICC, 20 µA at most (p. 6), and a debug probe's current from 3V3, about
    1 mA (assumed: no datasheet figure), have no other way back: they would lift this side's ground, and the gate with
    it, and turn the load step on. In R1204, 1.65% high, they lift the ground 0.23 V and the gate 0.25 V, under 0.5 V,
    half of Q1201's least threshold; a probe may take 2.1 mA. In normal use R1204 has R805's drop across it: 75 mV at
    most, 0.35 mA. LIMIT: with all three OUT_RTN pins open the output's return would go through R1204, up to 5 W.
    D1201 = 1N5401 (Vishay 88516, 19-Dec-2025, p. 2: 100 V, 3 A, 1.2 V at 3 A) takes a wound resistor's current at turn-off.
Debug header: J1206, the ST-LINK/V2-ISOL's 20-pin SWD connector, as bench.py had it (UM1075 Rev 10, Table 5, p. 13).

Resistors: Vishay MRS25 (28724, 07-Mar-2016): 1%, 50 ppm/K, 0.6 W at 70 °C.
Pillars: four M3 at the positions of the module's holes, from the layout; nylon, or metal joined to its own side's ground.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import connectors  # noqa: E402
import sheet  # noqa: E402

s = sheet.Sheet("Test carrier for the channel module, through-hole", paper="A2")
flags = iter(range(1, 10))
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    s.local(net, at, rot=ROT[d])


def stub(pin, net, d, length=2.54):
    """The pin's wire in direction d to its net's label."""
    end = mv(pin, STEP[d][0] * length, STEP[d][1] * length)
    s.wire(pin, end)
    label(net, end, d)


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
    """A two-pin part with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib, turn = {"R": ("Device:R", "d"), "C": ("Device:C_Polarized" if key == "c220u_63v" else "Device:C", "d"),
                 "F": ("Device:Fuse", "d"), "D": ("Device:D", "r")}[ref[0]]
    if key in ("ke36a", "bzx55b10"):
        lib = "Device:D_Zener"
    elif key.startswith("led_"):
        lib = "Device:LED"
    rot = {"d": {"d": 0, "u": 180, "r": 90, "l": 270}, "r": {"r": 0, "d": 270, "l": 180, "u": 90}}[turn][d]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81), rot=rot, part=key)
    assert p["1"] == mv(p1) and p["2"] == mv(p1, STEP[d][0] * 7.62, STEP[d][1] * 7.62), (ref, p.pins, p1)
    return p


def flag(at, side=11):
    """A PWR_FLAG on a supply that comes in through a connector, or for NUC_VIN through a diode: ERC sees no driver."""
    s.part("power:PWR_FLAG", f"#FLG{side}{next(flags):02d}", "PWR_FLAG", at)


def socket(ref, value, key, connector, at):
    """A module socket, wired from connectors.csv. The footprint is the pin header's own, not mirrored and not KiCad's
    PinSocket_2x..: the header hangs under the module with its pins down and the module lies over the carrier without
    being turned over, so seen from above, which is how both boards are drawn, header pin n stands over socket hole n. A
    socket is the same from both ends and either row may be 1; the numbers are only the footprint's. PinSocket_2x..
    has pad 2 to the left of pad 1 where PinHeader_2x.. has it to the right, and would swap the rows."""
    pins = [p for p in connectors.read() if p.connector == connector]
    j = s.part(f"Connector_Generic:Conn_02x{len(pins) // 2:02d}_Odd_Even", ref, value, at, part=key)
    for pin in pins:
        if pin.direction == "spare":
            s.no_connect(j[str(pin.pin)])
        else:
            stub(j[str(pin.pin)], pin.signal, "l" if pin.pin % 2 else "r", 5.08)


def test_points(first, nets, at, columns, pitch):
    for i, net in enumerate(nets):
        p = mv(at, pitch * (i % columns), 25.4 * (i // columns))
        s.part("Connector:TestPoint", f"TP{first + i}", "", p, part="testpoint_tht")
        stub(p, net, "d")


s.note("Test carrier (module design, section 7): through-hole parts only. Sums and datasheets in carrier.py.",
       (25.4, 22.86), size=2)
s.note("INPUT SIDE, on GNDP. References 11xx.", (25.4, 30.48), size=2)
s.note("ISOLATED SIDE, on COM. References 12xx.", (403.86, 30.48), size=2)
s.line((393.7, 25.4), (393.7, 350.52))
s.note("Nothing crosses this line: 1.5 mm along the surface,\n0.4 mm through the board, 500 V DC test.", (335.28, 345.44))

# ------------------------------------------------------------------------------------------- main input
s.note("Main input, 4.5-29.4 V. F1101 comes first. D1101 clamps VIN under 50 V and conducts if the leads are reversed,\n"
       "which opens F1101. C1101 and R1101 damp the leads against the module's ceramics.", (25.4, 40.64))
Y, YG = 60.96, 91.44
j = s.part("Connector_Generic:Conn_01x01", "J1102", "VIN +", (38.1, Y), mirror="y", part="fcr7350r")
f = two("F1101", "5A", "fuse_5a", (60.96, Y), "r")
path(j["1"], (48.26, Y), f["1"])
label("VIN_RAW", (48.26, Y), "r")
d = two("D1101", "1.5KE36A", "ke36a", (86.36, Y))
c = two("C1101", "220u", "c220u_63v", (109.22, Y))
r = two("R1101", "0.18", "r0r18_3w", (109.22, 76.2))
path(c["2"], (109.22, 72.39), r["1"])
label("VIN_DAMP", (109.22, 72.39), "r")
path(f["2"], (127.0, Y), dots=[d["1"], c["1"]])
label("VIN", (127.0, Y), "r")
j = s.part("Connector_Generic:Conn_01x01", "J1103", "VIN -", (38.1, YG), mirror="y", part="fcr7350b")
path(j["1"], (127.0, YG), dots=[(60.96, YG), (86.36, YG), (109.22, YG)])
flag((60.96, YG))
s.wire(d["2"], (86.36, YG))
s.wire(r["2"], (109.22, YG))
label("GNDP", (127.0, YG), "r")

# ------------------------------------------------------------------------------------------- 10 V input
s.note("10 V input, 9.7-10.3 V at the 10V test point (F1102 drops about 0.1 V). D1102, Q1101 and R1102 hold 10V under\n"
       "13.8 V, where U103 and U606 on the module are hurt, until F1102 opens. If 10V is over 10.5 V, switch off.",
       (165.1, 40.64))
j = s.part("Connector:Screw_Terminal_01x02", "J1104", "10 V IN", (177.8, Y), mirror="y", part="kf301")
f = two("F1102", "0.5A", "fuse_0a5", (203.2, Y), "r")
path(j["1"], (190.5, Y), f["1"])
label("V10_RAW", (190.5, Y), "r")
path(j["2"], (185.42, j["2"][1]), (185.42, YG), (274.32, YG), dots=[(228.6, YG), (241.3, YG)])
label("GNDP", (274.32, YG), "r")
z = two("D1102", "BZX55B10", "bzx55b10", (228.6, Y))
q = s.part("Transistor_FET:IRLZ44N", "Q1101", "IRLZ44N", (238.76, 73.66), part="irlz44n")
r = two("R1102", "1k", "r1k_tht", (228.6, 78.74))
path(z["2"], (228.6, 73.66), r["1"], dots=[(228.6, 73.66)])
path((228.6, 73.66), q["1"])
label("CLAMP_G", (228.6, 73.66), "l")
s.wire(r["2"], (228.6, YG))
s.wire(q["2"], (q["2"][0], Y))
s.wire(q["3"], (q["3"][0], YG))
path(f["2"], (274.32, Y), dots=[z["1"], (q["2"][0], Y), (254.0, Y)])
flag((254.0, Y))
label("10V", (274.32, Y), "r")

s.note("Fan: always on.", (309.88, 40.64))
j = s.part("Connector_Generic:Conn_01x02", "J1105", "FAN", (332.74, Y), part="b2b_xh")
stub(j["1"], "10V", "l", 7.62)
path(j["2"], (325.12, j["2"][1]), (325.12, 71.12))
label("GNDP", (325.12, 71.12), "d")

# ------------------------------------------------------------------------------------------- the module's input-side socket
s.note("J1101, the module's input-side socket: every pin as\nconnectors.csv gives it. 9, 10 and 13 are spare.",
       (25.4, 111.76))
socket("J1101", "INLET", "socket_2x13", "inlet", (63.5, 147.32))

# ------------------------------------------------------------------------------------------- Nucleo
s.note("NUCLEO-G431KB in two 15-pin socket strips: every pin as pins.csv gives it.\n"
       "VIN from 10V through D1103: 8.7 V at least.",
       (132.08, 111.76))
U = (190.5, 182.88)
u = s.part("upsu:NUCLEO-G431KB", "U1101", "NUCLEO-G431KB", U, part="nucleo_g431kb")
vin = u["CN3-1"]
YD = 134.62
d = two("D1103", "1N3595", "n1n3595", (167.64, YD), "l")
stub(d["2"], "10V", "l")
path(d["1"], (vin[0], YD), vin, dots=[(170.18, YD)])
flag((170.18, YD))
label("NUC_VIN", (vin[0], YD), "r")
path(u["CN3-14"], (u["CN3-14"][0], 142.24), (203.2, 142.24))
label("NUC_3V3", (203.2, 142.24), "r")
stub(u["CN3-2"], "GNDP", "d")                    # CN3-2 and CN4-4
for n, net in (("CN4-2", "TX_P"), ("CN4-1", "RX_P"), ("CN4-6", "HK_OFF"), ("CN4-7", "LED_GREEN"), ("CN4-8", "LED_AMBER"),
               ("CN4-9", "RUN_SET"), ("CN4-12", "RUN_OFF"), ("CN4-13", "LED_RED"), ("CN4-14", "TEST_PULSE"),
               ("CN4-15", "RUN")):
    stub(u[n], net, "r")
for n, net in (("CN3-12", "TRIP_PWM_P"), ("CN3-11", "BUTTON_READ"), ("CN3-9", "TEST_FITTED_IN"), ("CN3-6", "BOOT0_P")):
    stub(u[n], net, "l")
for n in ("CN3-3", "CN3-4", "CN3-13", "CN3-10", "CN3-8", "CN3-7", "CN3-5", "CN3-15", "CN4-5", "CN4-10", "CN4-11"):
    s.no_connect(u[n])      # T_NRST (with CN4-3), 5V, AVDD, A2, A4, A5, A7, D13, D2, D7, D8

# ------------------------------------------------------------------------------------------- button
s.note("Button: BUTTON is debounced here; its pull-up and Schmitt buffer are on the module.\n"
       "R1104: the Nucleo's pin, set as an output by mistake, cannot hold BUTTON high.", (259.08, 111.76))
YB = 129.54
sw = s.part("Switch:SW_Push", "SW1101", "TS665CJ", (266.7, 139.7), rot=270, part="ts665cj")
stub(sw["2"], "GNDP", "d")
r = two("R1103", "1k", "r1k_tht", (281.94, YB), "r")
path(sw["1"], (266.7, YB), r["1"])
label("BUTTON_SW", (266.7, YB), "r")
c = two("C1102", "100n", "c100n_tht", (299.72, YB))
stub(c["2"], "GNDP", "d")
r2 = two("R1104", "10k", "r10k_tht", (325.12, YB), "r")
path(r["2"], (307.34, YB), r2["1"], dots=[c["1"]])
label("BUTTON", (307.34, YB), "r")
stub(r2["2"], "BUTTON_READ", "r")

# ------------------------------------------------------------------------------------------- indicators
s.note("Indicators: 1.05-7.8 mA each. LED_GREEN rests low through R1108.", (259.08, 165.1))
for i, (net, ref, rr, mpn, key) in enumerate((("LED_AMBER", "D1105", "R1106", "WP710A10YD", "led_yellow_tht"),
                                              ("LED_RED", "D1106", "R1107", "WP710A10ID", "led_red_tht"),
                                              ("LED_GREEN", "D1104", "R1105", "WP710A10SGD", "led_green_tht"))):
    y = round(177.8 + 15.24 * i, 2)
    r = two(rr, "470", "r470r_tht", (289.56, y), "r")
    path((279.4, y), r["1"], dots=[(284.48, y)] if net == "LED_GREEN" else [])
    label(net, (279.4, y), "l")
    d = two(ref, mpn, key, (332.74, y), "l")
    path(r["2"], (302.26, y), d["2"])
    label(f"{net}_A", (302.26, y), "r")
    stub(d["1"], "GNDP", "d")
r = two("R1108", "10k", "r10k_tht", (284.48, 208.28))
stub(r["2"], "GNDP", "d")

# ------------------------------------------------------------------------------------------- test points, input side
s.note("Test points: each of J1101's signals, and NUC_3V3. With a blank Nucleo fitted NUC_3V3 can hold a command high\n"
       "through a jumper wire.", (25.4, 241.3))
inlet = list(connectors.signals("inlet"))
test_points(1101, inlet + ["NUC_3V3"], (33.02, 261.62), 10, 25.4)

# ------------------------------------------------------------------------------------------- the module's isolated-side socket
s.note("J1201, the module's isolated-side socket.\n8 and 9 are spare.", (403.86, 40.64))
socket("J1201", "OUTLET", "socket_2x8", "outlet", (434.34, 63.5))

# ------------------------------------------------------------------------------------------- output sockets
s.note("Output. OUT_SENSE meets OUT only at NT1201,\nat J1202's pad. J1204 is for the noise measurement.", (482.6, 40.64))
YO, YR = 63.5, 91.44
j1 = s.part("Connector_Generic:Conn_01x01", "J1202", "OUT +", (561.34, YO), part="fcr7350r")
j2 = s.part("Connector_Generic:Conn_01x01", "J1203", "OUT -", (561.34, YR), part="fcr7350b")
nt = s.part("Device:NetTie_2", "NT1201", "NetTie", (546.1, YO - 2.54), rot=270, part="nettie_tht")
assert nt["2"] == (546.1, YO), nt.pins
cx = s.part("Connector:Conn_Coaxial", "J1204", "SMA", (538.48, 76.2), part="bwsma")
path((497.84, YO), j1["1"], dots=[(510.54, YO), nt["2"]])
label("OUT", (497.84, YO), "l")
path(nt["1"], (546.1, 55.88), (497.84, 55.88))
label("OUT_SENSE", (497.84, 55.88), "l")
path((510.54, YO), (510.54, cx["1"][1]), cx["1"])
path((497.84, YR), j2["1"], dots=[(cx["2"][0], YR)])
label("OUT_RTN", (497.84, YR), "l")
s.wire(cx["2"], (cx["2"][0], YR))

# ------------------------------------------------------------------------------------------- load step
s.note("Load step: an external resistor on J1205 from OUT to LS_D, switched by Q1201. U1201 drives the gate from +5V\n"
       "(4.73 V at least). Off with LOAD_STEP open or low, and with +5V gone. D1201 takes the resistor's inductance.",
       (403.86, 111.76))
YL = 147.32
g = s.part("74xx:74AHCT125", "U1201", "SN74AHCT125N", (444.5, YL), part="ahct125n", unit=1)
r = two("R1202", "100k", "r100k_tht", (426.72, YL))
stub(r["2"], "COM", "d")
path((419.1, YL), g["2"], dots=[r["1"]])
label("LOAD_STEP", (419.1, YL), "l")
stub(g["1"], "COM", "d")
r = two("R1201", "220", "r220r_tht", (467.36, YL), "r")
path(g["3"], (454.66, YL), r["1"])
label("LS_DRV", (454.66, YL), "r")
q = s.part("Transistor_FET:IRLZ44N", "Q1201", "IRLZ44N", (502.92, YL), part="irlz44n")
r3 = two("R1203", "220k", "r220k_tht", (482.6, YL))
stub(r3["2"], "COM", "d")
path(r["2"], (485.14, YL), q["1"], dots=[r3["1"]])
label("LS_G", (485.14, YL), "r")
stub(q["3"], "OUT_RTN", "d")
d = two("D1201", "1N5401", "n1n5401", (520.7, 124.46))
j = s.part("Connector:Screw_Terminal_01x02", "J1205", "LOAD", (551.18, 129.54), part="kf301")
path(q["2"], (q["2"][0], 132.08), j["2"], dots=[d["2"]])
label("LS_D", (508.0, 132.08), "r")
s.note("R1204: this side's ground returns by OUT_RTN if the\nmodule's one COM pin is open. Without it U1201's supply\n"
       "current, and a debug probe's, would lift COM and the\ngate, and turn the load step on.", (513.08, 166.37))
r = two("R1204", "220", "r220r_tht", (530.86, YL))
stub(r["1"], "OUT_RTN", "u")
stub(r["2"], "COM", "d")
path(d["1"], (538.48, 124.46), (538.48, 129.54), j["1"], dots=[(530.86, 124.46)])
stub((530.86, 124.46), "OUT", "u")

s.note("U1201's supply, and its spare gates with their inputs on COM.", (403.86, 175.26))
g5 = s.part("74xx:74AHCT125", "U1201", "SN74AHCT125N", (424.18, 199.39), part="ahct125n", unit=5)
top, bottom = g5["14"], g5["7"]
path(top, (453.39, top[1]), dots=[(431.8, top[1]), (441.96, top[1])])
flag((441.96, top[1]), 12)
stub((431.8, top[1]), "+5V", "u")
c = two("C1201", "100n", "c100n_tht", (453.39, top[1]))
stub(c["2"], "COM", "d")
path(bottom, mv(bottom, 0, 2.54), mv(bottom, 20.32, 2.54), dots=[mv(bottom, 10.16, 2.54)])
flag(mv(bottom, 10.16, 2.54), 12)
label("COM", mv(bottom, 20.32, 2.54), "r")
for unit, x, (oe, a, y) in ((2, 474.98, "456"), (3, 510.54, ("10", "9", "8")), (4, 546.1, ("13", "12", "11"))):
    g = s.part("74xx:74AHCT125", "U1201", "SN74AHCT125N", (x, 193.04), part="ahct125n", unit=unit)
    s.no_connect(g[y])
    path(g[a], (g[a][0], 204.47), dots=[(g[a][0], g[oe][1])])
    s.wire((g[a][0], g[oe][1]), g[oe])
    label("COM", (g[a][0], 204.47), "d")

# ------------------------------------------------------------------------------------------- debug header
s.note("Debug header for an ST-LINK/V2-ISOL, 20-pin SWD (UM1075 Table 5). COM is the output's return, not the PC's\n"
       "ground: use the isolated probe.", (403.86, 223.52))
h = s.part("Connector_Generic:Conn_02x10_Odd_Even", "J1206", "ST-LINK", (444.5, 254.0), part="dc3_20")
for n, net in (("1", "3V3"), ("7", "SWDIO"), ("9", "SWCLK"), ("15", "NRST"), ("3", "COM"), ("5", "COM")):
    stub(h[n], net, "l", 5.08)
for n, net in (("2", "3V3"), ("12", "COM"), ("18", "COM"), ("20", "COM")):
    stub(h[n], net, "r", 5.08)
for n in ("4", "6", "8", "10", "11", "13", "14", "16", "17", "19"):
    s.no_connect(h[n])

# ------------------------------------------------------------------------------------------- test points, isolated side
s.note("Test points: each of J1201's signals, the load step's gate and drain.", (403.86, 292.1))
test_points(1201, list(connectors.signals("outlet")) + ["LS_G", "LS_D"], (411.48, 307.34), 7, 22.86)

s.save(ROOT / "hardware" / "carrier" / "carrier.kicad_sch")

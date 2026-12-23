# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/primary.kicad_sch: the primary controller, a NUCLEO-G431KB on the input side (design
section 4.7), and what it drives and reads. Run with the project's Python; tests in tests/test_hw_primary.py.

    .venv/bin/python hardware/channel/draw/primary.py

The Nucleo (UM2397 Rev 2), every pin as pins.csv gives it (Ruling Q: its three indicator pins and the four hand
changes stay). GND (CN3-2, CN4-4) on GNDP; its own 3V3 (CN3-14) is NUC_3V3; T_NRST, 5V, AVDD, A2, A4, A5 and A7
are not connected (pins.md).
    VIN (CN3-1) from 10V through D201, a BAS116: 10V is 9.72-10.28 V (input.py), the BAS116 drops at most 1.25 V
    at 150 mA (Nexperia BAS116 p. 3): 8.47 V at least, inside VIN's 7-12 V (UM2397 Table 5, p. 13). The Nucleo's
    ST-LINK runs from USB only (Fig. 8), so the board itself takes tens of mA: the STM32G431 and LD39050. Reversed,
    with the board unpowered and the Nucleo on its USB, the BAS116 leaks at most 80 nA (75 V, 150 °C, p. 3) into
    10V, whose LM51581 divider (R110 + R111, 30 kOhm) holds it at 2.4 mV at most. A Schottky would leak up to
    150 µA (PMEG6020ER, at 25 °C).

I²C (Ruling AW): R201, R202, 4.7 kOhm from SDA and SCL to NUC_3V3. The loader's pull-downs on PA5 and PA6 (25 kOhm
    at least) oppose them, so 4.7 kOhm at most (pins.md): 3.0 V x 25 / 29.7 = 2.53 V, above 0.7 VDD. The INA237's
    pins take 3.6 V / 4.65 kOhm = 0.77 mA, inside 5 mA, with or without its supply (SBOSA20A p. 3).

Button: SW201 (TS665CJ) pulls BUTTON_SW to GNDP; R203 = 1k to BUTTON_RC, C201 = 100 nF from BUTTON_RC to GNDP,
    R214 = 100k from BUTTON_RC to 3V3P. U203 (SN74LVC3G17, Schmitt buffer, on 3V3P with C203) makes BUTTON_SH from
    BUTTON_RC, and R215 = 200 Ohm takes it to BUTTON_N (U313 on the trips_input sheet and the Nucleo's PA1).
    Pressed: BUTTON_RC falls with 1k x 100n = 0.1 ms to 3.37 V x 1.02k / 98.4k = 35 mV, under VT- (0.84 V at least,
    SCES470F p. 5). Released: it rises with 100k x 100n = 10 ms and crosses VT+ (1.5 V at least; at most 1.87 V at
    VCC 3 V and 2.74 V at 4.5 V, 2.08 V on that line at 3.366 V) 5.1-11.5 ms later: after the contacts have settled
    (5 ms) and within 20 ms. Debounce as before, now with clean edges.
    BUTTON_N's edge: U203's output is 29 Ohm at most (VOH 2.3 V at -24 mA, VCC 3 V), with R215 at most 232 Ohm;
    into 50 pF (U313, PA1, tracks, a test point) 10-90% takes 25.5 ns, 9.9 ns/V over 2.59 V, inside the
    SN74LVC1G11's 10 ns/V (SCES487J p. 5); PA1, an STM32 input with hysteresis, sees the same edge. No capacitor on
    BUTTON_N.
    R215 also bounds PA1 set as an output against U203: 3.6 V / 197 Ohm = 18.3 mA, inside the STM32G431's 20 mA
    a pin (DS12589 Rev 6, Table 15, p. 69) and U203's 50 mA (SCES470F p. 4).
    Safe level with the Nucleo missing: U203, on 3V3P, drives BUTTON_N high, and R316 (100k to 3V3P, trips_input)
    still holds it if U203 is missing. Board unpowered, the Nucleo on its USB with PA1 high: U203's output takes
    its Ioff, 10 µA at most, through R215, counted in (a) below. The spare gates' inputs (6, 3) are on GNDP.

Indicators: green KT-0603YG (D202), amber KT-0603Y (D203), red KT-0603R (D204), each from its pin through 470 Ohm
    (R204, R206, R207) to GNDP. VF 1.8-2.4 V (KENTO p. 3): (3.0 - 2.4) / 478 = 1.3 mA at least, 3.6 / 462 = 7.8 mA
    at most. LED_GREEN rests low (pins.csv): R205, 10 kOhm to GNDP; nothing opposes it.

Fan: J201 (JST XH): pin 1 10V, pin 2 FAN_D, the drain of Q201 (AO3416, AOS Rev 5) with its source on GNDP.
    The AO3416's on-resistance is specified down to VGS 1.8 V (34 mOhm at most at 5 A; 26 mOhm at 2.5 V), VGS(th)
    0.4-1.1 V, IGSS 10 µA at most (p. 2); VDS 20 V, VGS ±8 V (p. 1). (The AO3400A it replaces is specified only
    from 2.5 V.) D205 (PMEG6020ER) takes the fan's turn-off current to 10V. FAN drives the gate through R208 = 10k.
    FAN rests high (pins.csv): R209 = 10k from FAN_PU, which D206 (BAS116) feeds from 3V3P. With the Nucleo missing
    the gate sits at 3.234 - 0.95 (BAS116 at 0 °C) - 10 µA x 20.3k = 2.08 V at least, above 1.8 V, so the fan runs;
    with the Nucleo driving FAN high, 3.0 - 10 µA x 10.2k = 2.90 V. With FAN low: (3.37 - 0.3) / 9.9k = 0.31 mA
    from 3V3P. With the board unpowered and FAN high, D206 is reversed and leaks at most 80 nA into 3V3P. VDS 20 V
    against 10.28 V and D205's 0.53 V: 54%.

Thermostat: U202 (TMP709, SBOS583B) on 3V3P with C202 = 100 nF. SET to GNDP through R210, 44.2 kOhm 0.1%:
    RSET = 0.0012 T^2 - 0.9308 T + 96.147 (kOhm, p. 9) gives 60.5 °C, ±3 °C (p. 5): 57.5-63.5 °C, above the 55 °C
    ambient. HYST to VCC: 10 °C. OT (open drain, 6 V whatever VCC is, p. 4) is FAN_TEMP, pulled up by R211 = 10k
    to NUC_3V3, not 3V3P, so it cannot feed an unpowered 3V3P. The Nucleo reads it and turns the fan on; nothing
    joins OT to the fan's gate (design section 12): the fan already runs whenever the Nucleo is not there to stop
    it.

Test jumper (design 4.4): J202 joins 3V3P to TEST_J. R212 = 10k drives TEST_FITTED against R314 (100k to GNDP):
    3.234 x 98.35 / (98.35 + 10.165) = 2.93 V, above the LVC inputs' 2.0 V. R213 = 470 Ohm and D207 (red) light
    the warning: (3.37 - 1.8) / 462 = 3.4 mA at most. With the jumper out TEST_J floats and TEST_FITTED rests low.
    The Nucleo reads the jumper on PA4 (CN3-9, TEST_FITTED_IN) through R216 = 1 MOhm (Ruling BH), so firmware cannot
    select the test mode: PA4 driven to 3.6 V lifts TEST_FITTED against R314 only to 3.6 x 101.65 / (101.65 +
    983.5) = 0.34 V, under the 0.8 V VIL of U306-U308 and U315. Fitted, PA4's 150 nA of leakage through R216 leaves
    it at 2.93 - 0.15 = 2.78 V, above 0.7 VDD (2.52 V at 3.6 V).

Back-powering
    (a) The board unpowered, the Nucleo on its USB. Every pin the Nucleo drives meets here only resistors,
    capacitors, an LED's resistor, the TMP709's OT (1 µA), U203's output through R215 (10 µA) and the BAS116s
    (80 nA each). With the other sheets
    (tests/test_hw_primary.py): at most 243 µA into 3V3P with every pin at 3.6 V, 0.54 V on R317. NUC_3V3 feeds the
    INA237's bus pins through R201 and R202, which take it whatever VS is. 10V: 2.4 mV at most (above).
    (b) The board powered, the Nucleo missing: every safe level holds through its resistor (FAN high, the fan on;
    LED_GREEN low; the others on the trips_input, link and housekeeping sheets). SDA, SCL and FAN_TEMP float with
    NUC_3V3 gone; nothing reads them then. A Nucleo fitted is powered whenever 10V is, from VIN.

Loads: 3V3P: TMP709 55 µA at most (p. 5), 0.31 mA through R209 while FAN is low, 3.4 mA and 0.33 mA while the test
    jumper is fitted; U203 10 µA at most (SCES470F p. 5). 10V: the Nucleo (tens of mA) and the fan through D201
    and J201. Nothing from 3V3, +9V3, -9V3, +5V or -5V.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Primary: Nucleo, button, indicators, fan, test jumper", paper="A3")
flags = iter(range(1, 20))
tps = iter(range(201, 260))

SHAPES = {"TX_P": "input", "RX_P": "output", "SDA": "bidirectional", "SCL": "output", "TRIP_PWM_P": "output",
          "BOOT0_P": "output", "RUN_SET": "output", "RUN_OFF": "output", "TEST_PULSE": "output", "RUN": "input",
          "BUTTON_N": "output", "TEST_FITTED": "output", "HK_OFF": "output"}
GLOBAL = {"3V3P", "GNDP", "10V"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    """A port for a net that leaves the sheet, a global label for the input side's rails, a local label otherwise;
    its text runs in direction d."""
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    elif net in GLOBAL:
        s.power(net, at, rot=ROT[d])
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
    """A resistor or capacitor with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81), rot={"d": 0, "u": 180, "r": 90, "l": 270}[d],
               part=key)
    assert p["1"] == mv(p1), (ref, p["1"], p1)
    return p


def to_ground(ref, value, key, p1):
    """A capacitor or resistor hanging from p1 down to GNDP."""
    p = two(ref, value, key, p1)
    stub(p["2"], "GNDP", "d")
    return p


def flag(at):
    """A PWR_FLAG standing on a wire, at a junction or the wire's end."""
    s.part("power:PWR_FLAG", f"#FLG02{next(flags):02d}", "PWR_FLAG", at)


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Primary controller (design 4.7): a NUCLEO-G431KB on the input side, from 10V. Every net that leaves is a "
       "port, or one of the input side's rails 3V3P, GNDP and 10V. Sums in primary.py.", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- the Nucleo, its supply
X, Y = 76.2, 116.84
s.note("NUCLEO-G431KB: every pin as pins.csv gives it; the unused header pins are not connected.", (25.4, 35.56))
s.note("VIN from 10V through D201, a BAS116:\n8.47 V at least at 150 mA (7-12 V).\nReversed it leaks 80 nA at most.",
       (25.4, 43.18))
u = s.part("upsu:NUCLEO-G431KB", "U201", "NUCLEO-G431KB", (X, Y), part="nucleo_g431kb")
YD = 66.04
d = s.part("Diode:BAS21", "D201", "BAS116", (49.53, YD), rot=180, part="bas116")
assert d["1"] == (45.72, YD) and d["3"] == (53.34, YD), (d["1"], d["3"])
s.no_connect(d["2"])
path((25.4, YD), d["1"])
label("10V", (25.4, YD), "l")
vin = u["CN3-1"]
path(d["3"], (vin[0], YD), vin, dots=[(58.42, YD)])
flag((58.42, YD))
s.local("NUC_VIN", (vin[0], YD))
for n in ("CN3-3", "CN3-4", "CN3-13"):          # T_NRST (CN3-3 and CN4-3 share it), 5V, AVDD
    s.no_connect(u[n])
stub(u["CN3-2"], "GNDP", "d")                    # CN3-2 and CN4-4

# I²C pull-ups, from the Nucleo's 3V3
s.note("I²C pull-ups to the Nucleo's own 3.3 V\n(Ruling AW), not to 3V3P.", (93.98, 63.5))
v3 = u["CN3-14"]
YR = 76.2
sda, scl = u["CN4-7"], u["CN4-8"]
r1 = two("R201", "4.7k", "r4k7_0603", (X + 43.18, sda[1]), "u")
r2 = two("R202", "4.7k", "r4k7_0603", (X + 60.96, scl[1]), "u")
path(v3, (v3[0], YR), (r2["2"][0], YR), r2["2"], dots=[(r1["2"][0], YR)])
s.wire((r1["2"][0], YR), r1["2"])
s.local("NUC_3V3", (r2["2"][0], YR))
path(sda, (X + 48.26, sda[1]), dots=[r1["1"]])
label("SDA", (X + 48.26, sda[1]), "r")
path(scl, (X + 66.04, scl[1]), dots=[r2["1"]])
label("SCL", (X + 66.04, scl[1]), "r")

# the other pins: ports and the labels to the blocks they drive or read
for n, net in (("CN4-2", "TX_P"), ("CN4-1", "RX_P"), ("CN4-5", "RUN_OFF"), ("CN4-6", "HK_OFF"),
               ("CN4-9", "RUN_SET"), ("CN4-10", "BOOT0_P"), ("CN4-14", "TEST_PULSE"), ("CN4-15", "RUN")):
    stub(u[n], net, "r")
for n, net in (("CN4-11", "LED_AMBER"), ("CN4-12", "FAN"), ("CN4-13", "LED_RED"), ("CN3-15", "LED_GREEN")):
    stub(u[n], net, "r", 17.78)
for n, net in (("CN3-12", "TRIP_PWM_P"), ("CN3-11", "BUTTON_N"), ("CN3-9", "TEST_FITTED_IN"), ("CN3-6", "FAN_TEMP")):
    stub(u[n], net, "l")
for n in ("CN3-10", "CN3-8", "CN3-7", "CN3-5"):  # A2, A4, A5, A7
    s.no_connect(u[n])

# ------------------------------------------------------------------------------------------- button
s.note("Button: 1k, 100 nF and 100k: in 0.1 ms, out 5.1-11.5 ms.\nU203 (Schmitt) and R215 give BUTTON_N fast "
       "edges.", (170.18, 35.56))
YB = 68.58
sw = s.part("Switch:SW_Push", "SW201", "TS665CJ", (177.8, 78.74), rot=270, part="ts665cj")
assert sw["1"] == (177.8, 73.66), sw["1"]
stub(sw["2"], "GNDP", "d")
r = two("R203", "1k", "r1k_0603", (193.04, YB), "r")
path(sw["1"], (177.8, YB), (180.34, YB), r["1"])
s.local("BUTTON_SW", (180.34, YB))
g = s.part("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (248.92, YB), part="sn74lvc3g17", unit=1)
r214 = two("R214", "100k", "r100k_0603", (205.74, YB), "u")
stub(r214["2"], "3V3P", "u")
to_ground("C201", "100n", "c100n_0603", (213.36, YB))
path(r["2"], (218.44, YB), g["1"], dots=[(205.74, YB), (213.36, YB)])
s.local("BUTTON_RC", (218.44, YB))
r = two("R215", "200", "r200r_0603", (279.4, YB), "r")
path(g["7"], (264.16, YB), r["1"])
s.local("BUTTON_SH", (264.16, YB))
s.wire(r["2"], (292.1, YB))
label("BUTTON_N", (292.1, YB), "r")

# U203's spare gates and its supply
s.note("U203's spare gates, inputs on GNDP; its supply.", (312.42, 35.56))
g2 = s.part("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (340.36, 55.88), part="sn74lvc3g17", unit=2)
g3 = s.part("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (340.36, 73.66), part="sn74lvc3g17", unit=3)
s.no_connect(g2["2"])
s.no_connect(g3["5"])
path(g2["6"], (320.04, g2["6"][1]), (320.04, 78.74), dots=[(320.04, g3["3"][1])])
s.wire((320.04, g3["3"][1]), g3["3"])
label("GNDP", (320.04, 78.74), "d")
g4 = s.part("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (375.92, 66.04), part="sn74lvc3g17", unit=4)
vcc, gnd = g4["8"], g4["4"]
path(vcc, (vcc[0], 45.72), dots=[(vcc[0], 50.8)])
label("3V3P", (vcc[0], 45.72), "u")
path((vcc[0], 50.8), (363.22, 50.8))
to_ground("C203", "100n", "c100n_0603", (363.22, 50.8))
path(gnd, (gnd[0], 83.82))
label("GNDP", (gnd[0], 83.82), "d")

# ------------------------------------------------------------------------------------------- indicators
s.note("Indicators: green, amber, red, 1.3-7.8 mA each.\nLED_GREEN rests low through R205.", (170.18, 101.6))
rows = (("LED_AMBER", "D203", "R206", "KT-0603Y", "kt0603y"),
        ("LED_RED", "D204", "R207", "KT-0603R", "kt0603r"),
        ("LED_GREEN", "D202", "R204", "KT-0603YG", "kt0603yg"))
for i, (net, ref, rr, mpn, key) in enumerate(rows):
    y = round(116.84 + 15.24 * i, 2)
    r = two(rr, "470", "r470r_0603", (187.96, y), "r")
    path((177.8, y), r["1"], dots=[(182.88, y)] if net == "LED_GREEN" else [])
    label(net, (177.8, y), "l")
    led = s.part("Device:LED", ref, mpn, (219.71, y), rot=180, part=key)
    assert led["2"] == (215.9, y) and led["1"] == (223.52, y), (led["1"], led["2"])
    path(r["2"], (198.12, y), led["2"])
    s.local(f"{net}_A", (198.12, y))
    stub(led["1"], "GNDP", "d")
to_ground("R205", "10k", "r10k_0603", (182.88, 147.32))

# ------------------------------------------------------------------------------------------- fan
s.note("Fan: Q201 switches the fan's return. FAN is pulled up from 3V3P\nthrough D206 and R209, so the fan runs "
       "without the Nucleo.", (250.19, 101.6))
YF = 149.86
r209 = two("R209", "10k", "r10k_0603", (264.16, 142.24))
d = s.part("Diode:BAS21", "D206", "BAS116", (264.16, 133.35), rot=90, part="bas116")
assert d["1"] == (264.16, 129.54) and d["3"] == (264.16, 137.16), (d["1"], d["3"])
s.no_connect(d["2"])
stub(d["1"], "3V3P", "u", 5.08)
path(d["3"], (264.16, 139.7), r209["1"])
s.local("FAN_PU", (264.16, 139.7))
r208 = two("R208", "10k", "r10k_0603", (271.78, YF), "r")
path((256.54, YF), r208["1"], dots=[r209["2"]])
label("FAN", (256.54, YF), "l")
q = s.part("Transistor_FET:AO3400A", "Q201", "AO3416", (297.18, YF), part="ao3416")
path(r208["2"], (281.94, YF), q["1"])
s.local("FAN_G", (281.94, YF))
stub(q["2"], "GNDP", "d")
d = s.part("Device:D", "D205", "PMEG6020ER", (312.42, 130.81), rot=270, part="pmeg6020er")
assert d["1"] == (312.42, 127.0) and d["2"] == (312.42, 134.62), (d["1"], d["2"])
j = s.part("Connector_Generic:Conn_01x02", "J201", "FAN", (342.9, 132.08), part="b2b_xh")
assert j["1"] == (337.82, 132.08) and j["2"] == (337.82, 134.62), (j["1"], j["2"])
path(q["3"], (299.72, 134.62), (302.26, 134.62), j["2"], dots=[d["2"]])
s.local("FAN_D", (302.26, 134.62))
path(d["1"], (312.42, 121.92), (332.74, 121.92), (332.74, 132.08), j["1"], dots=[(320.04, 121.92)])
stub((320.04, 121.92), "10V", "u", 5.08)

# ------------------------------------------------------------------------------------------- thermostat
s.note("Thermostat: U202 trips at 60.5 °C (57.5-63.5 °C), 10 °C hysteresis.\nThe Nucleo reads FAN_TEMP; "
       "R211 pulls it to NUC_3V3, not 3V3P.", (170.18, 177.8))
XT, YT = 233.68, 215.9
t = s.part("upsu:TMP709", "U202", "TMP709", (XT, YT), part="tmp709")
YV = YT - 15.24
set_, hyst, vcc, gnd, ot = t["1"], t["4"], t["5"], t["2"], t["3"]
path((195.58, YV), (vcc[0], YV), vcc, dots=[(210.82, YV), (220.98, YV)])
stub((210.82, YV), "3V3P", "u", 5.08)
path(hyst, (220.98, hyst[1]), (220.98, YV))      # crosses SET's wire: HYST goes up to VCC, SET down to GNDP
c = two("C202", "100n", "c100n_0603", (195.58, YV))
stub(c["2"], "GNDP", "d")
r = two("R210", "44.2k", "r44k2_01_0603", (205.74, set_[1]))
stub(r["2"], "GNDP", "d")
path(set_, (213.36, set_[1]), r["1"])
s.local("TSET", (213.36, set_[1]))
stub(gnd, "GNDP", "d")
r = two("R211", "10k", "r10k_0603", (251.46, ot[1]), "u")
stub(r["2"], "NUC_3V3", "u")
path(ot, (261.62, ot[1]), dots=[r["1"]])
label("FAN_TEMP", (261.62, ot[1]), "r")

# ------------------------------------------------------------------------------------------- test jumper
s.note("Saturation test jumper (design 4.4): J202 joins 3V3P to TEST_J,\nwhich sets TEST_FITTED (2.93 V at least) "
       "and lights D207.\nThe Nucleo reads it through R216, 1M: driving PA4 high gives only 0.34 V.", (25.4, 177.8))
j = s.part("Connector_Generic:Conn_01x02", "J202", "TEST", (38.1, 203.2), mirror="y", part="hdr_1x2")
assert j["1"] == (43.18, 203.2) and j["2"] == (43.18, 205.74), (j["1"], j["2"])
path(j["1"], (45.72, 203.2), (45.72, 195.58))
label("3V3P", (45.72, 195.58), "u")
r213 = two("R213", "470", "r470r_0603", (60.96, 205.74))
r212 = two("R212", "10k", "r10k_0603", (71.12, 205.74), "r")
path(j["2"], (48.26, 205.74), r212["1"], dots=[r213["1"]])
s.local("TEST_J", (48.26, 205.74))
r216 = two("R216", "1M", "r1m_0603", (86.36, 205.74))
path(r212["2"], (93.98, 205.74), dots=[r216["1"]])
label("TEST_FITTED", (93.98, 205.74), "r")
s.wire(r216["2"], (86.36, 218.44))
s.local("TEST_FITTED_IN", (86.36, 218.44), rot=270)
led = s.part("Device:LED", "D207", "KT-0603R", (60.96, 222.25), rot=90, part="kt0603r")
assert led["2"] == (60.96, 218.44) and led["1"] == (60.96, 226.06), (led["1"], led["2"])
path(r213["2"], (60.96, 215.9), led["2"])
s.local("TEST_J_A", (60.96, 215.9))
stub(led["1"], "GNDP", "d")

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["3V3P", "GNDP", "10V", "NUC_3V3", "RUN_SET", "RUN_OFF", "RUN", "TEST_PULSE", "TRIP_PWM_P", "HK_OFF",
               "BOOT0_P", "BUTTON_N", "TEST_FITTED", "FAN", "FAN_TEMP", "SDA", "SCL"]
s.note("Test points. The commands sit beside 3V3P, so each can be jumpered with the Nucleo out (design 7.1).",
       (25.4, 248.92))
for i, net in enumerate(TEST_POINTS):
    tp(net, (30.48 + 12.7 * i, 261.62))

s.save(ROOT / "hardware" / "channel" / "primary.kicad_sch")

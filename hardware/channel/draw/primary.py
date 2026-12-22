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

s = sheet.Sheet("Primary controller: Nucleo-G431KB, button, indicators, fan, test jumper", paper="A3")
flags = iter(range(1, 20))
tps = iter(range(201, 260))

SHAPES = {"TX_P": "input", "RX_P": "output", "SDA": "bidirectional", "SCL": "output", "TRIP_PWM_P": "output",
          "BOOT0_P": "output", "RUN_SET": "output", "RUN_OFF": "output", "TEST_PULSE": "output", "RUN": "input",
          "BUTTON_N": "output", "TEST_FITTED": "output", "HK_OFF": "output"}
GLOBAL = {"3V3P", "GNDP", "10V"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}
SUPPLIES = GLOBAL | {"NUC_3V3", "NUC_VIN"}


def label(net, at, d):
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    elif net in GLOBAL:
        s.power(net, at, rot=ROT[d])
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


def place(lib, ref, value, at, key, nets, rot=0, mirror=None, length=2.54, local_length=None, lengths=None, unit=1):
    """Each pin in nets runs a short wire away from the body to its net's label; None: unconnected. local_length:
    a longer wire to a local label, clear of a port's text on the pin beside it. lengths: a wire's length by pin."""
    p = s.part(lib, ref, value, at, rot=rot, mirror=mirror, part=key, unit=unit)
    where = {pin: p[pin] for pin in nets}
    xs, ys = [c[0] for c in where.values()], [c[1] for c in where.values()]
    done = set()
    for pin, net in nets.items():
        c = where[pin]
        if c in done:
            continue
        done.add(c)
        edges = [e for e, on in (("l", c[0] == min(xs)), ("r", c[0] == max(xs)), ("u", c[1] == min(ys)),
                                 ("d", c[1] == max(ys))) if on]
        d = side(c, at) if len(edges) != 1 else edges[0]
        if net is None:
            s.no_connect(c)
        elif d in "ud" and net not in SUPPLIES:
            bent(c, net, d, at)
        else:
            far = local_length if local_length and net not in SHAPES and net not in GLOBAL else length
            stub(c, net, d, (lengths or {}).get(pin, far))
    return p


def passives(x, y, items, step=10.16):
    """Two-pin parts across a column at x, one under another from y: (ref, value, key, left net, right net)."""
    for i, (ref, value, key, a, b) in enumerate(items):
        lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
        place(lib, ref, value, (x, round(y + step * i, 2)), key, {"1": a, "2": b}, rot=90)


def led(ref, mpn, key, at, anode):
    """An LED from anode (pin 2) to GNDP (pin 1, K), drawn left to right."""
    place("Device:LED", ref, mpn, at, key, {"2": anode, "1": "GNDP"}, rot=180, lengths={"1": 15.24})


def flag(net, at):
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG02{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Primary controller (design 4.7): a NUCLEO-G431KB on the input side, from 10V. Every net that leaves is a "
       "port, or one of the input side's rails 3V3P, GNDP and 10V. Sums in primary.py.", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- supply
s.note("VIN from 10V through D201, a BAS116:\n8.47 V at least at 150 mA (7-12 V).\nReversed it leaks 80 nA at most.",
       (25.4, 35.56))
place("Diode:BAS21", "D201", "BAS116", (43.18, 55.88), "bas116", {"1": "10V", "3": "NUC_VIN", "2": None})
for i, net in enumerate(("3V3P", "GNDP", "10V", "NUC_VIN")):
    flag(net, (27.94 + 15.24 * i, 71.12))

s.note("I²C pull-ups to the Nucleo's own 3.3 V\n(Ruling AW), not to 3V3P.", (93.98, 35.56))
passives(104.14, 55.88, [("R201", "4.7k", "r4k7_0603", "SDA", "NUC_3V3"),
                         ("R202", "4.7k", "r4k7_0603", "SCL", "NUC_3V3")])

s.note("Button: 1k, 100 nF and 100k: in 0.1 ms, out 5.1-11.5 ms.\nU203 (Schmitt) and R215 give BUTTON_N fast "
       "edges.", (154.94, 35.56))
place("Switch:SW_Push", "SW201", "TS665CJ", (167.64, 55.88), "ts665cj", {"1": "BUTTON_SW", "2": "GNDP"})
passives(210.82, 55.88, [("R203", "1k", "r1k_0603", "BUTTON_SW", "BUTTON_RC"),
                         ("C201", "100n", "c100n_0603", "BUTTON_RC", "GNDP"),
                         ("R214", "100k", "r100k_0603", "BUTTON_RC", "3V3P")])
place("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (160.02, 93.98), "sn74lvc3g17", {"1": "BUTTON_RC", "7": "BUTTON_SH"})
passives(210.82, 93.98, [("R215", "200", "r200r_0603", "BUTTON_SH", "BUTTON_N")])
s.note("U203's spare gates, inputs on GNDP; its supply.", (337.82, 35.56))
place("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (350.52, 55.88), "sn74lvc3g17", {"6": "GNDP", "2": None}, unit=2)
place("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (350.52, 76.2), "sn74lvc3g17", {"3": "GNDP", "5": None}, unit=3)
place("74xGxx:74LVC3G17", "U203", "SN74LVC3G17", (388.62, 63.5), "sn74lvc3g17", {"8": "3V3P", "4": "GNDP"}, unit=4)
passives(388.62, 93.98, [("C203", "100n", "c100n_0603", "3V3P", "GNDP")])

s.note("Indicators: green, amber, red, 1.3-7.8 mA each.\nLED_GREEN rests low through R205.", (238.76, 35.56))
for i, (net, ref, r, mpn, key) in enumerate((("LED_GREEN", "D202", "R204", "KT-0603YG", "kt0603yg"),
                                             ("LED_AMBER", "D203", "R206", "KT-0603Y", "kt0603y"),
                                             ("LED_RED", "D204", "R207", "KT-0603R", "kt0603r"))):
    y = 55.88 + 12.7 * i
    passives(248.92, y, [(r, "470", "r470r_0603", net, f"{net}_A")])
    led(ref, mpn, key, (297.18, y), f"{net}_A")
passives(248.92, 93.98, [("R205", "10k", "r10k_0603", "LED_GREEN", "GNDP")])

# ------------------------------------------------------------------------------------------- the Nucleo
s.note("NUCLEO-G431KB: every pin as pins.csv gives it; the unused header pins are not connected.", (25.4, 114.3))
NUCLEO = {"CN3-1": "NUC_VIN", "CN3-2": "GNDP", "CN3-3": None, "CN3-4": None, "CN3-5": None, "CN3-6": "FAN_TEMP",
          "CN3-7": None, "CN3-8": None, "CN3-9": "TEST_FITTED", "CN3-10": None, "CN3-11": "BUTTON_N",
          "CN3-12": "TRIP_PWM_P", "CN3-13": None, "CN3-14": "NUC_3V3", "CN3-15": "LED_GREEN",
          "CN4-1": "RX_P", "CN4-2": "TX_P", "CN4-3": None, "CN4-4": "GNDP", "CN4-5": "RUN_OFF", "CN4-6": "HK_OFF",
          "CN4-7": "SDA", "CN4-8": "SCL", "CN4-9": "RUN_SET", "CN4-10": "BOOT0_P", "CN4-11": "LED_AMBER",
          "CN4-12": "FAN", "CN4-13": "LED_RED", "CN4-14": "TEST_PULSE", "CN4-15": "RUN"}
place("upsu:NUCLEO-G431KB", "U201", "NUCLEO-G431KB", (78.74, 167.64), "nucleo_g431kb", NUCLEO, local_length=12.7)

# ------------------------------------------------------------------------------------------- fan
s.note("Fan: Q201 switches the fan's return. FAN is pulled up from 3V3P\nthrough D206 and R209, so the fan runs "
       "without the Nucleo.", (162.56, 114.3))
place("Connector_Generic:Conn_01x02", "J201", "FAN", (175.26, 137.16), "b2b_xh", {"1": "10V", "2": "FAN_D"},
      mirror="y", lengths={"1": 12.7})
place("Device:D", "D205", "PMEG6020ER", (200.66, 137.16), "pmeg6020er", {"1": "10V", "2": "FAN_D"}, rot=90)
place("Transistor_FET:AO3400A", "Q201", "AO3416", (228.6, 137.16), "ao3416",
      {"1": "FAN_G", "2": "GNDP", "3": "FAN_D"})
passives(175.26, 160.02, [("R208", "10k", "r10k_0603", "FAN", "FAN_G"), ("R209", "10k", "r10k_0603", "FAN_PU", "FAN")])
place("Diode:BAS21", "D206", "BAS116", (213.36, 170.18), "bas116", {"1": "3V3P", "3": "FAN_PU", "2": None})

# ------------------------------------------------------------------------------------------- thermostat
s.note("Thermostat: U202 trips at 60.5 °C (57.5-63.5 °C), 10 °C hysteresis.\nThe Nucleo reads FAN_TEMP; "
       "R211 pulls it to NUC_3V3, not 3V3P.", (269.24, 114.3))
place("upsu:TMP709", "U202", "TMP709", (289.56, 142.24), "tmp709",
      {"5": "3V3P", "2": "GNDP", "1": "TSET", "4": "3V3P", "3": "FAN_TEMP"})
passives(337.82, 132.08, [("R210", "44.2k", "r44k2_01_0603", "TSET", "GNDP"),
                          ("R211", "10k", "r10k_0603", "FAN_TEMP", "NUC_3V3"),
                          ("C202", "100n", "c100n_0603", "3V3P", "GNDP")])

# ------------------------------------------------------------------------------------------- test jumper
s.note("Saturation test jumper (design 4.4): J202 joins 3V3P to TEST_J,\nwhich sets TEST_FITTED (2.93 V at least) "
       "and lights D207.", (162.56, 193.04))
place("Connector_Generic:Conn_01x02", "J202", "TEST", (175.26, 215.9), "hdr_1x2", {"1": "3V3P", "2": "TEST_J"},
      mirror="y", lengths={"1": 12.7})
passives(203.2, 210.82, [("R212", "10k", "r10k_0603", "TEST_J", "TEST_FITTED"),
                         ("R213", "470", "r470r_0603", "TEST_J", "TEST_J_A")])
led("D207", "KT-0603R", "kt0603r", (246.38, 220.98), "TEST_J_A")

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["3V3P", "GNDP", "10V", "NUC_3V3", "RUN_SET", "RUN_OFF", "RUN", "TEST_PULSE", "TRIP_PWM_P", "HK_OFF",
               "BOOT0_P", "BUTTON_N", "TEST_FITTED", "FAN", "FAN_TEMP", "SDA", "SCL"]
s.note("Test points. The commands sit beside 3V3P, so each can be jumpered with the Nucleo out (design 7.1).",
       (25.4, 248.92))
for i, net in enumerate(TEST_POINTS):
    tp(net, (30.48 + 12.7 * i, 261.62))

s.save(ROOT / "hardware" / "channel" / "primary.kicad_sch")

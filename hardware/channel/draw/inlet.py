# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/inlet.kicad_sch: the module's input-side connector and the circuits beside it (module
design, sections 4 and 5): the 3V3P regulator, the 10 V reservoir, the button's buffer and the test jumper. Run with
the project's Python; tests in tests/test_hw_inlet.py.

    .venv/bin/python hardware/channel/draw/inlet.py

Connector: J101, wired from connectors.csv, a 2 x 13 pin header, HCTL PZ254-2-13-Z-8.5 (drawing PZ254-2-N-Z-8.5-XX
    rev A): 3.0 A a pin, 20 mOhm at most, 1000 V. Its plastic is 2.5 ±0.15 mm high and its mating pins 6.0 ±0.25 mm
    long; the tails are 3.0 ±0.25 mm. The plastic sits against the module's underside, pins down; in an 8.5 ±0.15 mm
    socket the boards are 11.0 ±0.3 mm apart. The tails stand 1.4 mm out of the top of a 1.6 mm board.
    VIN goes from J101 straight to the flyback's ceramics (flyback sheet). BUTTON and TEST_FITTED_IN end on this
    sheet; every other signal goes on to the channel.

3V3P: TPS70933 (TI SBVS186G) from 10 V, enabled from 10 V alone, as on the input sheet before
    EN must stay below 6.5 V (p. 4): R112 = R113 = 100k gives 10.3 * 1.13 * 101/(99 + 101) = 5.9 V at most and
    9.7 * 99/(99 + 101) = 4.8 V at least, above 0.9 V (p. 6). So 10V may reach 6.5 * 200/101 = 12.9 V, and EN's
    absolute maximum, 7 V (p. 4), is met at 13.9 V: the limit for whatever protects 10V on the base or carrier.
    Output C114 = 4.7 µF X7R, 50 V, 1206, linear.py's: 1.5 to 47 µF effective is needed (section 8.1.1, p. 15), and it
    alone leaves 3.23 µF at least. FH publishes no DC-bias curve: an equivalent Samsung part's typical one, less 10
    points, with 10% tolerance and 15% for temperature (hw_common.ceramic). C319 and C320 (trips_input sheet) are on
    the same rail.
    No power-good output. Load: at most 47 mA, from 212.1 °C/W (DBV, p. 5) and TJ 125 °C, with 55 °C around it:
    (125 - 55) / 212.1 / (10.3 - 3.3 V) = 47 mA.

10 V supervisor (protection gaps design, section 5.2): U106 (TPS3809K33, TI SLVS228D) makes V10_OK, into the RUN latch's
    clear on the trips_input sheet. Its supply is 10V through R122 = 5.76k over R123 = 3.4k (0.1%, 25 ppm/K), so its
    threshold, 2.87-2.99 V, is 7.71-8.23 V on 10V, with its own 25 µA at most (p. 6) in R122: over the 6.13 V at which
    the MOSFET is still driven fully, and under 9.7 V. The 0.2 V more that its delay is given for is 8.77 V. Its supply is
    3.54-3.84 V with 10V in its range (6 V recommended, 6.5 V at most, p. 5). RESET is defined from 1.1 V, 3.12 V on 10V,
    under the gate driver's lockout, 3.45 V at the least. C122 = 100 nF is its bypass (p. 4) and, with the divider's
    2.14k, a filter of 0.15-0.27 ms: 10V falling by the module's own load, up to about 0.15 A (a budget), out of its own
    capacitors (their least by typical bias curves), clears RUN over 6.13 V. V10_OK follows U106's
    supply, so it is up to 0.6 V over 3V3P; U327's input takes 5.5 V whatever its supply.
    Sums in tests/test_hw_supplies.py.

10 V reservoir: C118 = 47 µF hybrid (Panasonic EEHZC1H470P, ±20%) and C119 = 10 µF 50 V 1210 ceramic, the flyback
    sheet's; the 10 V converter's output keeps its own. 3V3P's start draws on them, whatever the base's 10 V does: the
    capacitors on 3V3P, 35.3 µF at most, take 120 µC at 3.4 V, and VCLK's (housekeeping sheet), 19.4 µF at most, 66 µC if
    both start at once: a dip of 4.94 V in 37.6 µF (47 µF at -20%), so 10V holds 4.76 V against the 3.64 V that VCLK's
    supervisor needs. It passes U106's threshold on the way, when RUN is clear in any case.

Button: the switch, its 1k and its 100 nF are on the carrier or the base, and BUTTON is the debounced line. R114 = 100k
    pulls it to 3V3P. U105 (SN74LVC3G17, Schmitt buffer, on 3V3P with C120) makes BUTTON_SH from it, and R115 +
    R119 = 2 x 100 Ohm take that to BUTTON_N (U313 on the trips_input sheet).
    BUTTON open: 3.234 V - 5 µA (II, SCES470F p. 5) x 101.7k = 2.73 V, above VT+, 2.08 V at most at 3.366 V.
    BUTTON_N's edge: U105's output is 29 Ohm at most (VOH 2.3 V at -24 mA, VCC 3 V), with the two at most 232 Ohm; into
    50 pF (U313, tracks, a test point) 10-90% takes 25.5 ns, 9.9 ns/V over 2.59 V, inside the SN74LVC1G11's 10 ns/V
    (SCES487J p. 5). No capacitor on BUTTON_N. The spare gate's input (3) is on GNDP.
    A controller powered alone meets U105's input on BUTTON, which takes 6.5 V with VCC at 0 and passes 10 µA at most
    (Ioff, SCES470F pp. 4-5), and R114, 100k into 3V3P.

MID watcher (protection gaps design, section 6): the optocoupler on the link sheet pulls MID_OVER_N low while MID is over
    the watcher's level, and MID_OK, from here to the RUN latch's clear, follows it. R120 = 100k holds MID_OVER_N high if
    the optocoupler's output is open. R121 = 10k and C121 = 100 pF (1% C0G) are the filter, 1 µs, so that a spike at a
    switching edge cannot clear RUN. U105's second gate, a Schmitt input, takes out the slow or uneven edge that the slow
    shunt reference gives. From 3V3P to its lowest falling threshold, 0.84 V (SCES470F p. 5), the filter takes 2.2 µs at
    the most. A low on MID_OK lasts far longer than the latch's clearing needs. Sums in tests/test_hw_watcher.py.

Test jumper (channel design 4.4): J103 joins 3V3P to TEST_J. R116 = 2.2k drives TEST_FITTED against R314 (22k to GNDP,
    trips_input sheet), whose five readers leak 10.15 µA at most into it: 3.234 x 21.64 / (21.64 + 2.24) = 2.93 V, less
    10.15 µA x 2.03k = 0.02 V: 2.91 V, above the LVC inputs' 2.0 V. R117 = 470 Ohm and
    D104 (red) light the warning: (3.37 - 1.8) / 462 = 3.4 mA at most. With the jumper out TEST_J floats and
    TEST_FITTED rests low.
    The controller reads the jumper on TEST_FITTED_IN through R118 = 1 MOhm (Ruling BH), so firmware cannot select the
    test mode: the pin driven to 3.6 V and the readers' 10.15 µA lift TEST_FITTED against R314 only to 0.08 + 0.22 =
    0.30 V, under the 0.8 V VIL of U306-U308, U315 and U318. (With R314 = 100k the readers alone could hold it at 1.03 V.)
    Fitted, 150 nA of leakage through R118 leaves the pin at 2.91 - 0.15 = 2.76 V, above 0.7 VDD (2.52 V at 3.6 V);
    with R116 = 10k against 22k it would read 1.98 V.

References: U103, C113, C114, R112 and R113 keep the numbers they had on the input sheet. The rest are new here; a part
    that comes from the primary sheet has its old reference beside it below.

Loads: 3V3P: 3.4 mA and 0.33 mA while the test jumper is fitted, 34 µA in R114 while the button is pressed and in R120 while
    MID is over the watcher's level, U105 10 µA at most. 10V: U103 and R112, R113 (50 µA), R122 and R123 (1.13 mA).
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import connectors  # noqa: E402
import sheet  # noqa: E402

s = sheet.Sheet("Inlet: the module's input-side connector", paper="A3")
flags = iter(range(1, 10))
tps = iter(range(101, 112))

# Ports, as this sheet sees them: what J101 receives goes out to the channel
SHAPES = {"TX_P": "input", "RX_P": "output", "TRIP_PWM_P": "output", "BOOT0_P": "output", "RUN_SET": "output",
          "RUN_OFF": "output", "TEST_PULSE": "output", "RUN": "input", "HK_OFF": "output", "BUTTON_N": "output",
          "TEST_FITTED": "output", "MID_OVER_N": "input", "MID_OK": "output", "V10_OK": "output"}
GLOBAL = {"VIN", "3V3P", "GNDP", "10V"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    """A port for a net that goes on to the channel, a global label for the input side's rails, a local label
    otherwise; its text runs in direction d."""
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
    s.part("power:PWR_FLAG", f"#FLG01{next(flags):02d}", "PWR_FLAG", at)


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Inlet (module design 4, 5): J101 and the circuits beside it, all on the input side. Sums in inlet.py.",
       (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- the connector
s.note("J101: every pin as connectors.csv gives it; pins down,\nodd pins one row and even pins the other.\n"
       "9, 10 and 13 are spare: not connected.", (25.4, 33.02))
j = s.part("Connector_Generic:Conn_02x13_Odd_Even", "J101", "INLET", (71.12, 71.12), part="hdr_2x13")
for pin in connectors.read():
    if pin.connector != "inlet":
        continue
    at = j[str(pin.pin)]
    if pin.direction == "spare":
        s.no_connect(at)
    else:
        inside = pin.signal not in SHAPES and pin.signal not in GLOBAL      # a longer wire, clear of its neighbours' text
        stub(at, pin.signal, "l" if pin.pin % 2 else "r", 22.86 if inside else 7.62)

# ------------------------------------------------------------------------------------------- 10 V reservoir
s.note("10 V reservoir: 3V3P's start draws on it.\nThe flags drive 10V and GNDP for the whole module.", (287.02, 35.56))
Y10 = 60.96
c = s.part("Device:C_Polarized", "C118", "47u", (309.88, Y10 + 3.81), part="eehzc1h470p")
assert c["1"] == (309.88, Y10), c["1"]
stub(c["2"], "GNDP", "d")
to_ground("C119", "10u", "c10u_1210", (325.12, Y10))
path((294.64, Y10), (340.36, Y10), dots=[(302.26, Y10), (309.88, Y10), (325.12, Y10)])
label("10V", (294.64, Y10), "l")
flag((302.26, Y10))
label("10V", (340.36, Y10), "r")
path((355.6, Y10), (355.6, 66.04))
flag((355.6, Y10))
label("GNDP", (355.6, 66.04), "d")

# ------------------------------------------------------------------------------------------- 3V3P
s.note("3V3P, from 10 V alone. No power-good output. Load it with at most 47 mA.\nAt 55 °C around U103: "
       "(125 - 55 °C) / 212 °C/W / (10.3 - 3.3 V) = 47 mA.", (149.86, 35.56))
ldo = s.part("upsu:TPS70933", "U103", "TPS70933", (208.28, 60.96), part="tps70933")
Y_IN, Y_OUT, Y_G = ldo["IN"][1], ldo["OUT"][1], 81.28
path((165.1, Y_IN), ldo["IN"], dots=[(172.72, Y_IN), (182.88, Y_IN)])
label("10V", (165.1, Y_IN), "l")
c_in = two("C113", "1u", "c1u_0603", (172.72, Y_IN))
r_en = two("R112", "100k", "r100k_0603", (182.88, Y_IN))
r_low = two("R113", "100k", "r100k_0603", mv(r_en["2"], 0, 2.54))
path(r_en["2"], r_low["1"])
path(r_en["2"], (193.04, r_en["2"][1]), (193.04, ldo["EN"][1]), ldo["EN"], dots=[r_en["2"]])
path(ldo["OUT"], (238.76, Y_OUT), dots=[(228.6, Y_OUT)])
label("3V3P", (238.76, Y_OUT), "r")
c_out = two("C114", "4u7", "c4u7_1206", (228.6, Y_OUT))
for p in (c_in["2"], r_low["2"], ldo["GND"], c_out["2"]):
    s.wire(p, (p[0], Y_G))
path((165.1, Y_G), (228.6, Y_G), dots=[(172.72, Y_G), (182.88, Y_G), (ldo["GND"][0], Y_G)])
label("GNDP", (165.1, Y_G), "l")
s.no_connect(ldo["NC"])

# ------------------------------------------------------------------------------------------- button
s.note("Button: BUTTON is debounced on the base. R114 holds it released if its pin is open;\nU105 (Schmitt), R115 and "
       "R119 give BUTTON_N fast edges whatever the base sends.", (149.86, 109.22))
YB = 142.24
r114 = two("R114", "100k", "r100k_0603", (175.26, YB), "u")                         # was R214
stub(r114["2"], "3V3P", "u")
g = s.part("74xGxx:74LVC3G17", "U105", "SN74LVC3G17", (200.66, YB), part="sn74lvc3g17", unit=1)      # was U203
path((165.1, YB), g["1"], dots=[r114["1"]])
label("BUTTON", (165.1, YB), "l")
r115 = two("R115", "100", "r100r_0603", (228.6, YB), "r")                           # was R215
r119 = two("R119", "100", "r100r_0603", (241.3, YB), "r")
path(g["7"], (215.9, YB), r115["1"])
s.local("BUTTON_SH", (215.9, YB))
s.wire(r115["2"], r119["1"])
s.wire(r119["2"], (256.54, YB))
label("BUTTON_N", (256.54, YB), "r")

s.note("U105's spare gate, its input on GNDP; its supply.", (287.02, 109.22))
g3 = s.part("74xGxx:74LVC3G17", "U105", "SN74LVC3G17", (314.96, 147.32), part="sn74lvc3g17", unit=3)
s.no_connect(g3["5"])
path(g3["3"], (294.64, g3["3"][1]), (294.64, 152.4))
label("GNDP", (294.64, 152.4), "d")
g4 = s.part("74xGxx:74LVC3G17", "U105", "SN74LVC3G17", (350.52, 139.7), part="sn74lvc3g17", unit=4)
vcc, gnd = g4["8"], g4["4"]
path(vcc, (vcc[0], 119.38), dots=[(vcc[0], 124.46)])
label("3V3P", (vcc[0], 119.38), "u")
path((vcc[0], 124.46), (337.82, 124.46))
to_ground("C120", "100n", "c100n_0603", (337.82, 124.46))                           # was C203
path(gnd, (gnd[0], 157.48))
label("GNDP", (gnd[0], 157.48), "d")

# ------------------------------------------------------------------------------------------- test jumper
s.note("Saturation test jumper (channel design 4.4): J103 joins 3V3P to TEST_J, which sets\nTEST_FITTED (2.91 V at "
       "least) and lights D104. The controller reads it through R118, 1M:\ndriving its pin high gives only 0.30 V.",
       (149.86, 182.88))
YJ = 210.82
jt = s.part("Connector_Generic:Conn_01x02", "J103", "TEST", (162.56, YJ), mirror="y", part="hdr_1x2")       # was J202
assert jt["1"] == (167.64, YJ) and jt["2"] == mv((167.64, YJ), 0, 2.54), (jt["1"], jt["2"])
YT = jt["2"][1]
path(jt["1"], (170.18, YJ), (170.18, YJ - 7.62))
label("3V3P", (170.18, YJ - 7.62), "u")
r117 = two("R117", "470", "r470r_0603", (185.42, YT))                               # was R213
r116 = two("R116", "2.2k", "r2k2_0603", (195.58, YT), "r")                           # was R212
path(jt["2"], (172.72, YT), r116["1"], dots=[r117["1"]])
s.local("TEST_J", (172.72, YT))
r118 = two("R118", "1M", "r1m_0603", (210.82, YT))                                  # was R216
path(r116["2"], (218.44, YT), dots=[r118["1"]])
label("TEST_FITTED", (218.44, YT), "r")
stub(r118["2"], "TEST_FITTED_IN", "d", 5.08)
led = s.part("Device:LED", "D104", "KT-0603R", mv((185.42, YT), 0, 16.51), rot=90, part="kt0603r")                 # was D207
assert led["2"] == mv((185.42, YT), 0, 12.7) and led["1"] == mv((185.42, YT), 0, 20.32), (led["1"], led["2"])
path(r117["2"], mv((185.42, YT), 0, 10.16), led["2"])
s.local("TEST_J_A", mv((185.42, YT), 0, 10.16))
stub(led["1"], "GNDP", "d")

# ------------------------------------------------------------------------------------------- the MID watcher's output
s.note("MID watcher (protection gaps design 6): MID_OVER_N, from the optocoupler on the link sheet, through 1 µs and\n"
       "a Schmitt buffer into the RUN latch's clear. R120: high if the optocoupler's output is open.", (274.32, 226.06))
YM = 251.46
path((309.88, YM), (326.39, YM), dots=[(317.5, YM)])
label("MID_OVER_N", (309.88, YM), "l")
r120 = two("R120", "100k", "r100k_0603", (317.5, YM), "u")
stub(r120["2"], "3V3P", "u")
r121 = two("R121", "10k", "r10k_0603", (326.39, YM), "r")
g2 = s.part("74xGxx:74LVC3G17", "U105", "SN74LVC3G17", (363.22, YM), part="sn74lvc3g17", unit=2)
path(r121["2"], g2["6"], dots=[(340.36, YM)])
to_ground("C121", "100p", "c100p_np0_0603", (340.36, YM))
path(g2["2"], (383.54, YM))
label("MID_OK", (383.54, YM), "r")

# ------------------------------------------------------------------------------------------- 10V's supervisor
s.note("10 V supervisor (protection gaps design 5.2): V10_OK clears RUN while 10V is under 7.71-8.23 V,\n"
       "and for 120-280 ms after. C122 holds U106's supply through ripple.", (25.4, 226.06))
YS = 251.46
path((40.64, YS), (53.34, YS))
label("10V", (40.64, YS), "l")
r122 = two("R122", "5.76k", "r5k76_01_0603", (53.34, YS), "r")
sup = s.part("Power_Supervisor:LM809", "U106", "TPS3809K33", (109.22, 261.62), part="tps3809k33")
path(r122["2"], (sup["VCC"][0], YS), sup["VCC"], dots=[(71.12, YS), (83.82, YS), (104.14, YS)])
s.local("V10_SENSE", (88.9, YS))
flag((104.14, YS))                          # the divider makes U106's supply
to_ground("R123", "3.4k", "r3k4_01_0603", (71.12, YS))
to_ground("C122", "100n", "c100n_0603", (83.82, YS))
stub(sup["GND"], "GNDP", "d")
stub(sup["~{RESET}"], "V10_OK", "r", 10.16)

# ------------------------------------------------------------------------------------------- test points
s.note("Test points for the nets that stay on the module.\nJ101's signals have theirs on the carrier.", (287.02, 182.88))
for i, net in enumerate(("3V3P", "BUTTON_N", "TEST_FITTED", "MID_OVER_N", "MID_OK", "V10_OK")):       # first three: TP201, 212, 213
    tp(net, (294.64 + 12.7 * i, 203.2))

s.save(ROOT / "hardware" / "channel" / "inlet.kicad_sch")

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws housekeeping.kicad_sch: the bridge driver and T2, and the isolated ±9.3 V, ±5 V and 3.3 V (design section 4.5).

    .venv/bin/python hardware/channel/draw/housekeeping.py

tests/test_hw_housekeeping.py checks every value below against its limit, with all tolerances at their worst;
tests/test_hw_housekeeping_rails.py simulates the raw rails. Resistors drift by their temperature coefficient over
65 K: 25 ppm/K for the 0.1% thin film, 200 ppm/K assumed for the 1% thick film.

VCLK: TPS70933 (TI SBVS186G) from 10V, for the input side's logic only (design section 12)
    3.267-3.333 V (±1%, p. 6). EN from 10V through R615 and R616, 100k each: 5.20 V at most on 10.3 V, below its
    6.5 V (p. 4); 1.68 V at least when 10V is at 3.4 V, the lowest at which the driver can still run (VOFF, SLUSBP4C
    p. 5), above its 0.9 V. Load at most 6.5 mA (tests/test_hw_housekeeping.py, vclk_load): dropout 0.65 V x
    6.5 / 50 = 0.08 V, so VCLK holds its range whenever the driver can run. C624 = 1 µF in, beside
    C605's 4.7 µF, and C625 = 4.7 µF and C630 = 10 µF (50 V X5R, 1210) out (2.2 µF each side, p. 6): 2.94 µF and
    10.87 µF at the least. C630 is for U609: a step on 10V charges VCLK at the regulator's current limit, 500 mA at the
    most, so VCLK rises at 21.7 µs/V or slower, and U609 gives RESET low during power-up only for 15 µs/V or slower
    (SLVS228D p. 6). At the most VCLK has 19.4 µF, inside the regulator's 47 µF (tests/test_hw_supplies.py). These are on
    the capacitors' typical bias curves less an allowance (hw_common.ceramic).

Oscillator: LTC6900 (Linear Technology 6900fa), changed from a Schmitt-trigger RC (design section 12)
    An SN74LVC1G14 at 3 V has VT+ 1.5-1.87 V and VT- 0.84-1.14 V (TI SCES218AA p. 7). Its period goes with
    ln((VCC - VT-) / (VCC - VT+) x VT+ / VT-), 0.700 to 1.147: ±24% from the thresholds alone, against ±10%.
    f = 10 MHz x 20k / (N x RSET) (p. 1), DIV open: N = 10. RSET is R601 + R618 + R619 = 22k + 1k +
    1k = 24k: 10 MHz x 20k / (10 x 24k) = 833 kHz. R601 1% and ±1.3% drift, the 1k parts 0.1% and 25 ppm/K:
    23.49k-24.51k. Error ±2.5% (I grade, -40 to 85 °C, p. 2) and 0.1 %/V x 0.33 V above
    the 3 V it is given at: 795.2-872.9 kHz, inside 765-935 kHz. RSET within 20k-200k (Note 2, p. 3).
    C601 = 100n on V+ and C602 = 1n (C0G, C622's part) on the open DIV pin (p. 5). The LTC1799 fits the same pads with RSET = 12k
    (parts.csv, alternative).

Toggle: SN74LVC1G74 (TI SCES794G) U602, D from /Q: Q is the clock halved. Q drives INA and /Q drives INB, with
    nothing between: each half cycle of the bridge is one clock period, exactly 50%, whatever the logic's thresholds.
    LTC6900 OUT 2.7 V and 0.3 V at 1 mA, V+ = 3 V (p. 3), against VIH 2.0 V and VIL 0.8 V (SCES794G p. 6). Q and /Q
    reach VCLK - 0.1 V and 0.1 V at 100 µA (p. 7), against VIN_H 2.3 V and VIN_L 1.0 V (UCC27524A SLUSBP4C p. 6).
    The delays' spread may make one half cycle up to 20 ns longer than the next: the driver's channels match within
    4 ns (SLUSBP4C p. 7), and Q and /Q each move 2.2-8.2 ns after the clock (SCES794G p. 7): 2 x 4 + 2 x 6 ns.

Stopped clock: U610, SN74LVC1G123 (TI SCES586E), retriggered by each rise of the clock on B (/A at GNDP); its Q
    presets U607, so EN falls at once if no rise comes within its window. R602 = 1k65 from Rext/Cext to VCLK and
    C622 = 1 nF NP0 from Cext to Rext/Cext (p. 12); Rext at least 1k (p. 5). The datasheet does not guarantee tw at
    1 nF (no minimum Cext, no note on accuracy): taken as K x R x C + B, K 1.0-1.2 and B 0-144 ns (Figure 5-6 shows
    K near 1.12 there, typical; the 28 pF figure leaves at most 144 ns above R x C, p. 7). R602 1% and ±1.3% drift,
    C622 5% and ±0.2%: 1.53-2.28 µs. Measure tw on the bench; R602 is the trim.
    Never cuts a pulse: 1.53 µs >= 1.2 x 1.26 µs, the longest clock period.
    A clock that stops just after a rise, on the fastest clock: the half cycle runs on from -V x T/2 until the window
    and the delays (13.2 + 7.9 + 23 ns: U610, U607's /PRE, the driver's EN) end it, with the 20 ns spread on top:
    10.3 V x (2.28 + 0.044 + 0.02 - 0.57 µs) = 18.2 µVs. A restart at once adds a half pulse (at most 51% of a
    period) with the spread: 24.4 µVs, inside 25.2 µVs less the spread, 24.99 µVs (a fault: rulings of the review).
    When the clock comes back, U610 is triggered by its first rise and EN rises at the next fall: a half pulse.
    While the supervisor holds U610's /CLR low, Q is low (p. 3), so EN is low; /CLR rising while the clock is high
    triggers it too. ICC while timing 0.37 mA, and at most 3.333 V / 1.63k = 2 mA in R602.

EN: U607, a second SN74LVC1G74, clocked by U608 (SN74LVC1G04) from the oscillator: D = HK_OFF, /Q to ENA and ENB.
    The toggle moves on the clock's rise and EN on its fall, halfway through the bridge's half cycle, where T2's flux
    is near zero: HK_OFF stops the bridge with no flux left and starts it with a half pulse, which centres the flux
    at once. /PRE is U610's Q. U609 (TPS3809K33, TI SLVS228D) holds U610's /CLR, and so /PRE and EN, low from VCLK =
    1.1 V until 120-280 ms after VCLK passes 2.87-2.99 V (pp. 5-6). HK_OFF open: R606 = 10k holds D low (pins.md: at
    most 100k; high, it takes 0.33 mA from the controller's pin), and the bridge runs. Unpowered, U607's output is off:
    R604 = 3.01k holds EN at 10.3 V x 3.01k / (3.01k + 50k) = 0.59 V, below VEN_L 0.95 V (p. 6). 50k is both ENx
    pull-ups together, each taken as 100k at the least: the D table gives none, the DGN table 200k typical, and the
    stronger the pull-up the higher EN sits. Powered, /Q gives 2.4 V or more at 3.333 / 3.01k = 1.1 mA, above VEN_H 2.3
    V. Each logic part has its own 100 nF on VCLK: C601, C603, C623 (U609, SLVS228D p. 4), C626, C627 and C628.

Driver: UCC27524A from 10V (9.7-10.3 V, inside 4.5-18 V, p. 4). C604 = 100n and C605 = 4.7 µF at VDD (p. 20).
    D package (SLUSBP4C p. 6): ROH 2.5-7.5 Ohm, ROL 0.15-1 Ohm at 10 mA.

T2: Würth 760301105, 1-6 the primary and 3-4 the secondary; 2-5 not connected (design section 12).
    R617 = 3.9 Ohm (1206, 0.25 W) from OUTA: it limits the start's current, when C606 and the rails are empty, and
    damps C606's ring with T2. The largest E12 value that keeps both raw rails at 7.5 V or more at the low corner,
    with R617 at its largest (1% and ±200 ppm/K: 3.99 Ohm), because the rectifier's gate driver runs from +9V3
    (tests/test_hw_housekeeping_rails.py; review ruling AB). C606 = 4.7 µF blocks DC in the primary; with 260 µH it
    resonates at 1 / (2 pi sqrt(260u x 4.23u)) = 4.8 kHz, far below the bridge's 397-437 kHz. Each half period puts the whole 10 V across the primary for one
    clock period: 10.3 V / 795.2 kHz = 12.95 µVs <= 0.6 x 25.2 µVs = 15.12 µVs (p. 1).
    tests/test_hw_housekeeping_events.py runs the stops and starts: the clock stalling, HK_OFF, power-up and dips.

Raw rails: a single secondary, with a bridge and two pumps (design section 12)
    D601-D604 (PMEG6020ER, 60 V) rectify both ends to +9V3 against COM. -9V3 comes from C607 and C608, one pump on
    each end of the winding, through D605-D608: both ends carry the same current, so the winding carries no DC.
    C609 and C610 = 10 µF, 50 V 1210: 6.3 µF at the least at 10.3 V. Every part on +9V3 and -9V3 is rated 20 V or more (14 V needed).
    tests/test_hw_housekeeping_rails.py gives the rails at each corner.

±5 V: LT3032-5 (3032ff rev F)
    ±4.85-5.15 V for 6 V <= |VIN| <= 20 V (p. 3). SHDN pins to their inputs: open, they turn the outputs off.
    C613 and C614 = 10n (C0G) from BYP to OUT, the most allowed and the lowest noise (p. 1, p. 15). C615 and C616 = 10 µF
    each: with a BYP capacitor 4.7 µF is needed (p. 17); 7.1 µF is the least at 5.25 V.
    R607-R610 are for the adjustable LT3032 on the same pads, and DNP: the -5's pins 2 and 8 may be tied to any
    point (p. 15), so no link is needed for either part. Fitted: VOUT = 1.22 x (1 + 46.4k / 15k) = 4.99 V (p. 16);
    with ADJ 1.184-1.256 V (p. 3), 0 to 100 nA into ADJ (p. 4) and 0.1% resistors: 4.83-5.17 V. R1 = 15k < 250k.

3.3 V: TPS560430X (TI SLVSE22B) from +9V3, EN tied to VIN (p. 3)
    Table 1, 1.1 MHz, 3.3 V (p. 15): L601 = 12 µH, 22 µF out (C620, C621 and C629, 3 x 10 µF 50 V 1210), RFBT 51.1k, RFBB
    22.1k. VOUT = 1.0 x (1 + 51.1 / 22.1) = 3.312 V. With VREF 0.985-1.015 V (p. 5), 50 nA at FB and 0.1% resistors:
    3.248-3.377 V, inside 3.201-3.399 V (±3%). 1% parts cannot: their ratio alone moves ±2%.
    The three leave 21.7 µF at the least at 3.4 V; two 22 µF 25 V 0805 parts, there before, left 18.4 µF. The least of
    each ceramic here takes 10% tolerance, 15% for temperature, and its typical DC-bias curve less an allowance, as no
    maker gives a limit for the bias (tests/hw_common.py: ceramic).
    L601 FNR4030S120MT: Isat 1.70 A, above the 1.4 A current limit (p. 6). C617 = 4.7 µF and C618 = 100n at VIN
    (2.2 µF and 0.1 µF, p. 19); C619 = 100n, 50 V for CB (0.1 µF, 16 V or more, p. 19).

Start-up: the raw rails rise first. The order of +5V and 3V3 after them is not guaranteed; 3V3 is probably first. The
TPS560430X starts above 4.0 V (UVLO, p. 5) and soft-starts in 1.8 ms typical (p. 6). +5V is slowed by C613, 10n on BYP:
about 15 ms typical. That figure is an inference from a sister part, the LT1761 (1761sff p. 15: 15 ms with 10n
and 10 µF); the LT3032's datasheet (3032ff) gives no start-up time, and neither gives a maximum. What a late +5V does
to the bleed's timer is on the flyback sheet.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Housekeeping: isolated ±9.3 V, ±5 V and 3.3 V through T2")
flags = iter(range(1, 20))


def gnd(at, rot=270):
    s.power("GNDP", at, rot=rot)


def com(at, rot=270):
    s.local("COM", at, rot=rot)


def flag(at):
    s.part("power:PWR_FLAG", f"#FLG06{next(flags):02d}", "PWR_FLAG", at)


def path(*points, dots=()):
    """A wire through the points, with a junction at each of dots."""
    s.wire(*points)
    for at in dots:
        s.junction(at)


def line(y, xs):
    """A horizontal wire through x positions, a junction at each inner one."""
    xs = sorted(xs)
    for a, b in zip(xs, xs[1:]):
        s.wire((a, y), (b, y))
    for x in xs[1:-1]:
        s.junction((x, y))


def column(x, ys):
    """A vertical wire through y positions, a junction at each inner one."""
    ys = sorted(ys)
    for a, b in zip(ys, ys[1:]):
        s.wire((x, a), (x, b))
    for y in ys[1:-1]:
        s.junction((x, y))


TOP = 40.64             # the logic's VCLK on the left, 10V over the driver
Y2 = 149.86             # the second row: VCLK's regulator, the supervisor and the sync flip-flop
RAIL = 114.3            # VCLK along the second row


def vclk(at, rot=0):
    s.local("VCLK", at, rot=rot)


# ---------------------------------------------------------------------------------------- oscillator
s.note("Oscillator: 833 kHz, halved", (15.24, 27.94), size=2)
osc = s.part("upsu:LTC6900", "U601", "LTC6900", (40.64, 76.2), part="ltc6900")
# RSET: R601 + R618 + R619, 22k + 1k + 1k = 24k
r_set = s.part("Device:R", "R601", "22k", (25.4, 45.72), part="r22k_0603")
r_set2 = s.part("Device:R", "R618", "1k", (25.4, 54.61), part="r1k_01_0603")
r_set3 = s.part("Device:R", "R619", "1k", (25.4, 63.5), part="r1k_01_0603")
path(r_set["2"], r_set2["1"])
path(r_set2["2"], r_set3["1"])
c_osc = s.part("Device:C", "C601", "100n", (45.72, 50.8), part="c100n_0603")
c_div = s.part("Device:C", "C602", "1n", (27.94, 85.09), part="c1n_np0_0603")
ff = s.part("74xGxx:74AUC1G74", "U602", "SN74LVC1G74", (68.58, 68.58), part="sn74lvc1g74")
c_ff = s.part("Device:C", "C603", "100n", (55.88, 50.8), part="c100n_0603")
vclk((17.78, TOP), rot=180)
line(TOP, [17.78, 25.4, 40.64, 45.72, 55.88, 66.04, 71.12])
path(r_set["1"], (25.4, TOP))
path(r_set3["2"], (25.4, osc["SET"][1]), osc["SET"])
path(osc["DIV"], (27.94, osc["DIV"][1]), c_div["1"])
gnd(c_div["2"])
path(osc["V+"], (40.64, TOP))
for c in (c_osc, c_ff):
    path(c["1"], (c["1"][0], TOP))
    gnd(c["2"])
gnd(osc["GND"])
# the clock in at C, and on to the inverter by label; D from /Q, by label
path(osc["OUT"], (53.34, osc["OUT"][1]))
column(53.34, [ff["C"][1], osc["OUT"][1], 88.9])
path((53.34, ff["C"][1]), ff["C"])
s.local("OSC", (53.34, 88.9), rot=270)
path(ff["D"], (53.34, ff["D"][1]))
s.local("~{Q}", (53.34, ff["D"][1]), rot=180)
path(ff["~{PRE}"], (66.04, TOP))
path(ff["VCC"], (71.12, TOP))
path(ff["~{CLR}"], (66.04, 86.36))
vclk((66.04, 86.36), rot=270)
gnd(ff["GND"])

# ---------------------------------------------------------------------------------------- detector
s.note("Stopped clock", (91.44, 27.94), size=2)
QA, QB = ff["Q"][1], ff["~{Q}"][1]                     # the two inputs' rows
mono = s.part("74xGxx:74LVC1G123", "U610", "SN74LVC1G123", (121.92, 96.52), part="sn74lvc1g123")
r_ext = s.part("Device:R", "R602", "1k65", (104.14, 82.55), part="r1k65_0603")
c_ext = s.part("Device:C", "C622", "1n", (96.52, 90.17), part="c1n_np0_0603")
s.wire(ff["~{Q}"], (91.44, QB))
s.local("~{Q}", (91.44, QB))
path(mono["Cext"], c_ext["2"])
path(mono["RCext"], (104.14, mono["RCext"][1]), r_ext["2"])
path(r_ext["2"], c_ext["1"], dots=[r_ext["2"]])
vclk(r_ext["1"], rot=180)
gnd(mono["~{A}"], rot=180)
path(mono["B"], (99.06, mono["B"][1]))
s.local("OSC", (99.06, mono["B"][1]), rot=180)
s.local("~{RESET}", mono["~{CLR}"])
path(mono["Q"], (139.7, mono["Q"][1]))
s.local("CLK_OK", (139.7, mono["Q"][1]))

# ---------------------------------------------------------------------------------------- driver
s.note("Driver from 10 V", (139.7, 27.94), size=2)
drv = s.part("Driver_FET:UCC27524D", "U603", "UCC27524A", (162.56, 71.12), part="ucc27524a")
c_vdd = s.part("Device:C", "C604", "100n", (170.18, 48.26), part="c100n_0603")
c_bulk = s.part("Device:C", "C605", "4u7", (180.34, 48.26), part="c4u7_1206")
JOG, EN_X = drv["INA"][0] - 3.81, drv["INA"][0] - 1.27
path(ff["Q"], (JOG, QA), (JOG, drv["INA"][1]), drv["INA"])
s.wire((91.44, QB), drv["INB"])
path(drv["ENA"], (EN_X, drv["ENA"][1]), (EN_X, 55.88))
s.local("EN", (EN_X, 55.88), rot=90)
path(drv["ENB"], (EN_X, drv["ENB"][1]), (EN_X, 83.82))
s.local("EN", (EN_X, 83.82), rot=270)
s.power("10V", (139.7, TOP), rot=180)
line(TOP, [139.7, 162.56, 170.18, 180.34])
path(drv["V_{DD}"], (162.56, TOP))
for c in (c_vdd, c_bulk):
    path(c["1"], (c["1"][0], TOP))
    gnd(c["2"])
path(drv["GND"], (162.56, 86.36))
gnd((162.56, 86.36))

# ---------------------------------------------------------------------------------------- T2
leg = s.part("Device:R", "R617", "3R9", (184.15, 68.58), rot=90, part="r3r9_1206")
block = s.part("Device:C", "C606", "4u7", (193.04, 68.58), rot=90, part="c4u7_1206")
t2 = s.part("upsu:760301105", "T601", "760301105", (203.2, 76.2), part="t2")
path(drv["OUTA"], leg["1"])
path(leg["2"], block["1"])
path(block["2"], t2["1"])
path(drv["OUTB"], (195.58, drv["OUTB"][1]), (195.58, t2["6"][1]), t2["6"])
s.no_connect(t2["2"])
s.no_connect(t2["5"])
path(t2["3"], (210.82, t2["3"][1]))
s.local("SEC_A", (210.82, t2["3"][1]))
path(t2["4"], (210.82, t2["4"][1]))
s.local("SEC_B", (210.82, t2["4"][1]))
s.note("T2 across the barrier: the input side\n(GNDP) on the left, the isolated side\n(COM) on the right. "
       "Only T2 joins them.\n2-5 unused. R617 limits the start and\ndamps C606 with T2.", (172.72, 99.06))

# ---------------------------------------------------------------------------------------- VCLK and EN
s.note("VCLK, and EN in step with the clock", (15.24, 106.68), size=2)
ldo = s.part("upsu:TPS70933", "U606", "TPS70933", (48.26, 137.16), part="tps70933")
c_in = s.part("Device:C", "C624", "1u", (20.32, 130.81), part="c1u_0603")
r_top = s.part("Device:R", "R615", "100k", (30.48, 130.81), part="r100k_0603")
r_bot = s.part("Device:R", "R616", "100k", (30.48, 143.51), part="r100k_0603")
c_out = s.part("Device:C", "C625", "4u7", (63.5, 138.43), part="c4u7_1206")
s.power("10V", (20.32, 121.92), rot=90)
s.wire((20.32, 121.92), (20.32, 127.0))
line(127.0, [20.32, 30.48, 35.56])
s.junction((20.32, 127.0))
path((35.56, 127.0), (35.56, ldo["IN"][1]), ldo["IN"])
gnd(c_in["2"])
path(r_top["2"], r_bot["1"])
path((30.48, ldo["EN"][1]), ldo["EN"], dots=[(30.48, ldo["EN"][1])])
gnd(r_bot["2"])
gnd(ldo["GND"])
s.no_connect(ldo["NC"])
line(ldo["OUT"][1], [ldo["OUT"][0], 63.5, 68.58])
gnd(c_out["2"])
inv = s.part("74xGxx:74LVC1G04", "U608", "SN74LVC1G04", (73.66, Y2 + 25.4), part="sn74lvc1g04")
sup = s.part("Power_Supervisor:LM809", "U609", "TPS3809K33", (190.5, RAIL + 10.16), part="tps3809k33")
sync = s.part("74xGxx:74AUC1G74", "U607", "SN74LVC1G74", (114.3, Y2), part="sn74lvc1g74")
mono2 = s.part("74xGxx:74LVC1G123", "U610", "SN74LVC1G123", (154.94, RAIL + 12.7), unit=2, part="sn74lvc1g123")
c_inv = s.part("Device:C", "C627", "100n", (73.66, RAIL + 3.81), part="c100n_0603")
c_slow = s.part("Device:C", "C630", "10u", (88.9, RAIL + 3.81), part="c10u_1210")
c_sup = s.part("Device:C", "C623", "100n", (203.2, RAIL + 3.81), part="c100n_0603")
c_sync = s.part("Device:C", "C626", "100n", (121.92, RAIL + 3.81), part="c100n_0603")
c_mono = s.part("Device:C", "C628", "100n", (139.7, RAIL + 3.81), part="c100n_0603")
vclk((63.5, RAIL), rot=180)
line(RAIL, [63.5, 68.58, 73.66, 88.9, 116.84, 121.92, 139.7, 154.94, 190.5, 203.2])
column(68.58, [RAIL, ldo["OUT"][1], inv["VCC"][1]])
for c in (c_inv, c_slow, c_sup, c_sync, c_mono):
    gnd(c["2"])
gnd(sup["GND"])
path(sync["VCC"], (116.84, RAIL))
gnd(mono2["GND"])
# the inverted clock times EN: the flip-flop's /Q moves on the clock's fall, halfway through a half cycle
path(inv["2"], (53.34, inv["2"][1]))
s.local("OSC", (53.34, inv["2"][1]), rot=180)
s.no_connect(inv["1"])
gnd(inv["GND"])
path(inv["4"], (99.06, inv["4"][1]), (99.06, sync["C"][1]), sync["C"])
path(sup["~{RESET}"], (sup["~{RESET}"][0] + 2.54, sup["~{RESET}"][1]))
s.local("~{RESET}", (sup["~{RESET}"][0] + 2.54, sup["~{RESET}"][1]), rot=270)
path(sync["~{PRE}"], (111.76, 127.0))
s.local("CLK_OK", (111.76, 127.0), rot=90)
s.no_connect(sync["Q"])
path(sync["~{CLR}"], (111.76, Y2 + 15.24))
vclk((111.76, Y2 + 15.24), rot=270)
gnd(sync["GND"])
r_en = s.part("Device:R", "R604", "3.01k", (132.08, sync["~{Q}"][1] + 3.81), part="r3k01_01_0603")
line(sync["~{Q}"][1], [sync["~{Q}"][0], 132.08, 139.7])
s.local("EN", (139.7, sync["~{Q}"][1]))
gnd(r_en["2"])
# HK_OFF into D, held low when open
r_off = s.part("Device:R", "R606", "10k", (86.36, sync["D"][1] + 3.81), part="r10k_0603")
s.port("HK_OFF", (81.28, sync["D"][1]), rot=180, shape="input")
line(sync["D"][1], [81.28, 86.36, sync["D"][0]])
gnd(r_off["2"])
s.note("Q drives INA and /Q INB straight: each half cycle is one clock period, exactly.\n"
       "U610 is retriggered by each rise of the clock. If no rise comes for 1.53-2.28 µs, its Q falls,\n"
       "presets U607 and EN goes low at once: both driver outputs low.\n"
       "EN is /Q of U607, clocked on the clock's fall, halfway through a half cycle of the bridge:\n"
       "HK_OFF high stops the bridge at the next fall; low, it starts with a half pulse.\n"
       "The TPS3809 clears U610, and so holds EN low, until VCLK has been above 2.93 V for 120 ms.\n"
       "Unpowered, R604 holds EN low against both enables' pull-ups.\n"
       "VCLK = 3.3 V for the logic only, from 10V: good down to 3.4 V, where the driver stops (UVLO).",
       (15.24, 203.2))
s.note("f = 10 MHz x 20k / (10 x 24k) = 833 kHz; 795-873 kHz at worst. DIV open: ÷10.", (15.24, 238.76))

# ---------------------------------------------------------------------------------------- raw rails
s.note("Raw rails: bridge and pumps", (213.36, 27.94), size=2)
POS, COM_Y, NEG = 50.8, 88.9, 124.46
A, B = 220.98, 246.38           # the bridge's columns
d_a = s.part("Device:D", "D601", "PMEG6020ER", (A, 60.96), rot=270, part="pmeg6020er")
d_c = s.part("Device:D", "D603", "PMEG6020ER", (A, 76.2), rot=270, part="pmeg6020er")
d_b = s.part("Device:D", "D602", "PMEG6020ER", (B, 60.96), rot=270, part="pmeg6020er")
d_d = s.part("Device:D", "D604", "PMEG6020ER", (B, 76.2), rot=270, part="pmeg6020er")
c_pos = s.part("Device:C", "C609", "10u", (271.78, 69.85), part="c10u_1210")
s.port("+9V3", (213.36, POS), rot=180, shape="output")
line(POS, [213.36, 215.9, A, B, 271.78, 309.88, 320.04])
flag((215.9, POS))
for d, x in ((d_a, A), (d_b, B)):
    path(d["K"], (x, POS))
column(A, [d_a["A"][1], 69.85, d_c["K"][1]])
column(B, [d_b["A"][1], 69.85, d_d["K"][1]])
path((A, 69.85), (218.44, 69.85))
s.local("SEC_A", (218.44, 69.85), rot=180)
path((B, 69.85), (251.46, 69.85))
s.local("SEC_B", (251.46, 69.85))
path(d_c["A"], (A, COM_Y))
path(d_d["A"], (B, COM_Y))
path(c_pos["1"], (271.78, POS))
path(c_pos["2"], (271.78, COM_Y))
# pumps: SEC_A and SEC_B each through a capacitor, clamped to COM and rectified to -9V3
PA, PB = 233.68, 264.16
c_pa = s.part("Device:C", "C607", "1u", (223.52, 106.68), rot=90, part="c1u_0603")
d_pa = s.part("Device:D", "D605", "PMEG6020ER", (PA, 99.06), rot=270, part="pmeg6020er")
d_na = s.part("Device:D", "D606", "PMEG6020ER", (PA, 114.3), rot=270, part="pmeg6020er")
c_pb = s.part("Device:C", "C608", "1u", (256.54, 106.68), rot=90, part="c1u_0603")
d_pb = s.part("Device:D", "D607", "PMEG6020ER", (PB, 99.06), rot=270, part="pmeg6020er")
d_nb = s.part("Device:D", "D608", "PMEG6020ER", (PB, 114.3), rot=270, part="pmeg6020er")
c_neg = s.part("Device:C", "C610", "10u", (284.48, 106.68), part="c10u_1210")
s.local("SEC_A", (215.9, 106.68), rot=180)
path((215.9, 106.68), c_pa["1"])
s.local("SEC_B", (248.92, 106.68), rot=180)
path((248.92, 106.68), c_pb["1"])
for c, up, down, x in ((c_pa, d_pa, d_na, PA), (c_pb, d_pb, d_nb, PB)):
    path(c["2"], (x, 106.68))
    column(x, [up["A"][1], 106.68, down["K"][1]])
    path(up["K"], (x, COM_Y))
    path(down["A"], (x, NEG))
line(COM_Y, [A, 226.06, PA, B, PB, 271.78, 284.48, 297.18])
s.port("COM", (297.18, COM_Y), shape="output")
path((226.06, COM_Y), (226.06, 83.82))
flag((226.06, 83.82))
path(c_neg["1"], (284.48, COM_Y))
path(c_neg["2"], (284.48, NEG))
line(NEG, [PA, PB, 276.86, 284.48, 294.64, 307.34, 314.96])
flag((276.86, NEG))
s.port("-9V3", (294.64, 129.54), rot=270, shape="output")
path((294.64, NEG), (294.64, 129.54))
s.note("Both ends of the winding drive a pump,\nso the winding carries no DC.", (213.36, 137.16))

# ---------------------------------------------------------------------------------------- ±5 V
s.note("±5 V: LT3032-5", (309.88, 27.94), size=2)
ldo = s.part("upsu:LT3032-5", "U604", "LT3032-5", (340.36, 76.2), part="lt3032_5")
c_inp = s.part("Device:C", "C611", "1u", (309.88, 54.61), part="c1u_0603")
c_inn = s.part("Device:C", "C612", "1u", (307.34, 120.65), part="c1u_0603")
c_bypp = s.part("Device:C", "C613", "10n", (368.3, 63.5), part="c10n_np0_0603")
c_bypn = s.part("Device:C", "C614", "10n", (365.76, 87.63), part="c10n_np0_0603")
c_outp = s.part("Device:C", "C615", "10u", (381.0, 54.61), part="c10u_1210")
c_outn = s.part("Device:C", "C616", "10u", (381.0, 105.41), part="c10u_1210")
# inputs: INP and SHDNP from +9V3, INN and SHDNN from -9V3
path(c_inp["1"], (309.88, POS))
com(c_inp["2"])
column(320.04, [POS, ldo["INP"][1], ldo["~{SHDNP}"][1]])
path((320.04, ldo["INP"][1]), ldo["INP"])
path((320.04, ldo["~{SHDNP}"][1]), ldo["~{SHDNP}"])
path(c_inn["2"], (307.34, NEG))
com(c_inn["1"], rot=90)
column(314.96, [ldo["INN"][1], ldo["~{SHDNN}"][1], NEG])
path((314.96, ldo["INN"][1]), ldo["INN"])
path((314.96, ldo["~{SHDNN}"][1]), ldo["~{SHDNN}"])
path(ldo["GND"], (340.36, 93.98))
com((340.36, 93.98))
s.no_connect(ldo["13"])
# outputs: OUTP up to +5V, OUTN down to -5V, each BYP capacitor to its output
P5, N5 = 50.8, 101.6
path(ldo["OUTP"], (355.6, ldo["OUTP"][1]), (355.6, P5))
line(P5, [355.6, 368.3, 381.0, 391.16])
s.port("+5V", (391.16, P5), shape="output")
path(ldo["BYPP"], (368.3, ldo["BYPP"][1]), c_bypp["2"])
path(c_bypp["1"], (368.3, P5))
path(c_outp["1"], (381.0, P5))
com(c_outp["2"])
path(ldo["OUTN"], (375.92, ldo["OUTN"][1]), (375.92, N5))
path(ldo["BYPN"], (365.76, ldo["BYPN"][1]), c_bypn["1"])
path(c_bypn["2"], (365.76, N5))
line(N5, [365.76, 375.92, 381.0, 391.16])
s.port("-5V", (391.16, N5), shape="output")
path(c_outn["1"], (381.0, N5))
com(c_outn["2"])
path(ldo["2"], (358.14, ldo["2"][1]))
s.local("ADJP", (358.14, ldo["2"][1]))
path(ldo["8"], (358.14, ldo["8"][1]))
s.local("ADJN", (358.14, ldo["8"][1]))
# the adjustable LT3032's dividers, not fitted
s.note("For the adjustable LT3032 only, DNP:\n1.22 V x (1 + 46.4k / 15k) = 4.99 V", (327.66, 116.84))
for x, out, adj, (top, bottom) in ((337.82, "+5V", "ADJP", ("R607", "R608")), (363.22, "-5V", "ADJN", ("R609", "R610"))):
    r_top = s.part("Device:R", top, "46k4", (x, 134.62), part="r46k4_01_0603", dnp=True)
    r_bot = s.part("Device:R", bottom, "15k", (x, 146.05), part="r15k_01_0603", dnp=True)
    path(r_top["1"], (x, 128.27))
    s.local(out, (x, 128.27), rot=90)
    column(x, [r_top["2"][1], 140.97, r_bot["1"][1]])
    path((x, 140.97), (x + 5.08, 140.97))
    s.local(adj, (x + 5.08, 140.97))
    com(r_bot["2"])

# ---------------------------------------------------------------------------------------- 3.3 V
s.note("3.3 V: TPS560430X from +9V3", (233.68, 170.18), size=2)
buck = s.part("upsu:TPS560430X", "U605", "TPS560430X", (279.4, 190.5), part="tps560430x")
c_vin = s.part("Device:C", "C617", "4u7", (238.76, 189.23), part="c4u7_1206")
c_hf = s.part("Device:C", "C618", "100n", (251.46, 189.23), part="c100n_0603")
c_cb = s.part("Device:C", "C619", "100n", (294.64, 187.96), rot=90, part="c100n_0603")
ind = s.part("Device:L", "L601", "12u", (309.88, 185.42), rot=90, part="fnr4030s120")
r_fbt = s.part("Device:R", "R611", "51k1", (322.58, 189.23), part="r51k1_01_0603")
r_fbb = s.part("Device:R", "R612", "22k1", (322.58, 209.55), part="r22k1_01_0603")
c_out3 = [s.part("Device:C", ref, "10u", (x, 189.23), part="c10u_1210")
          for ref, x in (("C620", 335.28), ("C621", 347.98), ("C629", 360.68))]
VIN = buck["VIN"][1]
s.local("+9V3", (231.14, VIN), rot=180)
line(VIN, [231.14, 238.76, 251.46, 264.16, buck["VIN"][0]])
path(buck["EN"], (264.16, buck["EN"][1]), (264.16, VIN))
for c in (c_vin, c_hf):
    com(c["2"])
path(buck["GND"], (279.4, 203.2))
com((279.4, 203.2))
SW = buck["SW"][1]
line(SW, [buck["SW"][0], 298.45, ind["1"][0]])
path(buck["CB"], c_cb["1"])
path(c_cb["2"], (298.45, SW))
line(SW, [ind["2"][0], 322.58, 335.28, 347.98, 360.68, 373.38])
s.port("3V3", (373.38, SW), shape="output")
path(buck["FB"], (292.1, buck["FB"][1]), (292.1, 205.74), (322.58, 205.74))
column(322.58, [r_fbt["2"][1], 205.74])
s.junction((322.58, 205.74))
com(r_fbb["2"])
for c in c_out3:
    com(c["2"])
s.note("FB: 1.0 V x (1 + 51.1k / 22.1k) = 3.31 V; 3.25-3.38 V at worst\n"
       "with 0.1% resistors. EN tied to VIN: on above 4.0 V.", (233.68, 223.52))

s.save(ROOT / "hardware" / "channel" / "housekeeping.kicad_sch")

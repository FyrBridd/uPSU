# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws housekeeping.kicad_sch: the bridge driver and T2, and the isolated ±9.3 V, ±5 V and 3.3 V (design section 4.5).

    .venv/bin/python hardware/channel/draw/housekeeping.py

tests/test_hw_housekeeping.py checks every value below against its limit, with all tolerances at their worst;
tests/test_hw_housekeeping_rails.py simulates the raw rails. Resistors drift by their temperature coefficient over
65 K: 25 ppm/K for the 0.1% thin film, 200 ppm/K assumed for the 1% thick film.

Oscillator: LTC6900 (Linear Technology 6900fa), changed from a Schmitt-trigger RC (design section 12)
    An SN74LVC1G14 at 3 V has VT+ 1.5-1.87 V and VT- 0.84-1.14 V (TI SCES218AA p. 7). Its period goes with
    ln((VCC - VT-) / (VCC - VT+) x VT+ / VT-), 0.700 to 1.147: ±24% from the thresholds alone, against ±10%.
    f = 10 MHz x 20k / (N x RSET) (p. 1), DIV open: N = 10. R601 = 24k: 10 MHz x 20k / (10 x 24k) = 833 kHz.
    R601 1% and ±1.3% drift: 23.45k-24.56k. Error ±2.5% (I grade, -40 to 85 °C, p. 2) and 0.1 %/V x 0.33 V above
    the 3 V it is given at: 793.9-874.4 kHz, inside 765-935 kHz. RSET within 20k-200k (Note 2, p. 3).
    C601 = 100n on V+ and C602 = 1n on the open DIV pin (p. 5).
    Supply 3V3P: 3.267-3.333 V (TPS70933, ±1%). Load on 3V3P: LTC6900 0.86 mA (p. 3), the flip-flop's 10 µA and
    500 µA for its clock at VCC - 0.6 V (SCES794G p. 7), the pull-downs 2 x 3.333 / 23.76k = 0.28 mA: 1.65 mA.

Flip-flop: SN74LVC1G74 (TI SCES794G), D from /Q: Q is the clock halved, at 50%. Q to INA, /Q to INB.
    Outputs at least 2.4 V at 16 mA (VCC = 3 V) and at most 0.1 V at 100 µA (p. 7): 2.4 V >= 2.3 V (VIN_H max) and
    0.1 V <= 1.0 V (VIN_L min, UCC27524A SLUSBP4C p. 6). Load on each: 3.333 / 23.76k + 3.333 / 60k (the internal
    120k taken at half) = 0.2 mA. LTC6900 OUT 2.7 V and 0.3 V at 1 mA, V+ = 3 V (p. 3), against VIH 2.0 V and VIL
    0.8 V (SCES794G p. 6). Without 3V3P the outputs are off and leak at most 10 µA (Ioff, p. 7): R602 and R603,
    24k each, hold INA and INB at 10 µA x 24.24k = 0.24 V at most, below 1.0 V.

Driver: UCC27524A from 10V (9.7-10.3 V, inside 4.5-18 V, p. 4). C604 = 100n and C605 = 4.7 µF at VDD (p. 20).
    HK_OFF high: R605 = 10k into Q601 (MMBT3904, onsemi Rev. 15). IC = 10.3 / 99k (R604) + 10.3 / 100k (the
    internal pull-up, 200k taken at half) = 0.217 mA; IB = (2.4 - 0.85) / 10.1k = 0.153 mA, from PB0's 2.4 V at
    least (DS12288 Table 55, p. 129). IC / IB = 1.4, under the 10 that VCE(sat) <= 0.2 V is given at (p. 2):
    ENA = ENB <= 0.2 V < 0.95 V (VEN_L min, p. 6), so both outputs are low, with or without 3V3P.
    HK_OFF open: R606 = 39k (pins.md: at most 100k) holds the base low; R604 pulls EN to 10 V and the driver runs.

T2: Würth 760301105, 1-6 the primary and 3-4 the secondary; 2-5 not connected (design section 12).
    C606 = 4.7 µF blocks DC in the primary; with 260 µH it resonates at 1 / (2 pi sqrt(260u x 4.23u)) = 4.8 kHz,
    far below the bridge's 397-437 kHz. Each half period puts the whole 10 V across the primary for one clock period:
    10.3 V / 793.9 kHz = 12.97 µVs <= 0.6 x 25.2 µVs = 15.12 µVs (p. 1).

Raw rails: a single secondary, with a bridge and two pumps (design section 12)
    D601-D604 (PMEG6020ER, 60 V) rectify both ends to +9V3 against COM. -9V3 comes from C607 and C608, one pump on
    each end of the winding, through D605-D608: both ends carry the same current, so the winding carries no DC.
    C609 and C610 = 10 µF. Every part on +9V3 and -9V3 is rated 20 V or more (14 V needed).
    tests/test_hw_housekeeping_rails.py gives the rails at each corner.

±5 V: LT3032-5 (3032ff rev F)
    ±4.85-5.15 V for 6 V <= |VIN| <= 20 V (p. 3). SHDN pins to their inputs: open, they turn the outputs off.
    C613 and C614 = 10n from BYP to OUT, the most allowed and the lowest noise (p. 1, p. 15). C615 and C616 = 10 µF
    each: with a BYP capacitor 4.7 µF is needed (p. 17); 9 µF at -10%, 5.4 µF if DC bias leaves 60%.
    R607-R610 are for the adjustable LT3032 on the same pads, and DNP: the -5's pins 2 and 8 may be tied to any
    point (p. 15), so no link is needed for either part. Fitted: VOUT = 1.22 x (1 + 46.4k / 15k) = 4.99 V (p. 16);
    with ADJ 1.184-1.256 V (p. 3), 0 to 100 nA into ADJ (p. 4) and 0.1% resistors: 4.83-5.17 V. R1 = 15k < 250k.

3.3 V: TPS560430X (TI SLVSE22B) from +9V3, EN tied to VIN (p. 3)
    Table 1, 1.1 MHz, 3.3 V (p. 15): L601 = 12 µH, 22 µF out (C620 and C621, two against DC bias), RFBT 51.1k, RFBB
    22.1k. VOUT = 1.0 x (1 + 51.1 / 22.1) = 3.312 V. With VREF 0.985-1.015 V (p. 5), 50 nA at FB and 0.1% resistors:
    3.248-3.377 V, inside 3.201-3.399 V (±3%). 1% parts cannot: their ratio alone moves ±2%.
    L601 FNR4030S120MT: Isat 1.70 A, above the 1.4 A current limit (p. 6). C617 = 4.7 µF and C618 = 100n at VIN
    (2.2 µF and 0.1 µF, p. 19); C619 = 100n, 50 V for CB (0.1 µF, 16 V or more, p. 19).

Start-up: the raw rails rise first; the LT3032-5 follows as they pass 5.3 V or so; the TPS560430X starts above
4.0 V (UVLO, p. 5) and soft-starts in 1.8 ms typical (p. 6). See the task report for the order and the times.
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


TOP = 40.64             # the input side's supply rails, 3V3P and 10V

# ---------------------------------------------------------------------------------------- oscillator
s.note("Oscillator: 833 kHz, halved to 417 kHz at 50%", (15.24, 27.94), size=2)
osc = s.part("upsu:LTC6900", "U601", "LTC6900", (48.26, 76.2), part="ltc6900")
r_set = s.part("Device:R", "R601", "24k", (30.48, 53.34), part="r24k_0603")
c_osc = s.part("Device:C", "C601", "100n", (60.96, 50.8), part="c100n_0603")
c_div = s.part("Device:C", "C602", "1n", (33.02, 85.09), part="c1n_0603")
ff = s.part("74xGxx:74AUC1G74", "U602", "SN74LVC1G74", (93.98, 68.58), part="sn74lvc1g74")
c_ff = s.part("Device:C", "C603", "100n", (111.76, 48.26), part="c100n_0603")
s.power("3V3P", (22.86, TOP), rot=180)
line(TOP, [22.86, 25.4, 30.48, 48.26, 60.96, 91.44, 96.52, 111.76])
flag((25.4, TOP))
path(r_set["1"], (30.48, TOP))
path(r_set["2"], (30.48, osc["SET"][1]), osc["SET"])
path(osc["DIV"], (33.02, osc["DIV"][1]), c_div["1"])
gnd(c_div["2"])
path(osc["V+"], (48.26, TOP))
path(c_osc["1"], (60.96, TOP))
gnd(c_osc["2"])
gnd(osc["GND"])
# the clock in at C; D from /Q, by label
path(osc["OUT"], (68.58, osc["OUT"][1]), (68.58, ff["C"][1]), ff["C"])
path(ff["D"], (76.2, ff["D"][1]))
s.local("~{Q}", (76.2, ff["D"][1]), rot=180)
path(ff["~{PRE}"], (91.44, TOP))
path(ff["VCC"], (96.52, TOP))
path(c_ff["1"], (111.76, TOP))
gnd(c_ff["2"])
path(ff["~{CLR}"], (91.44, 86.36))
s.power("3V3P", (91.44, 86.36), rot=270)
gnd(ff["GND"])
s.note("f = 10 MHz x 20k / (10 x 24k) = 833 kHz;\n794-874 kHz at worst. DIV open: ÷10.", (25.4, 104.14))

# ---------------------------------------------------------------------------------------- driver
s.note("Bridge driver from 10 V; HK_OFF stops it", (124.46, 27.94), size=2)
drv = s.part("Driver_FET:UCC27524D", "U603", "UCC27524A", (147.32, 71.12), part="ucc27524a")
r_ina = s.part("Device:R", "R602", "24k", (121.92, 57.15), part="r24k_0603")
r_inb = s.part("Device:R", "R603", "24k", (116.84, 77.47), part="r24k_0603")
c_vdd = s.part("Device:C", "C604", "100n", (160.02, 48.26), part="c100n_0603")
c_bulk = s.part("Device:C", "C605", "4u7", (172.72, 48.26), part="c4u7_1206")
path(ff["Q"], (124.46, ff["Q"][1]), (124.46, drv["INA"][1]), drv["INA"], dots=[(121.92, ff["Q"][1])])
path(r_ina["2"], (121.92, ff["Q"][1]))
s.power("GNDP", r_ina["1"], rot=90)
line(ff["~{Q}"][1], [ff["~{Q}"][0], 116.84, drv["INB"][0]])
s.local("~{Q}", (111.76, ff["~{Q}"][1]))
gnd(r_inb["2"])
s.power("10V", (129.54, TOP), rot=180)
line(TOP, [129.54, 134.62, 147.32, 160.02, 172.72])
path(drv["V_{DD}"], (147.32, TOP))
for c in (c_vdd, c_bulk):
    path(c["1"], (c["1"][0], TOP))
    gnd(c["2"])
path(drv["GND"], (147.32, 86.36))
path((147.32, 83.82), (152.4, 83.82), dots=[(147.32, 83.82)])
flag((152.4, 83.82))
gnd((147.32, 86.36))
flag((134.62, TOP))
# both enables: ENA by label, ENB by wire to Q601 and the pull-up
path(drv["ENA"], (132.08, drv["ENA"][1]))
s.local("EN", (132.08, drv["ENA"][1]), rot=180)
npn = s.part("Transistor_BJT:MMBT3904", "Q601", "MMBT3904", (129.54, 109.22), part="mmbt3904")
r_up = s.part("Device:R", "R604", "100k", (139.7, 96.52), part="r100k_0603")
r_base = s.part("Device:R", "R605", "10k", (116.84, 109.22), rot=90, part="r10k_0603")
r_off = s.part("Device:R", "R606", "39k", (106.68, 115.57), part="r39k_0603")
path(drv["ENB"], (132.08, drv["ENB"][1]), npn["C"])
s.local("EN", (132.08, 88.9), rot=180)
path(r_up["2"], (132.08, r_up["2"][1]))
s.junction((132.08, r_up["2"][1]))
s.power("10V", r_up["1"], rot=90)
gnd(npn["E"])
path(r_base["2"], npn["B"])
s.port("HK_OFF", (99.06, 109.22), rot=180, shape="input")
path((99.06, 109.22), (106.68, 109.22), r_base["1"], dots=[(106.68, 109.22)])
path(r_off["1"], (106.68, 109.22))
gnd(r_off["2"])
s.note("HK_OFF high: Q601 holds ENA and ENB low,\nso both outputs are low, with or without 3V3P.\n"
       "Open: R606 holds Q601 off and the driver runs.", (99.06, 129.54))

# ---------------------------------------------------------------------------------------- T2
s.note("T2 across the barrier", (182.88, 58.42), size=2)
block = s.part("Device:C", "C606", "4u7", (180.34, 68.58), rot=90, part="c4u7_1206")
t2 = s.part("upsu:760301105", "T601", "760301105", (195.58, 76.2), part="t2")
path(drv["OUTA"], block["1"])
path(block["2"], t2["1"])
path(drv["OUTB"], (185.42, drv["OUTB"][1]), (185.42, t2["6"][1]), t2["6"])
s.no_connect(t2["2"])
s.no_connect(t2["5"])
path(t2["3"], (205.74, t2["3"][1]))
s.local("SEC_A", (205.74, t2["3"][1]))
path(t2["4"], (205.74, t2["4"][1]))
s.local("SEC_B", (205.74, t2["4"][1]))
s.note("Input side (GNDP) on the left,\nisolated side (COM) on the right:\nonly T2 joins them. 2-5 unused.",
       (177.8, 96.52))

# ---------------------------------------------------------------------------------------- raw rails
s.note("Raw rails: bridge and pumps", (213.36, 27.94), size=2)
POS, COM_Y, NEG = 50.8, 88.9, 124.46
A, B = 220.98, 246.38           # the bridge's columns
d_a = s.part("Device:D", "D601", "PMEG6020ER", (A, 60.96), rot=270, part="pmeg6020er")
d_c = s.part("Device:D", "D603", "PMEG6020ER", (A, 76.2), rot=270, part="pmeg6020er")
d_b = s.part("Device:D", "D602", "PMEG6020ER", (B, 60.96), rot=270, part="pmeg6020er")
d_d = s.part("Device:D", "D604", "PMEG6020ER", (B, 76.2), rot=270, part="pmeg6020er")
c_pos = s.part("Device:C", "C609", "10u", (271.78, 69.85), part="c10u_1206")
s.port("+9V3", (213.36, POS), rot=180, shape="output")
line(POS, [213.36, 215.9, A, B, 271.78, 309.88, 320.04])
flag((215.9, POS))
for d, x in ((d_a, A), (d_b, B)):
    path(d["K"], (x, POS))
column(A, [d_a["A"][1], 69.85, d_c["K"][1]])
column(B, [d_b["A"][1], 69.85, d_d["K"][1]])
path((A, 69.85), (215.9, 69.85))
s.local("SEC_A", (215.9, 69.85), rot=180)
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
c_neg = s.part("Device:C", "C610", "10u", (284.48, 106.68), part="c10u_1206")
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
line(NEG, [PA, PB, 276.86, 284.48, 307.34, 314.96])
flag((276.86, NEG))
s.port("-9V3", (276.86, 129.54), rot=270, shape="output")
path((276.86, NEG), (276.86, 129.54))
s.note("Both ends of the winding drive a pump,\nso the winding carries no DC.", (213.36, 137.16))

# ---------------------------------------------------------------------------------------- ±5 V
s.note("±5 V: LT3032-5", (309.88, 27.94), size=2)
ldo = s.part("upsu:LT3032-5", "U604", "LT3032-5", (340.36, 76.2), part="lt3032_5")
c_inp = s.part("Device:C", "C611", "1u", (309.88, 54.61), part="c1u_0603")
c_inn = s.part("Device:C", "C612", "1u", (307.34, 120.65), part="c1u_0603")
c_bypp = s.part("Device:C", "C613", "10n", (368.3, 63.5), part="c10n_0603")
c_bypn = s.part("Device:C", "C614", "10n", (365.76, 87.63), part="c10n_0603")
c_outp = s.part("Device:C", "C615", "10u", (381.0, 54.61), part="c10u_1206")
c_outn = s.part("Device:C", "C616", "10u", (381.0, 105.41), part="c10u_1206")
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
c_o1 = s.part("Device:C", "C620", "22u", (335.28, 189.23), part="c22u_0805")
c_o2 = s.part("Device:C", "C621", "22u", (347.98, 189.23), part="c22u_0805")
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
line(SW, [ind["2"][0], 322.58, 335.28, 347.98, 360.68])
s.port("3V3", (360.68, SW), shape="output")
path(buck["FB"], (292.1, buck["FB"][1]), (292.1, 205.74), (322.58, 205.74))
column(322.58, [r_fbt["2"][1], 205.74])
s.junction((322.58, 205.74))
com(r_fbb["2"])
for c in (c_o1, c_o2):
    com(c["2"])
s.note("FB: 1.0 V x (1 + 51.1k / 22.1k) = 3.31 V; 3.25-3.38 V at worst\n"
       "with 0.1% resistors. EN tied to VIN: on above 4.0 V.", (233.68, 223.52))

s.save(ROOT / "hardware" / "channel" / "housekeeping.kicad_sch")

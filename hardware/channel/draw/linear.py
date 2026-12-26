# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/linear.kicad_sch: the LT3081 linear stage with its voltage and current loops, the voltage
sensing, the 8 mA sink, the fail-safe load and the output parts (design sections 4.6 and 4.4). Run with the
project's Python; it needs KiCad 10 or Docker. Everything here is on COM, the isolated side's ground; tests in
tests/test_hw_linear.py, and tests/test_linear.py runs this sheet through its circuit fixture.

What it is. simulation/models/linear.inc, part for part: U801 (LT3081) from MID_F, its SET through R802 (1.5 kΩ)
to SET, which the three LTC2057HV pull down: U802 the voltage loop, U803 IMON x 12.5, U804 the current loop's
integrator. Each has linear.inc's clamps (D801-D805, Q805-Q807). Sensing: two matched dividers (R812/R814 from
OUT_SENSE, after the ballast; R816/R818 from the ballast's REG_OUT sense pad) and U805 (TMUX7219), which joins
the first to V_FB while SENSE_SEL is low, its rest (R842). Output: C801 (4.7 µF ceramic) at the LT3081, R801
(50 mΩ ballast), C802 (22 µF polymer), the unfitted common-mode choke L801 bridged by R804 and R805, and D806
across the terminals. Q804 sinks 8 mA to -5V; Q803 is the fail-safe load; Q801 is KILL's pull-down on SET.
Departures from linear.inc and section 4.6 (design section 12): VAMP, the amplifiers' supply, is MID_F or +9V3
through D807/D808; D809 clamps a lost -5V at COM; Q802 holds SET down while -5V is missing; R840 feeds DAC_I to
U804; R806 keeps the loop closed if the OUT_SENSE track opens; OUT_RTN is the output's return, through R805.

Sums (datasheets: LT3081 3081fc, LTC2057 2057f, TMUX7219 SCDS407F, BSP129 Rev 1.42, BSS138BK Rev 1, BCP56 Rev 11,
BAT46WJ (Nexperia), MA50V JIERR Rev 2.0)
    VAMP: MID_F or +9V3 (7.5-10.2 V) less a BAT46WJ (350 mV at most at 10 mA, 25 °C, p. 4) at the amplifiers'
    5.8 mA (3 x 1.92 mA, the LTC2057HV's most to 125 °C, 2057f p. 6, and U805's 75 µA, SCDS407F p. 10): 7.2 V
    at the least, so U805's VDD (4.5-44 V, p. 5) and the LTC2057's supply (to -5V: 12 V or more; 4.75-60 V,
    2057f p. 1 and p. 6; 65 V absolute, p. 2) hold, and U804's input
    (DAC_I up to 3.75 V for 1.5 A) stays inside V+ - 1.5 V. At most MID_F, 35 V: 40 V to -5V. D808 stands VAMP
    less +9V3, 27.5 V at most; D807 stands 10.2 V. +9V3 and not +5V: D808's reverse leakage (44 µA at most at
    60 °C, p. 4) would otherwise hold a lost +5V up through trips_output's 110 kΩ, which KILL reads.
    -5V lost: the amplifiers' 5.8 mA flows out of V- and D809 holds -5V at 0.35 V at most. Then +IN of each
    LTC2057 may sit 0.35 V under V-, past its -0.3 V (2057f p. 2); the current is that of a junction 0.05 V into
    conduction through R820 or R840 (10 kΩ) or the LT3081's IMON current source, far under the 10 mA allowed.
    Q802 (BSP129, gate on -5V) then holds SET: VGS 0-0.35 V, 20 Ω at most at VGS 0 (p. 2). With -5V there VGS is
    -4.85 V at most, 2.75 V past its -2.1 V threshold, and it leaks at most 0.1 µA (25 °C) or 10 µA (125 °C) at
    240 V (p. 2), which the loop takes from SET's 50 µA. Q802 conducts only once -5V has risen past its threshold:
    with every rail lost and no KILL (the DACs at full scale, -5V falling in C616's 10 µF) OUT reaches 29 V, so
    KILL is what holds SET; with only -5V lost the DACs, which -5V does not feed, keep their setting, and OUT
    stays under 0.38 V, the rails falling fast or slowly (tests/test_hw_linear.py).
    KILL: Q801 (BSS138BK) on SET, after R802. KILL is 2.8-10.6 V when high (trips_output); VGS(th) 1.6 V at most
    (p. 2); 6.5 Ω at most at VGS 2.5 V, 25 °C (p. 6), twice that hot (p. 8). VGS ±20 V (p. 2). With 30 V held on
    OUT, (30 - 0.6) / (1.5k + 400 Ω) = 15.5 mA flows through the LT3081's SET clamp (3081fc p. 4, note 6) and R802:
    0.36 W, so R802 is a 2512 of 1 W; Q801 then holds SET at 15.5 mA x 13 Ω = 0.2 V.
    Sink: R807 470 Ω and R843 100 Ω in series, beside R844 10 kΩ, 539 Ω from SINK_E to -5V (4.85-5.15 V), each 1%
    and 100 ppm/K (1.65% over 65 K); VBE 0.60-0.75 V (BCP56 Rev 11 p. 6 gives none at 8 mA; 0.65 V at 25 °C by the
    model): (4.85 - 0.75) / 548 = 7.5 mA to (5.15 - 0.6) / 530 = 8.6 mA. Q804 takes 33.75 V x 8.6 mA = 0.29 W at
    most (0.65 W on the standard footprint, p. 2); R807 31 mW.
    Fail-safe, Q803 with R808 (91 Ω 1%, 1206) in its source; BSP129 Rev 1.42. The case: -5V lost and a battery or
    source holding OUT at 33 V (the OUT trip), for as long as it is connected, so a steady state. Strongest: IDSS
    has no maximum (p. 2), so the current is bounded only by (gate - VGS(th)) / R808. The gate is at most 0.35 V
    (D809, BAT46WJ at 10 mA, p. 4); VGS(th) -2.1 V at 25 °C (p. 2), moving -3.6 mV/K (fig. 10, p. 6, 2% line).
    At 55 °C ambient (the case 30 K over a 25 °C room, as the upsu design takes it) with 6 cm² of copper on the
    tab, 70 K/W (p. 2): R808 90.1 Ω, 31.0 mA, 0.94 W, Tj 121 °C against 150 °C (p. 1). R808 takes 87 mW of
    0.25 W. On a minimal footprint (115 K/W) Tj would be 169 °C, so the copper is a layout requirement, noted
    beside Q803. With 56 Ω it would be 53 mA, 1.6 W and 167 °C even with the copper. Weakest: VGS(th) -1.0 V at
    25 °C, -0.91 V at 0 °C; RDS(on) at VGS 0 at most 20 Ω at 25 °C, 18 Ω at 0 °C, 24 Ω at 55 °C (fig. 9, p. 6,
    98% line), taken as square law with K = 1 / (2 RDS |VGS(th)|), which is below IDSS's 50 mA and so the
    pessimistic one; gate 0 V; R808 91.9 Ω. Taking the LT3081's 5 mA, OUT is 0.72 V at 0 °C, 0.70 V at 25 °C and
    0.71 V at 55 °C: under 1 V by 0.28 V (tests/test_hw_linear.py: the fail_safe tests).
    Dividers: 56k over 10k (1/6.6), 0.1%, 10 ppm/K; 5.0 V at 33 V. Each draws 0.5 mA. U805's leakage, 45 nA at most
    to 125 °C (SCDS407F p. 10), into 8.5 kΩ: 0.4 mV at V_FB, 2.5 mV at the output.
    R806 (100 Ω, OUT_B to OUT_SENSE): if the OUT_SENSE track opens, the divider's 0.5 mA sets the output 50 mV high.
    REG_TEMP: TEMP sources 1 µA/°C, ±10 µA (3081fc p. 4); R811 and R845, 1 kΩ each in series, give 0.27 V at 125 °C at
    most, under TEMP's OUT + 0.4 V with OUT at 0 V (p. 10). C821 filters it (0.2 ms).
    IMON: R809 1 kΩ 0.1%, 0.2 V/A (290-330 µA at 1.5 A, p. 3). The control sheet takes it to PB15 through 100 kΩ
    (R908, into C918 and the BAS116 clamps) and 10 kΩ (R932), and to the AD7124's AIN1 through 100 kΩ (R924).
    ILIM open, the internal limit active; NC free (p. 10). SD and SDCOM of each LTC2057 float with 10 nF between
    them (2057f p. 22).
    VAMP's and MID_F's 100 nF (C809, C811-C814) are the bleed timer's 50 V C0G 1206 part (C428), at 35.5 V of the
    40 V that 80% of its rating allows; it loses nothing to the bias. The 10 nF from SD to SDCOM (C818-C820) are C0G too.
    Output: C801 4.7 µF 50 V X7R (1.97 µF at 29.4 V, parts.csv); C802 22 µF ±20%, 40 mΩ at most at 100 kHz, 50 V
    (MA50V p. 4). R801: RLP25FEGR050, 50 mΩ 3 W on 3 cm² of pad copper; pads 2 and 3 sense. D806: PMEG6020ER, 2 A,
    60 V. R804, R805: 0 Ω 1206, 2 A rated (UNI-ROYAL p. 5); L801 DLW5BTM102TQ2L (2.5 A, 34 mΩ) if fitted.
    Loads: VAMP 5.8 mA (from MID_F, or from +9V3 while MID_F is under about 9 V); -5V 5.8 mA (amplifiers) + 8.6 mA
    (sink) + 0.05 mA (nothing else) = 14.5 mA; +5V nothing fitted (U806, unfitted, would take 2.4 mA, SBOS662C
    p. 5); 3V3, 3V3P and 10V nothing.
Two values of the loops are made of two parts of the kit in parallel: R822 100 kΩ and R846 56 kΩ (35.9 kΩ), R836 and
R847 1 kΩ (500 Ω); linear.inc has the same two each.
Every loop resistor and capacitor has an unfitted twin of the same size between the same nets (a spare pad pair).
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402


s = sheet.Sheet("Linear stage: LT3081, loops, sink, fail-safe load", paper="A2")
flags = iter(range(1, 20))
tps = iter(range(801, 860))

SHAPES = {"COM": "passive", "MID_F": "passive", "+9V3": "passive", "+5V": "passive", "-5V": "passive",
          "OUT": "passive", "OUT_SENSE": "passive", "OUT_RTN": "passive", "DAC_V": "input", "DAC_I": "input",
          "SENSE_SEL": "input", "KILL": "input", "IMON": "output", "REG_TEMP": "output"}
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


def two(ref, value, key, p1, d="d", dnp=False):
    """A resistor or capacitor with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81),
               rot={"d": 0, "u": 180, "r": 90, "l": 270}[d], part=key, dnp=dnp)
    assert p["1"] == mv(p1), (ref, p["1"], p1)
    return p


def twin(ref, spare, value, key, p1, d, side, gap=10.16):
    """A loop part from p1 in direction d, and its unfitted twin beside it on side, wired in parallel."""
    p = two(ref, value, key, p1, d)
    q = two(spare, value, key, mv(p1, STEP[side][0] * gap, STEP[side][1] * gap), d, dnp=True)
    for n in ("1", "2"):
        s.wire(p[n], q[n])
        s.junction(p[n])
    return p


def beside(p, ref, value, key, d, side, gap=10.16):
    """A second fitted resistor wired in parallel with p, which runs in direction d, on side: the two make one value."""
    q = two(ref, value, key, mv(p["1"], STEP[side][0] * gap, STEP[side][1] * gap), d)
    for n in ("1", "2"):
        s.wire(p[n], q[n])


def to_ground(ref, value, key, p1, ground="COM"):
    """A capacitor or resistor hanging from p1 down to a ground."""
    p = two(ref, value, key, p1)
    stub(p["2"], ground, "d")
    return p


def diode(lib, ref, value, key, k, d):
    """A diode with its cathode at k and its anode 7.62 mm away in direction d."""
    p = s.part(lib, ref, value, mv(k, STEP[d][0] * 3.81, STEP[d][1] * 3.81), rot={"r": 0, "l": 180, "u": 90, "d": 270}[d],
               part=key)
    assert p["1"] == mv(k), (ref, p["1"], k)
    return p


def flag(at):
    """PWR_FLAG on a supply's wire, which must break at at."""
    s.part("power:PWR_FLAG", f"#FLG08{next(flags):02d}", "PWR_FLAG", at)


def tp(net, at):
    """A test point with a short wire down to its net's label."""
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


def amp(ref, at, sd, sdcom, c_plus, c_minus, c_sd):
    """An LTC2057HV: V+ up to VAMP and V- down to -5V, each with its 100 nF to COM; SD and SDCOM to their 10 nF
    on the left, under the inputs. The inputs and the output are wired by the caller."""
    x, y = at
    u = s.part("upsu:LTC2057HV", ref, "LTC2057HV", at, part="ltc2057hv")
    s.no_connect(u["NC"])
    j = (x, y - 30.48)
    path(u["V+"], (x, y - 33.02), dots=[j])
    label("VAMP", (x, y - 33.02), "u")
    path(j, (x + 7.62, y - 30.48))
    to_ground(c_plus, "100n", "c100n_c0g_1206", (x + 7.62, y - 30.48))
    j = (x, y + 17.78)
    path(u["V-"], (x, y + 20.32), dots=[j])
    label("-5V", (x, y + 20.32), "d")
    path(j, (x + 7.62, y + 17.78))
    to_ground(c_minus, "100n", "c100n_0603", (x + 7.62, y + 17.78))
    path(u["~{SD}"], (x - 20.32, y), (x - 25.4, y))
    s.local(sd, (x - 20.32, y))
    c = two(c_sd, "10n", "c10n_np0_0603", (x - 25.4, y))
    path(u["SDCOM"], (x - 12.7, y + 10.16), (x - 22.86, y + 10.16), (x - 25.4, y + 10.16), c["2"])
    s.local(sdcom, (x - 22.86, y + 10.16))
    return u


def clamp_pnp(ref, emitter, y):
    """A BC857B with its emitter wired up from the output line at emitter's x, its base on the right, its collector
    down: (part, base, collector)."""
    q = s.part("Transistor_BJT:BC857", ref, "BC857B", (emitter[0] + 2.54, y), rot=180, part="bc857b")
    path(emitter, q["E"])
    return q


s.note("Linear stage (design 4.6 and 4.4): simulation/models/linear.inc as drawn parts. Every net that leaves is a "
       "port; COM is the isolated side's ground. Unfitted R and C beside each loop part are spare pad pairs.",
       (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- supplies
s.note("VAMP, the amplifiers' supply: MID_F or +9V3, whichever is higher (D807, D808). D809 holds a lost -5V at COM.\n"
       "VAMP: C810 (1 µF) and C811-C813 at U802-U804's V+, C814 at U805. -5V: C815-C817 at U802-U804's V-. "
       "MID_F: C809 at U801's IN.", (25.4, 30.48))
y = 45.72
d = diode("Device:D_Schottky", "D809", "BAT46WJ", "bat46wj", (59.69, y), "l")
path((27.94, y), d["A"])
label("-5V", (27.94, y), "l")
path(d["K"], (71.12, y))
stub((71.12, y), "COM", "d")
y = 63.5
d = diode("Device:D_Schottky", "D808", "BAT46WJ", "bat46wj", (59.69, y), "l")
path((27.94, y), d["A"])
label("+9V3", (27.94, y), "l")
path(d["K"], (116.84, y), dots=[(76.2, y), (91.44, y), (101.6, y)])
s.local("VAMP", (116.84, y))
flag((101.6, y))
d = diode("Device:D_Schottky", "D807", "BAT46WJ", "bat46wj", (76.2, 66.04), "d")
s.wire((76.2, y), d["K"])
stub(d["A"], "MID_F", "d")
to_ground("C810", "1u", "c1u_0603", (91.44, y))

# ------------------------------------------------------------------------------------------- regulator and output
YM = 101.6      # MID_F, REG_OUT and OUT_B
s.note("Regulator and output: U801 from MID_F; C801 at its OUT; R801 the 50 mΩ ballast (pads 2 and 3 sense);\n"
       "C802 the polymer; L801 (unfitted) bridged by R804 and R805; D806 across the terminals; R806 keeps the loop "
       "closed if OUT_SENSE opens.", (25.4, 86.36))
u = s.part("upsu:LT3081", "U801", "LT3081", (101.6, 106.68), part="lt3081")
path((27.94, YM), u["IN"], dots=[(33.02, YM), (78.74, YM)])
label("MID_F", (27.94, YM), "l")
flag((33.02, YM))
to_ground("C809", "100n", "c100n_c0g_1206", (78.74, YM))
p = u["SET"]
path(p, mv(p, -2.54), mv(p, -2.54, 7.62))
s.local("SET_PIN", mv(p, -2.54, 7.62), rot=ROT["d"])
s.no_connect(u["ILIM"])
s.no_connect(u["NC"])
# IMON and TEMP to their loads, under the output line
p = u["IMON"]
path(p, (119.38, p[1]), (119.38, 116.84), (147.32, 116.84), dots=[(127, 116.84), (137.16, 116.84)])
label("IMON", (147.32, 116.84), "r")
r = two("R809", "1k", "r1k_01_0603", (127, 116.84))
r2 = two("R810", "1k", "r1k_01_0603", (137.16, 116.84), dnp=True)
s.wire(r["2"], r2["2"])
s.junction(r["2"])
stub(r["2"], "COM", "d")
p = u["TEMP"]
path(p, (116.84, p[1]), (116.84, 137.16), (147.32, 137.16), dots=[(127, 137.16), (137.16, 137.16)])
label("REG_TEMP", (147.32, 137.16), "r")
r = two("R811", "1k", "r1k_01_0603", (127, 137.16))
to_ground("R845", "1k", "r1k_01_0603", r["2"])
to_ground("C821", "100n", "c100n_0603", (137.16, 137.16))
# REG_OUT, C801, the ballast
rs = s.part("Device:R_Shunt", "R801", "50m", (177.8, YM), rot=90, part="r50m_kelvin_2512")
path(u["OUT"], (114.3, YM), rs["1"], dots=[(160.02, YM)])
s.local("REG_OUT", (114.3, YM))
to_ground("C801", "4.7u", "c4u7_1206", (160.02, YM))
# the unfitted current amplifier on the sense pads
s.note("Unfitted: U806 (INA240A1, x20) across the\nballast's sense pads, 1 V/A at IBALL", (165.1, 38.1))
ina = s.part("upsu:INA240A1D", "U806", "INA240A1", (195.58, 73.66), part="ina240a1", dnp=True)
path(rs["2"], (175.26, 93.98), (175.26, ina["IN+"][1]), ina["IN+"])
s.local("BALL_A", (175.26, 93.98), rot=ROT["u"])
path(rs["3"], (180.34, 93.98), (180.34, ina["IN-"][1]), ina["IN-"])
s.local("BALL_B", (180.34, 93.98), rot=ROT["u"])
g, r1, r2 = ina["GND"], ina["REF1"], ina["REF2"]
path(r1, mv(r1, 0, 2.54), mv(r2, 0, 2.54), r2, dots=[mv(g, 0, 2.54)])
s.wire(g, mv(g, 0, 2.54))
stub(mv(g, 0, 2.54), "COM", "d")
s.no_connect(ina["NC"])
vs = ina["VS"]
path(vs, mv(vs, 0, -10.16), dots=[mv(vs, 0, -7.62)])
label("+5V", mv(vs, 0, -10.16), "u")
path(mv(vs, 0, -7.62), mv(vs, 20.32, -7.62))
c = two("C822", "100n", "c100n_0603", mv(vs, 20.32, -7.62), dnp=True)
stub(c["2"], "COM", "d")
stub(ina["OUT"], "IBALL", "r", 5.08)
# OUT_B: the polymer, the sink, the fail-safe load, the sense resistor, then the terminals
OUT_B = [(195.58, YM), (220.98, YM), (248.92, YM), (264.16, YM), (299.72, YM)]
path(rs["4"], (203.2, YM), (300.99, YM), dots=OUT_B)
s.local("OUT_B", (203.2, YM))
c = s.part("Device:C_Polarized", "C802", "22u", (195.58, YM + 3.81), part="ma50v22m6x6")
stub(c["2"], "COM", "d")
s.note("8 mA sink to -5V (Q804; R807 and R843 beside R844) and the fail-safe load (Q803, R808),\n"
       "which conducts once -5V is lost. "
       "Layout: Q803 needs 6 cm² of copper on its tab (OUT_B):\nup to 31 mA and 0.94 W with a battery holding 33 V "
       "on OUT, Tj 121 °C at 55 °C ambient", (228.6, 50.8))
q = s.part("Transistor_BJT:BCP56", "Q804", "BCP56", (218.44, 114.3), part="bcp56")
path((220.98, YM), q["2"])
s.wire(q["4"], q["2"])     # the tab, also the collector
s.junction(q["2"])
b = q["1"]
path(b, mv(b, -2.54), mv(b, -2.54, 2.54))
label("COM", mv(b, -2.54, 2.54), "d")
r = two("R807", "470", "r470r_0603", mv(q["3"], 0, 7.62))
s.wire(q["3"], r["1"])
s.local("SINK_E", r["1"], rot=ROT["u"])
r2 = two("R843", "100", "r100r_0603", r["2"])
r3 = two("R844", "10k", "r10k_0603", mv(r["1"], 10.16))
path(r["1"], r3["1"])
path(r3["2"], mv(r2["2"], 10.16), r2["2"])
s.junction(r["1"])
s.junction(r2["2"])
stub(r2["2"], "-5V", "d")
q = s.part("upsu:BSP129", "Q803", "BSP129", (246.38, 114.3), part="bsp129")
path((248.92, YM), q["D"])
g = q["G"]
path(g, mv(g, -2.54), mv(g, -2.54, 2.54))
label("-5V", mv(g, -2.54, 2.54), "d")
r = two("R808", "91", "r91r_1206", mv(q["S"], 0, 7.62))
s.wire(q["S"], r["1"])
s.local("FS_S", r["1"], rot=ROT["u"])
stub(r["2"], "COM", "d")
r = two("R806", "100", "r100r_0603", (269.24, 88.9), "r")
path((264.16, YM), (264.16, 88.9), r["1"])
path(r["2"], (287.02, 88.9))
label("OUT_SENSE", (287.02, 88.9), "r")
# R804 and R805 bridge the unfitted choke's windings
YR = 132.08     # the return, OUT_RTN
r = two("R804", "0", "r0_1206", (300.99, YM), "r")
path(r["2"], (332.74, YM), dots=[(309.88, YM), (322.58, YM)])
label("OUT", (332.74, YM), "r")
lc = s.part("Device:L_Coupled_1243", "L801", "DLW5BTM102", (304.8, 116.84), part="dlw5btm102", dnp=True)
for n in ("1", "2"):
    s.wire(lc[n], (lc[n][0], YM))
path(lc["4"], mv(lc["4"], -2.54), (297.18, YR))      # out and round L801's text
path(lc["3"], mv(lc["3"], 2.54), (312.42, YR))
r = two("R805", "0", "r0_1206", (300.99, YR), "r")
path((294.64, YR + 2.54), (294.64, YR), r["1"], dots=[(297.18, YR)])
label("COM", (294.64, YR + 2.54), "d")
path(r["2"], (332.74, YR), dots=[(312.42, YR), (322.58, YR)])
label("OUT_RTN", (332.74, YR), "r")
d = diode("Device:D", "D806", "PMEG6020ER", "pmeg6020er", (322.58, 106.68), "d")
s.wire((322.58, YM), d["K"])
s.wire(d["A"], (322.58, YR))

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["SET", "SET_PIN", "VSET", "V_FB", "VFB_OUT", "VFB_REG", "VO", "IA", "ISET", "IO", "VAMP", "REG_OUT",
               "OUT_B", "IMON", "REG_TEMP", "KILL", "FS_S", "SINK_E", "IBALL", "COM"]
s.note("Test points for the bench", (358.14, 30.48))
for i, net in enumerate(TEST_POINTS):
    tp(net, (360.68 + 10.16 * i, 43.18))

# ------------------------------------------------------------------------------------------- voltage loop
XV, YV = 172.72, 260.35
s.note("Voltage loop: U802 compares VSET (DAC_V through R820) with V_FB; C805 and R822 beside R846 its compensation;\n"
       "D801 pulls SET down. Q805 keeps VO near SET; Q806 keeps VO from falling far below OUT (R826 limits its "
       "current)", (XV - 60.96, YV - 71.12))
u = amp("U802", (XV, YV), "SD_V", "SDC_V", "C811", "C815", "C818")
xf, yf, y2 = XV - 30.48, YV + 38.1, YV + 58.42        # the feedback's column and row, the clamp's return
# the input: DAC_V through R820 to VSET; D803 from Q806 rises from it
r = twin("R820", "R821", "10k", "r10k_0603", (XV - 45.72, YV - 7.62), "r", "u")
s.wire((XV - 50.8, YV - 7.62), r["1"])
label("DAC_V", (XV - 50.8, YV - 7.62), "l")
xd = XV - 25.4
path(r["2"], (XV - 35.56, YV - 7.62), u["+IN"], dots=[(xd, YV - 7.62)])
s.local("VSET", (XV - 35.56, YV - 7.62))
d = diode("Diode:1N4148WS", "D803", "1N4148WS", "1n4148ws", (xd, YV - 7.62), "u")
r = twin("R826", "R827", "22k", "r22k_0603", (xd, YV - 33.02), "d", "r")
s.wire(d["A"], r["2"])
s.local("QVL_R", d["A"], rot=ROT["u"])
q = s.part("Transistor_BJT:BC857", "Q806", "BC857B", (xd + 2.54, YV - 48.26), rot=180, part="bc857b")
path(q["C"], (xd, YV - 35.56), r["1"])
s.local("QVL_C", (xd, YV - 35.56), rot=ROT["u"])
stub(q["E"], "OUT_B", "u")
r = twin("R828", "R829", "100k", "r100k_0603", (XV - 2.54, YV - 48.26), "r", "u")
path(q["B"], (XV - 12.7, YV - 48.26), r["1"])
s.local("QVL_B", (XV - 12.7, YV - 48.26))
path(r["2"], (XV + 25.4, YV - 48.26), (XV + 25.4, YV - 7.62))
# -IN: V_FB, from the sense switch, the compensation and Q805's clamp
path(u["-IN"], (xf, YV - 5.08), (xf, y2), dots=[(xf, YV + 20.32), (xf, yf)])
# VO: the output, the compensation back to V_FB, R828 from Q806's base, Q805, then D801 to SET
d = diode("Device:D_Schottky", "D801", "BAT46WJ", "bat46wj", (XV + 45.72, YV - 7.62), "r")
path(u["OUT"], (XV + 30.48, YV - 7.62), d["K"], dots=[(XV + 20.32, YV - 7.62), (XV + 25.4, YV - 7.62),
                                                      (XV + 35.56, YV - 7.62)])
s.local("VO", (XV + 30.48, YV - 7.62))
c = twin("C805", "C806", "560p", "c560p_np0_0603", (XV + 17.78, yf), "l", "d")
path((XV + 20.32, YV - 7.62), (XV + 20.32, yf), c["1"])
r = twin("R822", "R823", "100k", "r100k_0603", (XV - 5.08, yf), "l", "d")
beside(r, "R846", "56k", "r56k_01b_0603", "l", "u")
path(c["2"], (XV + 2.54, yf), r["1"])
s.local("V_CV", (XV + 2.54, yf))
s.wire(r["2"], (xf, yf))
q = clamp_pnp("Q805", (XV + 35.56, YV - 7.62), YV + 20.32)
d2 = diode("Diode:1N4148WS", "D802", "1N4148WS", "1n4148ws", (XV + 2.54, y2), "r")
s.wire((xf, y2), d2["K"])
path(d2["A"], (XV + 20.32, y2), (XV + 35.56, y2), q["C"])
s.local("QV_C", (XV + 20.32, y2))
r = twin("R824", "R825", "100k", "r100k_0603", (XV + 53.34, YV + 20.32), "r", "d")
path(q["B"], (XV + 45.72, YV + 20.32), r["1"])
s.local("QV_B", (XV + 45.72, YV + 20.32))
xs = XV + 66.04
path(d["A"], (XV + 71.12, YV - 7.62), dots=[(xs, YV - 7.62)])
s.local("SET", (XV + 71.12, YV - 7.62))
path(r["2"], (xs, YV + 20.32), (xs, YV - 7.62))

# ------------------------------------------------------------------------------------------- voltage sense
XS, YS = XV - 86.36, YV + 20.32
s.note("Voltage sense: 56k over 10k from OUT_SENSE (after the ballast) and from REG_OUT's sense pad;\nU805 joins S1 "
       "to V_FB while SENSE_SEL is low (R842 holds it there)", (40.64, YV - 35.56))
u = s.part("upsu:TMUX7219", "U805", "TMUX7219", (XS, YS), part="tmux7219")
vdd = u["VDD"]
path(vdd, (XS, YS - 33.02), dots=[(XS, YS - 15.24), (XS, YS - 30.48)])
label("VAMP", (XS, YS - 33.02), "u")
path(u["EN"], (XS - 12.7, YS - 5.08), (XS - 12.7, YS - 15.24), (XS, YS - 15.24))
path((XS, YS - 30.48), (XS + 7.62, YS - 30.48))
to_ground("C814", "100n", "c100n_c0g_1206", (XS + 7.62, YS - 30.48))
j = (XS, YS + 12.7)
path(u["VSS"], mv(u["VSS"], 0, 2.54), mv(u["GND"], 0, 2.54), u["GND"], dots=[j])
stub(j, "COM", "d")


def divider(x, top, refs, net_top):
    """A 56k over 10k divider down the column at x from net_top at top to COM, its twins beside it on the left.
    Returns the tap."""
    (r_top, r_top2), (r_bot, r_bot2) = refs
    a = two(r_top, "56k", "r56k_01b_0603", (x, top))
    a2 = two(r_top2, "56k", "r56k_01b_0603", (x - 10.16, top), dnp=True)
    b = two(r_bot, "10k", "r10k_01b_0603", a["2"])
    b2 = two(r_bot2, "10k", "r10k_01b_0603", a2["2"], dnp=True)
    for p, p2 in ((a["1"], a2["1"]), (a["2"], a2["2"]), (b["2"], b2["2"])):
        s.wire(p, p2)
        s.junction(p)
    s.junction(a2["2"])
    stub(a["1"], net_top, "u")
    stub(b["2"], "COM", "d")
    return a["2"]


t = divider(XS - 35.56, YS - 33.02, (("R812", "R813"), ("R814", "R815")), "OUT_SENSE")
path(u["S1"], (XS - 15.24, u["S1"][1]), (XS - 15.24, t[1]), (XS - 25.4, t[1]), t)
s.local("VFB_OUT", (XS - 25.4, t[1]))
t = divider(XS - 35.56, YS + 12.7, (("R816", "R817"), ("R818", "R819")), "BALL_A")
path(u["S2"], (XS - 15.24, u["S2"][1]), (XS - 15.24, t[1]), (XS - 25.4, t[1]), t)
s.local("VFB_REG", (XS - 25.4, t[1]))
path(u["SEL"], (XS - 12.7, u["SEL"][1]), (XS - 12.7, YS + 25.4), (XS + 15.24, YS + 25.4), dots=[(XS + 5.08, YS + 25.4)])
label("SENSE_SEL", (XS + 15.24, YS + 25.4), "r")
to_ground("R842", "100k", "r100k_0603", (XS + 5.08, YS + 25.4))
path(u["D"], (XS + 15.24, YS), (xf, YS))
s.local("V_FB", (XS + 15.24, YS))

# ------------------------------------------------------------------------------------------- current loop
XA, XI, YI = 325.12, 426.72, YV        # U803, U804; U803 sits lower, its output on U804's feedback row
YA = YI + 22.86
s.note("Current loop: U803 multiplies IMON by 12.5 (R830, R832); U804 integrates against ISET (DAC_I through R840) "
       "with C807 and R836 beside R847;\nD804 pulls SET down. Q807 keeps IO near SET.", (XA - 48.26, YI - 71.12))
# U803: IMON x (1 + 11.5k / 1k)
u = amp("U803", (XA, YA), "SD_A", "SDC_A", "C812", "C816", "C819")
s.wire((XA - 38.1, YA - 7.62), u["+IN"])
label("IMON", (XA - 38.1, YA - 7.62), "l")
xf3, yf3 = XA - 30.48, YA + 38.1
path(u["-IN"], (xf3, YA - 5.08), (xf3, yf3))
r = twin("R830", "R831", "11.5k", "r11k5_01_0603", (XA + 5.08, yf3), "l", "d")
path(r["2"], (XA - 22.86, yf3), (xf3, yf3))
s.local("IA_FB", (XA - 22.86, yf3))
r = twin("R832", "R833", "1k", "r1k_01_0603", (xf3, yf3), "d", "l")
stub(r["2"], "COM", "d")
xf, yf = XI - 30.48, YI + 38.1
r = twin("R834", "R835", "10k", "r10k_0603", (XA + 33.02, YA - 7.62), "r", "d")
path(u["OUT"], (XA + 25.4, YA - 7.62), r["1"], dots=[(XA + 20.32, YA - 7.62)])
s.local("IA", (XA + 25.4, YA - 7.62))
path((XA + 20.32, YA - 7.62), (XA + 20.32, yf3), (XA + 5.08, yf3))
path(r["2"], (XI - 45.72, YA - 7.62), (xf, YA - 7.62))
s.local("I_FB", (XI - 45.72, YA - 7.62))
# U804: integrates ISET - IA / 10k into C807
u = amp("U804", (XI, YI), "SD_I", "SDC_I", "C813", "C817", "C820")
r = twin("R840", "R841", "10k", "r10k_0603", (XI - 45.72, YI - 7.62), "r", "u")
s.wire((XI - 50.8, YI - 7.62), r["1"])
label("DAC_I", (XI - 50.8, YI - 7.62), "l")
path(r["2"], (XI - 35.56, YI - 7.62), u["+IN"])
s.local("ISET", (XI - 35.56, YI - 7.62))
y2 = YI + 58.42
path(u["-IN"], (xf, YI - 5.08), (xf, y2), dots=[(xf, YA - 7.62), (xf, yf)])
d = diode("Diode:1N4148WS", "D804", "1N4148WS", "1n4148ws", (XI + 45.72, YI - 7.62), "r")
path(u["OUT"], (XI + 30.48, YI - 7.62), d["K"], dots=[(XI + 20.32, YI - 7.62), (XI + 35.56, YI - 7.62)])
s.local("IO", (XI + 30.48, YI - 7.62))
c = twin("C807", "C808", "10n", "c10n_np0_0603", (XI + 17.78, yf), "l", "d")
path((XI + 20.32, YI - 7.62), (XI + 20.32, yf), c["1"])
r = twin("R836", "R837", "1k", "r1k_01_0603", (XI - 5.08, yf), "l", "d")
beside(r, "R847", "1k", "r1k_01_0603", "l", "u")
path(c["2"], (XI + 2.54, yf), r["1"])
s.local("I_CI", (XI + 2.54, yf))
s.wire(r["2"], (xf, yf))
q = clamp_pnp("Q807", (XI + 35.56, YI - 7.62), YI + 20.32)
d2 = diode("Diode:1N4148WS", "D805", "1N4148WS", "1n4148ws", (XI + 2.54, y2), "r")
s.wire((xf, y2), d2["K"])
path(d2["A"], (XI + 20.32, y2), (XI + 35.56, y2), q["C"])
s.local("QI_C", (XI + 20.32, y2))
r838 = twin("R838", "R839", "100k", "r100k_0603", (XI + 53.34, YI + 20.32), "r", "d")
path(q["B"], (XI + 45.72, YI + 20.32), r838["1"])
s.local("QI_B", (XI + 45.72, YI + 20.32))

# ------------------------------------------------------------------------------------------- SET
xs = XI + 76.2
s.note("SET: R802 from the LT3081's pin; Q801 (KILL) and Q802 (-5V lost) pull SET down after it;\nC803 to COM. "
       "REG_TEMP and IMON to COM.", (XI + 45.72, YI - 50.8))
r = twin("R802", "R803", "1.5k", "r1k5_2512", (xs, YI - 27.94), "d", "r")
stub(r["1"], "SET_PIN", "u")
bus = [(xs, YI - 7.62), (xs, YI + 20.32), (xs, YI + 33.02), (xs, YI + 50.8)]
path(r["2"], *bus, (xs, YI + 71.12), dots=bus)
path(d["A"], (XI + 66.04, YI - 7.62), (xs, YI - 7.62))
s.local("SET", (XI + 66.04, YI - 7.62))
path(r838["2"], (xs, YI + 20.32))
c = twin("C803", "C804", "4.7n", "c4n7_np0_0603", (xs + 12.7, YI + 33.02), "d", "r", gap=12.7)
s.wire((xs, YI + 33.02), c["1"])
stub(c["2"], "COM", "d")
for ref, y, gate in (("Q801", YI + 50.8, "KILL"), ("Q802", YI + 71.12, "-5V")):
    lib, value, key = (("Transistor_FET:BSS138", "BSS138BK", "bss138bk") if ref == "Q801" else
                       ("upsu:BSP129", "BSP129", "bsp129"))
    q = s.part(lib, ref, value, (xs + 20.32, y + 5.08), mirror="y", part=key)
    s.wire((xs, y), q["D"])
    stub(q["S"], "COM", "d")
    g = q["G"]
    if gate == "KILL":
        stub(g, "KILL", "r", 7.62)
    else:
        path(g, mv(g, 5.08), mv(g, 5.08, 2.54))
        label("-5V", mv(g, 5.08, 2.54), "d")

s.save(ROOT / "hardware" / "channel" / "linear.kicad_sch")

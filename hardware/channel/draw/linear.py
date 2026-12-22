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
    Sink: R807 536 Ω from SINK_E to -5V (4.85-5.15 V), VBE 0.60-0.75 V (BCP56 Rev 11 p. 6 gives none at 8 mA;
    0.65 V at 25 °C by the model): (4.85 - 0.75) / 541 = 7.6 mA to (5.15 - 0.6) / 531 = 8.6 mA. Q804 takes
    33.75 V x 8.6 mA = 0.29 W at most (0.65 W on the standard footprint, p. 2); R807 39 mW.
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
    REG_TEMP: TEMP sources 1 µA/°C, ±10 µA (3081fc p. 4); R811 2 kΩ gives 0.27 V at 125 °C at most, under TEMP's
    OUT + 0.4 V with OUT at 0 V (p. 10). C821 filters it (0.2 ms).
    IMON: R809 1 kΩ 0.1%, 0.2 V/A (290-330 µA at 1.5 A, p. 3); the control sheet adds the 10 kΩ to PB15 (pins.md).
    ILIM open, the internal limit active; NC free (p. 10). SD and SDCOM of each LTC2057 float with 10 nF between
    them (2057f p. 22).
    Output: C801 4.7 µF 50 V X7R (1.97 µF at 29.4 V, parts.csv); C802 22 µF ±20%, 40 mΩ at most at 100 kHz, 50 V
    (MA50V p. 4). R801: RLP25FEGR050, 50 mΩ 3 W on 3 cm² of pad copper; pads 2 and 3 sense. D806: PMEG6020ER, 2 A,
    60 V. R804, R805: 0 Ω 1206, 2 A rated (UNI-ROYAL p. 5); L801 DLW5BTM102TQ2L (2.5 A, 34 mΩ) if fitted.
    Loads: VAMP 5.8 mA (from MID_F, or from +9V3 while MID_F is under about 9 V); -5V 5.8 mA (amplifiers) + 8.6 mA
    (sink) + 0.05 mA (nothing else) = 14.5 mA; +5V nothing fitted (U806, unfitted, would take 2.4 mA, SBOS662C
    p. 5); 3V3, 3V3P and 10V nothing.
Every loop resistor and capacitor has an unfitted twin of the same size between the same nets (a spare pad pair).
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Linear stage: LT3081, loops, sensing, sink, fail-safe load, output", paper="A2")
flags = iter(range(1, 20))
tps = iter(range(801, 860))

SHAPES = {"COM": "passive", "MID_F": "passive", "+9V3": "passive", "+5V": "passive", "-5V": "passive",
          "OUT": "passive", "OUT_SENSE": "passive", "OUT_RTN": "passive", "DAC_V": "input", "DAC_I": "input",
          "SENSE_SEL": "input", "KILL": "input", "IMON": "output", "REG_TEMP": "output"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}
SUPPLIES = {"COM", "VAMP", "-5V", "+5V", "+9V3", "MID_F"}

X = [40.64 + 66.04 * i for i in range(8)]
Y = [101.6 + 66.04 * j for j in range(5)]


def label(net, at, d):
    """A port for the sheet's ports, else a local label, at a wire's end that runs in direction d."""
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


def bent(pin, net, d, at):
    """A pin above or below the body: a short wire out, then sideways away from the centre to a label."""
    dx, dy = STEP[d]
    corner = (pin[0], round(pin[1] + dy * 2.54, 2))
    way = "l" if pin[0] <= at[0] else "r"
    end = (round(corner[0] + STEP[way][0] * 5.08, 2), corner[1])
    s.wire(pin, corner, end)
    label(net, end, way)


def place(lib, ref, value, at, key, nets, rot=0, mirror=None, dnp=False):
    """A part whose every pin in nets runs a short wire away from the body to its net's label; None: unconnected."""
    p = s.part(lib, ref, value, at, rot=rot, mirror=mirror, part=key, dnp=dnp)
    for pin, net in nets.items():
        c = p[pin]
        d = side(c, at)
        if net is None:
            s.no_connect(c)
        elif d in "ud" and net not in SUPPLIES:
            bent(c, net, d, at)
        else:
            stub(c, net, d)
    return p


def passives(x, y, items):
    """Two-pin parts across a column at x, one under another from y, each from a net on its left to one on its
    right: (ref, value, key, left net, right net[, unfitted]). Device:R or Device:C by the reference."""
    for i, (ref, value, key, a, b, *dnp) in enumerate(items):
        lib = "Device:R" if ref.startswith("R") else "Device:C"
        place(lib, ref, value, (x, round(y + 10.16 * i, 2)), key, {"1": a, "2": b}, rot=90, dnp=bool(dnp))


def pair(x, y, ref, twin, value, key, a, b):
    """A loop part and its unfitted twin, the spare pad pair beside it."""
    passives(x, y, [(ref, value, key, a, b), (twin, value, key, a, b, True)])


def diode(lib, ref, value, at, key, anode, cathode, rot=0):
    """K on the left, A on the right (rot 0); rot 180 turns it round."""
    place(lib, ref, value, at, key, {"1": cathode, "2": anode}, rot=rot)


def note(text, at):
    s.note(text, at)


def flag(net, at):
    """PWR_FLAG on a supply that only ports or diodes bring here."""
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG08{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    """A test point with a short wire down to its net's label."""
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


def amp(ref, at, plus, minus, out, sd, sdcom):
    return place("upsu:LTC2057HV", ref, "LTC2057HV", at, "ltc2057hv",
                 {"+IN": plus, "-IN": minus, "OUT": out, "V+": "VAMP", "V-": "-5V", "~{SD}": sd, "SDCOM": sdcom,
                  "NC": None})


s.note("Linear stage (design 4.6 and 4.4): simulation/models/linear.inc as drawn parts. Every net that leaves is a "
       "port; COM is the isolated side's ground. Unfitted R and C beside each loop part are spare pad pairs.",
       (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- supplies
note("VAMP, the amplifiers' supply: MID_F or +9V3, whichever is higher (D807, D808). D809 holds a lost -5V at COM.\n"
     "VAMP: C810 (1 µF) and C811-C813 at U802-U804's V+, C814 at U805. -5V: C815-C817 at U802-U804's V-. "
     "MID_F: C809 at U801's IN.", (25.4, 30.48))
diode("Device:D_Schottky", "D807", "BAT46WJ", (35.56, 45.72), "bat46wj", "MID_F", "VAMP", rot=180)
diode("Device:D_Schottky", "D808", "BAT46WJ", (35.56, 55.88), "bat46wj", "+9V3", "VAMP", rot=180)
diode("Device:D_Schottky", "D809", "BAT46WJ", (35.56, 66.04), "bat46wj", "-5V", "COM", rot=180)
caps = [("C810", "1u", "c1u_0603", "VAMP"), ("C811", "100n", "c100n_100v_0805", "VAMP"),
        ("C812", "100n", "c100n_100v_0805", "VAMP"), ("C813", "100n", "c100n_100v_0805", "VAMP"),
        ("C814", "100n", "c100n_100v_0805", "VAMP"), ("C815", "100n", "c100n_0603", "-5V"),
        ("C816", "100n", "c100n_0603", "-5V"), ("C817", "100n", "c100n_0603", "-5V"),
        ("C809", "100n", "c100n_100v_0805", "MID_F")]
for i, (ref, value, key, top) in enumerate(caps):
    place("Device:C", ref, value, (73.66 + 10.16 * i, 50.8), key, {"1": top, "2": "COM"})
for i, net in enumerate(("COM", "VAMP", "-5V", "+9V3", "MID_F", "+5V")):
    flag(net, (177.8 + 12.7 * i, 40.64))

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["SET", "SET_PIN", "VSET", "V_FB", "VFB_OUT", "VFB_REG", "VO", "IA", "ISET", "IO", "VAMP", "REG_OUT",
               "OUT_B", "IMON", "REG_TEMP", "KILL", "FS_S", "SINK_E", "IBALL", "COM"]
note("Test points for the bench", (271.78, 30.48))
for i, net in enumerate(TEST_POINTS):
    tp(net, (274.32 + 7.62 * i, 43.18))

# ------------------------------------------------------------------------------------------- power path
note("Regulator and output: U801 from MID_F; C801 at its OUT; R801 the 50 mΩ ballast (pads 2 and 3 sense);\n"
     "C802 the polymer; L801 (unfitted) bridged by R804 and R805; D806 across the terminals; R806 keeps the loop "
     "closed if OUT_SENSE opens.", (X[0] - 15.24, Y[0] - 22.86))
place("upsu:LT3081", "U801", "LT3081", (X[0], Y[0]), "lt3081",
      {"IN": "MID_F", "SET": "SET_PIN", "ILIM": None, "OUT": "REG_OUT", "IMON": "IMON", "TEMP": "REG_TEMP",
       "NC": None})
passives(X[1] - 12.7, Y[0] - 7.62, [("C801", "4.7u", "c4u7_1206", "REG_OUT", "COM")])
place("Device:R_Shunt", "R801", "50m", (X[1] + 12.7, Y[0]), "r50m_kelvin_2512",
      {"1": "REG_OUT", "2": "BALL_A", "3": "BALL_B", "4": "OUT_B"}, rot=90)
place("Device:C_Polarized", "C802", "22u", (X[2], Y[0] - 7.62), "ma50v22m6x6", {"1": "OUT_B", "2": "COM"}, rot=90)
place("Device:L_Coupled_1243", "L801", "DLW5BTM102", (X[2] + 25.4, Y[0] + 10.16), "dlw5btm102",
      {"1": "OUT_B", "2": "OUT", "4": "COM", "3": "OUT_RTN"}, dnp=True)
passives(X[3] + 7.62, Y[0] - 7.62, [("R804", "0", "r0_1206", "OUT_B", "OUT"),
                                    ("R805", "0", "r0_1206", "COM", "OUT_RTN"),
                                    ("R806", "100", "r100r_0603", "OUT_B", "OUT_SENSE")])
diode("Device:D", "D806", "PMEG6020ER", (X[3] + 7.62, Y[0] + 20.32), "pmeg6020er", "OUT_RTN", "OUT", rot=180)

# ------------------------------------------------------------------------------------------- current amplifier
note("Unfitted: U806 (INA240A1, x20) across the\nballast's sense pads, 1 V/A at IBALL", (X[4] - 15.24, Y[0] - 22.86))
place("upsu:INA240A1D", "U806", "INA240A1", (X[4], Y[0]), "ina240a1",
      {"IN+": "BALL_A", "IN-": "BALL_B", "VS": "+5V", "GND": "COM", "REF1": "COM", "REF2": "COM", "OUT": "IBALL",
       "NC": None}, dnp=True)
s.part("Device:C", "C822", "100n", (X[4] + 30.48, Y[0]), part="c100n_0603", dnp=True)
stub((X[4] + 30.48, Y[0] - 3.81), "+5V", "u")
stub((X[4] + 30.48, Y[0] + 3.81), "COM", "d")

# ------------------------------------------------------------------------------------------- sink, fail-safe
note("8 mA sink to -5V (Q804, R807) and the fail-safe load (Q803, R808),\nwhich conducts once -5V is lost. "
     "Layout: Q803 needs 6 cm² of copper on its tab (OUT_B):\nup to 31 mA and 0.94 W with a battery holding 33 V "
     "on OUT, Tj 121 °C at 55 °C ambient", (X[5] - 15.24, Y[0] - 22.86))
q = place("Transistor_BJT:BCP56", "Q804", "BCP56", (X[5], Y[0]), "bcp56", {"1": "COM", "2": "OUT_B", "3": "SINK_E"})
s.wire(q["4"], q["2"])     # the tab, also the collector
passives(X[5] + 25.4, Y[0] + 12.7, [("R807", "536", "r536r_0603", "SINK_E", "-5V")])
place("upsu:BSP129", "Q803", "BSP129", (X[6], Y[0]), "bsp129", {"G": "-5V", "D": "OUT_B", "S": "FS_S"})
passives(X[6] + 25.4, Y[0] + 12.7, [("R808", "91", "r91r_1206", "FS_S", "COM")])

# ------------------------------------------------------------------------------------------- SET
note("SET: R802 from the LT3081's pin; Q801 (KILL) and Q802 (-5V lost) pull SET down after it;\nC803 to COM. "
     "REG_TEMP and IMON to COM.", (X[0] - 15.24, Y[1] - 22.86))
pair(X[0], Y[1] - 10.16, "R802", "R803", "1.5k", "r1k5_2512", "SET_PIN", "SET")
pair(X[0], Y[1] + 12.7, "C803", "C804", "4.7n", "c4n7_np0_0603", "SET", "COM")
place("Transistor_FET:BSS138", "Q801", "BSS138BK", (X[1], Y[1]), "bss138bk", {"G": "KILL", "D": "SET", "S": "COM"})
place("upsu:BSP129", "Q802", "BSP129", (X[2], Y[1]), "bsp129", {"G": "-5V", "D": "SET", "S": "COM"})
passives(X[3], Y[1] - 10.16, [("R811", "2k", "r2k_0603", "REG_TEMP", "COM"),
                             ("C821", "100n", "c100n_0603", "REG_TEMP", "COM")])
pair(X[3], Y[1] + 12.7, "R809", "R810", "1k", "r1k_01_0603", "IMON", "COM")

# ------------------------------------------------------------------------------------------- voltage sense
note("Voltage sense: 56k over 10k from OUT_SENSE (after the ballast) and from REG_OUT's sense pad;\nU805 joins S1 "
     "to V_FB while SENSE_SEL is low (R842 holds it there)", (X[4] - 15.24, Y[1] - 22.86))
pair(X[4], Y[1] - 15.24, "R812", "R813", "56k", "r56k_01b_0603", "OUT_SENSE", "VFB_OUT")
pair(X[4], Y[1] + 5.08, "R814", "R815", "10k", "r10k_01b_0603", "VFB_OUT", "COM")
pair(X[5], Y[1] - 15.24, "R816", "R817", "56k", "r56k_01b_0603", "BALL_A", "VFB_REG")
pair(X[5], Y[1] + 5.08, "R818", "R819", "10k", "r10k_01b_0603", "VFB_REG", "COM")
place("upsu:TMUX7219", "U805", "TMUX7219", (X[6], Y[1]), "tmux7219",
      {"S1": "VFB_OUT", "S2": "VFB_REG", "SEL": "SENSE_SEL", "EN": "VAMP", "D": "V_FB", "VDD": "VAMP",
       "VSS": "COM", "GND": "COM"})
passives(X[7], Y[1], [("R842", "100k", "r100k_0603", "SENSE_SEL", "COM")])

# ------------------------------------------------------------------------------------------- voltage loop
note("Voltage loop: U802 compares VSET (DAC_V through R820) with V_FB; C805 and R822 its compensation;\n"
     "D801 pulls SET down. Q805 keeps VO near SET; Q806 keeps VO from falling far below OUT (R826 limits its "
     "current)", (X[0] - 15.24, Y[2] - 22.86))
pair(X[0], Y[2] - 10.16, "R820", "R821", "10k", "r10k_0603", "DAC_V", "VSET")
amp("U802", (X[1], Y[2]), "VSET", "V_FB", "VO", "SD_V", "SDC_V")
passives(X[1] - 12.7, Y[2] + 25.4, [("C818", "10n", "c10n_0603", "SD_V", "SDC_V")])
pair(X[2], Y[2] - 15.24, "C805", "C806", "560p", "c560p_np0_0603", "VO", "V_CV")
pair(X[2], Y[2] + 5.08, "R822", "R823", "36k", "r36k_0603", "V_CV", "V_FB")
diode("Device:D_Schottky", "D801", "BAT46WJ", (X[2], Y[2] + 25.4), "bat46wj", "SET", "VO")
place("Transistor_BJT:BC857", "Q805", "BC857B", (X[3], Y[2] - 7.62), "bc857b", {"B": "QV_B", "E": "VO", "C": "QV_C"})
diode("Diode:1N4148WS", "D802", "1N4148WS", (X[3], Y[2] + 7.62), "1n4148ws", "QV_C", "V_FB")
pair(X[3], Y[2] + 17.78, "R824", "R825", "100k", "r100k_0603", "QV_B", "SET")
place("Transistor_BJT:BC857", "Q806", "BC857B", (X[4], Y[2] - 7.62), "bc857b",
      {"B": "QVL_B", "E": "OUT_B", "C": "QVL_C"})
pair(X[4], Y[2] + 5.08, "R826", "R827", "22k", "r22k_0603", "QVL_C", "QVL_R")
diode("Diode:1N4148WS", "D803", "1N4148WS", (X[5], Y[2] - 7.62), "1n4148ws", "QVL_R", "VSET")
pair(X[5], Y[2] + 5.08, "R828", "R829", "100k", "r100k_0603", "QVL_B", "VO")

# ------------------------------------------------------------------------------------------- current loop
note("Current loop: U803 multiplies IMON by 12.5 (R830, R832); U804 integrates against ISET (DAC_I through R840) "
     "with C807 and R836;\nD804 pulls SET down. Q807 keeps IO near SET.", (X[0] - 15.24, Y[3] - 22.86))
amp("U803", (X[0], Y[3]), "IMON", "IA_FB", "IA", "SD_A", "SDC_A")
passives(X[0] - 12.7, Y[3] + 25.4, [("C819", "10n", "c10n_0603", "SD_A", "SDC_A")])
pair(X[1], Y[3] - 15.24, "R830", "R831", "11.5k", "r11k5_01_0603", "IA", "IA_FB")
pair(X[1], Y[3] + 5.08, "R832", "R833", "1k", "r1k_01_0603", "IA_FB", "COM")
pair(X[1], Y[3] + 25.4, "R834", "R835", "10k", "r10k_0603", "IA", "I_FB")
pair(X[2], Y[3] - 15.24, "R840", "R841", "10k", "r10k_0603", "DAC_I", "ISET")
amp("U804", (X[3], Y[3]), "ISET", "I_FB", "IO", "SD_I", "SDC_I")
passives(X[3] - 12.7, Y[3] + 25.4, [("C820", "10n", "c10n_0603", "SD_I", "SDC_I")])
pair(X[4], Y[3] - 15.24, "C807", "C808", "10n", "c10n_np0_0603", "IO", "I_CI")
pair(X[4], Y[3] + 5.08, "R836", "R837", "499", "r499r_0603", "I_CI", "I_FB")
diode("Diode:1N4148WS", "D804", "1N4148WS", (X[4], Y[3] + 25.4), "1n4148ws", "SET", "IO")
place("Transistor_BJT:BC857", "Q807", "BC857B", (X[5], Y[3] - 7.62), "bc857b", {"B": "QI_B", "E": "IO", "C": "QI_C"})
diode("Diode:1N4148WS", "D805", "1N4148WS", (X[5], Y[3] + 7.62), "1n4148ws", "QI_C", "I_FB")
pair(X[5], Y[3] + 17.78, "R838", "R839", "100k", "r100k_0603", "QI_B", "SET")

s.save(ROOT / "hardware" / "channel" / "linear.kicad_sch")

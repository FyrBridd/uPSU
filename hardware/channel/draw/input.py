# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws input.kicad_sch: sockets, fuse, reverse protection, input current, the 10 V rail and 3V3P.

    .venv/bin/python hardware/channel/draw/input.py

tests/test_hw_input.py checks every value below against its limit, with all tolerances at their worst.

Reverse protection: an ideal diode, LM74700-Q1 (TI ZHCSHV4G, the Chinese edition of SNOSD17G) driving an
NTMFS5C628NL (onsemi Rev. 1), source to the sockets
    No P-channel MOSFET of 40 V or more in stock gives its on-resistance at 4 V or less (design section 12).
    The pump holds the gate 8 V above ANODE at least, from ANODE at 3.2 V (p. 7), and stops at 13.9 V at most,
    inside VGS ±20 V (p. 1) and GATE to ANODE 15 V. On-resistance at most 3.3 mOhm at VGS 4.5 V (p. 2).
    At 4.5 V in and the fuse's 5 A, ANODE is 4.5 - 5 * 18.75m = 4.41 V, above the 3.9 V power-on (p. 6).
    C116 = 220n on VCAP: at least 0.1 µF and 10 x Ciss = 36 nF (p. 17) at -10%. C115 = 100n on ANODE (at least
    22 nF) and C117 = 4.7 µF on CATHODE (at least 100 nF); C117 also holds the drain when reversed leads pull
    ANODE down through the MOSFET's 4 nF Coss.

Suppressor: SMCJ30CA (Brightking, p. 3), changed from 33 V (design section 12)
    Stand-off 30 V with at most 1 µA, above 29.4 V. Breakdown at most 36.8 V, 48.4 V at 31 A: 0.374 Ohm. At
    15 A, half as much again as the lead sweep's most, it holds 42.4 V, inside the 50 V capacitors.

Damping: R101 = 100m in series with C101 (design section 12)
    Bench leads switched onto VIN's capacitors ring to nearly twice the supply; R101 damps that.
    tests/test_hw_input_surge.py, 29.4 V switched on through 0.5-5 µH leads of 20 and 50 mOhm, C101 at ±20%.
    Worst at 5 µH, 20 mOhm, C101 at -20%: 40.6 V on ANODE, 40.7 V on the INA237's pins, 40.9 V on VIN, 10.3 A
    in the suppressor. Worst in R101 at 0.5 µH: 139 A and 33 mJ, a metal plate.
    Reversed: -40.6 V on ANODE, 40.5 V across the MOSFET, -0.04 V on the INA237's pins, 10.1 A in the suppressor,
    all at 0.5 µH.

Input path at 2.6 A, hot and at its largest
    fuse 12.5m * 1.5 = 18.75m (Littelfuse 453, p. 2, nominal; x1.5 assumed); R102 10m * 1.01 * (1 + 200e-6 * 75)
    = 10.25m (ERJ-8BW, p. 2); L101 3.63m * 1.29 = 4.68m (SPM6530, p. 1): 33.7 mOhm. The ideal diode drops
    max(29 mV regulated (p. 6), 2.6 * 3.3m * 1.4 hot (Fig. 5) = 12 mV) = 29 mV.
    2.6^2 * 33.7m + 2.6 * 29m = 0.303 W <= 0.35 W, and 0.117 V lost.
    INA237 (ZHCSNF5A p. 5), changed from the INA226 (design section 12): bus 29.4 V <= 85 V;
    5 A * 10.25m = 51 mV <= 163.84 mV. VS from 3V3P, inside 2.7-5.5 V; address 0x40, A0 and A1 at GND (p. 17).
    SDA and SCL have no pull-ups here (Ruling AW): the primary sheet pulls them up to the Nucleo's own 3.3 V, so a
    Nucleo on its USB cannot lift an unpowered 3V3P through them. They take -0.3 to 6 V whatever VS is, and 5 mA
    at most (SBOSA20A, the English edition, p. 3); ALERT, which takes only VS + 0.3 V, is left open.

10 V rail: LM51581 (TI SNVSBZ7) as a SEPIC with a 1:1 coupled inductor
    FB: R110 = 27k, R111 = 3k: VOUT = 1.0 * (1 + 27/3) = 10.0 V (eq. 9, p. 24). With VREF 0.99-1.01 (p. 8)
    and 1% resistors: 0.99 * (1 + 26.73/3.03) = 9.72 V to 1.01 * (1 + 27.27/2.97) = 10.28 V, within ±3%.
    RT = 27k: f = 2.21e10 / (27k + 955) = 791 kHz (eq. 5, p. 18), ±11.8% (fsw2, p. 8) and 1% RT: 691-892 kHz.
    Duty at 4.38 V on the chip (4.5 V less the input path's 0.12 V) and 0.3 A: D = 0.74, below
    min(90%, 1 - 90.9 ns * 892 kHz) = 90% (DMAX1 and DMAX2, p. 8; eq. 12 and 13, p. 25).
    Switch peak, both windings' ripple added as if uncoupled (TI SNVR512): at 4.38 V, 37.6 µH, 691 kHz,
    10.28 V, windings hot: 1.34 A <= 0.85 * 1.63 A = 1.39 A (ILIM, p. 8).
    The margin is 3.4%, and kept: the ripple is only 0.125 A of the 1.34 A, so RT = 22k (841-1087 kHz) gives
    3.9%, and 68 µH gives 6.2% but has 60 in stock and takes the phase margin to 51°.
    Switch voltage at 29.4 V: 29.4 + 10.28 * 1.13 (OVP, p. 8) + 0.53 = 41.6 V <= 0.8 * 83 V = 66.4 V.
    Loop (SNVR512 current-mode model, continuous conduction): RCOMP 1k, CCOMP 470n, CHF 10n, output
    47 µF hybrid + 10 µF ceramic. Worst phase margin over L ±20%, f, C, ESR 0-30 mOhm, gm and ACS ±20%
    (typical only, p. 8), RCOMP, CCOMP and CHF: 59.3° at 4.38 V, 59.6° at 29.4 V. Nominal: 69° at
    0.86 kHz (4.5 V), 74° at 2.2 kHz (29.4 V).
    UVLO: R105 = 39k, R106 = 24k (eq. 1 and 2, p. 15): on at 1.5 * (1 + 39/24) = 3.94 V (3.69-4.19 V),
    off at 1.45 * 2.625 - 5 µA * 39k = 3.61 V (3.32-3.89 V), above BIAS's 3.2 V minimum (p. 6).
    C106 = 10n holds UVLO through dips; C107 = 47n: soft start 47n * 1 V / 10 µA = 4.7 ms (eq. 4, p. 17).
    MODE at 0 V: hiccup and spread spectrum off (p. 4), so a fan starting at 4.5 V only limits current.
    BIAS 100n and VCC 1 µF as TI recommends; PGOOD unused.

3V3P: TPS70933 (TI SBVS186G) from 10 V, enabled from 10 V alone
    EN must stay below 6.5 V (p. 4): R112 = R113 = 100k gives 10.28 * 1.13 * 101/(99 + 101) = 5.9 V at most
    and 9.72 * 99/(99 + 101) = 4.8 V at least, above 0.9 V (p. 6). Output 4.7 µF X5R, 25 V: 1.5 to 47 µF
    effective is needed (section 8.1.1, p. 15), so DC bias at 3.3 V may take up to 68% (assumed, not checked).
    No power-good output. Load: at most 47 mA, from 212.1 °C/W (DBV, p. 5) and TJ 125 °C, with 55 °C around it
    (the design's highest ambient, section 2): (125 - 55) / 212.1 / (10.3 - 3.3 V) = 47 mA.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Input: protection, input current, 10 V and 3V3P")
flags = iter(range(1, 10))


def gnd(at, rot=270):
    s.power("GNDP", at, rot=rot)


def flag(at):
    s.part("power:PWR_FLAG", f"#FLG01{next(flags):02d}", "PWR_FLAG", at)


def path(*points, dots=()):
    """A wire through the points, with a junction at each of dots."""
    s.wire(*points)
    for at in dots:
        s.junction(at)


def line(y, xs, label=None):
    """A horizontal wire through x positions, a junction at each inner one."""
    xs = sorted(xs)
    for a, b in zip(xs, xs[1:]):
        s.wire((a, y), (b, y))
    for x in xs[1:-1]:
        s.junction((x, y))


# ---------------------------------------------------------------------------------------- input and protection
s.note("Input: sockets, fuse, reverse protection, filter", (15.24, 27.94), size=2)
RAIL = 45.72
TAP_HI, TAP_LO = 99.06, 114.3      # the INA237's taps either side of R102
red = s.part("Connector_Generic:Conn_01x01", "J101", "red", (20.32, RAIL), mirror="y", part="fcr7350r")
black = s.part("Connector_Generic:Conn_01x01", "J102", "black", (20.32, 66.04), mirror="y", part="fcr7350b")
fuse = s.part("Device:Fuse", "F101", "5 A fast", (30.48, RAIL), rot=90, part="f0154005")
c_anode = s.part("Device:C", "C115", "100n", (36.83, 49.53), part="c100n_100v_0805")
tvs = s.part("Device:D_TVS", "D101", "SMCJ30CA", (48.26, 52.07), rot=90, part="smcj30ca")
# ideal diode: an N-channel MOSFET, source to the sockets, driven by U104
fet = s.part("Transistor_FET:NTMFS016N06CT1G", "Q101", "NTMFS5C628NL", (76.2, 48.26), rot=270, mirror="x",
             part="ntmfs5c628nl")
ideal = s.part("Power_Management:LM74700", "U104", "LM74700", (76.2, 71.12), part="lm74700")
c_pump = s.part("Device:C", "C116", "220n", (58.42, 59.69), part="c220n_0603")
shunt = s.part("Device:R", "R102", "10m", (106.68, RAIL), rot=90, part="erj8bw_10m")
filt = s.part("Device:L", "L101", "470n", (124.46, RAIL), rot=90, part="spm6530t_r47")
bulk = s.part("Device:C_Polarized", "C101", "100u", (137.16, 52.07), part="eehza1h101p")
damp = s.part("Device:R", "R101", "100m", (137.16, 62.23), part="r100m_2512")
path(red["1"], fuse["1"])
anode_x, cathode_x = ideal["ANODE"][0], ideal["CATHODE"][0]
line(RAIL, [fuse["2"][0], 36.83, 40.64, 48.26, anode_x, fet["S"][0]])
flag((40.64, RAIL))
path((36.83, RAIL), c_anode["1"])
gnd(c_anode["2"])
path((48.26, RAIL), tvs["A2"])
path(tvs["A1"], (48.26, 58.42))
gnd((48.26, 58.42))
# U104: ANODE, GATE and CATHODE straight up; the pump capacitor and EN back to ANODE
path((anode_x, RAIL), (anode_x, 55.88), ideal["ANODE"], dots=[(anode_x, 55.88)])
path(fet["G"], ideal["GATE"])
path((cathode_x, RAIL), ideal["CATHODE"])
c_cathode = s.part("Device:C", "C117", "4u7", (88.9, 49.53), part="c4u7_1206")
path((88.9, RAIL), c_cathode["1"])
gnd(c_cathode["2"])
path((anode_x, 55.88), c_pump["1"], (55.88, 55.88), dots=[c_pump["1"]])
path(c_pump["2"], (58.42, ideal["VCAP"][1]), ideal["VCAP"])
path(ideal["EN"], (55.88, ideal["EN"][1]), (55.88, 55.88))
path(ideal["GND"], (76.2, 83.82))
gnd((76.2, 83.82))
line(RAIL, [fet["D"][0], cathode_x, 88.9, TAP_HI, shunt["1"][0]])
line(RAIL, [shunt["2"][0], TAP_LO, filt["1"][0]])
line(RAIL, [filt["2"][0], 137.16, 142.24, 147.32])
path((137.16, RAIL), bulk["1"])
path(bulk["2"], damp["1"])
gnd(damp["2"])
flag((142.24, RAIL))
s.power("VIN", (147.32, RAIL))
line(66.04, [black["1"][0], 27.94, 33.02])
flag((27.94, 66.04))
gnd((33.02, 66.04))
s.note("C101 is the bulk capacitor,\nafter the MOSFET; R101 damps\nthe leads' ringing. The 10 µF\nceramics of the switching\nloop are on the flyback sheet.",
       (116.84, 78.74))

# ---------------------------------------------------------------------------------------- input current
s.note("Input current: INA237", (15.24, 83.82), size=2)
ina = s.part("Sensor_Energy:INA237", "U101", "INA237", (63.5, 119.38), mirror="y", part="ina237")
c_vs = s.part("Device:C", "C102", "100n", (68.58, 96.52), part="c100n_0603")
# the high side of R102, after fuse and MOSFET, and VBUS beside it
path((TAP_HI, RAIL), (TAP_HI, ina["Vbus"][1]), (TAP_HI, ina["Vin+"][1]), ina["Vin+"], dots=[(TAP_HI, ina["Vbus"][1])])
path(ina["Vbus"], (TAP_HI, ina["Vbus"][1]))
path((TAP_LO, RAIL), (TAP_LO, ina["Vin-"][1]), ina["Vin-"])
path(ina["VS"], (63.5, 92.71), (63.5, 90.17), dots=[(63.5, 92.71)])
s.power("3V3P", (63.5, 90.17), rot=90)
path((63.5, 92.71), c_vs["1"])
gnd(c_vs["2"], rot=0)
path(ina["GND"], (63.5, 134.62))
gnd((63.5, 134.62))
path(ina["A1"], (50.8, ina["A1"][1]), (50.8, ina["A0"][1]), ina["A0"], dots=[(50.8, ina["A1"][1])])
path((50.8, ina["A1"][1]), (50.8, 109.22))
gnd((50.8, 109.22), rot=90)
s.no_connect(ina["~{Alert}"])
path(ina["SDA"], (38.1, ina["SDA"][1]))
s.port("SDA", (38.1, ina["SDA"][1]), rot=180, shape="bidirectional")
path(ina["SCL"], (17.78, ina["SCL"][1]))
s.port("SCL", (17.78, ina["SCL"][1]), rot=180, shape="input")
s.note("SDA and SCL are pulled up on the primary sheet,\nto the Nucleo's 3.3 V (Ruling AW)", (17.78, 149.86))

# ---------------------------------------------------------------------------------------- 10 V rail
s.note("10 V rail: LM51581 as a SEPIC, 4.5-29.4 V in, 0.3 A out", (162.56, 27.94), size=2)
BUS = 50.8
u = s.part("upsu:LM51581", "U102", "LM51581", (279.4, 121.92), part="lm51581")
lc = s.part("Device:L_Coupled_1324", "L102", "47u", (311.15, 48.26), mirror="x", part="srf1280_470m")
c_in = s.part("Device:C", "C103", "4u7", (298.45, 54.61), part="c4u7_1206")
c_bias = s.part("Device:C", "C104", "100n", (287.02, 92.71), part="c100n_0603")
c_vcc = s.part("Device:C", "C105", "1u", (309.88, 120.65), part="c1u_0603")
c_cpl = s.part("Device:C", "C110", "4u7", (323.85, 49.53), part="c4u7_1206")
diode = s.part("Device:D", "D103", "PMEG6020ER", (334.01, 45.72), rot=180, part="pmeg6020er")
c_out = s.part("Device:C_Polarized", "C111", "47u", (345.44, 49.53), part="eehzc1h470p")
c_cer = s.part("Device:C", "C112", "10u", (355.6, 49.53), part="c10u_1206")
r_on = s.part("Device:R", "R105", "39k", (175.26, 104.14), part="r39k_0603")
r_off = s.part("Device:R", "R106", "24k", (175.26, 115.57), part="r24k_0603")
c_uvlo = s.part("Device:C", "C106", "10n", (165.1, 115.57), part="c10n_0603")
r_t = s.part("Device:R", "R107", "27k", (193.04, 120.65), part="r27k_0603")
c_ss = s.part("Device:C", "C107", "47n", (203.2, 123.19), part="c47n_0603")
r_fbt = s.part("Device:R", "R110", "27k", (215.9, 125.73), part="r27k_0603")
r_fbb = s.part("Device:R", "R111", "3k", (228.6, 125.73), part="r3k_0603")
r_comp = s.part("Device:R", "R109", "1k", (238.76, 128.27), part="r1k_0603")
c_comp = s.part("Device:C", "C108", "470n", (238.76, 135.89), part="c470n_0603")
c_hf = s.part("Device:C", "C109", "10n", (248.92, 128.27), part="c10n_0603")

s.power("VIN", (165.1, BUS), rot=180)
line(BUS, [165.1, 175.26, 279.4, 298.45, lc["1"][0]])
path((175.26, BUS), r_on["1"])
path((279.4, BUS), (279.4, 88.9), u["BIAS"], dots=[(279.4, 88.9)])
path((279.4, 88.9), c_bias["1"])
gnd(c_bias["2"])
gnd(c_in["2"])
path(lc["2"], (300.99, lc["2"][1]))
gnd((300.99, lc["2"][1]), rot=180)
# switch node: winding 1-3 to SW, and on through C110 to winding 2-4 and the rectifier
path(lc["3"], (316.23, 55.88), (316.23, u["SW"][1]), u["SW"], dots=[(316.23, 55.88)])
path((316.23, 55.88), (323.85, 55.88), c_cpl["2"])
line(lc["4"][1], [lc["4"][0], 323.85, diode["A"][0]])
line(RAIL, [diode["K"][0], 345.44, 355.6, 365.76, 378.46])
flag((365.76, RAIL))
s.power("10V", (378.46, RAIL))
for c in (c_out, c_cer):
    gnd(c["2"])
path(u["VCC"], (309.88, u["VCC"][1]))
gnd(c_vcc["2"])
s.no_connect(u["PGOOD"])
# the pins on the left, each to its own column, the upper rows furthest out
path(u["EN/UVLO/SYNC"], (175.26, u["EN/UVLO/SYNC"][1]), c_uvlo["1"], dots=[(175.26, u["EN/UVLO/SYNC"][1])])
path(r_on["2"], r_off["1"])
path(u["MODE"], (185.42, u["MODE"][1]), (185.42, 142.24))
path(u["RT"], r_t["1"])
path(u["SS"], c_ss["1"])
path(u["FB"], (228.6, u["FB"][1]), r_fbt["1"], dots=[(228.6, u["FB"][1])])
s.power("10V", r_fbt["2"], rot=270)
path(u["COMP"], (248.92, u["COMP"][1]), r_comp["1"], dots=[(248.92, u["COMP"][1])])
path(r_comp["2"], c_comp["1"])
GROUND = 142.24
for part in (c_uvlo, r_off, r_t, c_ss, r_fbb, c_comp, c_hf):
    path(part["2"], (part["2"][0], GROUND))
path(u["PGND"], (u["PGND"][0], GROUND))
path(u["AGND"], (u["AGND"][0], GROUND))
line(GROUND, [165.1, 175.26, 185.42, 193.04, 203.2, 228.6, 238.76, 248.92, u["PGND"][0], u["AGND"][0]])
gnd((165.1, GROUND), rot=180)
s.note("MODE at 0 V: no hiccup, no spread spectrum.\nUVLO on at 3.7-4.2 V, off at 3.3-3.9 V.", (190.5, 152.4))

# ---------------------------------------------------------------------------------------- 3V3P
s.note("3.3 V rail, input side: from 10 V alone", (162.56, 170.18), size=2)
ldo = s.part("upsu:TPS70933", "U103", "TPS70933", (210.82, 190.5), part="tps70933")
c_ldo_in = s.part("Device:C", "C113", "1u", (175.26, 191.77), part="c1u_0603")
r_en = s.part("Device:R", "R112", "100k", (185.42, 191.77), part="r100k_0603")
r_en_low = s.part("Device:R", "R113", "100k", (185.42, 201.93), part="r100k_0603")
c_ldo_out = s.part("Device:C", "C114", "4u7", (231.14, 191.77), part="c4u7_0805")
s.power("10V", (167.64, ldo["IN"][1]), rot=180)
line(ldo["IN"][1], [167.64, 175.26, 185.42, ldo["IN"][0]])
path(r_en["2"], (195.58, r_en["2"][1]), (195.58, ldo["EN"][1]), ldo["EN"], dots=[r_en["2"]])
path(r_en["2"], r_en_low["1"])
line(ldo["OUT"][1], [ldo["OUT"][0], 231.14, 241.3])
s.power("3V3P", (241.3, ldo["OUT"][1]))
LDO_GROUND = 208.28
for part in (c_ldo_in, c_ldo_out):
    path(part["2"], (part["2"][0], LDO_GROUND))
path(r_en_low["2"], (185.42, LDO_GROUND))
path(ldo["GND"], (ldo["GND"][0], LDO_GROUND))
line(LDO_GROUND, [170.18, 175.26, 185.42, ldo["GND"][0], 231.14])
gnd((170.18, LDO_GROUND), rot=180)
s.no_connect(ldo["NC"])
s.note("3V3P has no power-good output. Load it with at most 47 mA. At 55 °C around U103:\n"
       "(125 - 55 °C) / 212 °C/W / (10.3 - 3.3 V) = 47 mA.", (167.64, 218.44))

s.save(ROOT / "hardware" / "channel" / "input.kicad_sch")

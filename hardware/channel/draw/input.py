# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws input.kicad_sch: sockets, fuse, reverse protection, input current, the 10 V rail and 3V3P.

    .venv/bin/python hardware/channel/draw/input.py

tests/test_hw_input.py checks every value below against its limit, with all tolerances at their worst.

Reverse protection (Infineon IPD90P04P4L-04 Rev. 1.2)
    The gate is pulled to GNDP; a 12 V zener holds VGS within its -16 V rating (p. 1) at 29.4 V:
    |VGS| <= 12.6 V (MMSZ5242B, p. 3). R101 = 22k: (29.4 - 11.4) / 21.78k = 0.83 mA, 10 mW in the zener,
    15 mW in R101.
    At 4.5 V in and 2.6 A, |VGS| = 4.5 - 2.6 * (18.75m + 8.25m) = 4.43 V: just under the 4.5 V at which
    RDS(on) is specified (p. 2). Fig. 6 (p. 5) shows about 5 mOhm at 4 V, typical.

Input path at 2.6 A, hot and at its largest
    fuse 12.5m * 1.5 = 18.75m (Littelfuse 453, p. 2, nominal; x1.5 assumed); MOSFET 6.6m * 1.25 = 8.25m
    (p. 2 and Fig. 8, p. 5); R102 10m * 1.01 * (1 + 200e-6 * 75) = 10.25m (ERJ-8BW, p. 2); L101 3.63m * 1.29
    = 4.68m (SPM6530, p. 1). Sum 41.9 mOhm: 2.6^2 * 41.9m = 0.283 W <= 0.35 W, and 0.11 V lost.
    INA226 (SBOS547C p. 5): bus 29.4 V <= 36 V; 5 A * 10.25m = 51 mV <= 81.92 mV.

10 V rail: LM51581 (TI SNVSBZ7) as a SEPIC with a 1:1 coupled inductor
    FB: R110 = 27k, R111 = 3k: VOUT = 1.0 * (1 + 27/3) = 10.0 V (eq. 9, p. 24). With VREF 0.99-1.01 (p. 8)
    and 1% resistors: 0.99 * (1 + 26.73/3.03) = 9.72 V to 1.01 * (1 + 27.27/2.97) = 10.28 V, within ±3%.
    RT = 27k: f = 2.21e10 / (27k + 955) = 791 kHz (eq. 5, p. 18), ±11.8% (fsw2, p. 8) and 1% RT: 691-892 kHz.
    Duty at 4.39 V on the chip (4.5 V less the input path's 0.11 V) and 0.3 A: D = 0.74, below
    min(90%, 1 - 90.9 ns * 892 kHz) = 90% (DMAX1 and DMAX2, p. 8; eq. 12 and 13, p. 25).
    Switch peak, both windings' ripple added as if uncoupled (TI SNVR512): at 4.39 V, 37.6 µH, 691 kHz,
    10.28 V, windings hot: 1.34 A <= 0.85 * 1.63 A = 1.39 A (ILIM, p. 8).
    Switch voltage at 29.4 V: 29.4 + 10.28 * 1.13 (OVP, p. 8) + 0.53 = 41.6 V <= 0.8 * 83 V = 66.4 V.
    Loop (SNVR512 current-mode model, continuous conduction): RCOMP 1k, CCOMP 470n, CHF 10n, output
    47 µF hybrid + 10 µF ceramic. Worst phase margin over L ±20%, f, C, ESR 0-30 mOhm, gm and ACS ±20%
    (typical only, p. 8), RCOMP, CCOMP and CHF: 59.3° at 4.39 V, 59.6° at 29.4 V. Nominal: 69° at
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
red = s.part("Connector_Generic:Conn_01x01", "J101", "red", (20.32, RAIL), mirror="y", part="fcr7350r")
black = s.part("Connector_Generic:Conn_01x01", "J102", "black", (20.32, 66.04), mirror="y", part="fcr7350b")
fuse = s.part("Device:Fuse", "F101", "5 A fast", (35.56, RAIL), rot=90, part="f0154005")
tvs = s.part("Device:D_TVS", "D101", "SMBJ33CA", (45.72, 52.07), rot=90, part="smbj33ca")
fet = s.part("Transistor_FET:Q_PMOS_GDS", "Q101", "IPD90P04P4L-04", (60.96, 48.26), rot=90, part="ipd90p04p4l04")
zener = s.part("Device:D_Zener", "D102", "12V", (71.12, 52.07), rot=270, part="mmsz5242b")
pull = s.part("Device:R", "R101", "22k", (60.96, 62.23), part="r22k_0603")
shunt = s.part("Device:R", "R102", "10m", (86.36, RAIL), rot=90, part="erj8bw_10m")
filt = s.part("Device:L", "L101", "470n", (104.14, RAIL), rot=90, part="spm6530t_r47")
bulk = s.part("Device:C_Polarized", "C101", "100u", (116.84, 52.07), part="eehza1h101p")
path(red["1"], fuse["1"])
line(RAIL, [fuse["2"][0], 45.72, fet["D"][0]])
path((45.72, RAIL), tvs["A2"])
path(tvs["A1"], (45.72, 58.42))
gnd((45.72, 58.42))
line(RAIL, [fet["S"][0], 71.12, 81.28, shunt["1"][0]])
path((71.12, RAIL), zener["K"])
path(fet["G"], pull["1"], (71.12, 58.42), zener["A"], dots=[pull["1"]])
path(pull["2"], (60.96, 68.58))
gnd((60.96, 68.58))
line(RAIL, [shunt["2"][0], 93.98, filt["1"][0]])
line(RAIL, [filt["2"][0], 116.84, 121.92, 134.62])
path((116.84, RAIL), bulk["1"])
path(bulk["2"], (116.84, 58.42))
gnd((116.84, 58.42))
flag((121.92, RAIL))
s.power("VIN", (134.62, RAIL))
line(66.04, [black["1"][0], 27.94, 33.02])
flag((27.94, 66.04))
gnd((33.02, 66.04))
s.note("C101 is the bulk capacitor, after the MOSFET.\nThe 10 µF ceramics of the switching loop are on the flyback sheet.",
       (99.06, 71.12))

# ---------------------------------------------------------------------------------------- input current
s.note("Input current: INA226", (15.24, 83.82), size=2)
ina = s.part("Sensor_Energy:INA226", "U101", "INA226", (63.5, 119.38), mirror="y", part="ina226")
c_vs = s.part("Device:C", "C102", "100n", (68.58, 96.52), part="c100n_0603")
r_sda = s.part("Device:R", "R103", "4k7", (43.18, 115.57), part="r4k7_0603")
r_scl = s.part("Device:R", "R104", "4k7", (25.4, 118.11), part="r4k7_0603")
# the high side of R102, after fuse and MOSFET, and VBUS beside it
path((81.28, RAIL), (81.28, ina["Vbus"][1]), (81.28, ina["Vin+"][1]), ina["Vin+"], dots=[(81.28, ina["Vbus"][1])])
path(ina["Vbus"], (81.28, ina["Vbus"][1]))
path((93.98, RAIL), (93.98, ina["Vin-"][1]), ina["Vin-"])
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
path(ina["SDA"], r_sda["2"], (38.1, ina["SDA"][1]), dots=[r_sda["2"]])
s.port("SDA", (38.1, ina["SDA"][1]), rot=180, shape="bidirectional")
path(ina["SCL"], r_scl["2"], (17.78, ina["SCL"][1]), dots=[r_scl["2"]])
s.port("SCL", (17.78, ina["SCL"][1]), rot=180, shape="input")
for r in (r_sda, r_scl):
    path(r["1"], (r["1"][0], 106.68))
    s.power("3V3P", (r["1"][0], 106.68), rot=90)

# ---------------------------------------------------------------------------------------- 10 V rail
s.note("10 V rail: LM51581 as a SEPIC, 4.5-29.4 V in, 0.3 A out", (142.24, 27.94), size=2)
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

s.power("VIN", (147.32, BUS), rot=180)
line(BUS, [147.32, 175.26, 279.4, 298.45, lc["1"][0]])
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
s.note("3.3 V rail, input side: from 10 V alone", (142.24, 170.18), size=2)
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

s.save(ROOT / "hardware" / "channel" / "input.kicad_sch")

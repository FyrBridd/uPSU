# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/bench.kicad_sch: what the user and the bench reach on the isolated side (design sections
4.6 and 6): the output sockets, the coaxial output, the load-step switch and the controller's debug header. Run
with the project's Python; tests in tests/test_hw_bench.py.

    .venv/bin/python hardware/channel/draw/bench.py

Sockets: J1001 (red, FCR7350R) is OUT, J1002 (black, FCR7350B) is OUT_RTN, the return the linear sheet gives the
    sockets, the coax and the load step. OUT_SENSE joins OUT at NT1001 only, a net tie the layout puts on J1001's
    pad, so the voltage loop senses at the socket (R806 on the linear sheet holds it if the track opens).
Coax: J1003 (BWSMA-KE-Z001): centre OUT, shell OUT_RTN, for the noise measurement; 60 V AC (p. 6) against 35 V.

Load step: Q1001 (NTMFS5C628NL, onsemi Rev. 3) between LS_D and OUT_RTN; the external resistor goes on J1004
    (KF301, 300 V, 16 A) between OUT and LS_D. Its on-resistance is specified at VGS 4.5 V at the least (p. 2),
    more than 3V3 gives, so U1001 (SN74LV1T34, TI SCLS743A) on +5V, with C1001 = 100 nF, drives the gate through
    R1001 = 100 Ohm. +5V is 4.83-5.17 V; VOH is VCC - 0.1 V at -20 µA (p. 7), 4.73 V at least, and R1003 =
    1 MOhm, the gate's pull-down to COM, draws 5.26 µA at most. U1001's input is LOAD_STEP: VIH 2.11 V at most at
    VCC 5.5 V (p. 7), against 3V3's 3.248 V; its inputs take -0.5 to 7 V whatever VCC is (pp. 1, 6) and leak 1 µA
    at most, VCC 0 to 5.5 V (p. 7). R1002 = 100 kOhm holds LOAD_STEP to COM (pins.csv: low, received here), so a
    blank controller, one in reset (its pins float) or an unpowered one leaves the output low and the MOSFET off;
    with +5V gone U1001 drives nothing and R1003 holds the gate at COM. Gate drive: VOL/VOH within 0.35 V at 8 mA,
    VCC 4.5 V (p. 7), so the gate charges at about 8 mA, a few µs for the MOSFET's tens of nC. At 2 A, the
    channel's limit, RDS(on) of a few mOhm loses milliwatts. VDS 60 V (p. 1) against OUT's 35 V. D1001
    (PMEG6020ER) across the terminals takes a wound resistor's inductive current at turn-off. Off, Q1001 leaks at most 10 µA at 25 °C (p. 2) through the
    external resistor. OUT_RTN is COM through R805 (0 Ohm, linear sheet), so the gate drive is against COM.

Debug header: J1005 (DC3-2.54-20PAS) with the ST-LINK/V2-ISOL's 20-pin SWD pinout (UM1075 Rev 10, Table 5, p.
    13): 1 and 2 VAPP to 3V3, 7 SWDIO, 9 SWCLK, 15 NRST, 3, 5, 12, 18 and 20 on COM. Open, as Table 5 leaves them
    unconnected: 4, 6, 8, 11, 16, 17 and 19 (the ST-LINK's own 3.3 V); 10 and 14, the ISOL's SWIM pins, which a
    grounded pin would short; 13, SWO, optional and unused. COM is the output's return, not the PC's ground: use the
    ST-LINK/V2-ISOL.
    Back-powering: the ST-LINK's target-side buffers run from VAPP, so plugged into an unpowered channel it drives
    nothing into 3V3. A powered channel with an unpowered ST-LINK: only the STM32's own pull-ups on PA13 and NRST
    (25 kOhm at least, DS12288 p. 133) meet its pins, 0.14 mA each at most. With no ST-LINK, nothing.

Loads: 3V3: the ST-LINK's VAPP sense while one is fitted, and 34 µA through R1002 while LOAD_STEP is high
    (3.377 V / 99 kOhm). +5V: U1001, 10 µA at most, 1.5 mA more with its input at 3.4 V (p. 7, ΔICC), and 5.3 µA
    in R1003 while the step is on. Nothing from -5V, +9V3, -9V3, 3V3P or 10V.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Bench: output sockets, coax, load step, debug header", paper="A4")
tps = iter(range(1001, 1060))
flags = iter(range(1, 20))

SHAPES = {"COM": "passive", "3V3": "passive", "+5V": "passive", "OUT": "passive", "OUT_RTN": "passive",
          "OUT_SENSE": "output",
          "LOAD_STEP": "input", "SWDIO": "bidirectional", "SWCLK": "output", "NRST": "bidirectional"}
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


def two(ref, value, key, p1, d="d"):
    """A resistor or capacitor with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81), rot={"d": 0, "u": 180, "r": 90, "l": 270}[d],
               part=key)
    assert p["1"] == mv(p1), (ref, p["1"], p1)
    return p


def flag(at):
    """A PWR_FLAG standing on a wire's end."""
    s.part("power:PWR_FLAG", f"#FLG10{next(flags):02d}", "PWR_FLAG", at)


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Bench (design 4.6, 6): sockets, coax, load step and debug header, all on the isolated side.\nEvery net that "
       "leaves is a port. Sums in bench.py.", (25.4, 22.86), size=1.5)

# ------------------------------------------------------------------------------------------- sockets and coax
s.note("Sockets: OUT_SENSE meets OUT only at NT1001,\non J1001's pad. Coax J1003 for noise.", (25.4, 33.02))
YO, YR = 53.34, 81.28
j1 = s.part("Connector_Generic:Conn_01x01", "J1001", "OUT +", (101.6, YO), part="fcr7350r")
j2 = s.part("Connector_Generic:Conn_01x01", "J1002", "OUT -", (101.6, YR), part="fcr7350b")
nt = s.part("Device:NetTie_2", "NT1001", "NetTie", mv((86.36, YO), 0, -2.54), rot=270, part="nettie")
assert nt["2"] == (86.36, YO) and nt["1"] == mv((86.36, YO), 0, -5.08), (nt["1"], nt["2"])
cx = s.part("Connector:Conn_Coaxial", "J1003", "SMA", (83.82, 66.04), part="bwsma")
path((33.02, YO), j1["1"], dots=[(50.8, YO), nt["2"]])
label("OUT", (33.02, YO), "l")
path(nt["1"], (86.36, 45.72), (33.02, 45.72))
label("OUT_SENSE", (33.02, 45.72), "l")
path((50.8, YO), (50.8, cx["1"][1]), cx["1"])
path((33.02, YR), j2["1"], dots=[(cx["2"][0], YR)])
label("OUT_RTN", (33.02, YR), "l")
s.wire(cx["2"], (cx["2"][0], YR))

# ------------------------------------------------------------------------------------------- load step
s.note("Load step: an external resistor on J1004 from OUT to LS_D, switched by Q1001.\nU1001 drives its gate from "
       "+5V (4.73 V at least); R1002 holds LOAD_STEP low and R1003\nthe gate: off with the controller blank, in reset "
       "or unpowered, and with +5V gone.\nD1001 takes the resistor's inductance.", (119.38, 33.02))
YL = 78.74
u = s.part("74xGxx:74LVC1G34", "U1001", "SN74LV1T34", (157.48, YL), part="sn74lv1t34")
vcc, gnd = u["5"], u["3"]
s.no_connect(u["1"])
r = two("R1002", "100k", "r100k_0603", (132.08, YL))
stub(r["2"], "COM", "d")
path((124.46, YL), u["2"], dots=[r["1"]])
label("LOAD_STEP", (124.46, YL), "l")
path(vcc, (vcc[0], 50.8), dots=[(vcc[0], 55.88)])
label("+5V", (vcc[0], 50.8), "u")
c = two("C1001", "100n", "c100n_0603", (142.24, 55.88))
stub(c["2"], "COM", "d")
path((vcc[0], 55.88), (134.62, 55.88), dots=[c["1"]])
flag((134.62, 55.88))
path(gnd, (gnd[0], 96.52), dots=[(gnd[0], 93.98)])
label("COM", (gnd[0], 96.52), "d")
s.wire((gnd[0], 93.98), (160.02, 93.98))
flag((160.02, 93.98))
r = two("R1001", "100", "r100r_0603", (182.88, YL), "r")
path(u["4"], (172.72, YL), r["1"])
s.local("LS_DRV", (172.72, YL))
q = s.part("Transistor_FET:NTMFS016N06CT1G", "Q1001", "NTMFS5C628NL", (213.36, YL), part="ntmfs5c628nl")
r1003 = two("R1003", "1M", "r1m_0603", (195.58, YL))
stub(r1003["2"], "COM", "d")
path(r["2"], (198.12, YL), q["4"], dots=[r1003["1"]])
s.local("LS_G", (198.12, YL))
stub(q["1"], "OUT_RTN", "d")                    # sources 1, 2 and 3
d = s.part("Device:D", "D1001", "PMEG6020ER", (228.6, 59.69), rot=270, part="pmeg6020er")
assert d["1"] == (228.6, 55.88) and d["2"] == (228.6, 63.5), (d["1"], d["2"])
j = s.part("Connector:Screw_Terminal_01x02", "J1004", "LOAD", (259.08, 60.96), part="kf301")
assert j["1"] == (254.0, 60.96) and j["2"] == (254.0, 63.5), (j["1"], j["2"])
path(q["5"], (215.9, 63.5), (218.44, 63.5), j["2"], dots=[d["2"]])
s.local("LS_D", (218.44, 63.5))
path(d["1"], (228.6, 50.8), (248.92, 50.8), (248.92, 60.96), j["1"], dots=[(238.76, 50.8)])
stub((238.76, 50.8), "OUT", "u")

# ------------------------------------------------------------------------------------------- debug header
s.note("Debug header, ST-LINK/V2-ISOL 20-pin, SWD (UM1075 Table 5): grounds on 3, 5, 12, 18, 20; its SWIM\npins "
       "(10, 14) and its unconnected pins open. COM is the output's return, not the PC's ground.", (25.4, 101.6))
XJ, YJ = 50.8, 139.7
h = s.part("Connector_Generic:Conn_02x10_Odd_Even", "J1005", "ST-LINK", (XJ, YJ), part="dc3_20")
top = YJ - 20.32
path(h["1"], (XJ - 7.62, h["1"][1]), (XJ - 7.62, top), (XJ + 10.16, top), (XJ + 10.16, h["2"][1]), h["2"],
     dots=[(XJ + 2.54, top)])
stub((XJ + 2.54, top), "3V3", "u")
path(h["3"], (XJ - 12.7, h["3"][1]), (XJ - 12.7, h["5"][1]), h["5"])
label("COM", (XJ - 12.7, h["3"][1]), "l")
for n, net in (("7", "SWDIO"), ("9", "SWCLK"), ("15", "NRST")):
    stub(h[n], net, "l", 5.08)
xb = XJ + 12.7
path(h["12"], (xb, h["12"][1]), (xb, h["20"][1] + 5.08), dots=[(xb, h["18"][1]), (xb, h["20"][1])])
s.wire(h["18"], (xb, h["18"][1]))
s.wire(h["20"], (xb, h["20"][1]))
label("COM", (xb, h["20"][1] + 5.08), "d")
for n in ("4", "6", "8", "10", "11", "13", "14", "16", "17", "19"):
    s.no_connect(h[n])

# ------------------------------------------------------------------------------------------- test points
s.note("Test points.", (127.0, 116.84))
for i, net in enumerate(["3V3", "LOAD_STEP", "LS_G", "LS_D", "OUT", "OUT_RTN", "OUT_SENSE", "COM"]):
    tp(net, (132.08 + 10.16 * i, 129.54))

s.save(ROOT / "hardware" / "channel" / "bench.kicad_sch")

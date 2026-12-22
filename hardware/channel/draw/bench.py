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
SUPPLIES = {"COM", "3V3", "+5V", "OUT", "OUT_RTN"}


def label(net, at, d):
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


def bent(pin, net, d, at, reach=5.08):
    dx, dy = STEP[d]
    corner = (pin[0], round(pin[1] + dy * 2.54, 2))
    way = "l" if pin[0] <= at[0] else "r"
    end = (round(corner[0] + STEP[way][0] * reach, 2), corner[1])
    s.wire(pin, corner, end)
    label(net, end, way)


def place(lib, ref, value, at, key, nets, rot=0, mirror=None, length=2.54, lengths=None):
    """Each pin in nets runs a short wire away from the body to its net's label; None: unconnected. lengths: a
    wire's length by pin."""
    p = s.part(lib, ref, value, at, rot=rot, mirror=mirror, part=key)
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
            stub(c, net, d, (lengths or {}).get(pin, length))
    return p


def passives(x, y, items, step=10.16):
    for i, (ref, value, key, a, b) in enumerate(items):
        lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
        place(lib, ref, value, (x, round(y + step * i, 2)), key, {"1": a, "2": b}, rot=90)


def flag(net, at):
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG10{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


s.note("Bench (design 4.6, 6): sockets, coax, load step and debug header, all on the isolated side.\nEvery net that "
       "leaves is a port. Sums in bench.py.", (25.4, 22.86), size=1.5)

# ------------------------------------------------------------------------------------------- sockets and coax
s.note("Sockets: OUT_SENSE meets OUT only at NT1001,\non J1001's pad. Coax J1003 for noise.", (25.4, 33.02))
place("Connector_Generic:Conn_01x01", "J1001", "OUT +", (38.1, 50.8), "fcr7350r", {"1": "OUT"}, mirror="y")
place("Connector_Generic:Conn_01x01", "J1002", "OUT -", (38.1, 63.5), "fcr7350b", {"1": "OUT_RTN"}, mirror="y")
place("Device:NetTie_2", "NT1001", "NetTie", (76.2, 50.8), "nettie", {"1": "OUT_SENSE", "2": "OUT"})
place("Connector:Conn_Coaxial", "J1003", "SMA", (76.2, 66.04), "bwsma", {"1": "OUT", "2": "OUT_RTN"}, mirror="y")

# ------------------------------------------------------------------------------------------- load step
s.note("Load step: an external resistor on J1004 from OUT to LS_D, switched by Q1001.\nU1001 drives its gate from "
       "+5V (4.73 V at least); R1002 holds LOAD_STEP low and R1003\nthe gate: off with the controller blank, in reset "
       "or unpowered, and with +5V gone.\nD1001 takes the resistor's inductance.", (106.68, 33.02))
place("74xGxx:74LVC1G34", "U1001", "SN74LV1T34", (111.76, 76.2), "sn74lv1t34",
      {"1": None, "2": "LOAD_STEP", "3": "COM", "4": "LS_DRV", "5": "+5V"})
for i, net in enumerate(("+5V", "COM")):
    flag(net, (30.48 + 15.24 * i, 81.28))
passives(149.86, 55.88, [("R1002", "100k", "r100k_0603", "LOAD_STEP", "COM"),
                          ("R1003", "1M", "r1m_0603", "LS_G", "COM"),
                          ("R1001", "100", "r100r_0603", "LS_DRV", "LS_G"),
                          ("C1001", "100n", "c100n_0603", "+5V", "COM")])
place("Transistor_FET:NTMFS016N06CT1G", "Q1001", "NTMFS5C628NL", (180.34, 63.5), "ntmfs5c628nl",
      {"4": "LS_G", "5": "LS_D", "1": "OUT_RTN", "2": "OUT_RTN", "3": "OUT_RTN"})
place("Connector:Screw_Terminal_01x02", "J1004", "LOAD", (218.44, 55.88), "kf301", {"1": "OUT", "2": "LS_D"},
      lengths={"2": 12.7})
place("Device:D", "D1001", "PMEG6020ER", (243.84, 55.88), "pmeg6020er", {"1": "OUT", "2": "LS_D"}, rot=90)

# ------------------------------------------------------------------------------------------- debug header
s.note("Debug header, ST-LINK/V2-ISOL 20-pin, SWD (UM1075 Table 5): grounds on 3, 5, 12, 18, 20; its SWIM\npins "
       "(10, 14) and its unconnected pins open. COM is the output's return, not the PC's ground.", (25.4, 101.6))
DEBUG = {"1": "3V3", "2": "3V3", "7": "SWDIO", "9": "SWCLK", "15": "NRST",
         **{n: "COM" for n in ("3", "5", "12", "18", "20")},
         **{n: None for n in ("4", "6", "8", "10", "11", "13", "14", "16", "17", "19")}}
place("Connector_Generic:Conn_02x10_Odd_Even", "J1005", "ST-LINK", (63.5, 142.24), "dc3_20", DEBUG)

# ------------------------------------------------------------------------------------------- test points
s.note("Test points.", (127.0, 116.84))
for i, net in enumerate(["3V3", "LOAD_STEP", "LS_G", "LS_D", "OUT", "OUT_RTN", "OUT_SENSE", "COM"]):
    tp(net, (132.08 + 10.16 * i, 129.54))

s.save(ROOT / "hardware" / "channel" / "bench.kicad_sch")

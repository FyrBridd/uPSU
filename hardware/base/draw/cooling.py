# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws cooling.kicad_sch: the fan's switch and the thermostat, from the old primary sheet. Parked for the base board,
not built (README.md). Run with the project's Python; tests in tests/test_hw_cooling.py.

    .venv/bin/python hardware/base/draw/cooling.py

"The Nucleo" is the primary controller, which the base board will carry: FAN comes from it and FAN_TEMP goes to it.
NUC_3V3 is its own 3.3 V, 3.0-3.6 V. 3V3B is the base board's 3.3 V, 3.234-3.366 V, not designed yet.

Fan: J201 (JST XH): pin 1 10V, pin 2 FAN_D, the drain of Q201 (AO3416, AOS Rev 5) with its source on GNDP.
    The AO3416's on-resistance is specified down to VGS 1.8 V (34 mOhm at most at 5 A; 26 mOhm at 2.5 V), VGS(th)
    0.4-1.1 V, IGSS 10 µA at most (p. 2); VDS 20 V, VGS ±8 V (p. 1). (The AO3400A it replaces is specified only
    from 2.5 V.) D205 (PMEG6020ER) takes the fan's turn-off current to 10V. FAN drives the gate through R208 = 10k.
    FAN rests high: R209 = 10k from FAN_PU, which D206 (BAS116) feeds from 3V3B. With the Nucleo missing
    the gate sits at 3.234 - 0.95 (BAS116 at 0 °C) - 10 µA x 20.3k = 2.08 V at least, above 1.8 V, so the fan runs;
    with the Nucleo driving FAN high, 3.0 - 10 µA x 10.2k = 2.90 V. With FAN low: (3.37 - 0.3) / 9.9k = 0.31 mA
    from 3V3B. With the board unpowered and FAN high, D206 is reversed and leaks at most 80 nA into 3V3B. VDS 20 V
    against 10.28 V and D205's 0.53 V: 54%.

Thermostat: U202 (TMP709, SBOS583B) on 3V3B with C202 = 100 nF. SET to GNDP through R210, 44.2 kOhm 0.1%:
    RSET = 0.0012 T^2 - 0.9308 T + 96.147 (kOhm, p. 9) gives 60.5 °C, ±3 °C (p. 5): 57.5-63.5 °C, above the 55 °C
    ambient. HYST to VCC: 10 °C. OT (open drain, 6 V whatever VCC is, p. 4) is FAN_TEMP, pulled up by R211 = 10k
    to NUC_3V3, not 3V3B, so it cannot feed an unpowered 3V3B. The Nucleo reads it and turns the fan on; nothing
    joins OT to the fan's gate (design section 12): the fan already runs whenever the Nucleo is not there to stop
    it.

Loads: 3V3B: TMP709 55 µA at most (p. 5), 0.31 mA through R209 while FAN is low. 10V: the fan through J201.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Base board, parked: fan and thermostat", paper="A4")

SHAPES = {"FAN": "input", "FAN_TEMP": "output", "3V3B": "passive", "NUC_3V3": "passive"}
GLOBAL = {"GNDP", "10V"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    """A port for a net that leaves the sheet, a global label for the input side's rails, a local label otherwise;
    its text runs in direction d."""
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


# ------------------------------------------------------------------------------------------- fan
s.note("Fan: Q201 switches the fan's return. FAN is pulled up from 3V3B\nthrough D206 and R209, so the fan runs "
       "without the Nucleo.", (21.59, 27.94))
YF = 76.2
r209 = two("R209", "10k", "r10k_0603", (35.56, 68.58))
d = s.part("Diode:BAS21", "D206", "BAS116", (35.56, 59.69), rot=90, part="bas116")
assert d["1"] == (35.56, 55.88) and d["3"] == (35.56, 63.5), (d["1"], d["3"])
s.no_connect(d["2"])
stub(d["1"], "3V3B", "u", 5.08)
path(d["3"], (35.56, 66.04), r209["1"])
s.local("FAN_PU", (35.56, 66.04))
r208 = two("R208", "10k", "r10k_0603", (43.18, YF), "r")
path((27.94, YF), r208["1"], dots=[r209["2"]])
label("FAN", (27.94, YF), "l")
q = s.part("Transistor_FET:AO3400A", "Q201", "AO3416", (68.58, YF), part="ao3416")
path(r208["2"], (53.34, YF), q["1"])
s.local("FAN_G", (53.34, YF))
stub(q["2"], "GNDP", "d")
d = s.part("Device:D", "D205", "PMEG6020ER", (83.82, 57.15), rot=270, part="pmeg6020er")
assert d["1"] == (83.82, 53.34) and d["2"] == (83.82, 60.96), (d["1"], d["2"])
j = s.part("Connector_Generic:Conn_01x02", "J201", "FAN", (114.3, 58.42), part="b2b_xh")
assert j["1"] == (109.22, 58.42) and j["2"] == (109.22, 60.96), (j["1"], j["2"])
path(q["3"], (71.12, 60.96), (73.66, 60.96), j["2"], dots=[d["2"]])
s.local("FAN_D", (73.66, 60.96))
path(d["1"], (83.82, 48.26), (104.14, 48.26), (104.14, 58.42), j["1"], dots=[(91.44, 48.26)])
stub((91.44, 48.26), "10V", "u", 5.08)

# ------------------------------------------------------------------------------------------- thermostat
s.note("Thermostat: U202 trips at 60.5 °C (57.5-63.5 °C), 10 °C hysteresis.\nThe controller reads FAN_TEMP; "
       "R211 pulls it to NUC_3V3, not 3V3B.", (21.59, 104.14))
XT, YT = 85.09, 142.24
t = s.part("upsu:TMP709", "U202", "TMP709", (XT, YT), part="tmp709")
YV = YT - 15.24
set_, hyst, vcc, gnd, ot = t["1"], t["4"], t["5"], t["2"], t["3"]
path((46.99, YV), (vcc[0], YV), vcc, dots=[(62.23, YV), (72.39, YV)])
stub((62.23, YV), "3V3B", "u", 5.08)
path(hyst, (72.39, hyst[1]), (72.39, YV))      # crosses SET's wire: HYST goes up to VCC, SET down to GNDP
c = two("C202", "100n", "c100n_0603", (46.99, YV))
stub(c["2"], "GNDP", "d")
r = two("R210", "44.2k", "r44k2_01_0603", (57.15, set_[1]))
stub(r["2"], "GNDP", "d")
path(set_, (64.77, set_[1]), r["1"])
s.local("TSET", (64.77, set_[1]))
stub(gnd, "GNDP", "d")
r = two("R211", "10k", "r10k_0603", (102.87, ot[1]), "u")
stub(r["2"], "NUC_3V3", "u")
path(ot, (113.03, ot[1]), dots=[r["1"]])
label("FAN_TEMP", (113.03, ot[1]), "r")

# ------------------------------------------------------------------------------------------- test points
s.note("Test points", (165.1, 27.94))
for ref, net, x in (("TP214", "FAN", 170.18), ("TP215", "FAN_TEMP", 182.88)):
    s.part("Connector:TestPoint", ref, "", (x, 40.64))
    stub((x, 40.64), net, "d")

s.save(ROOT / "hardware" / "base" / "cooling.kicad_sch")

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws channel.kicad_sch: the seven sheets of one channel, wired to each other.

    .venv/bin/python hardware/channel/draw/channel.py

Signals run left to right. On the left, the input side: trips_input, whose ground is GNDP. In the middle, the three
sheets that hold the barrier's parts: flyback (T401, T1), link (the isolator U501, the MID watcher's optocoupler
U504, and C504, the barrier capacitor, not fitted) and housekeeping (T601, T2); their input-side ports are on their left
edge and their isolated ports on the right. On the right, the isolated side, whose ground is COM: trips_output, linear
and control. Ports on the left go to the inlet sheet, those on the right to the outlet sheet. VIN, 10V, 3V3P and
GNDP are global and need no wire here.

Every wire runs in a lane of its own in the gap between two columns; a net that also reaches the next gap crosses
above the sheets on a row of its own (sheet.Sheet.route). The rows of pins in the middle column sit 1.27 mm off
those of the columns either side, so two pins facing each other never share a row.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

HERE = ROOT / "hardware" / "channel"

# To the inlet sheet (left) and to the outlet sheet (right), in the order of the channel's pins on board.kicad_sch
INLET = ["RUN_SET", "RUN_OFF", "BUTTON_N", "TEST_PULSE", "TEST_FITTED", "RUN", "HK_OFF", "BOOT0_P", "RX_P", "TX_P",
         "TRIP_PWM_P", "MID_OVER_N", "MID_OK", "V10_OK"]
OUTLET = ["+5V", "3V3", "COM", "OUT", "OUT_SENSE", "OUT_RTN", "LOAD_STEP", "NRST", "SWCLK", "SWDIO"]

# x of each column's left edge and its width; the gaps between them are where the wires run
LABELS_L, A, B, C, LABELS_R = 25.4, 63.5, 152.4, 266.7, 381.0
WIDE_A, WIDE = 38.1, 50.8
TOP = 60.96             # the lowest of the rows above the sheets; the others are above it

# (file, left edge, right edge, top), each edge's ports from the top, "" an empty row
SHEETS = [
    ("trips_input.kicad_sch", A, WIDE_A, 72.39,
     ["RUN_SET", "RUN_OFF", "BUTTON_N", "TEST_PULSE", "TEST_FITTED", "RUN", "MID_OK", "V10_OK"],
     ["GATE_DRV", "ISENSE", "ISENSE_RTN", "", "GATE_P", "OUTPUT_ENABLE_P"]),
    ("flyback.kicad_sch", B, WIDE, 71.12,
     ["GATE_DRV", "ISENSE", "ISENSE_RTN"],
     ["VSW", "MID", "MID_F", "RECT_DRV", "BLEED_CMD", "V3_BAD", "+9V3", "+5V", "3V3", "COM"]),
    ("link.kicad_sch", B, WIDE, 111.76,
     ["GATE_P", "OUTPUT_ENABLE_P", "", "TRIP_PWM_P", "TX_P", "RX_P", "BOOT0_P", "MID_OVER_N"],
     ["GATE_OUT", "OUTPUT_ENABLE", "TRIP_PWM", "TX", "RX", "BOOT0", "MID", "3V3", "COM"]),
    ("housekeeping.kicad_sch", B, WIDE, 149.86,
     ["HK_OFF"],
     ["+9V3", "-9V3", "+5V", "-5V", "3V3", "COM"]),
    ("trips_output.kicad_sch", C, WIDE, 72.39,
     ["VSW", "MID", "RECT_DRV", "V3_BAD", "GATE_OUT", "OUTPUT_ENABLE", "TRIP_PWM", "", "+9V3", "+5V", "-5V", "3V3",
      "COM"],
     ["GATE_CMD", "RECT_CMD", "THR", "TRIPPED", "TRIP_RESET", "KILL", "OUT"]),
    ("linear.kicad_sch", C, WIDE, 120.65,
     ["MID_F", "", "+9V3", "+5V", "-5V", "COM"],
     ["KILL", "DAC_V", "DAC_I", "IMON", "REG_TEMP", "SENSE_SEL", "OUT", "OUT_SENSE", "OUT_RTN"]),
    ("control.kicad_sch", C, WIDE, 158.75,
     ["MID", "VSW", "BLEED_CMD", "TX", "RX", "BOOT0", "", "+9V3", "-9V3", "+5V", "-5V", "3V3", "COM"],
     ["GATE_CMD", "RECT_CMD", "THR", "TRIPPED", "TRIP_RESET", "DAC_V", "DAC_I", "IMON", "REG_TEMP", "SENSE_SEL", "OUT",
      "OUT_SENSE", "LOAD_STEP", "NRST", "SWCLK", "SWDIO"]),
]
REGIONS = [(LABELS_L, A), (A + WIDE_A, B), (B + WIDE, C), (C + WIDE, LABELS_R)]
# Nets that cross above a column take the rows from TOP upwards in this order; their ports sit on those rows
ABOVE = ["HK_OFF", "BOOT0_P", "RX_P", "TX_P", "TRIP_PWM_P", "MID_OVER_N", "COM", "3V3", "+5V"]
# The outlet's other ports, beside the pins they join
OUTLET_ROWS = {"OUT": 139.7, "OUT_SENSE": 142.24, "OUT_RTN": 144.78, "LOAD_STEP": 193.04, "NRST": 195.58,
               "SWCLK": 198.12, "SWDIO": 200.66}


def shapes(file: str) -> dict[str, str]:
    text = (HERE / file).read_text()
    return dict(re.findall(r'\(hierarchical_label\s+"([^"]*)"\s+\(shape\s+(\w+)\)', text))


def shape(net: str) -> str:
    """The port's shape on the channel: output if a sheet drives it, input if every sheet only reads it."""
    found = {shapes(file)[net] for file, *_ in SHEETS if net in shapes(file)}
    for kind in ("output", "bidirectional"):
        if kind in found:
            return kind
    return "input" if found == {"input"} else "passive"


s = sheet.Sheet("Channel: one isolated output and its input side", paper="A3")
ends: dict[str, list] = {}
for file, x, wide, y, left, right in SHEETS:
    height = 2.54 * (max(len(left), len(right)) + 2)
    for net, at in s.child(file, (x, y), (wide, height), left, right).items():
        ends.setdefault(net, []).append(at)

row = {net: round(TOP - 2.54 * i, 4) for i, net in enumerate(ABOVE)}
for net in INLET:
    pins = ends[net]
    at = (LABELS_L, row[net] if net in row else pins[0][1])
    s.port(net, at, rot=180, shape=shape(net))
    ends[net].append(at)
for net in OUTLET:
    at = (LABELS_R, row.get(net, OUTLET_ROWS.get(net)))
    s.port(net, at, shape=shape(net))
    ends[net].append(at)

order = ABOVE + [net for net in ends if net not in ABOVE]
s.route({net: ends[net] for net in order}, REGIONS, TOP)

# The barrier runs down the middle column
middle = B + WIDE / 2
s.line((middle, 30.48), (middle, 215.9))
s.note("INPUT SIDE: ground GNDP", (A, 30.48), size=2.54)
s.note("ISOLATED SIDE: ground COM", (middle + 5.08, 30.48), size=2.54)
s.note("Barrier (dashed). Only T401 (T1, flyback), T601 (T2, housekeeping), the isolator U501, the optocoupler U504\n"
       "and C504, not fitted (link), join the two sides. VIN, 10V, 3V3P and GNDP are global and stay on the input side.",
       (B - 25.4, 218.44))


s.save(HERE / "channel.kicad_sch")

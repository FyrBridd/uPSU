# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws board.kicad_sch, the whole board: input, primary controller, one channel and the bench sockets.

    .venv/bin/python hardware/channel/draw/channel.py
    .venv/bin/python hardware/channel/draw/board.py

Signals run left to right: the input sheet's I2C to the primary controller, the controller's signals to the
channel, the channel's isolated output to the bench sheet. Facing pins share a row, so each wire is straight. The
barrier runs through the channel (channel.kicad_sch); input and primary are on the input side, bench on the
isolated side.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

HERE = ROOT / "hardware" / "channel"
TOP = 50.8
I2C = ["SCL", "SDA"]
# The channel's ports, in the order channel.py lists them
PRIMARY = ["RUN_SET", "RUN_OFF", "BUTTON_N", "TEST_PULSE", "TEST_FITTED", "RUN", "HK_OFF", "BOOT0_P", "RX_P", "TX_P",
           "TRIP_PWM_P"]
BENCH = ["+5V", "3V3", "COM", "OUT", "OUT_SENSE", "OUT_RTN", "LOAD_STEP", "NRST", "SWCLK", "SWDIO"]

# (file, x, width, left ports, right ports)
SHEETS = [("input.kicad_sch", 25.4, 30.48, [], I2C),
          ("primary.kicad_sch", 81.28, 38.1, I2C, PRIMARY),
          ("channel.kicad_sch", 144.78, 50.8, PRIMARY, BENCH),
          ("bench.kicad_sch", 220.98, 30.48, BENCH, [])]

s = sheet.Sheet("Micro triple bench supply: one channel board", paper="A4")
ends: dict[str, list] = {}
regions = []
for file, x, wide, left, right in SHEETS:
    height = 2.54 * (max(len(left), len(right)) + 2)
    for net, at in s.child(file, (x, TOP), (wide, height), left, right).items():
        ends.setdefault(net, []).append(at)
    regions.append(x)
regions = [(x + wide, nxt) for (_, x, wide, *_), nxt in zip(SHEETS, regions[1:])]
s.route(ends, regions, TOP - 12.7)

middle = 144.78 + 50.8 / 2
s.line((middle, 30.48), (middle, 101.6))
s.note("INPUT SIDE: GNDP", (81.28, 33.02), size=2.54)
s.note("ISOLATED SIDE: COM", (middle + 5.08, 33.02), size=2.54)
s.note("Barrier (dashed): it runs through the channel sheet, where T1, T2, the isolator and C504 (not fitted) cross it.",
       (25.4, 104.14))

s.save(HERE / "board.kicad_sch")

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws board.kicad_sch, the module: the inlet, one channel and the outlet.

    .venv/bin/python hardware/channel/draw/inlet.py
    .venv/bin/python hardware/channel/draw/outlet.py
    .venv/bin/python hardware/channel/draw/channel.py
    .venv/bin/python hardware/channel/draw/board.py

Signals run left to right: from the input-side connector (J101, on the inlet sheet) through the channel to the
isolated-side connector (J1001, on the outlet sheet). Facing pins share a row, so each wire is straight. The barrier
runs through the channel (channel.kicad_sch); the inlet is on the input side, the outlet on the isolated side. VIN,
10V, 3V3P and GNDP are global and need no wire here.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

HERE = ROOT / "hardware" / "channel"
TOP = 50.8
# The channel's ports, in the order channel.py lists them
INLET = ["RUN_SET", "RUN_OFF", "BUTTON_N", "TEST_PULSE", "TEST_FITTED", "RUN", "HK_OFF", "BOOT0_P", "RX_P", "TX_P",
         "TRIP_PWM_P", "MID_OVER_N", "MID_OK", "V10_OK"]
OUTLET = ["+5V", "3V3", "COM", "OUT", "OUT_SENSE", "OUT_RTN", "LOAD_STEP", "NRST", "SWCLK", "SWDIO"]

# (file, x, width, left ports, right ports)
SHEETS = [("inlet.kicad_sch", 50.8, 38.1, [], INLET),
          ("channel.kicad_sch", 116.84, 50.8, INLET, OUTLET),
          ("outlet.kicad_sch", 193.04, 38.1, OUTLET, [])]

s = sheet.Sheet("Micro triple bench supply: one channel, plug-in module", paper="A4")
ends: dict[str, list] = {}
regions = []
for file, x, wide, left, right in SHEETS:
    height = 2.54 * (max(len(left), len(right)) + 2)
    for net, at in s.child(file, (x, TOP), (wide, height), left, right).items():
        ends.setdefault(net, []).append(at)
    regions.append(x)
regions = [(x + wide, nxt) for (_, x, wide, *_), nxt in zip(SHEETS, regions[1:])]
s.route(ends, regions, TOP - 12.7)

middle = 116.84 + 50.8 / 2
s.line((middle, 30.48), (middle, 101.6))
s.note("INPUT SIDE: GNDP", (50.8, 33.02), size=2.54)
s.note("ISOLATED SIDE: COM", (middle + 5.08, 33.02), size=2.54)
s.note("Barrier (dashed): it runs through the channel sheet, where T1, T2, the isolator, the optocoupler and C504 "
       "(not fitted) cross it.\n"
       "The module plugs into the test carrier, and later the base board, by J101 (inlet) and J1001 (outlet) only.",
       (25.4, 104.14))

s.save(HERE / "board.kicad_sch")

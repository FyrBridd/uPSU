# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/outlet.kicad_sch: the module's isolated-side connector, J1001, and nothing else (module
design, section 5). Run with the project's Python; tests in tests/test_hw_outlet.py.

    .venv/bin/python hardware/channel/draw/outlet.py

J1001 is wired from connectors.csv: a 2 x 8 pin header, HCTL PZ254-2-08-Z-8.5, of the same series as J101; inlet.py has
its figures. Every net is a port, COM too: the isolated side has no global labels.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import connectors  # noqa: E402
import sheet  # noqa: E402

# Ports, as this sheet sees them: what J1001 receives goes out to the channel
SHAPES = {"power": "passive", "in": "output", "out": "input", "both": "bidirectional"}

s = sheet.Sheet("Outlet: the module's isolated-side connector", paper="A4")
s.note("Outlet (module design 5): J1001, on the isolated side.", (25.4, 22.86), size=2)
s.note("Every pin as connectors.csv gives it; pins down, odd pins one row and even pins the other.\n"
       "9 and 10 are both COM, so either may be open. 8 is spare: not connected.", (25.4, 33.02))
j = s.part("Connector_Generic:Conn_02x08_Odd_Even", "J1001", "OUTLET", (91.44, 71.12), part="hdr_2x8")
for pin in connectors.read():
    if pin.connector != "outlet":
        continue
    x, y = j[str(pin.pin)]
    if pin.direction == "spare":
        s.no_connect((x, y))
        continue
    odd = pin.pin % 2
    end = (round(x + (-7.62 if odd else 7.62), 2), y)
    s.wire((x, y), end)
    s.port(pin.signal, end, rot=180 if odd else 0, shape=SHAPES[pin.direction])

s.save(ROOT / "hardware" / "channel" / "outlet.kicad_sch")

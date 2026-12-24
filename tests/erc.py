# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""ERC of one sheet tested alone, less the messages that come only from its supplies being driven on another sheet.

On the whole board (hardware/channel/board.kicad_sch) each supply has one driver: a regulator's power output or a
single PWR_FLAG, because two would be two power outputs on one net, an ERC error. A sheet tested alone then reports
the power pins on a supply that another sheet drives as not driven. Those messages, and only those, are dropped here;
tests/test_hw_board.py checks the whole board's ERC.
"""
import re

# Each shared supply and where the whole board drives it. The input side's three are driven on the inlet sheet in the
# module, and on the old input sheet for as long as that is the one under board.kicad_sch. For the base board's parked
# sheets, GNDP and 10V are driven on hardware/base/input.kicad_sch.
DRIVEN = {"GNDP": "inlet sheet, PWR_FLAG (input sheet, PWR_FLAG)", "10V": "inlet sheet, PWR_FLAG (input sheet, PWR_FLAG)",
          "3V3P": "inlet sheet, U103 (input sheet, U103)",
          "3V3B": "nothing yet: the base board's own 3.3 V regulator, to be designed (hardware/base/README.md)",
          "COM": "housekeeping sheet, PWR_FLAG", "+9V3": "housekeeping sheet, PWR_FLAG",
          "-9V3": "housekeeping sheet, PWR_FLAG", "+5V": "housekeeping sheet, U604",
          "-5V": "housekeeping sheet, U604", "3V3": "control sheet, PWR_FLAG"}


def alone(found: list, nl, own: tuple = ()) -> list:
    """found less each power pin reported not driven whose net is a supply driven on another sheet. own: the
    supplies the sheet drives itself, whose messages are kept."""
    out = []
    for v in found:
        m = re.match(r"/: Symbol (\S+) Pin (\S+) ", v.where)
        if v.type == "power_pin_not_driven" and m and nl.parts[m[1]].pins.get(m[2]) in set(DRIVEN) - set(own):
            continue
        out.append(v)
    return out

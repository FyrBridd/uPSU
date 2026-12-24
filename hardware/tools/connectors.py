# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads hardware/channel/connectors.csv, the module's two connectors. The module, its carrier and later the base
board are drawn from it; connectors.md says what the table means.
"""
import csv
import pathlib
from typing import NamedTuple

CHANNEL = pathlib.Path(__file__).resolve().parents[2] / "hardware" / "channel"
PIN_RATING = 3.0        # A: a 2.54 mm header pin


class Pin(NamedTuple):
    connector: str      # "inlet" or "outlet"
    pin: int
    signal: str         # the net's name; "spare" for a pin that is not connected
    direction: str      # as the module sees it: "power", "in", "out", "both" or "spare"
    ground: str         # the ground of the connector's side: "GNDP" or "COM"


def read(path=CHANNEL / "connectors.csv") -> list[Pin]:
    with open(path, newline="") as f:
        return [Pin(**{**row, "pin": int(row["pin"])}) for row in csv.DictReader(f)]


def signals(connector: str) -> dict[str, list[int]]:
    """Each signal of the connector and its pin numbers. Spares are not signals and are left out, so that no sheet
    joins them into a net; read() has them."""
    table: dict[str, list[int]] = {}
    for p in read():
        if p.connector == connector and p.direction != "spare":
            table.setdefault(p.signal, []).append(p.pin)
    if not table:
        raise KeyError(connector)
    return table

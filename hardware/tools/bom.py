# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes hardware/channel/bom.csv, the parts list of board.kicad_sch: one row per order code, test points left
out (they are bare copper), parts not fitted in rows of their own. Run with the project's Python; it needs KiCad 10
or Docker. tests/test_hw_board.py checks the file against the schematic.

    .venv/bin/python hardware/tools/bom.py
"""
import csv
import io
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import netlist  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARD = ROOT / "hardware" / "channel" / "board.kicad_sch"
BOM = ROOT / "hardware" / "channel" / "bom.csv"
COLUMNS = ["references", "quantity", "value", "mpn", "lcsc", "footprint", "fitted", "stock"]
# JLCPCB's stock of the scarce parts, read from their part pages on the day; anything else is plentiful
STOCK_DATE = "2026-12-23"
STOCK = {
    "LT3081ER#PBF": "33 (C117395) and 12 of LT3081ER#TRPBF (C670320)",
    "LM2901AVQDRQ1": "108", "SN74LVC1G0832DBVR": "679", "RT0603BRE0711K5L": "910",
    "LTC6900IS5#TRPBF": "10; the C grade LTC6900CS5 is the alternative", "TMUX1101DBVR": "61",
    "LT3032EDE-5#TRPBF": "75; the adjustable LT3032EDE (C117386) is the alternative",
}


def _order(ref: str) -> tuple:
    letters = re.match(r"[A-Z]+", ref)[0]
    return letters, int(ref[len(letters):])


def _value(parts) -> str:
    """One value for a row: a resistor's, capacitor's or inductor's, the same in every spelling, as the first
    reference spells it; any other part's values (a socket's colour, say) each once."""
    units = {"R": "Ω", "C": "F", "L": "H"}
    unit = {units.get(netlist.kind(p)) for p in parts}
    if len(unit) == 1 and None not in unit:
        found = {netlist.si(p.value, *unit) for p in parts}
        assert len(found) == 1, f"one order code, two values: {sorted((p.ref, p.value) for p in parts)}"
        return parts[0].value
    return " / ".join(dict.fromkeys(p.value for p in parts))


def rows(nl) -> list[dict]:
    groups = {}
    for p in nl.parts.values():
        if p.symbol == "Connector:TestPoint":
            continue
        key = (p.lcsc if p.lcsc != "by hand" else p.mpn, p.dnp)
        groups.setdefault(key, []).append(p)
    found = []
    for (_, dnp), parts in groups.items():
        parts.sort(key=lambda p: _order(p.ref))
        assert len({(p.mpn, p.footprint) for p in parts}) == 1, f"one order code, two parts: {[p.ref for p in parts]}"
        first = parts[0]
        found.append({"references": " ".join(p.ref for p in parts), "quantity": str(0 if dnp else len(parts)),
                      "value": _value(parts), "mpn": first.mpn, "lcsc": first.lcsc, "footprint": first.footprint,
                      "fitted": "no" if dnp else ("by hand" if first.lcsc == "by hand" else "yes"),
                      "stock": f"{STOCK_DATE}: {STOCK[first.mpn]}" if first.mpn in STOCK and not dnp else ""})
    return sorted(found, key=lambda r: (r["fitted"] == "no", _order(r["references"].split()[0])))


def text(nl) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows(nl))
    return out.getvalue()


if __name__ == "__main__":
    BOM.write_text(text(netlist.read(BOARD)))

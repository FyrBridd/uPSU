# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes a board's parts list, bom.csv beside its schematic: one row per order code, test points and bridged solder
jumpers left out (they are bare copper), parts not fitted in rows of their own, and what a part is bought with
(BOUGHT_WITH) in rows of its own. Run with the project's Python; it needs KiCad 10 or Docker. tests/test_hw_board.py
checks the module's file against the schematic, tests/test_hw_carrier.py the carrier's.

    .venv/bin/python hardware/tools/bom.py channel      # the module: hardware/channel/bom.csv
    .venv/bin/python hardware/tools/bom.py carrier      # the test carrier: hardware/carrier/bom.csv
"""
import argparse
import csv
import io
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import netlist  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARDS = {"channel": ROOT / "hardware" / "channel" / "board.kicad_sch",
          "carrier": ROOT / "hardware" / "carrier" / "carrier.kicad_sch"}
COLUMNS = ["references", "quantity", "value", "mpn", "lcsc", "footprint", "fitted", "stock"]
# JLCPCB's stock of every part with fewer than 1,000, read from their part pages on the day; every other order code had
# more. A part with fewer than 50 names its alternative
STOCK_DATE = "2026-12-30"
STOCK = {
    "LT3081ER#PBF": "33 (C117395) and 6 of LT3081ER#TRPBF (C670320), the same part on a reel",
    "LTC6900IS5#TRPBF": "9; the C grade LTC6900CS5#TRMPBF (C581010, 53) is the alternative, guaranteed from 0 to 70 °C only",
    "LT3032EDE-5#TRPBF": "64; the adjustable LT3032EDE (C117386, 118) is the alternative",
    "DAC80502DRXT": "22; no other DAC80502 is in stock; the DAC70502DRXR (C880348, 997), the same datasheet and package, "
                    "has 14 bits where the design takes 16",
    "LTC2057HVIS8#PBF": "80", "LM2901AVQDRQ1": "93", "CRGP2512F27R": "198",
    "TPS3809K33DBVR": "340", "EEHZC1H470P": "530", "REF5025IDGKR": "566", "SN74LVC1G0832DBVR": "644",
    "RT0603BRE0711K5L": "702",
}
# What must be bought with a fitted part and has no symbol of its own: the part's MPN to (value, mpn, lcsc, how many for
# each part). Both are in the parts' descriptions in hardware/lib/parts.csv
FUSE_HOLDER = ("fuse holder, 5 x 20 mm", "0031.8201", "by hand", 1)
BOUGHT_WITH = {"0235005.MXP": FUSE_HOLDER, "0235.500MXP": FUSE_HOLDER,
               "NUCLEO-G431KB": ("socket strip, 1 x 15", "PM254-1-15-Z-8.5", "C2897378", 2)}


def path(board: str) -> pathlib.Path:
    """The board's parts list, by its name in BOARDS."""
    return BOARDS[board].parent / "bom.csv"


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


def _bought_with(nl) -> list[dict]:
    """A row for each thing in BOUGHT_WITH that the fitted parts need; its references are those parts'."""
    needs = {}
    for p in sorted(nl.parts.values(), key=lambda p: _order(p.ref)):
        if not p.dnp and p.mpn in BOUGHT_WITH:
            needs.setdefault(BOUGHT_WITH[p.mpn], []).append(p.ref)
    return [{"references": " ".join(refs), "quantity": str(each * len(refs)), "value": value, "mpn": mpn, "lcsc": lcsc,
             "footprint": "", "fitted": "by hand" if lcsc == "by hand" else "yes", "stock": ""}
            for (value, mpn, lcsc, each), refs in needs.items()]


def rows(nl) -> list[dict]:
    groups = {}
    for p in nl.parts.values():
        if p.symbol in ("Connector:TestPoint", netlist.BRIDGED):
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
    found += _bought_with(nl)
    return sorted(found, key=lambda r: (r["fitted"] == "no", _order(r["references"].split()[0])))


def text(nl) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows(nl))
    return out.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Writes a board's parts list, bom.csv beside its schematic.")
    parser.add_argument("board", choices=BOARDS)
    name = parser.parse_args().board
    path(name).write_text(text(netlist.read(BOARDS[name])))

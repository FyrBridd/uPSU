# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prints a sheet's netlist in a fixed order, and compares two. Run with the project's Python; it needs KiCad 10 or
Docker. The first form writes a dump; the second prints what changed since, and exits 1 if anything did.

    .venv/bin/python hardware/tools/netdiff.py SHEET > FILE
    .venv/bin/python hardware/tools/netdiff.py FILE SHEET

A dump has one line for each part, its fields separated by tabs: reference, value, MPN, LCSC number, footprint,
"fitted" or "not fitted", then pin=net for each pin. KiCad's own name for an unnamed net, such as Net-(R1-Pad2), may
differ from run to run, so such a net is called by the lowest reference.pin on it, R1.2.
"""
import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import netlist  # noqa: E402

FIELDS = ("value", "mpn", "lcsc", "footprint", "fitted")


def _order(name: str) -> list:
    """Sorts R2 before R10."""
    return [(int(s), "") if s.isdecimal() else (-1, s) for s in re.findall(r"\d+|\D+", name)]


def _unnamed(net: str) -> bool:
    return netlist._short(net).startswith(("Net-(", "unconnected-("))


def dump(nl: netlist.Netlist) -> str:
    """One line for each part, in order of reference."""
    pins = sorted(((ref, pin) for ref, part in nl.parts.items() for pin in part.pins), key=lambda p: (_order(p[0]), _order(p[1])))
    names, nets = {}, {}
    for ref, pin in pins:
        net = nl.parts[ref].pins[pin]
        names.setdefault(net, f"{ref}.{pin}" if _unnamed(net) else net)
        nets.setdefault(ref, []).append(f"{pin}={names[net]}")
    lines = []
    for ref in sorted(nl.parts, key=_order):
        p = nl.parts[ref]
        lines.append("\t".join([ref, p.value, p.mpn, p.lcsc, p.footprint, "not fitted" if p.dnp else "fitted", *nets.get(ref, [])]))
    return "".join(f"{line}\n" for line in lines)


def _parse(text: str) -> dict[str, dict[str, str]]:
    """A dump's parts: reference to field or "pin N" to what it holds."""
    parts = {}
    for line in text.split("\n")[:-1]:
        ref, *cells = line.split("\t")
        fields = dict(zip(FIELDS, cells[:len(FIELDS)], strict=True))
        parts[ref] = fields | {f"pin {pin}": net for pin, net in (cell.split("=", 1) for cell in cells[len(FIELDS):])}
    return parts


def _whole(part: dict[str, str]) -> str:
    return ", ".join(f"{key} {text}" if key.startswith("pin ") else text for key, text in part.items() if text)


def _compare(a: str, b: str) -> list[str]:
    """diff() of two dumps."""
    old, new = _parse(a), _parse(b)
    lines = []
    for ref in sorted(old.keys() | new.keys(), key=_order):
        if ref not in old:
            lines.append(f"{ref} added: {_whole(new[ref])}")
        elif ref not in new:
            lines.append(f"{ref} removed: {_whole(old[ref])}")
        elif old[ref] != new[ref]:
            was, now = old[ref], new[ref]
            changes = [f"{key} {was.get(key) or 'none'} -> {now.get(key) or 'none'}"
                       for key in dict.fromkeys([*was, *now]) if was.get(key) != now.get(key)]
            lines.append(f"{ref} changed: {'; '.join(changes)}")
    return lines


def diff(a: netlist.Netlist, b: netlist.Netlist) -> list[str]:
    """One line for each part added, removed or changed from a to b, naming what changed."""
    return _compare(dump(a), dump(b))


def main():
    parser = argparse.ArgumentParser(description="Writes a dump of a sheet's netlist, or compares a sheet with a saved dump.")
    parser.add_argument("file", nargs="?", type=pathlib.Path, metavar="FILE", help="a saved dump")
    parser.add_argument("sheet", type=pathlib.Path, metavar="SHEET", help="a .kicad_sch file")
    args = parser.parse_args()
    now = dump(netlist.read(args.sheet))
    if args.file is None:
        sys.stdout.write(now)
        return 0
    lines = _compare(args.file.read_text(), now)
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())

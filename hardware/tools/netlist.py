# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads a sheet's netlist, as KiCad exports it, for the tests.

KiCad names a net by its sheet path, such as "/channel/linear/SET", and a
global one by its bare name. Here a net is called by its last part, "SET", when
no other net has that name; otherwise by the whole path. A sheet read alone and
the same sheet under the root therefore give the same names. A name is first
taken as such a short name: one that several nets share, global or not, raises
KeyError naming them all. Each reference must appear once.

A solder jumper drawn bridged (BRIDGED) is read as the copper it is: the nets on its two sides are one, under the name
the drawing gave either of them. drawn() still tells the sides apart.
"""
import pathlib
import re
import tempfile
import xml.etree.ElementTree as ET
from typing import NamedTuple

import kicad

PREFIX = {"p": -12, "n": -9, "u": -6, "µ": -6, "m": -3, "k": 3, "K": 3, "M": 6, "G": 9}
_VALUE = re.compile(r"(\d+(?:\.\d+)?)([pnuµmkKMG]?)(F|H|Ω|R|ohm)?|(\d+)([pnuµmkKMGR])(\d+)(F|H|Ω)?")
_UNIT = {"F": "F", "H": "H", "Ω": "Ω", "R": "Ω", "ohm": "Ω"}
# KiCad's own symbols of plain passives, and the letter each has
PASSIVES = {f"Device:{name}": name[0] for name in (
    "R", "R_Small", "R_US", "R_Small_US", "C", "C_Small", "C_Polarized", "C_Polarized_Small", "C_Polarized_US",
    "C_Polarized_Small_US", "L", "L_Small")}
UNITS = {"R": "Ω", "C": "F", "L": "H"}
BRIDGED = "Jumper:SolderJumper_2_Bridged"


def si(value: str, unit: str = "") -> float:
    """"4k7", "100n", "0R01", "10m", "2.2uH" and so on, in ohms, farads or henries.
    unit: "Ω", "F" or "H". A value that names another unit, or two, raises ValueError."""
    m = _VALUE.fullmatch(value.strip())
    if not m:
        raise ValueError(f"not a value: {value!r}")
    whole, prefix, fraction = (m[1], m[2], "") if m[1] else (m[4], m[5], m[6])
    own = {_UNIT[u] for u in (m[3], m[7], "R" if m[5] == "R" else None) if u}
    if len(own) > 1 or (unit and own - {unit}):
        raise ValueError(f"{value!r} is not a value in {unit or 'one unit'}")
    number = f"{whole}.{fraction}" if fraction else whole
    return float(f"{number}e{PREFIX.get(prefix, 0)}")


def _short(name: str) -> str:
    """The net's name without its sheet path. KiCad's own names, Net-(R1-Pad2), may contain "/"."""
    m = re.search(r"(?:^|/)((?:Net|unconnected)-\(.*\))$", name)
    return m[1] if m else name.rsplit("/", 1)[-1]


class Part(NamedTuple):
    ref: str
    value: str
    mpn: str
    lcsc: str
    footprint: str
    dnp: bool
    pins: dict[str, str]     # pin number to net
    symbol: str = ""         # library:name, such as Device:R


def _unnamed(net: str) -> bool:
    """A net that the drawing gave no name: KiCad names it after one of its pins."""
    return _short(net).startswith(("Net-(", "unconnected-("))


def kind(part: Part) -> str:
    """R, C or L for a plain resistor, capacitor or inductor: one with a symbol in PASSIVES or, if it has no symbol,
    that reference letter. "" for any other part, or if its symbol and reference letter disagree."""
    letter = part.ref.rstrip("0123456789")
    by_ref = letter if letter in ("R", "C", "L") else ""
    if part.symbol and part.symbol not in PASSIVES:
        return ""
    found = PASSIVES.get(part.symbol, by_ref)
    return found if by_ref in ("", found) else ""


class Netlist:
    def __init__(self, xml: str):
        root = ET.fromstring(xml)
        nets = {net.get("name"): net.findall("node") for net in root.iter("net")}
        shorts = [_short(name) for name in nets]
        self._names = {name: short if shorts.count(short) == 1 else name for name, short in zip(nets, shorts)}
        self._nets = {self._names[name]: {(n.get("ref"), n.get("pin")) for n in nodes} for name, nodes in nets.items()}
        pins = {}
        for name, nodes in nets.items():
            for n in nodes:
                pins.setdefault(n.get("ref"), {})[n.get("pin")] = self._names[name]
        symbols = {(s.get("lib"), s.get("part")): {p.get("num"): p.get("name") for p in s.iter("pin")} for s in root.iter("libpart")}
        self.types = {(n.get("ref"), n.get("pin")): n.get("pintype", "") for nodes in nets.values() for n in nodes}
        self._numbers: dict[str, dict[str, set]] = {}     # ref to pin name to pin numbers
        self.parts: dict[str, Part] = {}
        for comp in root.iter("comp"):
            ref = comp.get("ref")
            if ref in self.parts:
                raise ValueError(f"{ref} is used more than once; a sheet used twice repeats its references")
            source = comp.find("libsource")
            for number, name in symbols.get((source.get("lib"), source.get("part")), {}).items():
                self._numbers.setdefault(ref, {}).setdefault(name, set()).add(number)
            fields = {f.get("name"): f.text or "" for f in comp.iter("field")}
            dnp = any(p.get("name") == "dnp" for p in comp.findall("property"))
            symbol = f"{source.get('lib')}:{source.get('part')}"
            self.parts[ref] = Part(ref, comp.findtext("value", ""), fields.get("MPN", ""), fields.get("LCSC", ""),
                                   comp.findtext("footprint", ""), dnp, pins.get(ref, {}), symbol)
        self._drawn = {ref: part.pins for ref, part in self.parts.items()}
        for ref in sorted(self.parts):
            if self.parts[ref].symbol == BRIDGED:
                self._close(ref)

    def _close(self, ref: str):
        """Makes one net of those on the two sides of the jumper. ValueError if the drawing names both."""
        ends = sorted(set(self.parts[ref].pins.values()))
        named = [net for net in ends if not _unnamed(net)]
        if len(named) > 1:
            raise ValueError(f"{ref} joins {' and '.join(named)}; leave one side of a bridged jumper without a name")
        keep = named[0] if named else ends[0]
        for gone in (net for net in ends if net != keep):
            self._nets[keep] |= self._nets.pop(gone)
            self._names = {full: keep if net == gone else net for full, net in self._names.items()}
            self.parts = {r: p._replace(pins={n: keep if net == gone else net for n, net in p.pins.items()})
                          for r, p in self.parts.items()}

    def drawn(self, part: Part) -> dict[str, str]:
        """The part's pins and their nets as drawn, the two sides of a bridged jumper apart."""
        return self._drawn.get(part.ref, part.pins)

    def _net(self, name: str) -> str:
        found = sorted(full for full in self._names if _short(full) == name)
        if len(found) > 1:
            raise KeyError(f"{name} is ambiguous: {', '.join(found)}")
        if found:
            return self._names[found[0]]
        if name in self._names:     # a whole path
            return self._names[name]
        raise KeyError(f"no net {name}")

    def name(self, net: str) -> str:
        """The net's name as Part.pins gives it."""
        return self._net(net)

    def names(self, part: Part) -> dict[str, str]:
        """Each pin number of the part's symbol and its name."""
        return {n: name for name, numbers in self._numbers.get(part.ref, {}).items() for n in numbers}

    def numbers(self, part: Part) -> set[str]:
        """Every pin number of the part's symbol, including those of units that are not placed."""
        return {n for numbers in self._numbers.get(part.ref, {}).values() for n in numbers}

    def one(self, mpn: str) -> Part:
        """The one fitted part whose MPN starts with mpn."""
        found = [p for p in self.parts.values() if not p.dnp and p.mpn.startswith(mpn)]
        if len(found) != 1:
            raise LookupError(f"{len(found)} fitted parts are {mpn}: {[p.ref for p in found]}")
        return found[0]

    def net(self, name: str) -> set[tuple[str, str]]:
        """(ref, pin) of everything on the net."""
        return set(self._nets[self._net(name)])

    def on(self, part: Part, pin_name: str) -> str:
        """The net on a pin, given by name or, if it has none, by number."""
        numbers = self._numbers.get(part.ref, {}).get(pin_name) or ({pin_name} if pin_name in part.pins else set())
        nets = {part.pins[n] for n in numbers}
        if len(nets) != 1:
            raise KeyError(f"{part.ref} pin {pin_name} is on {sorted(nets) or 'no net'}")
        return nets.pop()

    def between(self, a: str, b: str) -> list[Part]:
        """The fitted two-pin parts that join nets a and b."""
        ends = sorted((self._net(a), self._net(b)))
        return [p for p in self.parts.values() if not p.dnp and len(p.pins) == 2 and sorted(p.pins.values()) == ends]

    def value(self, a: str, b: str) -> float:
        """The value of the single part between a and b, in ohms, farads or henries."""
        found = self.between(a, b)
        if len(found) != 1:
            raise LookupError(f"{len(found)} parts between {a} and {b}: {[p.ref for p in found]}")
        return si(found[0].value, UNITS.get(kind(found[0]), ""))


def read(sheet: pathlib.Path) -> Netlist:
    """The netlist of a sheet and everything below it."""
    sheet = pathlib.Path(sheet).resolve()
    kicad.sheets(sheet)
    with tempfile.TemporaryDirectory() as out:
        path = pathlib.Path(out) / "net.xml"
        kicad.cli("sch", "export", "netlist", "--format", "kicadxml", "-o", path, sheet.name, cwd=sheet.parent, mount=(out,))
        return Netlist(path.read_text())

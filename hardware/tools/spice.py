# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns a drawn sheet into an ngspice subcircuit, so the simulation tests can run it.

    text = spice.subckt(netlist.read(path), "trips", ["MID", "OUT", "COM"])

The circuit that uses it includes MODELS. A plain resistor, capacitor or
inductor becomes an element of its value. Every other fitted part becomes an
instance of the subcircuit in MODELS whose name is the longest start of its
MPN, ignoring case, with its pins in the order of their numbers. A part that
fits neither raises KeyError: nothing is left out silently, except parts that
are not fitted and the test points in TEST_POINTS that carry no MPN.

Nets become nodes named n_ and the net's name, with + as p, - as m and anything
else that ngspice would not take as _. Names are made distinct ignoring case, as
ngspice ignores it, and none is ever 0 or gnd. A net with only one pin on it
gets 1 GOhm to ground, so that ngspice can solve its voltage.
"""
import collections
import functools
import pathlib
import re

from netlist import Netlist, Part, si

ROOT = pathlib.Path(__file__).resolve().parents[2]
MODELS = ROOT / "hardware" / "lib" / "models.inc"

# KiCad's own symbols of plain passives, and the letter each has
PASSIVES = {f"Device:{name}": name[0] for name in (
    "R", "R_Small", "R_US", "R_Small_US", "C", "C_Small", "C_Polarized", "C_Polarized_Small", "C_Polarized_US",
    "C_Polarized_Small_US", "L", "L_Small")}
# KiCad's one-pin test points, which have no electrical behaviour
TEST_POINTS = {f"Connector:{name}" for name in (
    "TestPoint", "TestPoint_Small", "TestPoint_Alt", "TestPoint_Flag", "TestPoint_Probe", "TestPoint_Square")}
OPEN = "1e9"    # from a net with one pin to ground


@functools.cache
def _models(path: pathlib.Path) -> dict[str, tuple[str, int]]:
    """Lower-case name to (name, number of pins) of each subcircuit in the file."""
    text = re.sub(r"\n\+", " ", path.read_text())
    found = {}
    for line in text.splitlines():
        words = line.split()
        if words and words[0].lower() == ".subckt":
            pins = 0
            while 2 + pins < len(words) and "=" not in words[2 + pins] and words[2 + pins].lower() != "params:":
                pins += 1
            found[words[1].lower()] = (words[1], pins)
    return found


def _model(part: Part) -> tuple[str, int]:
    names = [name for name in _models(MODELS) if part.mpn and part.mpn.lower().startswith(name)]
    if not names:
        raise KeyError(f"{part.ref} ({part.value}, MPN {part.mpn or 'none'}, {part.symbol}) has no model in {MODELS.name}"
                       " and is not a plain resistor, capacitor or inductor")
    return _models(MODELS)[max(names, key=len)]


def _passive(part: Part, pins: list[str]) -> str | None:
    """R, C or L if the part is a plain two-pin passive with a value that can be read; otherwise None."""
    letter = part.ref.rstrip("0123456789")
    by_ref = letter if letter in ("R", "C", "L") else None
    if part.symbol and part.symbol not in PASSIVES:
        return None       # a symbol of something else: a bead, fuse, potentiometer, array...
    kind = PASSIVES.get(part.symbol, by_ref)
    if kind is None or by_ref not in (None, kind) or len(pins) != 2:
        return None
    try:
        si(part.value)
    except ValueError:
        return None
    return kind


def _order(number: str):
    return [(0, int(s), "") if s.isdigit() else (1, 0, s) for s in re.split(r"(\d+)", number) if s]


def _nodes(nets: list[str]) -> dict[str, str]:
    """A distinct node for each net, in the order given."""
    taken, out = set(), {}
    for net in nets:
        base = "n_" + re.sub(r"\W", "_", net.replace("+", "p").replace("-", "m"), flags=re.ASCII)
        node, i = base, 1
        while node.lower() in taken:
            i += 1
            node = f"{base}_{i}"
        taken.add(node.lower())
        out[net] = node
    return out


def subckt(nl: Netlist, name: str, ports: list[str], params: dict[str, str] | None = None) -> str:
    """The sheet as .subckt name, with ports, given as the sheet names them, in order.
    params: text to add to a modelled part's instance, by reference, such as {"U301": "vos=3m"}."""
    if not re.fullmatch(r"[A-Za-z_]\w*", name, re.ASCII):
        raise ValueError(f"{name!r} is not a subcircuit name ngspice takes")
    outer = [nl.name(port) for port in ports]
    repeated = sorted({port for port, net in zip(ports, outer) if outer.count(net) > 1})
    if repeated:
        raise ValueError(f"ports {', '.join(repeated)} name the same net")
    params = dict(params or {})
    elements = []       # (element name, nets, value)
    for part in sorted(nl.parts.values(), key=lambda p: _order(p.ref)):
        if part.dnp or (part.symbol in TEST_POINTS and not part.mpn):
            continue
        numbers = sorted(nl.numbers(part) | set(part.pins), key=_order)
        missing = [n for n in numbers if n not in part.pins]
        if missing:
            raise ValueError(f"{part.ref} pin {', '.join(missing)} is on no net; place every unit of it")
        nets = [part.pins[n] for n in numbers]
        ref = re.sub(r"\W", "_", part.ref, flags=re.ASCII)
        kind = _passive(part, numbers)
        if kind:
            value = si(part.value)
            if value == 0 and kind != "R":
                raise ValueError(f"{part.ref} is {part.value}")
            # 0 Ohm is a link: a source of 0 V, as ngspice refuses a resistor of 0
            elements.append((f"V_{ref}", nets, "0") if value == 0 else (f"{kind}_{ref}", nets, repr(value)))
            continue
        model, count = _model(part)
        if count != len(numbers):
            raise ValueError(f"{part.ref} has {len(numbers)} pins and its model {model} has {count}")
        elements.append((f"X_{ref}", nets, " ".join([model, *filter(None, [params.pop(part.ref, "")])])))
    if params:
        raise KeyError(f"params for {', '.join(sorted(params))}, which are not modelled parts of this sheet")
    used = collections.Counter(net for _, nets, _ in elements for net in nets)
    inner = sorted(set(used) - set(outer))
    nodes = _nodes(outer + inner)
    lines = [f".subckt {name} {' '.join(nodes[net] for net in outer)}"]
    lines += [f"* {nodes[net]} is {net}" for net in outer + inner]
    lines += [f"{element} {' '.join(nodes[net] for net in nets)} {value}" for element, nets, value in elements]
    lines += [f"Ropen{i} {nodes[net]} 0 {OPEN}" for i, net in enumerate((n for n in inner if used[n] == 1), start=1)]
    return "\n".join(lines + [f".ends {name}", ""])

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns a drawn sheet into an ngspice subcircuit, so the simulation tests can run it.

    text = spice.subckt(netlist.read(path), "trips", ["MID", "OUT", "COM"])

The circuit that uses it includes MODELS. A plain resistor, capacitor or
inductor becomes an element of its value. Every other fitted part becomes an
instance of the subcircuit in MODELS whose name is the longest start of its
MPN, ignoring case, with its pins in the order of their numbers. A part that
fits neither raises KeyError: nothing is left out silently, except parts that
are not fitted and the test points in TEST_POINTS that carry no MPN. A plain
passive whose MPN has a model raises ValueError, as the model would go unused.

Nets become nodes named n_ and the net's name, with + as p, - as m and anything
else that ngspice would not take as _. Names are made distinct ignoring case, as
ngspice ignores it, and none is ever 0 or gnd. A net that is not a port and has
only one pin on the sheet raises ValueError, as a misspelt label would, unless
KiCad named it unconnected-(...). A net with one pin left once parts that are
not fitted and test points are taken out gets 1 GOhm to ground, so that ngspice
can solve its voltage.
"""
import collections
import functools
import pathlib
import re

from netlist import BRIDGED, UNITS, Netlist, Part, kind, si

ROOT = pathlib.Path(__file__).resolve().parents[2]
MODELS = ROOT / "hardware" / "lib" / "models.inc"

# KiCad's one-pin test points, which have no electrical behaviour
TEST_POINTS = {f"Connector:{name}" for name in (
    "TestPoint", "TestPoint_Small", "TestPoint_Alt", "TestPoint_Flag", "TestPoint_Probe", "TestPoint_Square")}
OPEN = "1e9"    # from a net with one pin, or that only capacitors meet, to ground


@functools.cache
def _models(path: pathlib.Path) -> dict[str, tuple[str, int, set[str]]]:
    """Lower-case name to (name, number of pins, lower-case parameter names) of each subcircuit in the file."""
    text = re.sub(r"\n\+", " ", path.read_text())
    found = {}
    for line in text.splitlines():
        words = line.split()
        if words and words[0].lower() == ".subckt":
            pins = 0
            while 2 + pins < len(words) and "=" not in words[2 + pins] and words[2 + pins].lower() != "params:":
                pins += 1
            found[words[1].lower()] = (words[1], pins, set(re.findall(r"(\w+)\s*=", " ".join(words[2 + pins:]).lower())))
    return found


def _model(part: Part) -> tuple[str, int, set[str]] | None:
    """The model whose name is the longest start of the part's MPN, if any."""
    names = [name for name in _models(MODELS) if part.mpn and part.mpn.lower().startswith(name)]
    return _models(MODELS)[max(names, key=len)] if names else None


def _passive(part: Part, pins: list[str]) -> tuple[str, str]:
    """(R, C or L, "") for a plain two-pin passive with a value of its own kind; otherwise ("", why not)."""
    found = kind(part)
    if not found:
        return "", "is not a plain resistor, capacitor or inductor"     # a bead, fuse, potentiometer, array...
    if len(pins) != 2:
        return "", f"has {len(pins)} pins"
    try:
        si(part.value, UNITS[found])
    except ValueError:
        return "", f"has a value that is not in {UNITS[found]}"
    return found, ""


def _params(part: Part, model: tuple[str, int, set[str]], text: str) -> str:
    """text, if it sets only parameters the model has. ngspice would ignore any other without a word."""
    if re.sub(r"\w+\s*=\s*\S+", "", text).strip():
        raise ValueError(f"{part.ref}: params {text!r} are not name=value")
    unknown = sorted(set(re.findall(r"(\w+)\s*=", text.lower())) - model[2])
    if unknown:
        raise KeyError(f"{part.ref}: {model[0]} has no parameter {', '.join(unknown)}; it has {', '.join(sorted(model[2])) or 'none'}")
    return text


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
        # a bridged jumper is copper: netlist.py has already made one net of its two sides
        if part.dnp or part.symbol == BRIDGED or (part.symbol in TEST_POINTS and not part.mpn):
            continue
        numbers = sorted(nl.numbers(part) | set(part.pins), key=_order)
        missing = [n for n in numbers if n not in part.pins]
        if missing:
            raise ValueError(f"{part.ref} pin {', '.join(missing)} is on no net; place every unit of it")
        nets = [part.pins[n] for n in numbers]
        ref = re.sub(r"\W", "_", part.ref, flags=re.ASCII)
        letter, why = _passive(part, numbers)
        model = _model(part)
        if letter:
            if model:
                raise ValueError(f"{part.ref} is a plain {letter}, but its MPN {part.mpn} has the model {model[0]},"
                                 " which would go unused")
            value = si(part.value)
            if value == 0 and letter != "R":
                raise ValueError(f"{part.ref} is {part.value}")
            # 0 Ohm is a link: a source of 0 V, as ngspice refuses a resistor of 0
            elements.append((f"V_{ref}", nets, "0") if value == 0 else (f"{letter}_{ref}", nets, repr(value)))
            continue
        if not model:
            raise KeyError(f"{part.ref} ({part.value}, MPN {part.mpn or 'none'}, {part.symbol}) has no model in {MODELS.name}"
                           f" and {why}")
        if model[1] != len(numbers):
            raise ValueError(f"{part.ref} has {len(numbers)} pins and its model {model[0]} has {model[1]}")
        text = _params(part, model, params.pop(part.ref, ""))
        elements.append((f"X_{ref}", nets, " ".join(filter(None, [model[0], text]))))
    if params:
        raise KeyError(f"params for {', '.join(sorted(params))}, which are not modelled parts of this sheet")
    used = collections.Counter(net for _, nets, _ in elements for net in nets)
    inner = sorted(set(used) - set(outer))
    # pins on the sheet, counted before parts that are not fitted and test points were left out
    drawn = {(part.ref, number): net for part in nl.parts.values() for number, net in part.pins.items()}
    count = collections.Counter(drawn.values())
    lone = {net for net in inner if count[net] == 1 and not re.search(r"(^|/)unconnected-\(", net)}
    if lone:
        raise ValueError("only one pin on " + "; ".join(sorted(f"{net} ({ref} pin {number})" for (ref, number), net in drawn.items()
                                                               if net in lone))
                         + "; a label may be misspelt, or the pin needs a no-connect flag")
    dc = {net for name, nets, _ in elements if not name.startswith("C_") for net in nets}      # all but capacitors
    nodes = _nodes(outer + inner)
    lines = [f".subckt {name} {' '.join(nodes[net] for net in outer)}"]
    lines += [f"* {nodes[net]} is {net}" for net in outer + inner]
    lines += [f"{element} {' '.join(nodes[net] for net in nets)} {value}" for element, nets, value in elements]
    lines += [f"Ropen{i} {nodes[net]} 0 {OPEN}" for i, net in enumerate(
        (n for n in inner if used[n] == 1 or n not in dc), start=1)]
    return "\n".join(lines + [f".ends {name}", ""])

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Joins the netlists of two boards that plug together, a module and the board it plugs into, for the tests.

Pin n of a module's connector meets pin n of the other board's. The net they make has the module's name; every other net
keeps its own. The connectors themselves are left out, so that a net has only the parts that do something on it.
"""
import copy

import netlist


def _spare(net: str) -> bool:
    """A pin that is not connected: KiCad gives it a net of its own."""
    return netlist._short(net).startswith("unconnected-")


def join(module: netlist.Netlist, other: netlist.Netlist, mates: dict[str, str]) -> netlist.Netlist:
    """The two boards as one netlist. mates: each connector of the module and the other board's that it plugs into. A
    pin that is not connected on either side joins nothing. ValueError if a connector is missing or the two of a pair
    have different pins; if both boards use a reference, or a net name that the connectors do not join; or if one
    net of the other board would join two of the module's."""
    shared = sorted(module.parts.keys() & other.parts.keys())
    if shared:
        raise ValueError(f"both boards have {', '.join(shared)}")
    joined: dict[str, str] = {}         # the other board's net to the module's
    for a, b in mates.items():
        for ref, board, which in ((a, module, "module"), (b, other, "other board")):
            if ref not in board.parts:
                raise ValueError(f"no {ref} on the {which}")
        ours, theirs = module.parts[a].pins, other.parts[b].pins
        if ours.keys() != theirs.keys():
            raise ValueError(f"{a} has {len(ours)} pins and {b} {len(theirs)}, or their numbers differ")
        for pin, net in ours.items():
            if _spare(net) or _spare(theirs[pin]):
                continue
            if joined.setdefault(theirs[pin], net) != net:
                raise ValueError(f"{theirs[pin]} on {b} joins two nets of the module, "
                                 f"{' and '.join(sorted((joined[theirs[pin]], net)))}")
    names = {netlist._short(net): net for net in module._nets}
    clash = sorted(net for net in other._nets
                   if (same := names.get(netlist._short(net))) is not None and joined.get(net) != same)
    if clash:
        raise ValueError(f"both boards have a net {', '.join(clash)}, and the connectors do not join the two")

    gone = {*mates, *mates.values()}
    out = copy.copy(module)
    out.parts = {ref: p for ref, p in module.parts.items() if ref not in gone}
    out.parts |= {ref: p._replace(pins={n: joined.get(net, net) for n, net in p.pins.items()})
                  for ref, p in other.parts.items() if ref not in gone}
    nets: dict[str, set] = {}
    for board, name in ((module, {}), (other, joined)):
        for net, nodes in board._nets.items():
            nets.setdefault(name.get(net, net), set()).update(node for node in nodes if node[0] not in gone)
    out._nets = {net: nodes for net, nodes in nets.items() if nodes}
    out._names = {full: net for board in (module, other) for full, net in board._names.items()
                  if net in out._nets and (board is module or net not in joined)}
    out.types = {node: t for node, t in (module.types | other.types).items() if node[0] not in gone}
    out._numbers = {ref: n for ref, n in (module._numbers | other._numbers).items() if ref not in gone}
    return out

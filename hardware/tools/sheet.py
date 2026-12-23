# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws a KiCad schematic sheet from Python. Positions are in mm, on a 1.27 mm grid, y down.

    s = Sheet("Linear stage")
    r = s.part("Device:R", "R801", "10k", (50.8, 50.8), part="r10k_0603")
    s.wire(r["2"], (50.8, 60.96))
    s.port("SET", (50.8, 60.96))
    s.save(pathlib.Path("linear.kicad_sch"))

Nets that leave the sheet are ports (hierarchical labels), nets inside it are
local labels, and only power() makes a global one. Each library symbol is
embedded in the file. The file is written in KiCad 9's format and then upgraded
by KiCad itself. UUIDs come from what each item is, so the same script always
writes the same file.
"""
import collections
import copy
import csv
import functools
import itertools
import pathlib
import re
import uuid

import kicad

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "hardware" / "lib"
PARTS = LIB / "parts.csv"
GRID = 1.27
FORMAT = 20250114       # KiCad 9; kicad-cli upgrades it to the current one
SHAPES = ("input", "output", "bidirectional", "tri_state", "passive")
# Every sheet's title block: the day the schematic was last exported and its revision
DATE, REV = "2026-12-23", "0.1"
JUNCTION = 1.016  # mm, KiCad's usual dot


class Q(str):
    """A quoted string in an S-expression."""


_TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def _parse(text: str, start: int = 0) -> list:
    """The S-expression that starts at text[start]."""
    stack = []
    for m in _TOKEN.finditer(text, start):
        opening, closing, quoted, atom = m.groups()
        if opening:
            stack.append([])
        elif closing:
            done = stack.pop()
            if not stack:
                return done
            stack[-1].append(done)
        else:
            stack[-1].append(Q(re.sub(r"\\(.)", lambda e: "\n" if e[1] == "n" else e[1], quoted)) if quoted is not None else atom)
    raise ValueError("unbalanced S-expression")


def _number(x: float) -> str:
    text = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _dump(node, depth: int = 0) -> str:
    if isinstance(node, Q):
        return '"' + node.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(node, (int, float)):
        return _number(node)
    if not isinstance(node, list):
        return node
    text = "("
    for i, x in enumerate(node):
        text += "\n" + "\t" * (depth + 1) + _dump(x, depth + 1) if isinstance(x, list) else (" " if i else "") + _dump(x)
    return text + ")"


def _is(node, key: str) -> bool:
    return isinstance(node, list) and node and node[0] == key


def _get(node: list, key: str):
    return next((x for x in node if _is(x, key)), None)


@functools.cache
def _symbol(lib: pathlib.Path, name: str) -> list:
    """A symbol from the library file, with what it inherits filled in, as KiCad embeds it in a sheet."""
    text = lib.read_text()
    m = re.search(r'\(symbol\s+"' + re.escape(name) + r'"[\s)]', text)
    if not m:
        raise KeyError(f"no symbol {name} in {lib.name}")
    node = _parse(text, m.start())
    parent = _get(node, "extends")
    if parent is None:
        return node
    base = copy.deepcopy(_symbol(lib, parent[1]))
    own = {x[1]: x for x in node if _is(x, "property")}
    out = ["symbol", Q(name)]
    for x in base[2:]:
        if _is(x, "property"):
            x = own.pop(x[1], x)
        elif _is(x, "symbol"):
            x = ["symbol", Q(name + x[1][len(parent[1]):]), *x[2:]]
        elif isinstance(x, list) and _get(node, x[0]):
            x = _get(node, x[0])
        out.append(x)
    return out + list(own.values())


def _units(symbol: list, unit: int):
    """The drawing groups of one unit, in the first body style."""
    for x in symbol:
        if _is(x, "symbol"):
            u, style = map(int, x[1].rsplit("_", 2)[1:])
            if u in (0, unit) and style in (0, 1):
                yield x


def _turn(x: float, y: float, rot: int, mirror: str | None) -> tuple[float, float]:
    """From library coordinates (y up) to an offset on the sheet (y down)."""
    y = -y
    for _ in range(rot // 90 % 4):
        x, y = y, -x
    if mirror == "x":
        y = -y
    elif mirror == "y":
        x = -x
    return x, y


def _on_grid(*points) -> list[tuple[float, float]]:
    out = []
    for x, y in points:
        if abs(x / GRID - round(x / GRID)) > 1e-6 or abs(y / GRID - round(y / GRID)) > 1e-6:
            raise ValueError(f"({x}, {y}) is not on the {GRID} mm grid")
        out.append((round(x, 4), round(y, 4)))
    return out


@functools.cache
def _parts(path: pathlib.Path) -> dict[str, dict]:
    with open(path, newline="") as f:
        return {row["key"]: row for row in csv.DictReader(f)}


def _touch(a, b, c, d) -> bool:
    """Whether two level or upright wires would join or short: they overlap along a line, or one ends on the
    other. Two that only cross are not joined."""
    def on(p, q, r):
        return min(q[0], r[0]) <= p[0] <= max(q[0], r[0]) and min(q[1], r[1]) <= p[1] <= max(q[1], r[1])

    return on(a, c, d) or on(b, c, d) or on(c, a, b) or on(d, a, b)


class Placed:
    """A placed unit. Placed["pin name or number"] is where that pin's wire must end."""

    def __init__(self, ref: str, pins: list[tuple[str, str, tuple[float, float]]]):
        self.ref = ref
        self.pins = {number: at for number, _, at in pins}
        self._names = pins

    def __getitem__(self, pin: str) -> tuple[float, float]:
        found = {at for number, _, at in self._names if number == pin} or {at for _, name, at in self._names if name == pin}
        if len(found) != 1:
            raise KeyError(f"{self.ref} has {'several pins' if found else 'no pin'} {pin}")
        return found.pop()


def _effects(justify: str = "", hide: bool = False, size: float = 1.27) -> list:
    out = ["effects", ["font", ["size", size, size]]]
    if justify:
        out.append(["justify", *justify.split()])
    if hide:
        out.append(["hide", "yes"])
    return out


def _justify(rot: int) -> str:
    return "left" if rot in (0, 90) else "right"


class Sheet:
    def __init__(self, title: str, paper: str = "A3"):
        self.title, self.paper = title, paper
        self._symbols: dict[str, list] = {}     # lib_id to embedded symbol
        self._items: list = []                  # (uuid key, S-expression with None where the uuid goes)
        self._children: list = []

    def _add(self, key, node: list):
        self._items.append((key, node))

    def part(self, lib: str, ref: str, value: str, at, rot: int = 0, mirror: str | None = None, unit: int = 1,
             part: str = "", dnp: bool = False) -> Placed:
        """Places one unit of a symbol. part is a key in parts.csv, which gives footprint, MPN and LCSC."""
        if rot % 90 or mirror not in (None, "x", "y"):
            raise ValueError(f"{ref}: rot must be a multiple of 90 and mirror None, 'x' or 'y'")
        (x, y), = _on_grid(at)
        if ("symbol", ref, unit) in (key for key, _ in self._items):
            raise ValueError(f"{ref} unit {unit} is already on this sheet")
        library, name = lib.split(":")
        symbol = _symbol(LIB / "upsu.kicad_sym" if library == "upsu" else kicad.symbols(library), name)
        self._symbols[lib] = ["symbol", Q(lib), *symbol[2:]]
        units = max(int(s[1].rsplit("_", 2)[1]) for s in symbol if _is(s, "symbol"))
        if not 1 <= unit <= max(units, 1):
            raise ValueError(f"{lib} has no unit {unit}")
        pins, points = [], []
        for group in _units(symbol, unit):
            for item in group[2:]:
                if _is(item, "pin"):
                    dx, dy = _turn(float(_get(item, "at")[1]), float(_get(item, "at")[2]), rot, mirror)
                    pins.append((str(_get(item, "number")[1]), str(_get(item, "name")[1]), (round(x + dx, 4), round(y + dy, 4))))
                elif isinstance(item, list):
                    radius = float((_get(item, "radius") or [0, 0])[1])
                    for p in (p for p in item[1:] if isinstance(p, list) and p and p[0] in ("start", "end", "mid", "center", "pts")):
                        for xy in (p[1:] if p[0] == "pts" else [p]):
                            for sx, sy in ((-1, -1), (1, 1)) if p[0] == "center" else ((0, 0),):
                                points.append(_turn(float(xy[1]) + sx * radius, float(xy[2]) + sy * radius, rot, mirror))
        fields = self._fields(points, [(px - x, py - y) for _, _, (px, py) in pins], 1.27 * max(len(ref), len(value)),
                              pad=GRID if dnp else 0.0)
        if ref.startswith("#"):     # power symbols and flags: KiCad numbers them, nobody reads the number
            fields["Value"] = fields.pop("Reference")
        row = _parts(PARTS)[part] if part else {}
        props = {p[1]: p[2] for p in symbol if _is(p, "property")}
        values = {"Reference": ref, "Value": value, "Footprint": row.get("footprint", props.get("Footprint", "")),
                  "Datasheet": props.get("Datasheet", ""), "Description": props.get("Description", "")}
        if row:
            values |= {"MPN": row["mpn"], "LCSC": row["lcsc"]}
        node = ["symbol", ["lib_id", Q(lib)], ["at", x, y, rot]]
        if mirror:
            node.append(["mirror", mirror])
        node += [["unit", unit], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "yes" if dnp else "no"],
                 ["uuid", None]]
        # KiCad turns and mirrors field text with the symbol. Undo that, so that it reads left to right.
        angle = 90 if rot % 180 else 0
        backwards = _turn(*((0, 1) if angle else (1, 0)), rot, mirror)[0] < 0
        for key, text in values.items():
            (dx, dy), justify = fields.get(key, ((0, 0), ""))
            if backwards:
                justify = {"left": "right", "right": "left"}.get(justify, justify)
            node.append(["property", Q(key), Q(text), ["at", round(x + dx, 4), round(y + dy, 4), angle], _effects(justify, hide=key not in fields)])
        # KiCad lists every pin of the symbol under each unit; those of other units would otherwise get random uuids
        numbers = [number for number, _, _ in pins]
        for u in range(1, max(units, 1) + 1):
            numbers += [str(_get(p, "number")[1]) for group in _units(symbol, u) for p in group[2:]
                        if _is(p, "pin") and str(_get(p, "number")[1]) not in numbers]
        node += [["pin", Q(number), ["uuid", (ref, unit, "pin", number)]] for number in numbers]
        node.append(["instances", ["project", Q(""), ["path", None, ["reference", Q(ref)], ["unit", unit]]]])
        self._add(("symbol", ref, unit), node)
        return Placed(ref, pins)

    @staticmethod
    def _fields(points, pins, width: float, pad: float = 0.0) -> dict:
        """Offsets of reference and value: beside the body, on a side without pins. width: of the longer text.
        pad: more room from the body, for an unfitted part, whose cross KiCad draws a little beyond it."""
        if not points:
            points = pins or [(0, 0)]
        left, right = min(p[0] for p in points) - pad, max(p[0] for p in points) + pad
        top, bottom = min(p[1] for p in points) - pad, max(p[1] for p in points) + pad
        free = lambda test: not any(test(px, py) for px, py in pins)
        cx, cy = (left + right) / 2, (top + bottom) / 2
        if free(lambda px, py: px > right):
            spots = (right + 1.27, cy - 1.27), (right + 1.27, cy + 1.27), "left"
        elif free(lambda px, py: py < top):
            spots = (cx, top - 3.81), (cx, top - 1.27), ""
        elif free(lambda px, py: px < left):
            spots = (left - 1.27, cy - 1.27), (left - 1.27, cy + 1.27), "right"
        elif free(lambda px, py: py > bottom):
            spots = (cx, bottom + 1.27), (cx, bottom + 3.81), ""
        elif not pad and free(lambda px, py: py < top and px < left + width + 1.27):
            # pins on every side: inside the top left corner, if the top pins leave room
            spots = (left, top - 3.81), (left, top - 1.27), "left"
        else:
            # or outside the top right corner, above the pins on the right
            spots = (right + 1.27, top - 3.81), (right + 1.27, top - 1.27), "left"
        return {key: (spot, spots[2]) for key, spot in zip(("Reference", "Value"), spots[:2])}

    def wire(self, *points):
        """A wire through the points, which must be at least two."""
        if len(points) < 2:
            raise ValueError("a wire needs two points")
        points = _on_grid(*points)
        for a, b in zip(points, points[1:]):
            self._add(("wire", a, b), ["wire", ["pts", ["xy", *a], ["xy", *b]], ["stroke", ["width", 0], ["type", "default"]], ["uuid", None]])

    def junction(self, at):
        """A dot of a set size: with the default size (0), kicad-cli's PDF draws no dot at all."""
        (at,) = _on_grid(at)
        self._add(("junction", at), ["junction", ["at", *at], ["diameter", JUNCTION], ["color", 0, 0, 0, 0], ["uuid", None]])

    def no_connect(self, at):
        (at,) = _on_grid(at)
        self._add(("no_connect", at), ["no_connect", ["at", *at], ["uuid", None]])

    def local(self, net: str, at, rot: int = 0):
        """A label for a net that stays on this sheet."""
        (at,) = _on_grid(at)
        self._add(("label", net, at), ["label", Q(net), ["at", *at, rot], _effects(_justify(rot) + " bottom"), ["uuid", None]])

    def port(self, net: str, at, rot: int = 0, shape: str = "passive"):
        """A hierarchical label: a net that leaves this sheet through its parent."""
        if shape not in SHAPES:
            raise ValueError(f"shape must be one of {SHAPES}")
        (at,) = _on_grid(at)
        self._add(("port", net, at), ["hierarchical_label", Q(net), ["shape", shape], ["at", *at, rot], _effects(_justify(rot)), ["uuid", None]])

    def power(self, net: str, at, rot: int = 0):
        """A global label. Only the input side's supplies are global. It points right; rot 180 points it left."""
        if rot % 90:
            raise ValueError("rot must be a multiple of 90")
        (at,) = _on_grid(at)
        self._add(("power", net, at), ["global_label", Q(net), ["shape", "passive"], ["at", *at, rot % 360],
                                       _effects(_justify(rot % 360)), ["uuid", None]])

    def child(self, file: str, at, size, ports: list[str], right: list[str] = ()) -> dict[str, tuple[float, float]]:
        """A sheet symbol for the sheet in file, with ports down its left edge and those in right down its right
        edge, one every 2.54 mm; "" leaves a row empty. Each pin takes the shape of its port in the file. Returns
        where each port's wire ends."""
        (x, y), (w, h) = _on_grid(at, size)
        rows = max(len(ports), len(right))
        if h < GRID * 2 * (rows + 1):
            raise ValueError(f"{file}: {h} mm is too short for {rows} ports")
        pins = {}
        for edge, names in ((x, ports), (round(x + w, 4), right)):
            for i, port in enumerate(names):
                if port in pins:
                    raise ValueError(f"{file}: port {port} is placed twice")
                if port:
                    pins[port] = (edge, round(y + 2 * GRID * (i + 1), 4))
        self._children.append((file, (x, y), (w, h), pins))
        return pins

    def line(self, *points):
        """A dashed line that joins nothing, such as the isolation barrier."""
        points = _on_grid(*points)
        self._add(("line", tuple(points)), ["polyline", ["pts", *(["xy", *p] for p in points)],
                                            ["stroke", ["width", 0], ["type", "dash"]], ["fill", ["type", "none"]], ["uuid", None]])

    def route(self, nets: dict[str, list], regions: list[tuple[float, float]], top: float, pitch: float = 2 * GRID):
        """Wires each net's ends: sheet pins and ports at the edges of the regions, the gaps between columns of
        sheets. In each region a net gets a vertical lane, pitch apart, and every end a horizontal wire to it; two
        ends facing each other on one row are joined straight. A net in several regions joins its lanes along a
        row of its own above the sheets, from top upwards. Wires meet only at their ends, with a junction where
        three meet. Wires of two nets that would touch raise ValueError."""
        wires, bridges, taken = [], 0, collections.Counter()
        for net, ends in nets.items():
            groups: dict[int, list] = {}
            for end in _on_grid(*ends):
                found = [i for i, (x0, x1) in enumerate(regions) if x0 <= end[0] <= x1]
                if len(found) != 1:
                    raise ValueError(f"{net}: {end} is in {len(found)} regions")
                groups.setdefault(found[0], []).append(end)
            if len(groups) == 1 and all(len(g) == 2 and g[0][1] == g[1][1] for g in groups.values()):
                (a, b), = groups.values()
                wires.append((net, a, b))
                continue
            row = round(top - bridges * pitch, 4) if len(groups) > 1 else None
            bridges += row is not None
            lanes = []
            for i, group in sorted(groups.items()):
                x0, x1 = regions[i]
                x = round(x0 + (2 + taken[i]) * pitch, 4)
                taken[i] += 1
                if x > x1 - 2 * pitch:
                    raise ValueError(f"no room for {net}'s lane between {x0} and {x1}")
                lanes.append(x)
                wires += [(net, end, (x, end[1])) for end in group]
                ys = sorted({y for _, y in group} | ({row} if row is not None else set()))
                wires += [(net, (x, a), (x, b)) for a, b in zip(ys, ys[1:])]
            if row is not None:
                wires += [(net, (a, row), (b, row)) for a, b in zip(lanes, lanes[1:])]
        wires = [(n, a, b) for n, a, b in wires if a != b]
        for (n, a, b), (m, c, d) in itertools.combinations(wires, 2):
            if n != m and _touch(a, b, c, d):
                raise ValueError(f"{n} and {m} touch: {a}-{b} and {c}-{d}")
        ends = collections.Counter(p for _, a, b in wires for p in (a, b))
        for n, a, b in wires:
            self.wire(a, b)
        for p, count in sorted(ends.items()):
            if count >= 3:
                self.junction(p)

    def note(self, text: str, at, size: float = 1.27):
        self._add(("note", text, tuple(at)), ["text", Q(text), ["exclude_from_sim", "no"], ["at", *at, 0], _effects("left", size=size), ["uuid", None]])

    def save(self, path: pathlib.Path):
        """Writes the sheet and has KiCad upgrade it to its current format. Its child sheets must be saved first."""
        path = pathlib.Path(path).resolve()
        for file, *_ in self._children:
            if not (path.parent / file).exists():
                raise FileNotFoundError(f"{path.name} names {file}, which is not in {path.parent}")
        space = uuid.uuid5(uuid.NAMESPACE_URL, f"upsu:{path.name}")
        seen: dict = {}

        def make(key) -> Q:
            n = seen[repr(key)] = seen.get(repr(key), -1) + 1
            return Q(uuid.uuid5(space, repr((key, n))))

        root = make("sheet")
        items = []
        for key, node in self._items:
            node = copy.deepcopy(node)
            _get(node, "uuid")[1] = make(key)
            for pin in (p for p in node if _is(p, "pin")):
                pin[2][1] = make(pin[2][1])
            if _get(node, "instances"):
                project = _get(_get(node, "instances"), "project")
                project[1], _get(project, "path")[1] = Q(path.stem), Q(f"/{root}")
            items.append(node)
        uses = collections.Counter(file for file, *_ in self._children)
        count = collections.Counter()
        for page, (file, (x, y), (w, h), pins) in enumerate(self._children, start=2):
            count[file] += 1
            # a sheet used more than once is numbered: channel1, channel2...
            name = pathlib.Path(file).stem + (str(count[file]) if uses[file] > 1 else "")
            node = ["sheet", ["at", x, y], ["size", w, h], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
                    ["dnp", "no"], ["stroke", ["width", 0.1524], ["type", "solid"]], ["fill", ["color", 0, 0, 0, 0]],
                    ["uuid", make(("child", name))],
                    ["property", Q("Sheetname"), Q(name), ["at", x, y - 0.7116, 0], _effects("left bottom")],
                    ["property", Q("Sheetfile"), Q(file), ["at", x, y + h + 0.5846, 0], _effects("left top")]]
            shapes = dict(re.findall(r'\(hierarchical_label\s+"([^"]*)"\s+\(shape\s+(\w+)\)', (path.parent / file).read_text()))
            for port, at in pins.items():
                if port not in shapes:
                    raise ValueError(f"{file} has no port {port}")
                left = at[0] == x
                node.append(["pin", Q(port), shapes[port], ["at", *at, 180 if left else 0], ["uuid", make(("child", name, port))],
                             _effects("left" if left else "right")])
            node.append(["instances", ["project", Q(path.stem), ["path", Q(f"/{root}"), ["page", Q(str(page))]]]])
            items.append(node)
        tree = ["kicad_sch", ["version", FORMAT], ["generator", Q("eeschema")], ["generator_version", Q("9.0")], ["uuid", root],
                ["paper", Q(self.paper)], ["title_block", ["title", Q(self.title)], ["date", Q(DATE)], ["rev", Q(REV)]],
                ["lib_symbols", *self._symbols.values()],
                *items, ["sheet_instances", ["path", Q("/"), ["page", Q("1")]]], ["embedded_fonts", "no"]]
        path.write_text(_dump(tree) + "\n")
        kicad.cli("sch", "upgrade", path.name, cwd=path.parent)

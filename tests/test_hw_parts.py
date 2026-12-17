# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts library: symbols and footprints against the pin tables read from the datasheets."""
import csv
import functools
import pathlib
import re

import pytest

import kicad
import sheet
from sheet import _get, _is, _parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "hardware" / "lib"
OWN = LIB / "upsu.kicad_sym"
DESIGN = ROOT / "docs" / "superpowers" / "specs" / "2026-12-16-channel-board-design.md"
PITCH = 0.5  # mm, the finest lead pitch we assemble

# T1 is wound in the board's copper, so it has no footprint file yet. Task 16 draws it and removes this exception.
NO_FOOTPRINT_YET = {"t1"}

# Two-terminal parts that may be fitted either way round.
NON_POLAR = {"Device:L"}

# The datasheet names these pins NC but lets them connect: LT3032-5 pins 2 and 8 take the adjustable part's divider.
NC_MAY_CONNECT = {("upsu:LT3032-5", "2"), ("upsu:LT3032-5", "8")}

# The net of the biggest pad: the tab or exposed pad, where a wrong guess scraps a board.
BIG_PAD = {
    "LT3081ER#PBF": "OUT",
    "LT3032EDE-5#TRPBF": "GND",
    "LT3032EDE#PBF": "GND",
    "LM51581RTER": "AGND",
    "BSC093N15NS5": "D",
    "BSC070N10NS5": "D",
    "BSP129H6327": "D",
    "BCP56,115": "C",
}


def _rows(name: str) -> list[dict]:
    with open(LIB / name, newline="") as f:
        return list(csv.DictReader(f))


@functools.cache
def parts() -> list[dict]:
    return _rows("parts.csv")


@functools.cache
def pinouts() -> dict[str, dict[str, str]]:
    table: dict[str, dict[str, str]] = {}
    for row in _rows("pinouts.csv"):
        pins = table.setdefault(row["mpn"], {})
        assert row["pin"] not in pins, f"{row['mpn']} pin {row['pin']} twice"
        assert row["datasheet"] and row["page"], f"{row['mpn']} pin {row['pin']} has no datasheet page"
        pins[row["pin"]] = row["name"]
    return table


def _symbol(ref: str) -> list:
    lib, name = ref.split(":")
    return sheet._symbol(OWN if lib == "upsu" else kicad.symbols(lib), name)


def _pins(ref: str) -> dict[str, dict]:
    """Every pin of every unit: number to name, type and whether it is hidden."""
    found = {}

    def walk(node, unit):
        for x in node:
            if _is(x, "pin"):
                number, name = _get(x, "number")[1], _get(x, "name")[1]
                hidden = "hide" in x or _get(x, "hide") in (["hide", "yes"],)
                old = found.get(number)
                assert old is None or old["name"] == name, f"{ref} pin {number} has two names"
                found[number] = {"name": name, "type": x[1], "hidden": hidden, "unit": unit}
            elif _is(x, "symbol"):
                walk(x, int(x[1].split("_")[-2]))

    walk(_symbol(ref), 0)
    return found


def _footprint_path(ref: str) -> pathlib.Path:
    lib, name = ref.split(":")
    if lib == "upsu":
        return LIB / "upsu.pretty" / f"{name}.kicad_mod"
    try:
        return kicad.shared(f"footprints/{lib}.pretty/{name}.kicad_mod")
    except kicad.KicadError:
        return LIB / "missing" / f"{lib}.pretty" / f"{name}.kicad_mod"


def _pads(ref: str) -> list[dict]:
    """Copper pads with a number: number, centre and size with the pad's rotation applied."""
    node = _parse(_footprint_path(ref).read_text())
    pads = []
    for x in node:
        if not _is(x, "pad") or not x[1] or x[2] not in ("smd", "thru_hole"):
            continue
        at, size = _get(x, "at"), _get(x, "size")
        w, h = float(size[1]), float(size[2])
        if len(at) > 3 and round(float(at[3])) % 180 == 90:
            w, h = h, w
        pads.append({"number": str(x[1]), "x": float(at[1]), "y": float(at[2]), "w": w, "h": h})
    return pads


def _plain(name: str) -> str:
    """A pin name without KiCad's overbar and subscript markup, in capitals."""
    return re.sub(r"[~_^]\{([^}]*)\}", r"\1", name).replace("−", "-").replace(" ", "").upper()


# Where KiCad's own symbol names a pin differently from the datasheet: (MPN, pin) to KiCad's name.
KICAD_NAMES = {
    ("INA226AIDGSR", "9"): "Vin-",
    ("INA226AIDGSR", "10"): "Vin+",
}


def _same(kicad_name: str, datasheet: str, number: str) -> bool:
    """KiCad's own symbols shorten names; these are the shortenings allowed."""
    k, d = _plain(kicad_name), _plain(datasheet)
    if k == d:
        return True
    if d.startswith(k + "-"):  # STM32: PC14 for PC14-OSC32_IN
        return True
    if k in ("+", "-") and "IN" in d and d.replace("IN", "").lstrip("0123456789").startswith(k):
        return True  # comparators: + for IN+, +IN and 1IN+
    if k == "" and d.endswith("OUT"):
        return True
    if k == "" and d == {"1": "+", "2": "-"}.get(number):
        return True  # polarised capacitor: pin 1 is +
    if k == "V+" and d in ("VCC", "VDD", "V+"):
        return True
    if k == "V-" and d in ("GND", "V-", "VSS"):
        return True
    return False


def _keyed(rows) -> list:
    return [pytest.param(r, id=r["key"]) for r in rows]


def _with_pins():
    return [r for r in parts() if r["symbol"] not in NON_POLAR]


def test_columns_and_keys():
    with open(LIB / "parts.csv", newline="") as f:
        assert next(csv.reader(f)) == "key,mpn,lcsc,symbol,footprint,description,max_v,max_w,alternative,height_mm".split(",")
    with open(LIB / "pinouts.csv", newline="") as f:
        assert next(csv.reader(f)) == "mpn,package,pin,name,datasheet,page".split(",")
    keys = [r["key"] for r in parts()]
    assert len(keys) == len(set(keys))


def test_every_own_symbol_and_main_part_has_a_pin_table():
    own = re.findall(r'^\t\(symbol "([^"]+)"', OWN.read_text(), re.M)
    assert own
    used = {r["symbol"] for r in parts()}
    for name in own:
        assert f"upsu:{name}" in used, f"{name} is in upsu.kicad_sym but no part uses it"
    for row in _with_pins():
        assert row["mpn"] in pinouts(), f"{row['key']} ({row['mpn']}) has no rows in pinouts.csv"
    table = DESIGN.read_text().split("### 8.1")[1].split("\n#")[0]
    main = re.findall(r"^\| ([A-Z0-9][^|, ]*)[^|]*\| (C\d+[^|]*)\|", table, re.M)
    assert len(main) == 14
    for name, codes in main:
        row = [r for r in parts() if r["mpn"].startswith(name)]
        assert row, f"{name} from section 8.1 is not in parts.csv"
        assert row[0]["mpn"] in pinouts(), f"{name} from section 8.1 has no rows in pinouts.csv"
        assert row[0]["lcsc"] in re.findall(r"C\d+", codes), f"{name}: order code is not the one in section 8.1"


@pytest.mark.parametrize("row", _keyed(_with_pins()))
def test_symbol_pins_are_the_datasheet_pins(row):
    pins, table = _pins(row["symbol"]), pinouts()[row["mpn"]]
    assert sorted(pins) == sorted(table), f"{row['symbol']} pin numbers differ from the datasheet"
    own = row["symbol"].startswith("upsu:")
    for number, pin in pins.items():
        name = table[number]
        if own:
            assert _plain(pin["name"]) == _plain(name), f"pin {number}: {pin['name']} where the datasheet has {name}"
        else:
            if (row["mpn"], number) in KICAD_NAMES:
                assert pin["name"] == KICAD_NAMES[row["mpn"], number]
            else:
                assert _same(pin["name"], name, number), f"KiCad's pin {number} is {pin['name']}, the datasheet's is {name}"
    channels = {}
    for number, pin in pins.items():
        digit = re.match(r"\d", table[number])  # LM339: 1OUT, 1IN- and 1IN+ belong in one unit
        if digit and pin["unit"]:
            channels.setdefault(pin["unit"], set()).add(digit[0])
    if len({p["unit"] for p in pins.values()} - {0}) > 1:
        assert all(len(c) == 1 for c in channels.values()), f"a unit mixes channels: {channels}"


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["symbol"].startswith("upsu:")))
def test_own_symbols_have_meaningful_pin_types(row):
    for number, pin in _pins(row["symbol"]).items():
        assert not (pin["hidden"] and pin["type"].startswith("power")), f"pin {number} is a hidden power pin"
        if _plain(pin["name"]) in ("NC", "DNC") and (row["symbol"], number) not in NC_MAY_CONNECT:
            assert pin["type"] == "no_connect", f"pin {number} is {pin['name']} but {pin['type']}"


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["key"] not in NO_FOOTPRINT_YET))
def test_footprint_pads_are_the_symbol_pins(row):
    pads = {p["number"] for p in _pads(row["footprint"])}
    assert pads == set(_pins(row["symbol"])), f"{row['footprint']} pads differ from {row['symbol']} pins"


@pytest.mark.parametrize("row", _keyed(parts()))
def test_order_code_and_footprint_file(row):
    assert re.fullmatch(r"C\d+|by hand", row["lcsc"]), f"{row['key']}: no order code"
    assert row["mpn"] and row["description"]
    assert row["height_mm"] or row["lcsc"] == "by hand", f"{row['key']}: no height"
    for column in ("max_v", "max_w", "height_mm"):
        assert row[column] == "" or float(row[column]) > 0
    if row["key"] not in NO_FOOTPRINT_YET:
        assert _footprint_path(row["footprint"]).exists(), f"{row['footprint']} does not exist"


def _pitch(pads: list[dict]) -> float:
    """The smallest centre distance between neighbouring pads of the same size in a row or column."""
    best = float("inf")
    for axis, other in (("x", "y"), ("y", "x")):
        rows: dict[tuple, list[float]] = {}
        for p in pads:
            rows.setdefault((round(p[other], 2), round(p["w"], 3), round(p["h"], 3)), []).append(p[axis])
        for line in rows.values():
            line.sort()
            best = min([best, *(b - a for a, b in zip(line, line[1:]) if b - a > 1e-6)])
    return best


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["lcsc"] != "by hand"))
def test_no_lead_pitch_below_half_a_millimetre(row):
    assert _pitch(_pads(row["footprint"])) >= PITCH - 1e-6


@pytest.mark.parametrize("mpn", BIG_PAD)
def test_biggest_pad_net(mpn):
    row = next(r for r in parts() if r["mpn"] == mpn)
    big = max(_pads(row["footprint"]), key=lambda p: p["w"] * p["h"])
    assert pinouts()[mpn][big["number"]] == BIG_PAD[mpn]


def test_pitch_finds_the_finest_row():
    pads = [{"number": str(i), "x": i * 0.4, "y": 0.0, "w": 0.2, "h": 0.8} for i in range(4)]
    pads.append({"number": "5", "x": 0.6, "y": 2.0, "w": 2.0, "h": 2.0})
    assert _pitch(pads) == pytest.approx(0.4)


def test_every_part_places_and_erc_finds_its_symbol_and_footprint(tmp_path):
    """Through the channel board's own library tables."""
    channel = ROOT / "hardware" / "channel"
    for name in kicad.TABLES:
        (tmp_path / name).write_text((channel / name).read_text().replace("${KIPRJMOD}", str(channel)))
    s = sheet.Sheet("Parts", paper="A2")
    placed = [r for r in parts() if r["key"] not in NO_FOOTPRINT_YET]
    for i, row in enumerate(placed):
        s.part(row["symbol"], f"U{i + 1}", row["mpn"], (38.1 + (i % 6) * 76.2, 38.1 + (i // 6) * 76.2), part=row["key"])
    s.save(tmp_path / "parts.kicad_sch")
    found = kicad.erc(tmp_path / "parts.kicad_sch")
    assert [v for v in found if v.type.startswith("lib_symbol") or v.type == "footprint_link_issues"] == []

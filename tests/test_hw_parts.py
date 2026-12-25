# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts library: symbols and footprints against the pin tables read from the datasheets."""
import csv
import functools
import math
import pathlib
import re
import sys

import pytest

import kicad
import sheet
from known_open import KnownOpen
from sheet import _get, _is, _parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "hardware" / "lib"
OWN = LIB / "upsu.kicad_sym"
DESIGN = ROOT / "docs" / "superpowers" / "specs" / "2026-12-16-channel-board-design.md"
PITCH = 0.5  # mm, the finest lead pitch we assemble

# Part types fitted by JLCPCB on the module, by the first letters of their references: the module design's caps
# (section 9, its table of part types). A cap rises only for a change that was dropped with no other merge found
# (cost-down section 7).
MODULE_BOM = ROOT / "hardware" / "channel" / "bom.csv"
CAPS = {"R": 41, "C": 17, "U": 29, "Q": 8, "other": 15, "total": 110}
TYPES_RECORDED = {"R": 62, "C": 25, "U": 28, "Q": 9, "other": 15, "total": 139}
TYPES_OPEN = ("known open until Task 13 (cost-down): part types fitted by JLCPCB on the module, recorded "
              + ", ".join(f"{name} {TYPES_RECORDED[name]} of {cap}" for name, cap in CAPS.items()))

# Every part has its footprint file now; T1's is drawn by hardware/tools/t1_footprint.py (Task 16).
NO_FOOTPRINT_YET: set[str] = set()

# Parts that need no pin table: two-terminal parts that may be fitted either way round, and one-pin sockets.
NON_POLAR = {"Device:L", "Device:R", "Device:C", "Device:Fuse", "Device:D_TVS", "Connector_Generic:Conn_01x01",
             "Jumper:SolderJumper_2_Open", "Device:NetTie_2", "Device:FerriteBead", "Connector:TestPoint"}

# The datasheet names these pins NC but lets them connect: LT3032-5 pins 2 and 8 take the adjustable part's divider.
NC_MAY_CONNECT = {("upsu:LT3032-5", "2"), ("upsu:LT3032-5", "8")}

# Pad numbers that are not 1, 2, 3...: the pad at the top left, and why numbering is not checked round the part.
FIRST_PAD = {"upsu:NUCLEO-32": "CN4-1"}
CENTRE_PAD = {"Connector_Coaxial:SMA_Amphenol_901-144_Vertical": "pad 1 is the centre pin, inside four ground pads"}
NOT_ROUND = {"upsu:NUCLEO-32": "two sockets numbered CN3-n and CN4-n, each from the USB end",
             "upsu:L_Bourns_SRF1280": "Bourns numbers 1, 2 along one side and 4, 3 along the other, clockwise (p. 1)",
             "Connector_IDC:IDC-Header_2x10_P2.54mm_Vertical": "odd pins along one row, even along the other (UM1075 Table 4)",
             "Connector_PinHeader_2.54mm:PinHeader_2x13_P2.54mm_Vertical": "odd pins one row, even the other (connectors.md)",
             "Connector_PinHeader_2.54mm:PinHeader_2x08_P2.54mm_Vertical": "odd pins one row, even the other (connectors.md)",
             "Package_TO_SOT_THT:TO-220-3_Vertical": "three leads in one row"}

# Rows of pinouts.csv for a tab or exposed pad that the datasheet names but does not number.
UNNUMBERED = ("TAB", "EP")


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


def numbered(mpn: str) -> dict[str, str]:
    """The pins of a part that the datasheet numbers."""
    return {k: v for k, v in pinouts()[mpn].items() if k not in UNNUMBERED}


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
    """A pin name in capitals, without subscript and superscript markup. Overbars (~{...}) stay: they are meaning."""
    return re.sub(r"[_^]\{([^}]*)\}", r"\1", name).replace("−", "-").replace(" ", "").upper()


# Where KiCad's own symbol names a pin otherwise than the datasheet: (symbol, pin) to (datasheet name, KiCad's name).
# Each entry is one pin read against the datasheet; anything not listed must match exactly.
KICAD_NAMES = {
    ("Sensor_Energy:INA237", "3"): ("ALERT", "~{Alert}"),
    ("Sensor_Energy:INA237", "9"): ("IN-", "Vin-"),
    ("Sensor_Energy:INA237", "10"): ("IN+", "Vin+"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "3"): ("PC14-OSC32_IN", "PC14"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "4"): ("PC15-OSC32_OUT", "PC15"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "5"): ("PF0-OSC_IN", "PF0"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "6"): ("PF1-OSC_OUT", "PF1"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "7"): ("PG10-NRST", "PG10"),
    ("MCU_ST_STM32G4:STM32G474CBTx", "45"): ("PB8-BOOT0", "PB8"),
    ("Comparator:TLV3501AIDBV", "1"): ("-IN", "-"),
    ("Comparator:TLV3501AIDBV", "3"): ("+IN", "+"),
    ("Comparator:TLV3501AIDBV", "5"): ("OUT", ""),
    ("Comparator:LM339", "1"): ("1OUT", ""),
    ("Comparator:LM339", "2"): ("2OUT", ""),
    ("Comparator:LM339", "3"): ("VCC", "V+"),
    ("Comparator:LM339", "4"): ("2IN-", "-"),
    ("Comparator:LM339", "5"): ("2IN+", "+"),
    ("Comparator:LM339", "6"): ("1IN-", "-"),
    ("Comparator:LM339", "7"): ("1IN+", "+"),
    ("Comparator:LM339", "8"): ("3IN-", "-"),
    ("Comparator:LM339", "9"): ("3IN+", "+"),
    ("Comparator:LM339", "10"): ("4IN-", "-"),
    ("Comparator:LM339", "11"): ("4IN+", "+"),
    ("Comparator:LM339", "12"): ("GND", "V-"),
    ("Comparator:LM339", "13"): ("4OUT", ""),
    ("Comparator:LM339", "14"): ("3OUT", ""),
    ("Diode:BAS21", "2"): ("n.c.", "NC"),
    ("Diode:BAT54S", "1"): ("ANODE", "A"),
    ("Diode:BAT54S", "2"): ("CATHODE", "K"),
    ("Diode:BAT54S", "3"): ("CATHODE/ANODE", "COM"),
    ("Device:C_Polarized", "1"): ("+", ""),
    ("Device:C_Polarized", "2"): ("-", ""),
    ("74xGxx:74AUC1G74", "1"): ("CLK", "C"),
    ("74xGxx:74LVC1G04", "2"): ("A", ""),
    ("74xGxx:74LVC1G04", "4"): ("Y", ""),
    ("74xGxx:74LVC1G34", "1"): ("N.C.", "NC"),
    ("74xGxx:74LVC1G34", "2"): ("A", ""),
    ("74xGxx:74LVC1G34", "4"): ("Y", ""),
    ("74xGxx:74LVC1G123", "7"): ("Rext/Cext", "RCext"),
    ("Power_Supervisor:LM809", "3"): ("VDD", "VCC"),
    ("Analog_Switch:TMUX1101DBV", "1"): ("D", ""),
    ("Analog_Switch:TMUX1101DBV", "2"): ("S", ""),
    ("Analog_Switch:TMUX1101DBV", "4"): ("SEL", ""),
    ("Analog_Switch:TMUX1102DBV", "1"): ("D", ""),
    ("Analog_Switch:TMUX1102DBV", "2"): ("S", ""),
    ("Analog_Switch:TMUX1102DBV", "4"): ("SEL", ""),
    ("74xGxx:74LVC1G0832", "1"): ("A", ""),
    ("74xGxx:74LVC1G0832", "3"): ("B", ""),
    ("74xGxx:74LVC1G0832", "4"): ("Y", ""),
    ("74xGxx:74LVC1G0832", "6"): ("C", ""),
    ("74xGxx:74LVC1G11", "1"): ("A", ""),
    ("74xGxx:74LVC1G11", "3"): ("B", ""),
    ("74xGxx:74LVC1G11", "4"): ("Y", ""),
    ("74xGxx:74LVC1G11", "6"): ("C", ""),
    ("74xGxx:74LVC1G02", "1"): ("A", ""),
    ("74xGxx:74LVC1G02", "2"): ("B", ""),
    ("74xGxx:74LVC1G02", "4"): ("Y", ""),
    ("74xGxx:74LVC3G17", "1"): ("1A", ""),
    ("74xGxx:74LVC3G17", "2"): ("3Y", ""),
    ("74xGxx:74LVC3G17", "3"): ("2A", ""),
    ("74xGxx:74LVC3G17", "5"): ("2Y", ""),
    ("74xGxx:74LVC3G17", "6"): ("3A", ""),
    ("74xGxx:74LVC3G17", "7"): ("1Y", ""),
    ("74xx:74AHCT125", "1"): ("1~{OE}", ""),
    ("74xx:74AHCT125", "2"): ("1A", ""),
    ("74xx:74AHCT125", "3"): ("1Y", ""),
    ("74xx:74AHCT125", "4"): ("2~{OE}", ""),
    ("74xx:74AHCT125", "5"): ("2A", ""),
    ("74xx:74AHCT125", "6"): ("2Y", ""),
    ("74xx:74AHCT125", "8"): ("3Y", ""),
    ("74xx:74AHCT125", "9"): ("3A", ""),
    ("74xx:74AHCT125", "10"): ("3~{OE}", ""),
    ("74xx:74AHCT125", "11"): ("4Y", ""),
    ("74xx:74AHCT125", "12"): ("4A", ""),
    ("74xx:74AHCT125", "13"): ("4~{OE}", ""),
    # a two-terminal current resistor on a four-pad land: 1 and 2 are one end, 3 and 4 the other
    ("Device:R_Shunt", "1"): ("A", ""),
    ("Device:R_Shunt", "2"): ("A", ""),
    ("Device:R_Shunt", "3"): ("B", ""),
    ("Device:R_Shunt", "4"): ("B", ""),
}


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
    assert len(main) == 17
    for name, codes in main:
        row = [r for r in parts() if r["mpn"].startswith(name)]
        assert row, f"{name} from section 8.1 is not in parts.csv"
        assert row[0]["mpn"] in pinouts(), f"{name} from section 8.1 has no rows in pinouts.csv"
        assert row[0]["lcsc"] in re.findall(r"C\d+", codes), f"{name}: order code is not the one in section 8.1"


@pytest.mark.parametrize("row", _keyed(_with_pins()))
def test_symbol_pins_are_the_datasheet_pins(row):
    pins, table = _pins(row["symbol"]), dict(numbered(row["mpn"]))
    for pad in _big(row) if row["key"] not in NO_FOOTPRINT_YET else []:
        if pad["number"] not in table:
            table[pad["number"]] = _tab(row["mpn"])
    assert sorted(pins) == sorted(table), f"{row['symbol']} pin numbers differ from the datasheet"
    own = row["symbol"].startswith("upsu:")
    for number, pin in pins.items():
        name = table[number]
        if own:
            assert _plain(pin["name"]) == _plain(name), f"pin {number}: {pin['name']} where the datasheet has {name}"
        else:
            listed = KICAD_NAMES.get((row["symbol"], number))
            if listed is None:
                assert _plain(pin["name"]) == _plain(name), f"KiCad's pin {number} is {pin['name']}, the datasheet's is {name}"
            else:
                assert _plain(pin["name"]) != _plain(name), f"KICAD_NAMES lists pin {number}, which matches; remove it"
                assert (_plain(name), pin["name"]) == (_plain(listed[0]), listed[1]), \
                    f"pin {number} is {name} in the datasheet and {pin['name']} in KiCad, not {listed} as listed"
    channels = {}
    for number, pin in pins.items():
        digit = re.match(r"\d", table[number] or "")  # LM339: 1OUT, 1IN- and 1IN+ belong in one unit
        if digit and pin["unit"]:
            channels.setdefault(pin["unit"], set()).add(digit[0])
    if len({p["unit"] for p in pins.values()} - {0}) > 1:
        assert all(len(c) == 1 for c in channels.values()), f"a unit mixes channels: {channels}"


@pytest.mark.parametrize("row", _keyed(parts()))
def test_no_hidden_power_pins(row):
    """KiCad joins a hidden power pin to the global net of its name, whatever the sheet draws."""
    for number, pin in _pins(row["symbol"]).items():
        assert not (pin["hidden"] and pin["type"].startswith("power")), f"pin {number} is a hidden power pin"


def test_a_hidden_power_pin_is_found(tmp_path, monkeypatch):
    lib = tmp_path / "upsu.kicad_sym"
    lib.write_text('(kicad_symbol_lib (version 20251024) (generator "test") (symbol "X" (symbol "X_1_1" '
                   '(pin power_in line (at 0 0 0) (length 2.54) (hide yes) (name "VCC") (number "1")))))')
    monkeypatch.setattr(sys.modules[__name__], "OWN", lib)
    assert _pins("upsu:X")["1"] == {"name": "VCC", "type": "power_in", "hidden": True, "unit": 1}


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["symbol"].startswith("upsu:")))
def test_own_nc_pins_are_no_connect(row):
    for number, pin in _pins(row["symbol"]).items():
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


def _big(row) -> list[dict]:
    """Tabs and exposed pads: pads more than twice the median area of the part's pads, on parts with more than two."""
    pads = _pads(row["footprint"])
    if len({p["number"] for p in pads}) <= 2:
        return []
    areas = sorted(p["w"] * p["h"] for p in pads)
    middle = areas[len(areas) // 2]
    return [p for p in pads if p["w"] * p["h"] > 2 * middle]


def _tab(mpn: str) -> str | None:
    """The net the datasheet gives a tab or exposed pad that it does not number."""
    names = {v for k, v in pinouts().get(mpn, {}).items() if k in UNNUMBERED}
    assert len(names) <= 1, f"{mpn}: more than one net for its tab"
    return names.pop() if names else None


def _net(row, number: str) -> str:
    table = numbered(row["mpn"]) if row["mpn"] in pinouts() else {}
    return table.get(number) or _tab(row["mpn"]) or _pins(row["symbol"])[number]["name"]


def _fitted():
    return _keyed(r for r in parts() if r["key"] not in NO_FOOTPRINT_YET)


@pytest.mark.parametrize("row", _fitted())
def test_tabs_and_exposed_pads_carry_the_datasheet_net(row):
    big = _big(row)
    tab = _tab(row["mpn"])
    if tab:
        assert big, f"the datasheet gives a tab or exposed pad ({tab}) that {row['footprint']} lacks"
    for pad in big:
        listed = numbered(row["mpn"]).get(pad["number"])
        assert listed or tab, f"pad {pad['number']} is a tab or exposed pad the datasheet does not name"
        if listed and tab:
            assert listed == tab, f"pad {pad['number']} is {listed}, but the datasheet's tab is {tab}"
        assert _plain(_pins(row["symbol"])[pad["number"]]["name"]) == _plain(listed or tab)


def _touch(a, b) -> bool:
    return abs(a["x"] - b["x"]) <= (a["w"] + b["w"]) / 2 + 1e-3 and abs(a["y"] - b["y"]) <= (a["h"] + b["h"]) / 2 + 1e-3


@pytest.mark.parametrize("row", _fitted())
def test_copper_that_touches_is_one_net(row):
    """DE14's necks to the exposed pads, TDSON-8's drain fingers."""
    pads = _pads(row["footprint"])
    for i, a in enumerate(pads):
        for b in pads[i + 1:]:
            if a["number"] != b["number"] and _touch(a, b):
                assert _plain(_net(row, a["number"])) == _plain(_net(row, b["number"])), \
                    f"pads {a['number']} and {b['number']} touch but are different nets"


@pytest.mark.parametrize("row", _fitted())
def test_pad_one_is_top_left(row):
    pads = _pads(row["footprint"])
    first = [p for p in pads if p["number"] == FIRST_PAD.get(row["footprint"], "1")]
    assert first, f"{row['footprint']} has no pad {FIRST_PAD.get(row['footprint'], '1')}"
    one = min(first, key=lambda p: (p["x"], p["y"]))
    if row["footprint"] in CENTRE_PAD:
        middle = ((min(p["x"] for p in pads) + max(p["x"] for p in pads)) / 2,
                  (min(p["y"] for p in pads) + max(p["y"] for p in pads)) / 2)
        assert math.dist((one["x"], one["y"]), middle) <= 1e-3, "pad 1 is not the centre pin"
        return
    left = min(p["x"] for p in pads)
    assert one["x"] <= left + 1e-3, f"pad 1 is not in the leftmost column"
    assert one["y"] <= min(p["y"] for p in pads if p["x"] <= left + 1e-3) + 1e-3, "pad 1 is not at the top of its column"


def _round(pads: list[dict]) -> list[tuple[int, float]]:
    """Each numbered lead, outermost pad of its number and no tabs, with its angle round the part (counter-clockwise, y up)."""
    big = {id(p) for p in pads if p["w"] * p["h"] > 2 * sorted(q["w"] * q["h"] for q in pads)[len(pads) // 2]}
    cx = (min(p["x"] for p in pads) + max(p["x"] for p in pads)) / 2
    cy = (min(p["y"] for p in pads) + max(p["y"] for p in pads)) / 2
    leads = {}
    for p in pads:
        if id(p) in big:
            continue
        d = math.hypot(p["x"] - cx, p["y"] - cy)
        if p["number"] not in leads or d > leads[p["number"]][0]:
            leads[p["number"]] = (d, math.degrees(math.atan2(cy - p["y"], p["x"] - cx)))
    return sorted((int(k), a) for k, (_, a) in leads.items())


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["key"] not in NO_FOOTPRINT_YET
                                       and r["footprint"] not in NOT_ROUND))
def test_pads_are_numbered_counter_clockwise(row):
    """Seen from the top, as KiCad draws a footprint. A mirrored or renumbered land pattern turns the other way."""
    leads = _round(_pads(row["footprint"]))
    if len(leads) < 3:
        return
    turned = 0.0
    for (_, a), (_, b) in zip(leads, leads[1:]):
        step = (b - a) % 360
        assert 0 < step < 180, f"pads {leads} do not run counter-clockwise"
        turned += step
    assert turned < 360


def test_counter_clockwise_finds_a_mirrored_part():
    pads = [{"number": str(n), "x": x, "y": y, "w": 1.0, "h": 0.5}
            for n, x, y in ((1, -2, -1), (2, -2, 1), (3, 2, 1), (4, 2, -1))]
    angles = [a for _, a in _round(pads)]
    assert all(0 < (b - a) % 360 < 180 for a, b in zip(angles, angles[1:]))
    for p in pads:
        p["x"] = -p["x"]
    angles = [a for _, a in _round(pads)]
    assert not all(0 < (b - a) % 360 < 180 for a, b in zip(angles, angles[1:]))


@pytest.mark.parametrize("row", _keyed(r for r in parts() if r["max_w"]))
def test_power_rating_says_its_condition(row):
    """max_w is the datasheet's figure on a minimal or standard footprint, or else the copper it needs, or the design's limit."""
    condition = r"(on a minimal footprint|on the standard footprint|on \d+(\.\d+)? cm² of \w+ copper|by design section [\d.]+)"
    assert re.search(rf"(^|[ ;,]){re.escape(row['max_w'])} W {condition}", row["description"]), \
        f"{row['key']}: the description does not say on what {row['max_w']} W holds"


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


def fitted_types(bom_path) -> dict[str, int]:
    """The order codes JLCPCB fits (bom.csv: fitted "yes"; parts fitted by hand and copper features have none), counted
    by the first letters of their references: R, C, U, Q, anything else in "other", and all of them in "total"."""
    codes = {name: set() for name in ("R", "C", "U", "Q", "other")}
    with open(bom_path, newline="") as f:
        for row in csv.DictReader(f):
            if row["fitted"] == "yes":
                for ref in row["references"].split():
                    letters = re.match(r"[A-Z]+", ref)[0]
                    codes[letters if letters in codes else "other"].add(row["lcsc"])
    found = {name: len(c) for name, c in codes.items()}
    return found | {"total": len(set().union(*codes.values()))}


@pytest.mark.xfail(strict=True, raises=KnownOpen, reason=TYPES_OPEN)
def test_part_types_stay_under_the_cap():
    """Each part type costs its feeder's loading (cost-down section 7): every class and the total at or under CAPS.
    The recorded counts are exact, so a type added or saved is seen."""
    found = fitted_types(MODULE_BOM)
    over = ", ".join(f"{name} {found[name]} of {cap}" for name, cap in CAPS.items() if found[name] > cap)
    assert found == TYPES_RECORDED, f"{found}: not the recorded {TYPES_RECORDED}"
    if over:
        raise KnownOpen(over)


def test_fitted_types_counts_order_codes_by_class(tmp_path):
    """One order code on two rows counts once; not fitted and fitted by hand do not count; letters other than R, C, U
    and Q (here D, FB, SW) are "other"."""
    bom = tmp_path / "bom.csv"
    bom.write_text("references,fitted,lcsc\nR1 R2,yes,C1\nR3,yes,C1\nR4,no,C2\nC1,yes,C3\nU1,yes,C4\nQ1,yes,C5\n"
                   "D1,yes,C6\nFB1 SW1,yes,C7\nT1,by hand,by hand\n")
    assert fitted_types(bom) == {"R": 1, "C": 1, "U": 1, "Q": 1, "other": 2, "total": 6}

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools that draw a KiCad sheet and read it back, checked against KiCad itself."""
import itertools
import subprocess
import sys
import types
import xml.etree.ElementTree as ET

import pytest

import join
import kicad
import netdiff
import netlist
import sheet
from hw_common import Network, ceramic, spread
from netlist import si

# one worker draws the shared hierarchy once
pytestmark = pytest.mark.xdist_group("hw_tools")

PARTS = """key,mpn,lcsc,symbol,footprint,description,max_v,max_w,alternative,height_mm
r10k,RC0603FR-0710KL,C98220,Device:R,Resistor_SMD:R_0603_1608Metric,"10 kΩ, 1%, 0603",75,0.1,,0.55
nofp,X,C1,Device:R,Resistor_SMD:R_No_Such_Footprint,a footprint KiCad does not have,75,0.1,,0.55
"""

# a symbol of our own, as Task 7's hardware/lib/upsu.kicad_sym will hold them; width is changed in one test
OWN = """(kicad_symbol_lib (version 20251024) (generator "test")
 (symbol "X2" (pin_names (offset 0)) (exclude_from_sim no) (in_bom yes) (on_board yes)
  (property "Reference" "X" (at 2.54 0 0) (effects (font (size 1.27 1.27))))
  (property "Value" "X2" (at 2.54 -2.54 0) (effects (font (size 1.27 1.27))))
  (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (property "Description" "Two pins" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (symbol "X2_0_1" (rectangle (start -WIDTH 2.54) (end WIDTH -2.54) (stroke (width 0.254) (type default)) (fill (type none))))
  (symbol "X2_1_1"
   (pin passive line (at 0 5.08 270) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
   (pin passive line (at 0 -5.08 90) (length 2.54) (name "B" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27))))))
  (embedded_fonts no)))
"""


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    path = tmp_path_factory.mktemp("lib") / "parts.csv"
    path.write_text(PARTS)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sheet, "PARTS", path)
        yield path


def divider(folder, name="divider", first=1):
    """VIN - 10k - TAP - 4k7 - COM, and a 1k between VIN and COM that is not fitted."""
    s = sheet.Sheet("Divider")
    r1 = s.part("Device:R", f"R{first}", "10k", (50.8, 50.8), part="r10k")
    r2 = s.part("Device:R", f"R{first + 1}", "4k7", (50.8, 63.5))
    r3 = s.part("Device:R", f"R{first + 2}", "1k", (63.5, 57.15), dnp=True)
    s.wire(r1["2"], r2["1"])
    s.local("TAP", r1["2"])
    s.wire(r1["1"], (50.8, 44.45), (63.5, 44.45), r3["1"])
    s.junction((50.8, 44.45))
    s.port("VIN", (50.8, 44.45), rot=180)
    s.wire(r2["2"], (50.8, 69.85), (63.5, 69.85), r3["2"])
    s.junction((50.8, 69.85))
    s.port("COM", (50.8, 69.85), rot=180)
    s.note("A divider", (38.1, 38.1))
    path = folder / f"{name}.kicad_sch"
    s.save(path)
    return path


@pytest.fixture(scope="module")
def drawn(parts, tmp_path_factory):
    """Two children, a root with each once, and a root with the same child twice."""
    folder = tmp_path_factory.mktemp("hierarchy")
    a, b = divider(folder, "a"), divider(folder, "b", first=101)

    def root(name, files, tap=None):
        s = sheet.Sheet(name)
        if tap:  # a TAP on the root itself, besides the children's
            getattr(s, tap)("TAP", s.part("Device:R", "R9", "1k", (50.8, 101.6))["1"])
        for i, file in enumerate(files):
            pins = s.child(file, (101.6 + 50.8 * i, 50.8), (25.4, 12.7), ["VIN", "COM"])
            s.wire(pins["VIN"], (pins["VIN"][0] - 7.62, pins["VIN"][1]))
            s.wire(pins["COM"], (pins["COM"][0] - 7.62, pins["COM"][1]))
            s.power("VIN", (pins["VIN"][0] - 7.62, pins["VIN"][1]))
            s.power("COM", (pins["COM"][0] - 7.62, pins["COM"][1]))
        s.save(folder / f"{name}.kicad_sch")
        return folder / f"{name}.kicad_sch"

    paths = dict(a=a, one=root("one", ["a.kicad_sch"]), both=root("both", ["a.kicad_sch", "b.kicad_sch"], tap="power"),
                 local=root("local", ["a.kicad_sch"], tap="local"), twice=root("twice", ["a.kicad_sch"] * 2))
    # twice repeats R1 to R3, which Netlist refuses; its test reads it itself
    return {name: (path, None if name == "twice" else netlist.read(path)) for name, path in paths.items()}


def test_drawn_divider_reads_back(drawn):
    nl = drawn["a"][1]
    assert nl.value("VIN", "TAP") == 10e3 and nl.value("TAP", "COM") == 4.7e3
    assert {ref for ref, _ in nl.net("TAP")} == {"R1", "R2"}
    assert nl.between("VIN", "COM") == [] and nl.parts["R3"].dnp
    r1 = nl.one("RC0603FR")
    assert (r1.ref, r1.lcsc, r1.footprint) == ("R1", "C98220", "Resistor_SMD:R_0603_1608Metric")
    assert nl.on(r1, "2") == "TAP" and r1.pins == {"1": "VIN", "2": "TAP"}


def test_names_and_references_are_the_same_alone_and_under_the_root(drawn):
    alone, under = drawn["a"][1], drawn["one"][1]
    assert {ref: p.pins for ref, p in under.parts.items()} == {ref: p.pins for ref, p in alone.parts.items()}
    assert {ref for ref, _ in drawn["both"][1].net("VIN")} == {"R1", "R3", "R101", "R103"}


def test_same_local_name_on_two_sheets_is_refused(drawn):
    """Also when one of them is the root's own local net or a global one."""
    both, local = drawn["both"][1], drawn["local"][1]
    with pytest.raises(KeyError, match="/a/TAP, /b/TAP, TAP"):
        both.net("TAP")
    assert both.value("/a/TAP", "COM") == 4.7e3 and both.parts["R9"].pins["1"] == "TAP"
    with pytest.raises(KeyError, match="/TAP, /a/TAP"):
        local.net("TAP")
    assert local.net("/TAP") == {("R9", "1")}


def test_a_child_used_twice_has_its_own_nets_but_repeats_its_references(drawn):
    path = drawn["twice"][0]
    with pytest.raises(ValueError, match="R1"):
        netlist.read(path)
    kicad.cli("sch", "export", "netlist", "--format", "kicadxml", "-o", "twice.xml", path.name, cwd=path.parent)
    names = {net.get("name") for net in ET.parse(path.parent / "twice.xml").iter("net")}
    assert {"/a1/TAP", "/a2/TAP"} <= names


def test_a_reference_used_twice_on_one_sheet_is_refused():
    s = sheet.Sheet("Twice")
    s.part("Comparator:LM339", "U1", "LM339", (50.8, 50.8), unit=1)
    s.part("Comparator:LM339", "U1", "LM339", (76.2, 50.8), unit=2)
    with pytest.raises(ValueError, match="U1"):
        s.part("Comparator:LM339", "U1", "LM339", (101.6, 50.8), unit=2)


def test_a_missing_sheet_is_refused(parts, tmp_path):
    s = sheet.Sheet("Root")
    s.child("missing.kicad_sch", (50.8, 50.8), (25.4, 12.7), [])
    with pytest.raises(FileNotFoundError, match="missing.kicad_sch"):
        s.save(tmp_path / "root.kicad_sch")
    assert not (tmp_path / "root.kicad_sch").exists()
    leaf = divider(tmp_path, "leaf")
    for name, child, ports in (("mid", "leaf", ["VIN", "COM"]), ("root", "mid", [])):
        s = sheet.Sheet(name)
        s.child(f"{child}.kicad_sch", (50.8, 50.8), (25.4, 12.7), ports)
        s.save(tmp_path / f"{name}.kicad_sch")
    leaf.unlink()
    with pytest.raises(FileNotFoundError, match="leaf.kicad_sch"):
        netlist.read(tmp_path / "root.kicad_sch")
    with pytest.raises(FileNotFoundError, match="leaf.kicad_sch"):
        kicad.erc(tmp_path / "root.kicad_sch")


def test_routed_sheets_join_pin_to_pin(parts, tmp_path):
    """Pins on either edge take their port's shape; route() joins them through lanes, and KiCad agrees."""
    divider(tmp_path, "a")
    divider(tmp_path, "b", first=101)
    s = sheet.Sheet("Routed")
    a = s.child("a.kicad_sch", (50.8, 50.8), (25.4, 12.7), [], ["VIN", "COM"])
    b = s.child("b.kicad_sch", (127.0, 52.07), (25.4, 12.7), ["COM", "VIN"])
    s.route({"VIN": [a["VIN"], b["VIN"]], "COM": [a["COM"], b["COM"]]}, [(76.2, 127.0)], top=38.1)
    s.line((101.6, 25.4), (101.6, 76.2))
    s.save(tmp_path / "routed.kicad_sch")
    nl = netlist.read(tmp_path / "routed.kicad_sch")
    assert nl.net("VIN") == {("R1", "1"), ("R3", "1"), ("R101", "1"), ("R103", "1")}
    assert nl.net("COM") == {("R2", "2"), ("R3", "2"), ("R102", "2"), ("R103", "2")}
    assert [v for v in kicad.erc(tmp_path / "routed.kicad_sch") if v.severity == "error"] == []
    with pytest.raises(ValueError, match="touch"):
        s.route({"X": [(76.2, 63.5), (127.0, 60.96)], "Y": [(76.2, 60.96), (127.0, 58.42)]}, [(76.2, 127.0)], top=38.1)
    with pytest.raises(ValueError, match="no port NONE"):
        s.child("a.kicad_sch", (50.8, 101.6), (25.4, 12.7), ["NONE"])
        s.save(tmp_path / "wrong.kicad_sch")


def test_saved_file_is_current_and_repeatable(drawn, tmp_path):
    first = drawn["a"][0]
    again = divider(tmp_path, "a")
    assert again.read_text() == first.read_text()
    kicad.cli("sch", "upgrade", "--force", again.name, cwd=tmp_path)
    assert again.read_text() == first.read_text()


def test_a_part_with_several_units_saves_the_same_each_time(tmp_path):
    """KiCad lists every pin of the symbol under each placed unit. Those of the other units need their uuids too,
    or KiCad makes random ones and every save differs."""
    def draw(folder):
        folder.mkdir()
        s = sheet.Sheet("Units")
        for unit in (1, 2, 3):
            s.part("74xGxx:74LVC2G17", "U1", "74LVC2G17", (50.8 * unit, 50.8), unit=unit)
        s.save(folder / "units.kicad_sch")
        return (folder / "units.kicad_sch").read_text()

    assert draw(tmp_path / "a") == draw(tmp_path / "b")


def test_pins_are_where_kicad_puts_them(tmp_path):
    """Every pin of every unit, turned and mirrored every way, joins the label drawn at its position."""
    s = sheet.Sheet("Pins")
    placed = [s.part("Transistor_BJT:Q_NPN_BCE", f"Q{i + 1}", "Q", (25.4 + 25.4 * (i % 6), 25.4 + 25.4 * (i // 6)), rot, mirror)
              for i, (rot, mirror) in enumerate(itertools.product((0, 90, 180, 270), (None, "x", "y")))]
    # LMV339 extends LM339, whose fifth unit holds the supply pins
    placed += [s.part("Comparator:LMV339", "U1", "LMV339", (25.4 + 25.4 * unit, 101.6), rot=90, unit=unit) for unit in range(1, 6)]
    placed += [s.part("74xGxx:74LVC2G08", "U2", "74LVC2G08", (38.1 + 38.1 * unit, 152.4), mirror="y", unit=unit) for unit in range(1, 4)]
    for p in placed:
        for number, at in p.pins.items():
            s.local(f"{p.ref}_{number}", at)
    s.save(tmp_path / "pins.kicad_sch")
    nl = netlist.read(tmp_path / "pins.kicad_sch")
    assert len(nl.parts["U1"].pins) == 14 and len(nl.parts["U2"].pins) == 8
    for p in placed:
        assert {n: nl.parts[p.ref].pins[n] for n in p.pins} == {n: f"{p.ref}_{n}" for n in p.pins}
    assert nl.on(nl.parts["Q5"], "B") == "Q5_1"


def test_erc_checks_symbols_and_footprints_against_their_libraries(parts, tmp_path, monkeypatch):
    """KiCad's libraries, and our own through a project table beside the sheet, as Task 7 will set it up."""
    (tmp_path / "upsu.kicad_sym").write_text(OWN.replace("WIDTH", "1.016"))
    (tmp_path / "sym-lib-table").write_text('(sym_lib_table (version 7) (lib (name "upsu") (type "KiCad") '
                                            '(uri "${KIPRJMOD}/upsu.kicad_sym") (options "") (descr "")))\n')
    monkeypatch.setattr(sheet, "LIB", tmp_path)
    s = sheet.Sheet("Libraries")
    s.part("Device:R", "R1", "10k", (50.8, 50.8), part="r10k")
    s.part("upsu:X2", "X1", "X2", (76.2, 50.8), part="r10k")
    s.part("Device:R", "R2", "10k", (101.6, 50.8), part="nofp")
    s.save(tmp_path / "libs.kicad_sch")
    found = kicad.erc(tmp_path / "libs.kicad_sch")
    assert [v.type for v in found if v.type.startswith("lib_symbol")] == []
    assert [v.where.split(": ")[1].split()[1] for v in found if v.type == "footprint_link_issues"] == ["R2"]
    (tmp_path / "upsu.kicad_sym").write_text(OWN.replace("WIDTH", "2.032"))
    found = kicad.erc(tmp_path / "libs.kicad_sch")
    assert [(v.type, "X1" in v.where) for v in found if v.type.startswith("lib_symbol")] == [("lib_symbol_mismatch", True)]


def test_erc_reports_an_unconnected_pin(tmp_path):
    s = sheet.Sheet("Open pin")
    r1 = s.part("Device:R", "R1", "10k", (50.8, 50.8))
    s.port("A", r1["1"])
    s.save(tmp_path / "open.kicad_sch")
    found = [v.where for v in kicad.erc(tmp_path / "open.kicad_sch") if v.type == "pin_not_connected" and "R1" in v.where]
    assert len(found) == 1 and "Pin 2" in found[0]


def test_script_runs_with_pcbnew(tmp_path):
    (tmp_path / "version.py").write_text("import sys, pcbnew\nprint(pcbnew.Version(), sys.argv[1])\n")
    version, arg = kicad.script(tmp_path / "version.py", "x", cwd=tmp_path).split()
    assert version.startswith("10.") and arg == "x"
    with pytest.raises(kicad.KicadError, match="no_such.kicad_sch"):
        kicad.cli("sch", "upgrade", "no_such.kicad_sch", cwd=tmp_path)


def test_values():
    assert [si(v) for v in ("4k7", "100n", "0R01", "10m", "1u", "2.2uH")] == [4700, 1e-7, .01, .01, 1e-6, 2.2e-6]
    assert [si(v) for v in ("10", "1M", "22µF", "0.1", "50mΩ", "2R2")] == [10, 1e6, 22e-6, .1, .05, 2.2]
    with pytest.raises(ValueError):
        si("10k 1%")
    # a unit, given, must be the value's own if it has one
    assert [si("100nF", "F"), si("4R7", "Ω"), si("10u", "H"), si("2.2uH", "H"), si("50mΩ", "Ω")] == [1e-7, 4.7, 1e-5, 2.2e-6, .05]
    for value, unit in (("100nF", "Ω"), ("4R7", "F"), ("10uH", "F"), ("1ohm", "H"), ("120R", "H"), ("2R2F", "")):
        with pytest.raises(ValueError, match=value):
            si(value, unit)


def test_off_grid_and_unknown_pins_are_refused():
    s = sheet.Sheet("Bad")
    with pytest.raises(ValueError):
        s.wire((0, 0), (1.0, 0))
    with pytest.raises(KeyError):
        s.part("Device:R", "R1", "1k", (50.8, 50.8))["3"]


def test_a_global_label_points_any_way():
    s = sheet.Sheet("Labels")
    for rot in (0, 90, 180, 270):
        s.power("VIN", (50.8, 50.8 + 2.54 * (rot // 90)), rot=rot)
    found = [(node[3][3], node[4][-1][1]) for _, node in s._items]
    assert found == [(0, "left"), (90, "left"), (180, "right"), (270, "right")]
    with pytest.raises(ValueError):
        s.power("VIN", (50.8, 50.8), rot=45)


@pytest.mark.kicad
def test_a_part_with_pins_on_every_side_has_its_name_above_a_corner():
    """Not below the body, where a ground pin and its label would run through the text."""
    s = sheet.Sheet("Fields")
    ina = s.part("Sensor_Energy:INA226", "U1", "INA226", (50.8, 50.8))
    (_, node), = s._items
    justified = lambda effects: next((j[1] for j in effects[1:] if j[0] == "justify"), "")
    fields = [(p[2].strip('"'), p[3][1], p[3][2], justified(p[4])) for p in node if p[0] == "property" and p[1] in ("Reference", "Value")]
    sides = [y for number, (x, y) in ina.pins.items() if number not in ("6", "7")]    # VS on top, GND below
    for text, x, y, justify in fields:
        assert y <= min(sides) - 1.27 and justify in ("left", "right"), fields
        start, end = (x, x + 1.27 * len(text)) if justify == "left" else (x - 1.27 * len(text), x)
        assert not start - 1.27 < ina["VS"][0] < end + 1.27, fields


def test_a_part_whose_top_pins_leave_no_room_has_its_name_outside_the_top_right_corner():
    """Pins on every side, and one on top near the left: the text goes right of the body, above the right pins."""
    body = [(-5.08, -5.08), (5.08, 5.08)]
    pins = [(7.62, 0), (-7.62, 0), (0, 7.62), (-2.54, -7.62)]      # right, left, bottom, top near the left
    width = 1.27 * 8
    fields = sheet.Sheet._fields(body, pins, width)
    assert fields == {"Reference": ((5.08 + 1.27, -5.08 - 3.81), "left"),
                      "Value": ((5.08 + 1.27, -5.08 - 1.27), "left")}
    for (x, y), _ in fields.values():
        assert y < -5.08 and x > max(px for px, py in pins if py < -5.08), "above the body, clear of the top pins"


@pytest.mark.kicad
def test_a_power_flag_shows_its_value_only():
    s = sheet.Sheet("Flag")
    s.part("power:PWR_FLAG", "#FLG01", "PWR_FLAG", (50.8, 50.8))
    (_, node), = s._items
    shown = [p[1] for p in node if p[0] == "property" and ["hide", "yes"] not in p[4]]
    assert shown == ["Value"]


def unnamed(folder, value="4k7", other="COM", extra=None):
    """VIN - 10k - 4k7 - COM with no name on the net between them, and a 1k from VIN to other."""
    folder.mkdir()
    s = sheet.Sheet("Unnamed")
    r1 = s.part("Device:R", "R1", "10k", (50.8, 50.8), part="r10k")
    r2 = s.part("Device:R", "R2", value, (50.8, 63.5))
    r10 = s.part("Device:R", "R10", "1k", (76.2, 50.8), dnp=True)
    s.wire(r1["2"], r2["1"])
    for net, at in (("VIN", r1["1"]), ("COM", r2["2"]), ("VIN", r10["1"]), (other, r10["2"])):
        s.power(net, at)
    if extra:
        r = s.part("Device:R", extra, "1k", (101.6, 50.8))
        s.power("VIN", r["1"])
        s.power("COM", r["2"])
    s.save(folder / "unnamed.kicad_sch")
    return folder / "unnamed.kicad_sch"


@pytest.fixture(scope="module")
def plain(parts, tmp_path_factory):
    """The sheet the comparisons start from: its path and its netlist."""
    path = unnamed(tmp_path_factory.mktemp("netdiff") / "plain")
    return path, netlist.read(path)


def test_dump_is_the_same_for_the_same_sheet_drawn_twice(plain, tmp_path):
    """In order of reference, R2 before R10, and with KiCad's own name for the middle net replaced."""
    nl = plain[1]
    assert nl.parts["R1"].pins["2"].startswith("Net-(")
    assert netdiff.dump(nl) == netdiff.dump(netlist.read(unnamed(tmp_path / "again"))) == (
        "R1\t10k\tRC0603FR-0710KL\tC98220\tResistor_SMD:R_0603_1608Metric\tfitted\t1=VIN\t2=R1.2\n"
        "R2\t4k7\t\t\t\tfitted\t1=R1.2\t2=COM\n"
        "R10\t1k\t\t\t\tnot fitted\t1=VIN\t2=COM\n")


def test_diff_names_a_changed_value(plain, tmp_path):
    changed = netlist.read(unnamed(tmp_path / "value", value="5k1"))
    assert netdiff.diff(plain[1], changed) == ["R2 changed: value 4k7 -> 5k1"]


def test_diff_names_a_part_moved_to_another_net(plain, tmp_path):
    moved = netlist.read(unnamed(tmp_path / "net", other="OUT"))
    assert netdiff.diff(plain[1], moved) == ["R10 changed: pin 2 COM -> OUT"]


def test_diff_names_an_added_and_a_removed_part(plain, tmp_path):
    more = netlist.read(unnamed(tmp_path / "more", extra="R3"))
    assert netdiff.diff(plain[1], more) == ["R3 added: 1k, fitted, pin 1 VIN, pin 2 COM"]
    assert netdiff.diff(more, plain[1]) == ["R3 removed: 1k, fitted, pin 1 VIN, pin 2 COM"]


def test_diff_of_a_sheet_with_itself_is_empty(plain, tmp_path):
    """Read twice, so by two exports of KiCad's."""
    assert netdiff.diff(plain[1], netlist.read(plain[0])) == []


def test_netdiff_command_saves_a_dump_and_compares_a_sheet_with_it(plain, tmp_path):
    def run(*args):
        done = subprocess.run([sys.executable, netdiff.__file__, *map(str, args)], capture_output=True, text=True)
        assert done.stderr == ""
        return done.returncode, done.stdout

    code, dump = run(plain[0])
    assert (code, dump) == (0, netdiff.dump(plain[1]))
    (tmp_path / "saved.txt").write_text(dump)
    assert run(tmp_path / "saved.txt", plain[0]) == (0, "")
    changed = unnamed(tmp_path / "value", value="5k1")
    assert run(tmp_path / "saved.txt", changed) == (1, "R2 changed: value 4k7 -> 5k1\n")


def board(folder, name, connector, nets, parts, pins=4):
    """A sheet with one connector, its pins on the nets given in order (None: a spare), and 1k resistors, each
    reference between two nets. An "" is a net with no name, shared by all that have it."""
    s = sheet.Sheet(name)
    j = s.part(f"Connector_Generic:Conn_01x{pins:02d}", connector, "", (50.8, 50.8))
    at = {str(i): net for i, net in enumerate(nets, 1)}
    loose = []
    for pin, net in at.items():
        if net is None:
            s.no_connect(j[pin])
        elif net:
            s.local(net, j[pin])
        else:
            loose.append(j[pin])
    for i, (ref, ends) in enumerate(parts.items()):
        r = s.part("Device:R", ref, "1k", (101.6 + 25.4 * i, 50.8), part="r10k")
        for pin, net in zip("12", ends):
            if net:
                s.local(net, r[pin])
            else:
                loose.append(r[pin])
    for a, b in zip(loose, loose[1:]):
        s.wire(a, (a[0], 101.6), (b[0], 101.6), b)
    path = folder / f"{name}.kicad_sch"
    s.save(path)
    return netlist.read(path)


@pytest.fixture(scope="module")
def mated(parts, tmp_path_factory):
    """A module and a base that share SUPPLY and GND on one connector; the module's SIG is the base's LINE. Pin 4 is a
    spare on the module and the base's EXTRA."""
    folder = tmp_path_factory.mktemp("join")
    module = board(folder, "module", "J1", ["SUPPLY", "GND", "SIG", None], {"R1": ("SUPPLY", "SIG"),
                                                                           "R2": ("SIG", "INNER"),
                                                                           "R3": ("INNER", "GND")})
    base = board(folder, "base", "J11", ["SUPPLY", "GND", "LINE", "EXTRA"], {"R11": ("LINE", "OUTER"),
                                                                             "R12": ("OUTER", "GND"),
                                                                             "R13": ("EXTRA", "GND")})
    return folder, module, base


def test_join_gives_a_joined_net_the_modules_name(mated):
    _, module, base = mated
    nl = join.join(module, base, {"J1": "J11"})
    assert isinstance(nl, netlist.Netlist)
    assert nl.net("SIG") == {("R1", "2"), ("R2", "1"), ("R11", "1")}
    assert nl.net("GND") == {("R3", "2"), ("R12", "2"), ("R13", "2")}
    assert nl.parts["R11"].pins == {"1": "SIG", "2": "OUTER"}
    with pytest.raises(KeyError, match="LINE"):
        nl.net("LINE")


def test_join_keeps_the_names_of_the_nets_it_does_not_join(mated):
    """A spare pin joins nothing: the net on the other board's side of it stays its own."""
    _, module, base = mated
    nl = join.join(module, base, {"J1": "J11"})
    assert nl.net("INNER") == {("R2", "2"), ("R3", "1")} and nl.net("OUTER") == {("R11", "2"), ("R12", "1")}
    assert nl.net("EXTRA") == {("R13", "1")}


def test_a_joined_netlist_is_read_like_any_other(mated):
    """The connectors are gone, from the parts and from the nets, and both boards' parts answer; neither of the netlists
    that went in has changed."""
    _, module, base = mated
    before = netdiff.dump(module), netdiff.dump(base)
    nl = join.join(module, base, {"J1": "J11"})
    assert set(nl.parts) == {"R1", "R2", "R3", "R11", "R12", "R13"}
    refs = {ref for part in nl.parts.values() for net in part.pins.values() for ref, _ in nl.net(net)}
    assert refs == set(nl.parts) == {ref for ref, _ in nl.types}
    assert nl.value("SIG", "OUTER") == 1e3 and nl.on(nl.parts["R12"], "2") == "GND"
    assert nl.numbers(nl.parts["R12"]) == nl.numbers(nl.parts["R1"]) == {"1", "2"}
    assert (netdiff.dump(module), netdiff.dump(base)) == before


def test_join_refuses_a_reference_both_boards_have(mated):
    folder, module, _ = mated
    base = board(folder, "same_ref", "J11", ["SUPPLY", "GND", "LINE", None], {"R2": ("LINE", "GND")})
    with pytest.raises(ValueError, match="R2"):
        join.join(module, base, {"J1": "J11"})


def test_join_refuses_a_net_name_both_boards_have_and_no_pin_joins(mated):
    """INNER is inside both. SIG on the wrong pin, too: the module's SIG would meet LINE, and another SIG remain."""
    folder, module, _ = mated
    inner = board(folder, "same_net", "J11", ["SUPPLY", "GND", "LINE", None], {"R11": ("LINE", "INNER")})
    with pytest.raises(ValueError, match="INNER"):
        join.join(module, inner, {"J1": "J11"})
    crossed = board(folder, "crossed", "J11", ["SUPPLY", "GND", "LINE", "SIG"], {"R11": ("LINE", "SIG")})
    with pytest.raises(ValueError, match="SIG"):
        join.join(module, crossed, {"J1": "J11"})


def test_join_refuses_to_short_two_of_the_modules_nets(mated):
    """One net of the base's on pins 1 and 2, the module's SUPPLY and GND: neither name would be true."""
    folder, module, _ = mated
    short = board(folder, "short", "J11", ["BUS", "BUS", "LINE", None], {"R11": ("LINE", "BUS")})
    with pytest.raises(ValueError, match="GND.*SUPPLY"):
        join.join(module, short, {"J1": "J11"})


def test_two_of_the_other_boards_nets_on_one_of_the_modules_become_one(parts, tmp_path):
    base = board(tmp_path, "base", "J11", ["SUPPLY", "GND", "LINE"], {"R11": ("LINE", "GND")}, pins=3)
    module = board(tmp_path, "module", "J1", ["SUPPLY", "BUS", "BUS"], {"R1": ("SUPPLY", "BUS")}, pins=3)
    assert join.join(module, base, {"J1": "J11"}).net("BUS") == {("R1", "2"), ("R11", "1"), ("R11", "2")}


def test_join_refuses_connectors_that_do_not_mate(mated):
    """A connector that a board does not have, and two with different numbers of pins."""
    folder, module, base = mated
    with pytest.raises(ValueError, match="J2 "):
        join.join(module, base, {"J2": "J11"})
    with pytest.raises(ValueError, match="J12 "):
        join.join(module, base, {"J1": "J12"})
    five = board(folder, "five", "J11", ["SUPPLY", "GND", "LINE", None, None], {"R11": ("LINE", "GND")}, pins=5)
    with pytest.raises(ValueError, match="J1 .*J11"):
        join.join(module, five, {"J1": "J11"})


def test_two_unnamed_nets_join_under_the_modules_name(parts, tmp_path):
    """KiCad names an unnamed net after a pin on it, here maybe the connector's; the joined net is still one."""
    module = board(tmp_path, "module", "J1", ["", "GND"], {"R1": ("", "GND")}, pins=2)
    base = board(tmp_path, "base", "J11", ["", "GND"], {"R11": ("", "GND")}, pins=2)
    nl = join.join(module, base, {"J1": "J11"})
    net = nl.parts["R1"].pins["1"]
    assert net == module.parts["R1"].pins["1"] and net.startswith("Net-(")
    assert nl.net(net) == {("R1", "1"), ("R11", "1")} and len(nl.between(net, "GND")) == 2


# ------------------------------------------------------------- a value made of several parts (tests/hw_common.py)

BRD, WAF, TEN = "RT0603BRD071KL", "0603WAF1002T5E", "0603WAF100JT5E"      # 0.1% 25 ppm/K, 1% 100, 1% 400


def ladder(*resistors, dnp=()):
    """A netlist of two-pin parts only: (ref, value, mpn, net, net) each."""
    symbol = {"R": "Device:R", "C": "Device:C", "U": "x:Comparator", "T": "Connector:TestPoint"}
    found = {ref: netlist.Part(ref, value, mpn, "", "", ref in dnp, {"1": a, "2": b}, symbol[ref[0]])
             for ref, value, mpn, a, b in resistors}
    return types.SimpleNamespace(parts=found, name=lambda net: net)


def test_network_is_one_resistor_or_several_in_series_and_parallel():
    one = Network(ladder(("R1", "10k", WAF, "A", "B")), "A", "B")
    assert (one.refs, one.ohms()) == (["R1"], 10e3)
    two = Network(ladder(("R1", "10k", WAF, "A", "x"), ("R2", "1k", BRD, "x", "B"), ("TP1", "", "", "x", "x")), "A", "B")
    assert (two.refs, two.ohms()) == (["R1", "R2"], 11e3)
    three = Network(ladder(("R1", "10k", WAF, "A", "x"), ("R2", "1k", BRD, "x", "B"), ("R3", "11k", WAF, "B", "A")),
                    "B", "A")
    assert (three.refs, three.ohms()) == (["R1", "R2", "R3"], pytest.approx(5.5e3))


def test_network_leaves_out_unfitted_parts_and_paths_through_other_nets():
    """R2 is not fitted; R3 and R4 meet at U1's input, which is a node of its own and not part of the value."""
    nl = ladder(("R1", "10k", WAF, "A", "B"), ("R2", "10k", WAF, "A", "B"), ("R3", "10k", WAF, "A", "y"),
                ("R4", "10k", WAF, "y", "B"), ("U1", "", "", "y", "C"), dnp=("R2",))
    assert Network(nl, "A", "B").refs == ["R1"]
    with pytest.raises(AssertionError, match="no resistor"):
        Network(nl, "A", "C").ohms()


def test_network_takes_each_part_at_its_own_spread():
    nl = ladder(("R1", "10k", WAF, "A", "x"), ("R2", "1k", BRD, "x", "B"), ("R3", "10", TEN, "B", "C"))
    assert [spread(nl.parts[r]) for r in ("R1", "R2", "R3")] == pytest.approx([0.0165, 0.002625, 0.036])
    n = Network(nl, "A", "B")
    assert n.most == pytest.approx(10165 + 1002.625) and n.least == pytest.approx(9835 + 997.375)
    assert n.ohms(lambda p: 2.0 if p.ref == "R2" else 1.0) == pytest.approx(12e3)


def test_network_of_capacitors_adds_in_parallel_and_not_in_series():
    """R1, beside them, is no part of the value; a net that a resistor meets joins no capacitors."""
    f, j = "CC0603FRNPO9BN101", "CC0603JRNPO9BN103"          # C0G, 30 ppm/K: 1% and 5%
    nl = ladder(("C1", "100p", f, "A", "x"), ("C2", "100p", f, "x", "y"), ("C3", "100p", f, "y", "B"),
                ("C4", "10n", j, "B", "D"), ("C5", "10n", j, "D", "B"), ("R1", "1k", WAF, "A", "B"),
                ("C6", "10n", j, "D", "z"), ("C7", "10n", j, "z", "E"), ("R2", "1k", WAF, "z", "E"))
    three, two = Network(nl, "A", "B", "C"), Network(nl, "D", "B", "C")
    assert three.refs == ["C1", "C2", "C3"] and three.farads() == pytest.approx(100e-12 / 3)
    assert (three.least, three.most) == pytest.approx((100e-12 / 3 * (1 - 0.01195), 100e-12 / 3 * (1 + 0.01195)))
    assert two.refs == ["C4", "C5"] and two.most == pytest.approx(20e-9 * 1.05195)
    assert Network(nl, "A", "B").refs == ["R1"]
    with pytest.raises(AssertionError, match="no capacitor"):
        Network(nl, "D", "E", "C").farads()


def test_a_class_2_ceramic_takes_its_bias_curve_the_allowance_and_15_percent():
    parts = ladder(("C1", "1u", "CL10A105KB8NNNC", "A", "B"), ("C2", "4u7", "1206B475K500NT", "A", "B"),
                   ("C3", "33p", "CC0603JRNPO9BN330", "A", "B")).parts
    assert ceramic(parts["C1"], 2.5) == pytest.approx((0.9 * (0.893 - 0.05) * 0.85, 1.1 * 1.15))
    assert ceramic(parts["C1"], 0)[0] == pytest.approx(0.9 * 0.95 * 0.85)
    assert ceramic(parts["C2"], 3.3)[0] == pytest.approx(0.9 * (0.999 - 0.10) * 0.85)      # an equivalent part's curve
    with pytest.raises(AssertionError, match="outside"):
        ceramic(parts["C1"], 40)
    with pytest.raises(KeyError):
        ceramic(parts["C3"], 1)


def test_spread_refuses_a_part_whose_coefficient_is_not_given():
    with pytest.raises(AssertionError, match="PPM_PER_K"):
        spread(ladder(("R1", "0.05", "RLP25FEGR050", "A", "B")).parts["R1"])

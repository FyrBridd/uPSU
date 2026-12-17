# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools that draw a KiCad sheet and read it back, checked against KiCad itself."""
import itertools

import pytest

import kicad
import netlist
import sheet
from netlist import si

# one worker draws the shared hierarchy once
pytestmark = pytest.mark.xdist_group("hw_tools")

PARTS = """key,mpn,lcsc,symbol,footprint,description,max_v,max_w,alternative,height_mm
r10k,RC0603FR-0710KL,C98220,Device:R,Resistor_SMD:R_0603_1608Metric,"10 kΩ, 1%, 0603",75,0.1,,0.55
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

    def root(name, files):
        s = sheet.Sheet(name)
        for i, file in enumerate(files):
            pins = s.child(file, (101.6 + 50.8 * i, 50.8), (25.4, 12.7), ["VIN", "COM"])
            s.wire(pins["VIN"], (pins["VIN"][0] - 7.62, pins["VIN"][1]))
            s.wire(pins["COM"], (pins["COM"][0] - 7.62, pins["COM"][1]))
            s.power("VIN", (pins["VIN"][0] - 7.62, pins["VIN"][1]))
            s.power("COM", (pins["COM"][0] - 7.62, pins["COM"][1]))
        s.save(folder / f"{name}.kicad_sch")
        return folder / f"{name}.kicad_sch"

    paths = dict(a=a, one=root("one", ["a.kicad_sch"]), both=root("both", ["a.kicad_sch", "b.kicad_sch"]),
                 twice=root("twice", ["a.kicad_sch"] * 2))
    return {name: (path, netlist.read(path)) for name, path in paths.items()}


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
    with pytest.raises(KeyError, match="/a/TAP.*/b/TAP"):
        drawn["both"][1].net("TAP")
    assert drawn["both"][1].value("/a/TAP", "COM") == 4.7e3


def test_a_child_used_twice_has_its_own_nets(drawn):
    nl = drawn["twice"][1]
    assert nl.net("/a1/TAP") and nl.net("/a2/TAP")
    with pytest.raises(KeyError, match="/a1/TAP.*/a2/TAP"):
        nl.net("TAP")


def test_saved_file_is_current_and_repeatable(drawn, tmp_path):
    first = drawn["a"][0]
    again = divider(tmp_path, "a")
    assert again.read_text() == first.read_text()
    kicad.cli("sch", "upgrade", "--force", again.name, cwd=tmp_path)
    assert again.read_text() == first.read_text()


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


def test_off_grid_and_unknown_pins_are_refused():
    s = sheet.Sheet("Bad")
    with pytest.raises(ValueError):
        s.wire((0, 0), (1.0, 0))
    with pytest.raises(KeyError):
        s.part("Device:R", "R1", "1k", (50.8, 50.8))["3"]

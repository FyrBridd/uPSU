# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""A drawn sheet turned into an ngspice subcircuit, and run."""
import math
import re

import pytest

import netlist
import sheet
import sim
import spice

# one worker draws the sheets once
pytestmark = pytest.mark.xdist_group("hw_spice")

PARTS = """key,mpn,lcsc,symbol,footprint,description,max_v,max_w,alternative,height_mm
r10k,RC0603FR-0710KL,C98220,Device:R,Resistor_SMD:R_0603_1608Metric,"10 kΩ, 1%, 0603",75,0.1,,0.55
c100n,CL10B104KB8NNNC,C1591,Device:C,Capacitor_SMD:C_0603_1608Metric,"100 nF, 50 V, X7R, 0603",50,,,0.9
tlv3201,TLV3201AIDBVR,by hand,upsu:TLV3201,Package_TO_SOT_SMD:SOT-23-5,"Comparator, 40 ns, push-pull",5.5,,,1.45
bead,BLM18PG601SN1D,by hand,Device:FerriteBead,Inductor_SMD:L_0603_1608Metric,"600 Ω at 100 MHz, 0603",,,,0.9
"""

# TLV3201 in SOT-23-5 or SC70-5: 1 OUT, 2 GND, 3 IN+, 4 IN-, 5 VCC (TI SBOS561C, page 3). Task 7 draws the real one.
PIN = '(pin {kind} line (at {x} {y} {angle}) (length 2.54) (name "{name}" (effects (font (size 1.27 1.27)))) ' \
      '(number "{number}" (effects (font (size 1.27 1.27)))))'
PINS = [("output", 7.62, 0, 180, "OUT", 1), ("power_in", 0, -7.62, 90, "GND", 2), ("input", -7.62, 2.54, 0, "IN+", 3),
        ("input", -7.62, -2.54, 0, "IN-", 4), ("power_in", 0, 7.62, 270, "VCC", 5)]
OWN = """(kicad_symbol_lib (version 20251024) (generator "test")
 (symbol "TLV3201" (pin_names (offset 0.508)) (exclude_from_sim no) (in_bom yes) (on_board yes)
  (property "Reference" "U" (at 5.08 5.08 0) (effects (font (size 1.27 1.27))))
  (property "Value" "TLV3201" (at 5.08 -5.08 0) (effects (font (size 1.27 1.27))))
  (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (property "Description" "Comparator" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
  (symbol "TLV3201_0_1" (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0.254) (type default)) (fill (type none))))
  (symbol "TLV3201_1_1"
""" + "\n".join(PIN.format(kind=k, x=x, y=y, angle=a, name=n, number=num) for k, x, y, a, n, num in PINS) + """)
  (embedded_fonts no)))
"""

PORTS = ["IN", "REF", "OUT", "VCC", "COM"]


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """IN - 10k - TAP - 100n - COM, and a TLV3201 comparing TAP with REF; a 1k across C1 that is not fitted,
    and a test point on TAP. A second sheet has a ferrite bead, which has no model."""
    folder = tmp_path_factory.mktemp("spice")
    (folder / "parts.csv").write_text(PARTS)
    (folder / "upsu.kicad_sym").write_text(OWN)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sheet, "PARTS", folder / "parts.csv")
        mp.setattr(sheet, "LIB", folder)
        s = sheet.Sheet("RC and comparator")
        r1 = s.part("Device:R", "R1", "10k", (50.8, 50.8), part="r10k")
        c1 = s.part("Device:C", "C1", "100n", (63.5, 63.5), part="c100n")
        r2 = s.part("Device:R", "R2", "1k", (76.2, 63.5), dnp=True)
        tp = s.part("Connector:TestPoint", "TP1", "TAP", (88.9, 50.8))
        u1 = s.part("upsu:TLV3201", "U1", "TLV3201", (127, 63.5), part="tlv3201")
        s.port("IN", r1["1"], rot=180)
        for pin in (r1["2"], c1["1"], r2["1"], tp["1"], u1["IN+"]):
            s.local("TAP", pin)
        for pin in (c1["2"], r2["2"], u1["GND"]):
            s.port("COM", pin)
        s.port("REF", u1["IN-"], rot=180)
        s.port("OUT", u1["OUT"])
        s.port("VCC", u1["VCC"])
        s.save(folder / "rc.kicad_sch")

        s = sheet.Sheet("Bead")
        r1 = s.part("Device:R", "R1", "10k", (50.8, 50.8), part="r10k")
        fb = s.part("Device:FerriteBead", "FB1", "600R@100MHz", (50.8, 76.2), part="bead")
        s.port("IN", r1["1"], rot=180)
        s.local("MID", r1["2"])
        s.local("MID", fb["1"])
        s.port("COM", fb["2"])
        s.save(folder / "bead.kicad_sch")
    return {name: netlist.read(folder / f"{name}.kicad_sch") for name in ("rc", "bead")}


def run(nl, sources, measures, params=None, stop="2m"):
    text = spice.subckt(nl, "drawn", PORTS, params)
    return sim.run("drawn", None, {"lib": spice.MODELS, "subckt": text, "circuit": sources + "\nX1 in ref out vcc 0 drawn",
                                   "step": "1u", "stop": stop, "measures": measures}).meas


STEP = "Vin in 0 PULSE(0 1 0 1n 1n 1 2)\nVref ref 0 0.632\nVcc vcc 0 5"


def test_drawn_rc_and_comparator_switch_at_one_time_constant(drawn):
    m = run(drawn["rc"], STEP, "meas tran t_switch when v(out)=2.5 rise=1\nmeas tran high min v(out) from=1.1m to=2m")
    assert m["t_switch"] == pytest.approx(1.0e-3, rel=.02) and m["high"] > 4.5


def test_comparator_offset_is_a_parameter(drawn):
    """50 mV of offset moves the threshold to 0.682 V."""
    m = run(drawn["rc"], STEP, "meas tran t_switch when v(out)=2.5 rise=1", params={"U1": "vos=50m"})
    assert m["t_switch"] == pytest.approx(-1e-3 * math.log(1 - .682), rel=.02)


def test_comparator_without_supply_gives_0_v_through_1_megohm(drawn):
    """Its input is above the reference, so it would be high. 1 V through another 1 MΩ meets it half way."""
    m = run(drawn["rc"], "Vin in 0 1\nVref ref 0 0.632\nVcc vcc 0 0\nVt t 0 1\nRt t out 1meg",
            "meas tran out avg v(out) from=1m to=2m")
    assert m["out"] == pytest.approx(.5, abs=.01)


def test_unmodelled_part_raises(drawn):
    with pytest.raises(KeyError, match="FB1"):
        spice.subckt(drawn["bead"], "bead", ["IN", "COM"])


def test_drawn_parts_become_elements(drawn):
    """The resistor across C1 is not fitted, and the test point has no behaviour."""
    text = spice.subckt(drawn["rc"], "drawn", PORTS)
    names = [line.split()[0] for line in text.splitlines() if line and line[0] not in "*."]
    assert sorted(names) == ["C_C1", "R_R1", "X_U1"]


# Netlists written by hand, as KiCad exports them, for what a drawing would take long to show

def xml(parts, nets) -> str:
    """parts: (ref, value, symbol, mpn, pins as {number: name}, dnp); nets: {name: [(ref, pin)]}."""
    comps, libs = [], {}
    for ref, value, symbol, mpn, pins, dnp in parts:
        lib, part = symbol.split(":")
        libs[symbol] = (f'<libpart lib="{lib}" part="{part}"><pins>'
                        + "".join(f'<pin num="{n}" name="{name}" type="passive"/>' for n, name in pins.items()) + "</pins></libpart>")
        comps.append(f'<comp ref="{ref}"><value>{value}</value><footprint/><fields><field name="MPN">{mpn}</field></fields>'
                     f'<libsource lib="{lib}" part="{part}"/>' + ('<property name="dnp"/>' if dnp else "") + "</comp>")
    out = ["<export><components>", *comps, "</components><libparts>", *libs.values(), "</libparts><nets>"]
    for name, nodes in nets.items():
        out.append(f'<net name="{name}">' + "".join(f'<node ref="{r}" pin="{p}"/>' for r, p in nodes) + "</net>")
    return "".join(out + ["</nets></export>"])


TWO = {"1": "~", "2": "~"}


def elements(text: str) -> dict[str, list[str]]:
    return {line.split()[0]: line.split()[1:] for line in text.splitlines() if line and line[0] not in "*.+"}


BRIDGED, OPEN_JUMPER = "Jumper:SolderJumper_2_Bridged", "Jumper:SolderJumper_2_Open"


def with_jumper(symbol: str, far: str = "Net-(JP1-B)"):
    """R1 from A to TIMER, a solder jumper from TIMER to `far`, R2 from there to B, and R3, not fitted, across it."""
    parts = [("R1", "1k", "Device:R", "", TWO, False), ("R2", "2k", "Device:R", "", TWO, False),
             ("R3", "10", "Device:R", "", TWO, True), ("JP1", "link", symbol, "SolderJumper-2", {"1": "A", "2": "B"}, False)]
    return netlist.Netlist(xml(parts, {"A": [("R1", "1")], "/x/TIMER": [("R1", "2"), ("JP1", "1"), ("R3", "1")],
                                       far: [("JP1", "2"), ("R3", "2"), ("R2", "1")], "B": [("R2", "2")]}))


def test_a_bridged_solder_jumper_is_read_as_closed():
    """Its two sides are one net under the name that was given, whichever side has it; drawn() tells the sides apart.
    The simulated sheet has neither the jumper nor what is not fitted across it. An open one joins nothing."""
    nl = with_jumper(BRIDGED)
    assert nl.parts["R1"].pins["2"] == nl.parts["R2"].pins["1"] == "TIMER" and set(nl.parts["JP1"].pins.values()) == {"TIMER"}
    assert nl.name("Net-(JP1-B)") == nl.name("/x/TIMER") == nl.name("TIMER") == "TIMER"
    assert nl.net("TIMER") == {("R1", "2"), ("JP1", "1"), ("JP1", "2"), ("R3", "1"), ("R3", "2"), ("R2", "1")}
    assert nl.between("A", "TIMER") == [nl.parts["R1"]] and nl.between("TIMER", "B") == [nl.parts["R2"]]
    assert nl.drawn(nl.parts["JP1"]) == {"1": "TIMER", "2": "Net-(JP1-B)"} and nl.drawn(nl.parts["R1"]) == nl.parts["R1"].pins
    found = elements(spice.subckt(nl, "x", ["A", "B"]))
    assert found["R_R1"][1] == found["R_R2"][0] and not [name for name in found if "JP1" in name or "R3" in name]
    still = with_jumper(OPEN_JUMPER)
    assert still.parts["R1"].pins["2"] == "TIMER" and still.parts["R2"].pins["1"] == "Net-(JP1-B)"


def test_a_bridged_solder_jumper_between_two_named_nets_is_refused():
    """Closed, they would be one net with two names, and a test that asks for one would not say so."""
    with pytest.raises(ValueError, match="JP1 joins .*FAR.*TIMER"):
        with_jumper(BRIDGED, far="/x/FAR")


def test_node_names_are_legal_and_distinct():
    names = ["+5V", "-5V", "5V", "gnd", "GND", "0", "/a/TAP", "/b/TAP", "Net-(U1-B)", "unconnected-(U1-Pad3)", "µ"]
    parts = [(f"R{i}", "1k", "Device:R", "", TWO, False) for i in range(len(names))]
    nets = {name: [(f"R{i}", "1"), (f"R{(i + 1) % len(names)}", "2")] for i, name in enumerate(names)}
    nl = netlist.Netlist(xml(parts, nets))
    text = spice.subckt(nl, "x", ["+5V", "gnd"])
    nodes = {node for pins in elements(text).values() for node in pins[:2]}
    assert len({node.lower() for node in nodes}) == len(names)
    assert all(re.fullmatch(r"[A-Za-z_]\w*", node, re.ASCII) for node in nodes)
    assert not {node.lower() for node in nodes} & {"0", "gnd"}
    head = text.splitlines()[0].split()
    assert head[:2] == [".subckt", "x"] and len(head) == 4 and set(head[2:]) <= nodes


def test_ports_must_be_nets_of_the_sheet_and_named_once():
    nl = netlist.Netlist(xml([("R1", "1k", "Device:R", "", TWO, False)], {"A": [("R1", "1")], "B": [("R1", "2")]}))
    with pytest.raises(KeyError, match="C"):
        spice.subckt(nl, "x", ["A", "C"])
    with pytest.raises(ValueError, match="A"):
        spice.subckt(nl, "x", ["A", "A"])
    text = spice.subckt(nl, "x", ["B", "A"])
    a, b = elements(text)["R_R1"][:2]
    assert text.splitlines()[0].split()[2:] == [b, a]


MODELS = """* test models
.subckt CMP out gnd inp inn vcc vos=1m
R1 out gnd 1k
.ends
.subckt cmp9 a b
+ c d e
R1 a b 1k
.ends
"""
FIVE = {"1": "OUT", "2": "GND", "3": "+", "4": "-", "5": "VCC"}


@pytest.fixture
def models(tmp_path, monkeypatch):
    path = tmp_path / "models.inc"
    path.write_text(MODELS)
    monkeypatch.setattr(spice, "MODELS", path)


def test_model_is_the_longest_prefix_of_the_mpn_with_pins_in_number_order(models):
    nets = {f"N{n}": [("U1", n), ("U2", n)] for n in "12345"}
    nets["unconnected-(U1-Pad3)"] = [("U1", "3")]       # an unconnected pin keeps a node of its own
    nets["unconnected-(U2-Pad3)"] = [("U2", "3")]
    del nets["N3"]
    parts = [("U1", "x", "upsu:CMP", "cmp123", FIVE, False), ("U2", "x", "upsu:CMP", "CMP9-Q", FIVE, False)]
    text = spice.subckt(netlist.Netlist(xml(parts, nets)), "x", ["N1"])
    found = elements(text)
    assert found["X_U1"][-1] == "CMP" and found["X_U2"][-1] == "cmp9"
    assert found["X_U1"][:2] == found["X_U2"][:2] and found["X_U1"][2] != found["X_U2"][2]
    # each lone pin has a high resistance to ground, so ngspice can solve its voltage
    lone = [pins for name, pins in found.items() if name.startswith("Ropen")]
    assert sorted(p[0] for p in lone) == sorted([found["X_U1"][2], found["X_U2"][2]]) and all(p[1] == "0" for p in lone)


def test_parameters_go_to_their_part(models):
    nets = {f"N{n}": [("U1", n)] for n in "12345"}
    text = spice.subckt(netlist.Netlist(xml([("U1", "x", "upsu:CMP", "CMP", FIVE, False)], nets)), "x", list(nets), {"U1": "vos=3m"})
    assert elements(text)["X_U1"][-2:] == ["CMP", "vos=3m"]
    with pytest.raises(KeyError, match="U9"):
        spice.subckt(netlist.Netlist(xml([("U1", "x", "upsu:CMP", "CMP", FIVE, False)], nets)), "x", list(nets), {"U9": "vos=3m"})


def test_a_misspelt_parameter_raises(models):
    """ngspice would ignore it without a word, and run at the model's own value."""
    nets = {f"N{n}": [("U1", n)] for n in "12345"}
    nl = netlist.Netlist(xml([("U1", "x", "upsu:CMP", "CMP", FIVE, False)], nets))
    with pytest.raises(KeyError, match="voss"):
        spice.subckt(nl, "x", list(nets), {"U1": "voss=50m"})
    with pytest.raises(ValueError, match="U1"):
        spice.subckt(nl, "x", list(nets), {"U1": "vos 50m"})


def test_a_model_with_other_pins_or_a_pin_off_the_sheet_raises(models):
    four = {n: n for n in "1234"}
    nets = {f"N{n}": [("U1", n)] for n in "1234"}
    with pytest.raises(ValueError, match="U1"):
        spice.subckt(netlist.Netlist(xml([("U1", "x", "upsu:CMP", "CMP", four, False)], nets)), "x", [])
    # pin 5 is on a unit that was not placed, so it is on no net
    with pytest.raises(ValueError, match="U1.*5"):
        spice.subckt(netlist.Netlist(xml([("U1", "x", "upsu:CMP", "CMP", FIVE, False)], nets)), "x", [])


def test_passives_come_from_their_values(models):
    parts = [("R1", "4k7", "Device:R", "", TWO, False), ("R2", "4k7", "Device:R_Small", "", TWO, False),
             ("R3", "1M", "Device:R", "", TWO, True), ("C1", "2.2u", "Device:C_Polarized", "EEHZA1H101P", TWO, False),
             ("L1", "10uH", "Device:L", "", TWO, False), ("R4", "0R", "Device:R", "", TWO, False),
             ("X1", "1k", "Device:R", "", TWO, False)]
    nets = {"A": [(p[0], "1") for p in parts], "B": [(p[0], "2") for p in parts]}
    found = elements(spice.subckt(netlist.Netlist(xml(parts, nets)), "x", ["A", "B"]))
    assert {name: pins[2] for name, pins in found.items()} == {
        "R_R1": "4700.0", "R_R2": "4700.0", "C_C1": "2.2e-06", "L_L1": "1e-05", "V_R4": "0", "R_X1": "1000.0"}


@pytest.mark.parametrize("ref, value, symbol, pins", [
    ("FB1", "600R@100MHz", "Device:FerriteBead", TWO),
    ("L1", "120R", "Device:L_Ferrite", TWO),            # a bead drawn with an L reference
    ("F1", "500mA", "Device:Fuse", TWO),
    ("RV1", "10k", "Device:R_Potentiometer", {"1": "1", "2": "2", "3": "3"}),
    ("RN1", "10k", "Device:R_Pack04", {str(n): "R" for n in range(1, 9)}),
    ("R1", "10k 1%", "Device:R", TWO),                  # a value that cannot be read
    ("C1", "100n", "Device:R", TWO),                    # reference and symbol disagree
    # a unit of another kind
    ("L1", "600R", "Device:L", TWO),                    # a bead's value on an inductor
    ("L2", "1uF", "Device:L_Small", TWO),
    ("R1", "100nF", "Device:R", TWO),
    ("R2", "1mH", "Device:R", TWO),
    ("C1", "10uH", "Device:C", TWO),
    ("C2", "4R7", "Device:C", TWO),
    ("C3", "10ohm", "Device:C_Small", TWO),
])
def test_parts_that_are_not_plain_passives_need_a_model(models, ref, value, symbol, pins):
    nl = netlist.Netlist(xml([(ref, value, symbol, "", pins, False)], {f"N{n}": [(ref, n)] for n in pins}))
    with pytest.raises(KeyError, match=ref):
        spice.subckt(nl, "x", [])


def test_only_test_points_without_an_mpn_are_left_out(models):
    one = {"1": "1"}
    for parts, raises in (([("TP1", "A", "Connector:TestPoint", "", one, False)], None),
                          ([("TP2", "A", "Connector:TestPoint", "5001", one, False)], "TP2"),
                          ([("J1", "A", "Connector:Conn_01x01_Pin", "", one, False)], "J1")):
        nl = netlist.Netlist(xml(parts, {"A": [(parts[0][0], "1")]}))
        if raises:
            with pytest.raises(KeyError, match=raises):
                spice.subckt(nl, "x", ["A"])
        else:
            assert elements(spice.subckt(nl, "x", ["A"])) == {}


def test_a_plain_passive_whose_mpn_has_a_model_raises(models):
    """Its model would otherwise go unused."""
    nl = netlist.Netlist(xml([("R1", "1k", "Device:R", "CMP-R", TWO, False)], {"A": [("R1", "1")], "B": [("R1", "2")]}))
    with pytest.raises(ValueError, match="R1.*CMP"):
        spice.subckt(nl, "x", ["A", "B"])


def test_value_refuses_a_unit_of_another_kind():
    parts = [("R1", "100nF", "Device:R", "", TWO, False), ("C1", "100nF", "Device:C", "", TWO, False)]
    nl = netlist.Netlist(xml(parts, {"A": [("R1", "1")], "B": [("R1", "2"), ("C1", "1")], "C": [("C1", "2")]}))
    assert nl.value("B", "C") == pytest.approx(1e-7)
    with pytest.raises(ValueError, match="100nF"):
        nl.value("A", "B")


def test_a_net_that_only_capacitors_meet_has_a_path_to_ground(models):
    """ngspice cannot solve the DC voltage between capacitors in series without one."""
    parts = [("C1", "100p", "Device:C", "", TWO, False), ("C2", "100p", "Device:C", "", TWO, False),
             ("R1", "1k", "Device:R", "", TWO, False)]
    nets = {"A": [("C1", "1"), ("R1", "1")], "M": [("C1", "2"), ("C2", "1")], "B": [("C2", "2"), ("R1", "2")]}
    found = elements(spice.subckt(netlist.Netlist(xml(parts, nets)), "x", ["B"]))
    assert [pins for name, pins in found.items() if name.startswith("Ropen")] == [[found["C_C1"][1], "0", "1e9"]]


def test_a_named_net_with_one_pin_raises(models):
    """That is what a misspelt label looks like."""
    nl = netlist.Netlist(xml([("R1", "1k", "Device:R", "", TWO, False)], {"A": [("R1", "1")], "TYPO": [("R1", "2")]}))
    with pytest.raises(ValueError, match="TYPO.*R1 pin 2"):
        spice.subckt(nl, "x", ["A"])
    assert "R_R1" in elements(spice.subckt(nl, "x", ["A", "TYPO"]))


def test_a_net_left_with_one_pin_by_a_test_point_or_an_unfitted_part_runs(models):
    parts = [("R1", "1k", "Device:R", "", TWO, False), ("TP1", "SIG", "Connector:TestPoint", "", {"1": "1"}, False),
             ("R2", "1k", "Device:R", "", TWO, False), ("R3", "1k", "Device:R", "", TWO, True)]
    nets = {"A": [("R1", "1"), ("R2", "1"), ("R3", "2")], "SIG": [("R1", "2"), ("TP1", "1")], "SIG2": [("R2", "2"), ("R3", "1")]}
    found = elements(spice.subckt(netlist.Netlist(xml(parts, nets)), "x", ["A"]))
    assert sorted(pins[0] for name, pins in found.items() if name.startswith("Ropen")) == [found["R_R1"][1], found["R_R2"][1]]

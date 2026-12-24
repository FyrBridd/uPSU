# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The outlet sheet: the module's isolated-side connector and nothing else (module design, section 5)."""
import re

import pytest

import connectors
import netlist
from test_hw_inlet import CHANNEL, PARTS, check_connector, check_erc

SHEET = CHANNEL / "outlet.kicad_sch"


@pytest.fixture(scope="module")
def nl():
    return netlist.read(SHEET)


def test_every_pin_goes_where_the_table_says(nl):
    check_connector(nl, "J1001", "outlet")


def test_outlet_has_only_the_connector(nl):
    assert set(nl.parts) == {"J1001"}
    assert nl.parts["J1001"].mpn in PARTS


def test_every_net_is_a_port(nl):
    """The isolated side has no global labels; nothing of the input side is here."""
    text = SHEET.read_text()
    assert set(re.findall(r'\(hierarchical_label "([^"]+)"', text)) == set(connectors.signals("outlet"))
    assert "(global_label" not in text and "(label" not in text


def test_erc_reports_only_the_ports(nl):
    check_erc(SHEET, nl, list(connectors.signals("outlet")))

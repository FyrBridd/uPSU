# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The controllers' pin assignment, against ST's pin data, ST's loader (AN2606) and the Nucleo-32 manual (UM2397)."""
import csv
import functools
import pathlib
import re
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHANNEL = ROOT / "hardware" / "channel"
PINS = CHANNEL / "pins.csv"
NOTES = CHANNEL / "pins.md"
XML = {"channel": CHANNEL / "st" / "STM32G474C(B-C-E)Tx.xml", "primary": CHANNEL / "st" / "STM32G431K(6-8-B)Ux.xml"}
COLUMNS = ["board", "pin", "signal", "function", "safe", "loader"]

CHANNEL_NEEDS = {
    "GATE_CMD", "RECT_CMD", "VSW", "MID", "OUT", "IMON", "THR", "VREF", "TX", "RX",
    "SPI_SCK", "SPI_MOSI", "SPI_MISO", "DAC_CS_N", "ADC_CS_N", "ADC_RDY_N", "REG_TEMP", "BOARD_TEMP",
    "BLEED_CMD", "TRIP_RESET", "SENSE_SEL", "LOAD_STEP", "TRIPPED", "BOOT0", "SWDIO", "SWCLK", "NRST",
}
PRIMARY_NEEDS = {
    "TX_P", "RX_P", "TRIP_PWM_P", "FAN", "TEST_PULSE", "RUN_SET", "RUN_OFF", "HK_OFF", "BOOT0_P",
    "LED_GREEN", "LED_AMBER", "LED_RED", "RUN", "BUTTON_N", "TEST_FITTED", "FAN_TEMP", "SDA", "SCL",
}
# Outputs that turn power on, bleed MID, clear a trip or stop housekeeping when high. A blank controller, or one
# running ST's loader, must leave them low.
POWER_ON = {
    "channel": {"GATE_CMD", "RECT_CMD", "BLEED_CMD", "TRIP_RESET", "LOAD_STEP"},
    "primary": {"RUN_SET", "TEST_PULSE", "HK_OFF"},
}
GPIO = {
    "channel": {"DAC_CS_N", "ADC_CS_N", "ADC_RDY_N", "BLEED_CMD", "TRIP_RESET", "SENSE_SEL", "LOAD_STEP", "TRIPPED"},
    "primary": {"RUN_SET", "RUN_OFF", "HK_OFF", "BOOT0_P", "LED_GREEN", "LED_AMBER", "LED_RED",
                "RUN", "BUTTON_N", "TEST_FITTED", "FAN_TEMP"},
}

# What ST's loader does with each pin, from AN2606 Rev 71: Table 118 (STM32G47x, pp. 284-286) and Table 116
# (STM32G431, pp. 279-281). The two agree pin for pin, but for I2C4, which only the STM32G47x has. Pins that our
# packages lack (PC4, PC6-PC11) are left out. "drives" covers outputs, open-drain lines and USB lines, which the
# AN calls input/output; "listens" covers inputs. Then the pin's pull, 25-55 kOhm (DS12288 Rev 6, p. 128). For PB13
# and PB15 Table 118 prints "n pull-down" and "npull-down": a pull-down or none, so each use takes the worse.
LOADER = {
    "PA9": ("drives", "USART1_TX", "up"), "PA10": ("listens", "USART1_RX", "up"),
    "PA2": ("drives", "USART2_TX", "up"), "PA3": ("listens", "USART2_RX", "up"),
    "PA8": ("drives", "I2C2_SDA", "up"),
    "PA4": ("listens", "SPI1_NSS", "down"), "PA5": ("listens", "SPI1_SCK", "down"),
    "PA6": ("drives", "SPI1_MISO", "down"), "PA7": ("listens", "SPI1_MOSI", "down"),
    "PB12": ("listens", "SPI2_NSS", "down"), "PB13": ("listens", "SPI2_SCK", "down or none"),
    "PB14": ("drives", "SPI2_MISO", "down"), "PB15": ("listens", "SPI2_MOSI", "down or none"),
    "PA11": ("drives", "USB_DM", ""), "PA12": ("drives", "USB_DP", ""),
}
STRENGTH = ["none", "listens", "drives"]
# Rows whose resting level the loader opposes, and why that is harmless. Never a POWER_ON signal.
LOADER_AGAINST_SAFE = {
    ("channel", "SENSE_SEL"): "the loader drives PA9 high, so the output is sensed before the ballast: only a reading",
    ("primary", "SDA"): "the I2C pull-up, at most 4.7 kOhm, holds the bus high against PA5's pull-down",
    ("primary", "SCL"): "the I2C pull-up, at most 4.7 kOhm, holds the bus high against PA6's pull-down",
}

# Pins that take at most 3.6 V (TT_a): DS12288 Rev 6 and DS12589 Rev 6, Table 12, I/O structure column.
TT_A = {
    "channel": {"PA0", "PA1", "PA3", "PA4", "PA5", "PA6", "PA7", "PB0", "PB1", "PB2", "PB10", "PB11", "PB12", "PB13",
                "PB14", "PB15"},
    "primary": {"PA0", "PA1", "PA2", "PA3", "PA4", "PA5", "PA6", "PA7", "PB0"},
}

# Pulls on a pin from reset until firmware changes them: DS12288 Rev 6 and DS12589 Rev 6, Table 12 notes 5 and 6.
# PB4 and PB6 also get a 5.1 kOhm pull-down while PA10 or PA9 is high (USB Type-C dead-battery support).
RESET_PULL = {"PA13": "up", "PA14": "down", "PA15": "up", "PB4": "up"}
DEAD_BATTERY = {"PB4", "PB6"}

# The Nucleo-32 header: UM2397 Rev 2, Table 11 (p. 22). STM32G431 pins behind each header pin; the first is wired
# directly, the second joined by a solder bridge fitted on delivery (SB2, SB3; Table 9, p. 17).
NUCLEO = {
    "D0": ("PA10",), "D1": ("PA9",), "D2": ("PA12",), "D3": ("PB0",), "D4": ("PB7", "PA5"), "D5": ("PA15", "PA6"),
    "D6": ("PB6",), "D7": ("PF0",), "D8": ("PF1",), "D9": ("PA8",), "D10": ("PA11",), "D11": ("PB5",),
    "D12": ("PB4",), "D13": ("PB3",),
    "A0": ("PA0",), "A1": ("PA1",), "A2": ("PA3",), "A3": ("PA4",), "A4": ("PA5", "PB7"), "A5": ("PA6", "PA15"),
    "A6": ("PA7",), "A7": ("PA2",),
}
# Header pins the Nucleo itself uses as delivered, and the change that frees each (UM2397 Table 9, pp. 17-18, and
# section 5.1). None: the pin belongs to the USB serial link and cannot be freed.
NUCLEO_BUSY = {
    "A7": ("USB serial link (T_VCP_TX on PA2)", None),
    "A2": ("USB serial link (PA3 is T_VCP_RX; A2 not connected)", None),
    "D13": ("debugger (T_SWO on PB3)", "SB4"),
    "D7": ("crystal pin PF0-OSC_IN, not connected", "SB8"),
    "D8": ("crystal pin PF1-OSC_OUT, not connected", "SB11"),
    "D2": ("jumper to GND fitted on delivery", "HW1"),
}


@functools.cache
def rows() -> list[dict]:
    with open(PINS, newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == COLUMNS
        return list(reader)


def board(name: str) -> dict[str, dict]:
    """The rows of one board by signal."""
    table: dict[str, dict] = {}
    for row in rows():
        if row["board"] == name:
            assert row["signal"] not in table, f"{name} {row['signal']} twice"
            table[row["signal"]] = row
    return table


@functools.cache
def st_pins(name: str) -> dict[str, set[str]]:
    """ST's pin name -> the signals it can carry. A pin's dedicated function (BOOT0 in PB8-BOOT0) counts too."""
    ns = {"m": "http://dummy.com"}
    table = {}
    for pin in ET.parse(XML[name]).getroot().findall("m:Pin", ns):
        signals = {s.get("Name") for s in pin.findall("m:Signal", ns)}
        table[pin.get("Name")] = signals | set(pin.get("Name").split("-")[1:])
    return table


@functools.cache
def pinout(mpn: str) -> dict[str, str]:
    """Pin number -> name, from pinouts.csv: CN4-2 -> D0 for the Nucleo, 8 -> PA0 for the STM32G474."""
    with open(ROOT / "hardware" / "lib" / "pinouts.csv", newline="") as f:
        return {r["pin"]: r["name"] for r in csv.DictReader(f) if r["mpn"] == mpn}


def header() -> dict[str, str]:
    return pinout("NUCLEO-G431KB")


def mcu_pins(row: dict) -> tuple[str, ...]:
    """The microcontroller pins a row's pin reaches: one for the channel, one or two behind a Nucleo header pin."""
    if row["board"] == "channel":
        return (row["pin"],)
    return NUCLEO[header()[row["pin"]]]


def port(pin: str) -> str:
    return pin.split("-")[0]


def test_columns_and_boards():
    assert {r["board"] for r in rows()} == {"channel", "primary"}
    for row in rows():
        assert row["safe"] in ("low", "high", "any"), row
        assert all(row[c] for c in COLUMNS), row


def test_every_signal_present_once():
    assert set(board("channel")) == CHANNEL_NEEDS
    assert set(board("primary")) == PRIMARY_NEEDS
    for name in ("channel", "primary"):
        pins = [r["pin"] for r in rows() if r["board"] == name]
        assert len(pins) == len(set(pins)), f"{name}: a pin used twice"
    joined = [p for r in rows() if r["board"] == "primary" for p in mcu_pins(r)]
    assert len(joined) == len(set(joined)), "two primary signals reach one STM32G431 pin"


def test_channel_function_is_in_st_data():
    for row in board("channel").values():
        assert row["pin"] in pinout("STM32G474CBT6").values(), row
        assert row["pin"] in st_pins("channel"), row
        assert row["function"] in st_pins("channel")[row["pin"]], row


def test_primary_function_is_in_st_data():
    by_port = {port(name): signals for name, signals in st_pins("primary").items()}
    for row in board("primary").values():
        assert row["function"] in by_port[mcu_pins(row)[0]], row


def test_channel_functions_do_their_jobs():
    ch = board("channel")
    gate = re.fullmatch(r"HRTIM1_CH([A-F])([12])", ch["GATE_CMD"]["function"])
    rect = re.fullmatch(r"HRTIM1_CH([A-F])([12])", ch["RECT_CMD"]["function"])
    assert gate and rect and gate[1] == rect[1] and gate[2] != rect[2], "not the two outputs of one HRTIM timer"
    fast = {s: re.fullmatch(r"ADC(\d)_IN([1-5])", ch[s]["function"]) for s in ("VSW", "MID", "OUT", "IMON")}
    assert all(fast.values()), "fast ADC inputs are ADCx_IN1 to ADCx_IN5 (DS12288 Rev 6, p. 142)"
    assert fast["VSW"][1] != fast["MID"][1], "VSW and MID must be on different ADCs"
    for s in ("THR", "VREF", "REG_TEMP", "BOARD_TEMP"):
        assert re.fullmatch(r"ADC\d_IN\d+", ch[s]["function"]), s
    assert (ch["TX"]["pin"], ch["TX"]["function"]) == ("PA2", "USART2_TX")
    assert (ch["RX"]["pin"], ch["RX"]["function"]) == ("PA3", "USART2_RX")
    spi = {s: re.fullmatch(r"SPI(\d)_(\w+)", ch[f"SPI_{s}"]["function"]) for s in ("SCK", "MOSI", "MISO")}
    assert all(m and m[2] == s for s, m in spi.items()) and len({m[1] for m in spi.values()}) == 1
    assert (ch["BOOT0"]["pin"], ch["BOOT0"]["function"]) == ("PB8-BOOT0", "BOOT0")
    assert (ch["SWDIO"]["pin"], ch["SWDIO"]["function"]) == ("PA13", "SYS_JTMS-SWDIO")
    assert (ch["SWCLK"]["pin"], ch["SWCLK"]["function"]) == ("PA14", "SYS_JTCK-SWCLK")
    assert (ch["NRST"]["pin"], ch["NRST"]["function"]) == ("PG10-NRST", "NRST")
    for s in GPIO["channel"]:
        assert ch[s]["function"] == "GPIO", s
    assert ch["SENSE_SEL"]["safe"] == "low", "linear.inc: 0 senses after the ballast, the normal setting"
    # Each external interrupt line serves one pin number of any port.
    assert re.sub(r"\D", "", ch["TRIPPED"]["pin"]) != re.sub(r"\D", "", ch["ADC_RDY_N"]["pin"])


def test_primary_functions_do_their_jobs():
    pr = board("primary")
    rx = re.fullmatch(r"USART(\d)_RX", pr["TX_P"]["function"])  # TX_P runs from the channel to the primary
    tx = re.fullmatch(r"USART(\d)_TX", pr["RX_P"]["function"])
    assert rx and tx and rx[1] == tx[1] != "2", "one USART, not USART2, which the Nucleo wires to its USB"
    sda, scl = re.fullmatch(r"I2C(\d)_SDA", pr["SDA"]["function"]), re.fullmatch(r"I2C(\d)_SCL", pr["SCL"]["function"])
    assert sda and scl and sda[1] == scl[1]
    for s in ("TRIP_PWM_P", "FAN", "TEST_PULSE"):
        assert re.fullmatch(r"TIM\d+_CH\d", pr[s]["function"]), s
    for s in GPIO["primary"]:
        assert pr[s]["function"] == "GPIO", s


def loader(row: dict) -> list[tuple[str, str, str]]:
    """What the loader does with each microcontroller pin a row reaches."""
    return [LOADER.get(port(p), ("none", "", "")) for p in mcu_pins(row)]


def test_loader_column_follows_an2606():
    for row in rows():
        action, signal, _ = max(loader(row), key=lambda f: STRENGTH.index(f[0]))
        assert row["loader"].split()[0] == action, row
        assert signal in row["loader"], row
        for _, _, pull in loader(row):
            if pull:
                assert f"pull-{pull}" in row["loader"], row


def against_safe(row: dict) -> bool:
    """The loader drives or pulls the row's net away from its safe level. A doubtful pull counts against it."""
    found = loader(row)
    if row["safe"] == "low":
        return any(action == "drives" or pull == "up" for action, _, pull in found)
    if row["safe"] == "high":
        return any(pull.startswith("down") for _, _, pull in found)
    return False


def test_power_on_pins_rest_low():
    for name, signals in POWER_ON.items():
        for s in signals:
            assert board(name)[s]["safe"] == "low", s
            assert (name, s) not in LOADER_AGAINST_SAFE


def test_loader_leaves_safe_levels():
    for row in rows():
        assert against_safe(row) == ((row["board"], row["signal"]) in LOADER_AGAINST_SAFE), row


def test_three_volt_pins_listed():
    """pins.md names every signal on a pin that takes at most 3.6 V, for the sheets to clamp or keep in range."""
    section = re.search(r"^## Pins that take at most 3\.6 V\n(.*?)(^## |\Z)", NOTES.read_text(), re.M | re.S)
    assert section, "pins.md has no section on 3.6 V pins"
    for row in rows():
        if TT_A[row["board"]] & {port(p) for p in mcu_pins(row)}:
            assert re.search(rf"\b{row['signal']}\b", section[1]), row


def test_reset_pulls_agree_with_safe():
    for row in rows():
        for pin in map(port, mcu_pins(row)):
            if row["safe"] == "low":
                assert RESET_PULL.get(pin) != "up", row
            if row["safe"] == "high":
                assert RESET_PULL.get(pin) != "down" and pin not in DEAD_BATTERY, row


def test_primary_pins_on_free_nucleo_header_pins():
    notes = NOTES.read_text()
    for row in board("primary").values():
        name = header().get(row["pin"])
        assert name in NUCLEO, f"{row['signal']} on {row['pin']}: not a signal pin of the Nucleo-32 header"
        use, change = NUCLEO_BUSY.get(name, (None, None))
        if use:
            assert change, f"{row['signal']} on {name}: {use}"
            assert re.search(rf"\b{change}\b", notes), f"{row['signal']} on {name} needs {change}; pins.md must say so"

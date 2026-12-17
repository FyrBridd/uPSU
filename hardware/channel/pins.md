# Controller pins

`pins.csv` assigns the pins of the channel controller (STM32G474CBT6, LQFP-48) and the primary controller (NUCLEO-G431KB). The sheets are wired from it, and firmware is written to it.

| Column | Meaning |
|---|---|
| `board` | `channel` or `primary` |
| `pin` | Channel: ST's pin name, as in `hardware/lib/pinouts.csv`. Primary: the Nucleo-32 header pin, such as `CN4-2` |
| `signal` | A net from the net table, or one of the local names below |
| `function` | The pin's function, by ST's name in the XML in `st/`. `GPIO` for plain inputs and outputs |
| `safe` | The level a resistor holds the net at while no controller drives it. `any`: no resistor is needed |
| `loader` | What ST's loader does with the pin: `drives`, `listens` or `none`, then the loader's signal |

Local names: `SPI_SCK`, `SPI_MOSI`, `SPI_MISO`, `DAC_CS_N`, `ADC_CS_N` and `ADC_RDY_N` (the AD7124's DOUT/RDY, on an interrupt pin) join the controller to the DAC80502 and AD7124-4. `BOARD_TEMP` is the sensor near the MOSFETs and T1. `LED_GREEN`, `LED_AMBER` and `LED_RED` drive the indicator. `FAN_TEMP` is the fan's temperature fallback.

## Sources

- ST's pin data: `STM32_open_pin_data` on GitHub, commit 45c04599e2e0a788c5ed9b6218dc5a28a36041f7, BSD-3-Clause. The two files in `st/` are unchanged copies.
- ST AN2606 Rev 71: Table 116 (STM32G431, pp. 279–281) and Table 118 (STM32G47x, pp. 284–286).
- ST DS12288 Rev 6 (STM32G474) and DS12589 Rev 6 (STM32G431): Table 12 notes 5 and 6, pull-ups and pull-downs after reset.
- ST UM2397 Rev 2: Table 9 (solder bridges, pp. 17–18) and Table 11 (header, p. 22).

## Changes to the Nucleo before it is fitted

The primary needs 18 signal pins. As delivered, the Nucleo-32 header has 14 free signal nets, so:

- **Remove the HW1 jumper** between D2 and GND (CN4-5 and CN4-4). It also stops the Nucleo plugging into a socket.
- **Close SB8 and SB11**, so that D7 and D8 reach PF0 and PF1 (`BOOT0_P` and `LED_AMBER`). Leave SB9, SB10 and SB13 open: the crystal stays off, and firmware runs from HSI. If SB8 is left open, `BOOT0_P` rests low and the channel cannot start its loader.
- **Open SB4**, so that D13 (PB3) no longer reaches the ST-LINK's SWO input (`LED_GREEN`). SWD programming does not need SWO.

As delivered, SB2 and SB3 join A4 to D4 (PB7, with PA5) and A5 to D5 (PA15, with PA6). The board wires `SDA` and `SCL` to D4 and D5 only and leaves A4 and A5 (CN3-8, CN3-7) unconnected. A7 (PA2) is the USB serial link and A2 is not connected: both stay unconnected.

A red and green indicator that mixes amber would need one pin fewer, and SB4 could then stay closed.

## For the sheets and firmware

- Every signal whose `safe` is `low` or `high` gets a resistor of at most 100 kΩ to that level.
- PB4 and PB6, on both controllers, get a 5.1 kΩ pull-down from reset while PA10 or PA9 is high (USB Type-C dead-battery support). Firmware sets `UCPD1_DBDIS` first. On the primary, `RUN` (PB4) must therefore come from a push-pull output. On the channel, the spare PA10 gets a pull-down so that `SPI_MISO` (PB4) is never loaded.
- If LD2 joins D13 to PB8-BOOT0 (UM2397 section 6.6.1), `LED_GREEN`'s pull-down keeps the Nucleo out of its own loader. Firmware drives PB3 and leaves PB8 an input.
- Primary firmware sets PA5 and PA6 as floating inputs (UM2397 Table 9).
- The channel's PF0, PF1, PC14 and PC15 are kept free for crystals.

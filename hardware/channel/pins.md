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

Local names: `SPI_SCK`, `SPI_MOSI`, `SPI_MISO`, `DAC_CS_N`, `ADC_CS_N` and `ADC_RDY_N` (the AD7124's DOUT/RDY, `ADC_DOUT` on the control sheet, on an interrupt pin) join the controller to the DAC80502 and AD7124-4. `BOARD_TEMP` is the sensor near the MOSFETs and T1. `LED_GREEN`, `LED_AMBER` and `LED_RED` drive the indicator. `FAN_TEMP` is the TMP709 thermostat's output (open drain, 60.5 °C), which the Nucleo reads and answers by turning the fan on. It does not drive the fan itself, so a Nucleo that hangs with `FAN` low leaves the fan off.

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

## Resistors to the safe level

Every signal whose `safe` is `low` or `high` gets a resistor to that level, on the side that receives it:

- **At most 100 kΩ** where no pull inside a controller opposes the level, which holds for every row but `SDA`, `SCL` and `SENSE_SEL` (the test checks this against AN2606 and the datasheets). Input leakage is at most 150 nA (DS12288 Rev 6, p. 128), 15 mV across 100 kΩ.
- **At most 4.7 kΩ** where an internal pull opposes it. Those pulls are 25–55 kΩ (DS12288 p. 128). A 4.7 kΩ pull-down against 25 kΩ to 3.6 V gives 0.57 V, below 0.8 V and 0.3 VDD. A 4.7 kΩ pull-up against 25 kΩ to ground gives 0.84 VDD, 2.53 V at VDD = 3.0 V, above 2.0 V and 0.7 VDD. This applies to the INA237's I²C pull-ups: while the Nucleo's loader runs, PA5 pulls `SDA` down and PA6 pulls `SCL` down through SB2 and SB3.

## Pins that take at most 3.6 V

These pins are TT_a, not 5 V tolerant (DS12288 Rev 6 and DS12589 Rev 6, Table 12). Their nets stay within 0 to 3.3 V, or are clamped:

- Channel: `VSW` (PA0; it also swings below zero), `MID` (PA1), `RX` (PA3), `BOARD_TEMP` (PA4), `REG_TEMP` (PA5), `THR` (PB0), `OUT` (PB1), `VREF` (PB2), `LOAD_STEP` (PB10), `TRIPPED` (PB11; driven by the trip latch, an SN74LVC1G74 on the channel's 3V3), `GATE_CMD` (PB12), `RECT_CMD` (PB13), `IMON` (PB15). The spares PA6, PA7 and PB14 are TT_a too.
- Primary: `TRIP_PWM_P` (PA0), `BUTTON_N` (PA1), `TEST_FITTED` (PA4, which reads it through R216, 1 MΩ, on `TEST_FITTED_IN`, so that the pin set high cannot select the test mode: Ruling BH), `FAN_TEMP` (PA7), `HK_OFF` (PB0), and `SDA` and `SCL`, which reach PA5 and PA6 through SB2 and SB3. A2 and A7 are unused.

## For the sheets and firmware

- **Dead-battery pull-downs.** PB6 gets a 5.1 kΩ pull-down while PA9 is high, and PB4 while PA10 is high, on both controllers, from reset until firmware sets `UCPD1_DBDIS` (DS12288 Table 12 note 6). Firmware sets it first. On the primary, `RUN` (PB4) must therefore come from a push-pull output. On the channel, the spare PA10 gets a 4.7 kΩ pull-down (R912) so that `SPI_MISO` (PB4) is never loaded: against the loader's pull-up it holds PA10 at 0.54 V at most; `SENSE_SEL` on PA9 switches the pull-down onto `BLEED_CMD` (PB6), which is its safe level anyway.
- **`ADC_RDY_N`** is the AD7124's DOUT/RDY (`ADC_DOUT`), the same chip pin that drives `SPI_MISO`. It reaches PC13 through a 1 kΩ resistor, and PB4 through another, so a PC13 or PB4 wrongly set as an output cannot fight DOUT. RDY shows only while `ADC_CS_N` is low. The AD7124 takes any frame on the shared clock while its CS is low, so firmware raises `ADC_CS_N` before every DAC write.
- **`IMON`** reaches PB15 through 100 kΩ into a 10 nF capacitor, with low-leakage clamps (BAS116) to COM and `VREF`, then 10 kΩ to the pin, so that neither the loader's pull-down nor the ADC's sampling loads the current loop's feedback node (Rimon is 1 kΩ in `simulation/models/linear.inc`). The AD7124's branch is 100 kΩ into 100 nF. Together the two move the node's impedance by 2.0% and 0.36° at most at any frequency. The pull-down exists only while the loader runs. At its worst, 25 kΩ, it and 110 kΩ load Rimon with 135 kΩ: IMON reads 0.74% low and the current loop allows 0.75% more current. In normal running PB15 is an analog input with no pull. PB15's own leakage through 110 kΩ makes its reading good to about 75 mA, enough for the headroom control; the AD7124 reads the current that is shown.
- **`SENSE_SEL`** rests low: 0 senses after the ballast, the normal setting (`linear.inc`). While the loader runs it drives PA9 high, so the voltage loop senses before the ballast and the output sits lower by the ballast's drop. This is harmless.
- **`REG_TEMP` and `BOARD_TEMP`** go both to the AD7124 and to these STM32 pins.
- **Series resistors.** Firmware may set any pin as an output, so a pin that meets another part's output or an analog node does so through a resistor (control sheet): `REG_TEMP` 22 kΩ, `BOARD_TEMP` and `VREF` 10 kΩ, `RX`, `TRIPPED`, `BOOT0` and `SPI_MISO` 1 kΩ. Firmware reads `REG_TEMP`, `BOARD_TEMP` and `VREF` with 640.5-cycle sampling (33 kΩ at most, DS12288 Table 67).
- **Rails.** The check of its rails at start-up uses dividers on spare AD7124 inputs and the `VREF` reading on PB2. No pin is assigned for it.
- If LD2 joins D13 to PB8-BOOT0 (UM2397 section 6.6.1), `LED_GREEN`'s pull-down keeps the Nucleo out of its own loader. Firmware drives PB3 and leaves PB8 an input.
- Primary firmware sets PA5 and PA6 as floating inputs (UM2397 Table 9).
- The channel's PF0, PF1, PC14 and PC15 are kept free for crystals.
- **`TRIP_PWM`** runs at 20 kHz (`TRIP_PWM_P`, TIM2_CH1 on the primary).
- **The DAC80502** starts with its internal reference on and the external one fed to VREFIO through 10 Ω (control sheet). Firmware's first DAC writes: a soft reset (code 1010 in TRIGGER's SOFT-RESET bits, SBAS793A p. 22), then REF-PWDWN = 1 in CONFIG, then the gains, then the codes. It writes the DAC again before it clears a trip.
- **The AD7124-4** uses REFIN1: firmware sets REF_BUFP = 1 and REF_BUFM = 0. Every channel has AINM = AVSS. Gain 2 for `OUT_SENSE` (AIN0), `IMON` (AIN1) and `REG_TEMP` (AIN2); gain 1, buffered, for `BOARD_TEMP` (AIN3), +5V (AIN4) and -5V (AIN5). AIN6 and AIN7 are not connected.
- **Fast ADC sampling.** `MID` and `VSW` have 1.5 kΩ sources at most and are sampled for 24.5 cycles; `OUT` has 4.14 kΩ and is sampled for 92.5 cycles or more (DS12288 Table 67).

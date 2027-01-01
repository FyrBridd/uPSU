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

Local names: `SPI_SCK`, `SPI_MOSI`, `SPI_MISO`, `DAC_CS_N`, `ADC_CS_N` and `ADC_RDY_N` (the AD7124's DOUT/RDY, `ADC_DOUT` on the control sheet, on an interrupt pin) join the controller to the DAC80502 and AD7124-4. `BOARD_TEMP` is the sensor near the MOSFETs and T1. `LED_GREEN`, `LED_AMBER` and `LED_RED` drive the indicator. `TEST_FITTED` reaches the primary controller through 1 MΩ, on the net and connector pin `TEST_FITTED_IN`. `BUTTON_READ` is the carrier's name for the debounced button line, `BUTTON`, after the series resistor to the Nucleo's pin.

## Sources

- ST's pin data: `STM32_open_pin_data` on GitHub, commit 45c04599e2e0a788c5ed9b6218dc5a28a36041f7, BSD-3-Clause. The two files in `st/` are unchanged copies.
- ST AN2606 Rev 71: Table 116 (STM32G431, pp. 279–281) and Table 118 (STM32G47x, pp. 284–286).
- ST DS12288 Rev 6 (STM32G474) and DS12589 Rev 6 (STM32G431): Table 12 notes 5 and 6, pull-ups and pull-downs after reset.
- ST UM2397 Rev 2: Table 9 (solder bridges, pp. 17–18) and Table 11 (header, p. 22).

## Changes to the Nucleo before it is fitted

The primary needs 14 signal pins, and the Nucleo-32 header has 14 free signal nets as delivered. Every one is used. One change by hand remains, and no soldering:

- **Pull off the HW1 jumper** between D2 and GND (CN4-5 and CN4-4): it stops the Nucleo plugging into a socket. The circuit does not need the change, because D2 is not used.

Every solder bridge stays as delivered:

- **SB8 and SB11 stay open.** D7 and D8 (PF0 and PF1) are not used. SB9, SB10 and SB13 stay open too: the crystal is off, and firmware runs from HSI.
- **SB4 stays closed.** D13 (PB3) is the ST-LINK's SWO line and is not used.
- **SB2 and SB3 stay closed.** They join A4 to D4 (PB7, with PA5) and A5 to D5 (PA15, with PA6). The board wires `LED_GREEN` and `LED_AMBER` to D4 and D5 only.

A2, A4, A5, A7, D2, D7, D8 and D13 (CN3-10, CN3-8, CN3-7, CN3-5, CN4-5, CN4-10, CN4-11 and CN3-15) stay unconnected on the carrier. A7 (PA2) is the USB serial link. No signal net is left over: one more signal would need one of the bridges changed.

## Resistors to the safe level

Every signal whose `safe` is `low` or `high` gets a resistor to that level, on the side that receives it:

- **At most 100 kΩ** where no pull inside a controller opposes the level, which holds for every row but `SENSE_SEL` (the test checks this against AN2606 and the datasheets). Input leakage is at most 150 nA (DS12288 Rev 6, p. 128), 15 mV across 100 kΩ.
- **At most 4.7 kΩ** where an internal pull opposes it. Those pulls are 25–55 kΩ (DS12288 p. 128). A 4.7 kΩ pull-down against 25 kΩ to 3.6 V gives 0.57 V, below 0.8 V and 0.3 VDD. A 4.7 kΩ pull-up against 25 kΩ to ground gives 0.84 VDD, 2.53 V at VDD = 3.0 V, above 2.0 V and 0.7 VDD. No row of the table is in this case; the spare PA10 is (R912, below). `SENSE_SEL` is not held against the loader, which drives it: see below.

`BUTTON_READ` has no resistor of its own. The module's pull-up on `BUTTON` holds it high through the carrier's series resistor.

## Pins that take at most 3.6 V

These pins are TT_a, not 5 V tolerant (DS12288 Rev 6 and DS12589 Rev 6, Table 12). Their nets stay within 0 to 3.3 V, or are clamped:

- Channel: `VSW` (PA0; it also swings below zero), `MID` (PA1), `RX` (PA3), `BOARD_TEMP` (PA4), `REG_TEMP` (PA5), `THR` (PB0), `OUT` (PB1), `VREF` (PB2), `LOAD_STEP` (PB10), `TRIPPED` (PB11; driven by the trip latch, an SN74LVC1G74 on the channel's 3V3), `GATE_CMD` (PB12), `RECT_CMD` (PB13), `IMON` (PB15). The spares PA6, PA7 and PB14 are TT_a too.
- Primary: `TRIP_PWM_P` (PA0), `BUTTON_READ` (PA1), `TEST_FITTED` (PA4, which reads it through R118, 1 MΩ, on `TEST_FITTED_IN`, so that the pin set high cannot select the test mode: Ruling BH), `BOOT0_P` (PA7), `HK_OFF` (PB0), and `LED_GREEN` and `LED_AMBER`, which reach PA5 and PA6 through SB2 and SB3. A2 and A7 are unused.

## For the sheets and firmware

- **Dead-battery pull-downs.** PB6 gets a 5.1 kΩ pull-down while PA9 is high, and PB4 while PA10 is high, on both controllers, from reset until firmware sets `UCPD1_DBDIS` (DS12288 Table 12 note 6). Firmware sets it first. On the primary, `RUN` (PB4) must therefore come from a push-pull output. It does, through 470 Ω: against that pull-down the pin is at 2.79 V at least, above the 2.52 V it needs at VDD = 3.6 V (two assumptions: the pull-down is taken 20% low, as ST gives no tolerance; and the drop of the latch's output is taken on the line between its datasheet's two points, 100 µA and 16 mA). On the channel, the spare PA10 gets a 4.7 kΩ pull-down (R912) so that `SPI_MISO` (PB4) is never loaded: against the loader's pull-up it holds PA10 at 0.54 V at most; `SENSE_SEL` on PA9 switches the pull-down onto `BLEED_CMD` (PB6), which is its safe level anyway.
- **`ADC_RDY_N`** is the AD7124's DOUT/RDY (`ADC_DOUT`), the same chip pin that drives `SPI_MISO`. It reaches PC13 through a 1 kΩ resistor, and PB4 through another, so a PC13 or PB4 wrongly set as an output cannot fight DOUT. RDY shows only while `ADC_CS_N` is low. The AD7124 takes any frame on the shared clock while its CS is low, so firmware raises `ADC_CS_N` before every DAC write.
- **`IMON`** reaches PB15 through 100 kΩ into a 10 nF capacitor, with low-leakage clamps (BAS116) to COM and `VREF`, then 10 kΩ to the pin, so that neither the loader's pull-down nor the ADC's sampling loads the current loop's feedback node (Rimon is 1 kΩ in `simulation/models/linear.inc`). The AD7124's branch is 100 kΩ into 100 nF. Together the two move the node's impedance by 2.0% and 0.36° at most at any frequency. The pull-down exists only while the loader runs. At its worst, 25 kΩ, it and 110 kΩ load Rimon with 135 kΩ: IMON reads 0.74% low and the current loop allows 0.75% more current. In normal running PB15 is an analog input with no pull. PB15's own leakage through 110 kΩ makes its reading good to about 75 mA, enough for the headroom control; the AD7124 reads the current that is shown.
- **`SENSE_SEL`** rests low: 0 senses after the ballast, the normal setting (`linear.inc`). While the loader runs it drives PA9 high, so the voltage loop senses before the ballast and the output sits lower by the ballast's drop. This is harmless.
- **`REG_TEMP` and `BOARD_TEMP`** go both to the AD7124 and to these STM32 pins.
- **Series resistors.** Firmware may set any pin as an output, so a pin that meets another part's output or an analog node does so through a resistor (control sheet): `REG_TEMP` 22 kΩ, `BOARD_TEMP` and `VREF` 10 kΩ, `RX`, `TRIPPED`, `BOOT0` and `SPI_MISO` 1 kΩ. On the primary side `RUN` and `TX_P`, which the module drives, each come through 470 Ω on the module: a pin set as an output by mistake carries 7.8 mA at most, and on `RUN` it does not turn the gate on (with 3V3P at 3 V or more). Firmware reads `REG_TEMP`, `BOARD_TEMP` and `VREF` with 640.5-cycle sampling (33 kΩ at most, DS12288 Table 67).
- **Rails.** The check of its rails at start-up uses dividers on spare AD7124 inputs and the `VREF` reading on PB2. No pin is assigned for it.
- LD2 is on PB8-BOOT0 as delivered (UM2397 section 6.6.1). Nothing on the carrier reaches PB8 or PB3. Firmware leaves both alone, so that the Nucleo starts as ST delivers it.
- **`LED_AMBER` may glow** from reset until firmware sets its pin: PA15 has a pull-up of 25–55 kΩ after reset. While the Nucleo's loader runs, PA6 may light it. Neither means anything.
- Primary firmware sets PA5 and PA6 as floating inputs (UM2397 Table 9), because PB7 and PA15 drive `LED_GREEN` and `LED_AMBER` on the same nets.
- The channel's PF0, PF1, PC14 and PC15 are kept free for crystals.
- **`RUN` cannot be set for 120–280 ms after 10 V returns.** A supervisor on 10 V clears the RUN latch while 10 V is under 7.71–8.23 V, and for that long after it is back; the one on 3V3P does the same for its rail. An edge of `RUN_SET` in that time does nothing and is not remembered: firmware makes a new rising edge after it, and reads `RUN` to see that it took.
- **`RUN_OFF`'s pulse is 20 ns or longer, and `RUN_SET` rises only after it ends.** This rule is firmware's to keep. If `RUN_SET` rises again within 20.0 ns of the start of the clearing pulse, RUN's rise can start a gate pulse under a `GATE_CMD` that is already high ([channel design](../../docs/superpowers/specs/2026-12-16-channel-board-design.md), section 4.4). The 20.0 ns is a sum (`RUN_CLEAR_NEEDS`, held by `test_the_cycle_logic_keeps_inside_the_flip_flops_timing`); that a shorter pulse can start one follows from the logic, and no test shows it. `RUN_SET` needs a new rising edge each time.
- **`TRIP_PWM`** runs at 20 kHz (`TRIP_PWM_P`, TIM2_CH1 on the primary).
- **`GATE_CMD`'s period is 5.0 µs or more.** The input side passes a gate pulse only when 4.05–4.85 µs have gone since the last one it passed (the least gate period, [channel design](../../docs/superpowers/specs/2026-12-16-channel-board-design.md), section 4.4). A pulse that comes sooner is dropped whole, and the gate then waits for the next. A train at 4.90 µs or more is never cut. That allows for HSI16, which has no crystal to hold it. At its fastest it is 1.56% fast over 0 to 85 °C, which covers the module's ambient (DS12288 Rev 6, Table 43, p. 120: 16.08 MHz as delivered, 1% more from 0 to 85 °C, 0.05% more over VDD), and a period set to 5.0 µs is then 4.92 µs. Over the part's whole range, −40 to 125 °C, it is 2.06% fast (1.5% more in place of the 1%) and the period is 4.899 µs, which is still over the 4.85 µs within which the input side is ready again. The sheet passes a train at either whole. A period set under 5.0 µs may lose pulses. A pulse that is passed less than about 4.85 µs after the one before also starts the timing ramp up to 78 mV above its rest, so the 9 A trip's blanking can be under its 150 ns and the on-time limit up to 0.21 µs short. Both are sums that no test holds; the 150 ns is held at 4.90 µs only (`test_a_train_at_the_ceiling_keeps_its_blanking`). With the test jumper fitted the figures are 9.2–10.7 µs, for `TEST_PULSE`.
- **The DAC80502** starts with its internal reference on and the external one fed to VREFIO through 10 Ω (control sheet). Firmware's first DAC writes: a soft reset (code 1010 in TRIGGER's SOFT-RESET bits, SBAS793A p. 22), then REF-PWDWN = 1 in CONFIG, then the gains, then the codes. It writes the DAC again before it clears a trip.
- **The AD7124-4** uses REFIN1: firmware sets REF_BUFP = 1 and REF_BUFM = 0. Every channel has AINM = AVSS. Gain 2 for `OUT_SENSE` (AIN0), `IMON` (AIN1) and `REG_TEMP` (AIN2); gain 1, buffered, for `BOARD_TEMP` (AIN3), +5V (AIN4) and -5V (AIN5). AIN6 and AIN7 are not connected.
- **Fast ADC sampling.** `MID` and `VSW` have 1.5 kΩ sources at most and are sampled for 24.5 cycles; `OUT` has 4.29 kΩ (4.36 kΩ at most) and is sampled for 92.5 cycles or more (DS12288 Table 67).

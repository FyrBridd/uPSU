# μPSU channel board: stage 1 hardware design

Status: approved by the owner on 2026-12-17
Date: 2026-12-16

This is the design of the single-channel prototype board. It follows the [μPSU specification](2026-12-15-upsu-design.md), called "the spec" below, and uses the part values from the [stage 1 simulation results](../../results/stage1-simulation.md).

Decisions marked **D** were made by the owner. Everything else is proposed.

## 1. What this is and why

One 0–30 V, 1.5 A isolated channel on one circuit board, with the planar transformer T1 printed in that same board (D).

The simulation says the channel works. This board finds out whether it does, in the area and with the cooling it will have in the finished instrument. Its channel circuit is meant to be copied three times into the stage 2 board with few changes.

### Goals

- Pass the acceptance tests in section 8 of the spec.
- Fit the channel circuit, T1 included, inside 50 × 110 mm.
- Measure what simulation cannot: T1's real values, noise, temperature, IMON accuracy and loop stability.
- Make two working channels from one order, so that series and parallel use can be tested.

### Non-goals

- USB-C, USB PD, the FTDI chip, relays and the enclosure. These are stage 2.
- CH3, the 6 V 3 A channel.
- The lowest cost. This is a prototype with room for measurement.

### What would make this a failure

- A firmware bug, or a board with no firmware, can damage the board or put an unwanted voltage on the output. The schematic as drawn does not yet meet this: a wrong gate rate (Ruling BG) can take the primary side's parts past their ratings; `HK_OFF` with RUN set (Ruling BD, if the isolator's output toggles by itself) and a repeated test pulse with the jumper fitted can pump MID past its parts' ratings (section 12, known open).
- T1 or a hardware trip cannot be tested before full power is applied.
- The circuit only works because it uses area, height or airflow that the enclosure will not have.

## 2. Constraints

| Constraint | Value |
|---|---|
| Channel area | 50 × 110 mm. Test fixtures, sockets and the controller header sit outside it |
| Height | 30 mm above the board, 8 mm below |
| Assembly | JLCPCB (D). Hand fitting only for T1's core, the housekeeping transformer, the plug-in controller and connectors |
| Input | 4.5–29.4 V |
| Isolation | 70 V DC working, 500 V DC test. At least 1.5 mm along a surface and 0.4 mm through the board |
| Protection | Everything in section 3.6 of the spec works with the firmware stopped or wrong |
| Operating ambient | 0–55 °C around the board, for the owner to confirm. The schematic's checks use it: the fail-safe load's limits, the LT3081's junction and the parts' heat (Ruling AV) |
| Spending | Nothing is ordered until the owner approves the finished layout and a live quote |

## 3. Approaches considered

The choice was about where T1 goes.

| Approach | Trade-off | Outcome |
|---|---|---|
| Separate T1 test board, 4 layers | Cheap to revise, but it adds an order, a connector in a high-current path, and area. Its stack-up is one the channel board can use anyway | Dropped |
| Separate T1 board, 6 layers | Less copper loss, with the same drawbacks and a higher price | Dropped |
| Two stacked winding boards | 87–109 pF between windings, which is at or over the limit, and two 1.6 mm boards do not fit the core | Dropped |
| **T1 printed in the channel board, 4 layers** | Shortest connections, smallest area, one order, and the form stage 2 needs. A change to the windings means a new channel board | **Chosen by the owner** |

This is reasonable because a printed winding is predictable. With JLCPCB's tolerances, leakage is expected to vary by about ±7%, and the inductance is set by a film spacer that can be changed by hand. The bare spare boards still let T1 be measured before any power is applied.

## 4. Circuit

```
                USB / input side (GNDP)         ║        isolated side (COM)
                                                ║
 sockets ─ fuse ─ reverse protection ─ filter ──╫─ T1 ═ rectifier ─ MID 300 µF ─ bleed ─ ripple filter ─ LT3081 ─ ballast ─ OUT
                    │        primary MOSFET ────╫─┘        ▲                     ▲                        ▲
                    │          ▲                ║          │                     │                        │
                    │   driver ◄ AND ◄──────────╫── GATE ◄─┴── channel controller (STM32G474) ─ DAC ─ CV/CC loops
                    │          ▲  ▲             ║                  ▲        ▲
                    │   9 A trip  RUN latch     ║                  │        └─ ADC, temperature
                    │   on-time   ▲   ▲         ║              trip latch ◄─ MID > 35 V, OUT > 33 V, OUT > threshold
                    │   limit   button │        ║                  ▲
                    ├─ 10 V rail ─ bridge driver ─╫─ T2 ═ ±9.3 V ═ ±5 V, 3.3 V
                    └─ primary controller (Nucleo) ◄─ digital isolator ─► serial, threshold, output enable
```

T2 is the housekeeping transformer. GNDP is the input ground and COM is the channel's own ground.

### 4.1 Input and 10 V rail

| Function | Choice |
|---|---|
| Protection | 4 mm sockets, 5 A replaceable fuse, an ideal diode against reversed leads (LM74700-Q1 controller and NTMFS5C628NL N-channel MOSFET), 30 V suppressor (SMCJ30CA) |
| Input capacitors | 100 µF hybrid (EEHZA1H101P) with a 100 mΩ damping resistor in series (RLP25FEER100), and 10 µF 50 V ceramics, to leave 15 µF at 29.4 V |
| Measurement | INA237 and a 10 mΩ resistor, read by the primary controller |
| 10 V rail | LM51581 as a SEPIC converter, from 4.5–29.4 V. Its 83 V switch is needed: the voltage across it is input plus output |
| 3.3 V rail, input side | TPS70933 linear regulator from 10 V, for the trip logic. It does not depend on the primary controller being fitted |

### 4.2 Getting the gate signal across

The spec asked for an isolated gate driver. This design uses a digital isolator, logic on the input side, and an ordinary driver instead. The reason is the 9 A current trip: the current is measured on the input side, so the trip must act there, without a round trip across the barrier.

One ISO7762F carries every signal. Its outputs go low when the other side has no power: below its 1.7 V undervoltage lockout. While that side's supply falls between 2.25 and 1.7 V they are not determined (section 4.4, "While 3V3 falls"). The primary controller's pins reach it only through logic with Ioff on 3V3P, so a Nucleo running from its own USB cannot power 3V3P through the isolator.

| Signal | Direction | When low or lost |
|---|---|---|
| GATE | Channel to input | MOSFET off |
| Serial, channel to primary | Channel to input | No data |
| Serial, primary to channel | Input to channel | No data |
| TRIP_PWM, the adjustable trip threshold | Input to channel | Threshold falls to zero, so the output turns off |
| OUTPUT_ENABLE | Input to channel | Trip latch set, so the output turns off |
| BOOT0 | Input to channel | Normal start. High at power-up starts ST's built-in loader, so firmware can be updated over the serial link |

### 4.3 Flyback

| Part | Choice |
|---|---|
| T1 | 6:10 turns, 20 µH. Section 5 |
| Primary MOSFET | BSC070N10NS5, 100 V, 7 mΩ, with a UCC27517A driver on 10 V |
| Rectifier | BSC093N15NS5, 150 V, 9.3 mΩ, in the secondary's return, with a UCC27517A driver on the +9.3 V rail |
| Primary current | 10 mΩ, 3 W, 2512 resistor in the source |
| Clamp | Two SMCJ20A suppressors in series with an ES1D, from drain to input |
| Rectifier snubber | 68 Ω and 680 pF |
| Gate resistors | 2.2 Ω, pulse-proof 1206 (CRCW12062R20FKEAHP), one at each MOSFET's gate (section 12) |
| MID capacitors | Three EEHZA1H101P (300 µF, 9.3 mΩ) and ceramics leaving 12 µF at 32 V |
| Bleed | 54 Ω: two 27 Ω pulse-rated 2512 parts (CRGP2512F27R) in series, switched, with a hardware limiter |
| Ripple filter | 1 µH (FNR5020S1R0MT) with 100 Ω across it, ceramics leaving 22 µF at 32 V, and 47 µF (EEHZC1H470P) in series with 0.2 Ω |

Changes from the simulated values, and why:

- **Clamp.** With T1's real resistance and worst leakage, the simulated 42 V clamp loses 1.9 W, above the 1.5 W one SMC part can lose. Two 20 V parts clamp at about 48 V and lose 1.65 W between them.
- **MID capacitors.** 300 µF instead of 330 µF. The loop was simulated stable from 231 to 396 µF, so a −20% part still fits.

**Bleed protection.** At 35.5 V, the highest MID the trips allow, the bleed takes up to 23.9 W, 11.9 W in each of its two parts. Firmware that left it on, or switched it fast, would burn it, so a hardware limiter counts the time the bleed is driven. The request first passes a low-pass (about 0.2 ms) and a comparator with hysteresis, whose output drives both the bleed's gate, through 100 Ω, and the timer's switch. So the gate is only ever fully on or fully off, whatever the request: any frequency, a steady level in between, or a ramp. This delays the bleed by at most 0.20 ms after the request rises and 0.32 ms after it falls, within 0.5 ms; the closed-loop simulations take the bleed as immediate. A held request gives one pulse of 160–231 ms; the next comes only after the request has fallen, and 13 s or more after the pulse ended. Whatever the request does, the bleed conducts at most 2.7% of the time on average, and at most 0.49 s in any 10 s: each part then stays inside its 2 W rating and its datasheet's pulse curves.

### 4.4 Hardware trips

None of these needs firmware to act. Each ends a pulse, but none limits how soon the next pulse may start: the limits below hold per pulse at up to the firmware's 200 kHz, and the rate is firmware's (Ruling BG, below).

| Trip | Where | How | Action |
|---|---|---|---|
| Primary current over 9 A | Input side | TLV3201 comparator at 85 mV, with about 30 ns of filtering, measured from R401's own return. Limit, with every tolerance at its worst and R401's 1 nH at the low end: the gate drive ends at 7.5–10.3 A at 1.61 A/µs, and at 10.3 A or less at 5 A/µs, where the low end is reported, not limited, as that slope comes only as T1 saturates. Calculated: 7.64–9.63 A at 1.61 A/µs and 7.44–10.07 A at 5 A/µs. Normal use stops a single pulse at 6.8 A, and 7.5 A is 10% above that. T1 reaches 0.32 T at about 11.4 A with 22 µH, and 10.3 A is 10% below that | Ends this pulse |
| Gate on for more than 4.6 µs | Input side | Resistor, capacitor and logic | Ends this pulse |
| Blanking | Input side | Ignores the 9 A comparator for the first 157–302 ns of each pulse, at worst as drawn (150 ns at least) | See below |
| RUN latch | Input side | Flip-flop. The button clears it directly; only the primary controller can set it. It also drives OUTPUT_ENABLE, so clearing it trips the isolated side | Gate off, output off |
| Gate and rectifier both on | Isolated side | Interlock with at least 100 ns between them at the primary MOSFET, because GATE takes 40–90 ns longer to arrive than the rectifier's drive. The gate has priority. From the gate command's end the rectifier waits for a timer, 267–476 ns at worst; from the rectifier's end the gate waits 74–182 ns. Each timer is held empty by a flip-flop after a pulse of any width. The rectifier's drive also waits 48–124 ns after its request, longer than any request a gate command arriving at the same moment can leave in flight; the delay's capacitor is emptied while there is no request, so each delay starts from none | Never overlap |
| Rectifier current reaching zero | Isolated side | TLV3501 reading the rectifier's drain through a BSS131 cascode and a BAT54S clamp, against −3.2 mV; ignored for the first 156–303 ns | Rectifier off for this cycle |
| Rectifier on for more than 4.9 µs | Isolated side | Resistor, capacitor and logic: 4.49–4.83 µs at worst | Rectifier off for this cycle |
| MID over 35 V, OUT over 33 V, OUT over threshold, +9V3 under 6.2 V | Isolated side | LM2901AV-Q1, the LM339's A grade to 125 °C. At worst MID 34.73–35.27 V and OUT 32.75–33.25 V; the threshold within ±(2% + 100 mV) from 1 to 33 V. Each acts within 5 µs | Latches: gate and rectifier off, KILL high. OUTPUT_ENABLE low and the isolated side's 3V3 supervisor set the latch too |

- **Blanking.** When the MOSFET turns on, current rises through T1's leakage at up to 78 A/µs. Each nanohenry in the current resistor then adds 78 mV to the 85 mV threshold, which could end good pulses at full load. The models now include it (1 nH, with this blanking). The blanking avoids this: 150 ns at least, and 157–302 ns at worst as drawn. At 1.61 A/µs T1's current rises by about 0.25–0.5 A in that time. The resistor also gets four-wire tracks.
- **How often the gate may pulse (known open, Ruling BG).** Nothing on the input side limits the rate. A pulse shorter than the blanking is never seen by the 9 A trip, so a `GATE_P` train of such pulses passes it whole. On the drawn sheet, with R401 held above the trip, 150 ns on and 150 ns off, or 180 ns on and 140 ns off, reaches `GATE_DRV` at 49–56% duty, against 3.2–6.1% at 200 kHz (`tests/test_hw_trips_input.py`). In the power stage's models a 1 MHz train of 500 ns pulses into an empty MID takes the primary to 12.9–22.0 A, past the 10.3 A window and T1's 11.4 A point, and puts 10–34 W in each clamp part, against 1.5 W; at 200 kHz it is 10.2–10.3 A and about 1.25 W (`tests/test_power_stage.py`). R405, the rectifier snubber's resistor, takes 0.97 W at 200 kHz and 4.86 W at 1 MHz (C·V²·f), against 60% of its 2 W up to 247 kHz. Two things can do it: a wrong HRTIM period on the channel controller, and an isolator output that toggles by itself. Section 12 gives the options.
- **Saturation test jumper.** In normal use the on-time limit stops a single pulse at 6.8 A, so neither the 9 A trip nor saturation could be checked. One jumper raises the trip to 13 A (11.5–14.04 A at worst at 1.61 A/µs, 11.5–14.5 A at 5 A/µs) and the on-time limit to 10 µs. The same jumper holds OUTPUT_ENABLE low and lights a warning, so the channel cannot run with it fitted. The test pulse then comes from the primary controller. The Nucleo reads the jumper through R216 (1 MΩ, on `TEST_FITTED_IN`), so a pin driven high lifts `TEST_FITTED` only to 0.34 V, under its readers' 0.8 V: firmware cannot select the mode (Ruling BH). With the jumper fitted, a `TEST_PULSE` that repeats pumps MID with nothing on the input side to stop it: each pulse stores 1.2–2.3 mJ, and 172–591 pulses take an empty MID past 50 V. Single pulses only, with MID watched (known open, section 12).
- The trips use their own 2.5 V reference (REF3425), separate from the one the DAC and ADC use. One failed reference cannot both raise the output and hide it. On the isolated side it runs from +9V3.
- **The threshold.** TRIP_PWM (20 kHz, duty = threshold / 35 V) switches a gate on the trips' reference between COM and the reference, before two RC stages (470 µs each), so the isolator's own output level does not count. 100% is 2.5 V, 35 V at the output. The comparator's offset is multiplied by 14 there, which is why the A grade is used. THR, read by the channel controller, has its own 100 kΩ from the same gate.
- The trip latch clears on the rising edge of reset only, and never while a fault is present.
- The transistor that pulls the LT3081's SET pin to zero is switched on from MID itself and has to be actively held off. This covers a controller that is blank or in reset. Its gate, KILL, comes from MID through 39 kΩ with a 10 V Zener, and two BSS138 in series hold it low: one on the trip latch's TRIP_OK, one on +5V. So KILL rises when the latch is set and whenever 3V3, +5V or both are missing, with MID from 3 V up. This holds for +5V, which R431 holds down once it is lost; for 3V3 only once it is below about 0.15 V at Q702's gate, which the ADC's clamps prevent while MID and OUT are up: a lost 3V3 is held at 1.44 V, where the latch is not specified (section 12, the task 16 rows; known open).
- **While 3V3 falls.** The isolator's outputs are not determined while its isolated supply is between 2.25 and 1.7 V. Every housekeeping stop with the input side powered and RUN set passes through that window: `HK_OFF` from the primary firmware as well as a failed regulator. If GATE_P toggles then, the input side gives a pulse at each rise, which the isolated trips cannot stop, and MID can be pumped past the LT3081's 40 V and its capacitors' 50 V. Through the window the trip latch and the gates are inside their supply range and the isolator's input is held low, so harm needs the isolator's output to toggle by itself: the datasheet does not exclude it, but it is physically unlikely. With the STM32 running and 3V3's whole load at 100 mA the window lasts about 0.36 ms (73 pulses at 200 kHz, MID from 35.5 V to about 38.8 V); with almost nothing drawn, about 33 ms. If the primary firmware clears RUN before it sets `HK_OFF`, the gate is off through the window. That is a firmware rule guarding a hardware hazard, and it does not cover a failed regulator. Known open, with the two items above: what the board does with the isolated 3.3 V lost is one decision for the owner (section 12, Ruling BD).
- **Losing the isolated supply.** Pulling SET to zero is not enough here. The LT3081's own operating current, up to 5 mA, flows to the output, and the 8 mA sink that normally absorbs it needs −5 V. MID could then hold an open output at several volts for some seconds. A depletion-mode MOSFET (BSP129) with a source resistor, held off by the −5 V rail, therefore loads the output whenever that rail is missing. The output must stay below 1 V. 91 Ω in its source limits its current to at most 31 mA (section 12), which adds to the drain on a battery left connected to an unpowered channel. With a battery holding 33 V on the output that is up to 0.94 W for as long as it stays connected, so the MOSFET's tab needs 6 cm² of copper (section 12). A second BSP129, its gate on −5 V too, holds SET at COM once −5 V is missing, because KILL does not rise when only −5 V is lost (section 12).

### 4.5 Housekeeping

| Function | Choice |
|---|---|
| Drive | An LTC6900 oscillator set by one resistor runs at 833 kHz (794–874 kHz at worst). It and its logic run from their own 3.3 V regulator on 10 V (VCLK). A flip-flop halves the clock to 417 kHz. Its Q drives one driver input and its /Q the other, with nothing between, so each half cycle lasts exactly one clock period: 50%, apart from up to 20 ns that the spread of the flip-flop's and the driver's delays can add to one half. A retriggerable monostable (SN74LVC1G123), retriggered by each rise of the clock, turns the driver off 1.53–2.28 µs after the last rise if the clock stops; it never acts while the clock runs. A UCC27524A drives T2 as a full bridge from 10 V, through 3.9 Ω and a 4.7 µF capacitor that blocks DC |
| T2 | Würth 760301105, fitted by hand |
| Raw rails | About ±9.3 V (7.6–10.0 V simulated, at least 7.5 V because the rectifier's gate driver runs from +9.3 V) from one secondary. At the board's summed loads, with 5% added, +9.3 V falls to 7.44 V at the low corner (7.55 V without the 5%): known open (section 12). A diode bridge makes +9.3 V. A charge pump on each end of the winding makes −9.3 V |
| On/off | The primary controller can stop the driver. A second flip-flop, clocked on the clock's fall, changes the enable only halfway through a half cycle, so stops and starts leave T2's core centred. A supervisor clears the monostable, and so holds the driver off, until VCLK has been good for 120 ms. With no controller fitted it runs |
| ±5 V | LT3032-5. The adjustable LT3032 fits the same pads, with two resistor pairs that are drawn but not fitted |
| 3.3 V | TPS560430X switching regulator from +9.3 V |

Switching housekeeping off and on resets the channel controller, which gives a way out if it hangs. With BOOT0 held high during this, it starts ST's loader reliably. Off, the channel draws less than the spec's 0.1 W.

T2's flux has two limits. Running, starting and commanded stops (HK_OFF, power-up, dips of 10 V) must keep it inside 0.6 of T2's 25.2 µVs, less what the delays' spread can add to a pulse at 10.3 V: 14.91 µVs. A clock that stops while the bridge runs is a fault. Its limit is the whole 25.2 µVs less the same spread, 24.99 µVs, at every instant, and both outputs must be low afterwards. The worst stop reaches 18.2 µVs by the sum and 17.5 µVs simulated; a restart straight after it, 24.4 µVs and 22.5 µVs.

The delays' spread can make one half cycle up to 20 ns longer than the next. Then the secondary carries DC, and T2's core carries it as a flux offset of 260 µH times the mean current. With the full 20 ns, at both corners and both clock extremes (simulated): once the rails have charged (from 1 ms after the start) the flux stays inside 11.1 µVs, within 14.91 µVs; while they charge at the start it reaches 18.2 µVs, within 24.99 µVs. The secondary's mean is 21–23 mA at the low corner and 3.2–3.5 mA at the high one, an offset of up to 6.0 µVs; it is held through the flux, not on its own. With no spread the mean stays inside 1 mA. This relaxes the 14.91 µVs limit for the start under the worst spread only (a ruling of the review). On the bench: measure the two half cycles' widths at the driver's outputs; they must differ by 20 ns or less.

Each start drives more current than the driver's 0.3 A continuous output rating. The datasheet does not allow this; it is an accepted exception. From empty, at the high corner, the primary carries 0.79 A RMS over the first 0.3 ms and peaks at 1.35 A, and its RMS over one bridge period stays above 0.3 A for 0.37 ms. At the low corner it is 0.36 A, 0.61 A and 0.17 ms. At the board's summed loads (section 12) the high corner gives 0.81 A, 1.35 A and 0.455 ms, against the 0.42 ms the tests accept: known open. The heat: 2.1 × 10⁻⁴ A²s in the first 0.9 ms (simulated), through at most 8.5 Ω of output resistance (7.5 Ω pull-up and 1 Ω pull-down, SLUSBP4C p. 6), puts at most 1.8 mJ in the driver. Taken to stay in a silicon die of 1 mm² and 0.3 mm (the size is assumed; silicon holds 0.7 J/(g·K) at 2.33 g/cm³), that warms it by 3.6 K. A soft start would remove the exception if it is not accepted.

At the design's loads, housekeeping's estimated input power is 0.92 W per channel, with VCLK's 6.5 mA at most from 10 V (67 mW). The spec's target was 0.8 W, so this design raises it to 1.0 W. The power budget assumes 1.5 W of housekeeping with the primary controller included.

**At the drawn board's loads this is not met** (Ruling BF; known open, section 12). The board's summed loads, with 5% added, were simulated in task 16. There the bridge takes 106.6 mA from 10 V at the low corner, the driver's own supply 3.8 mA and VCLK 6.5 mA: 116.9 mA, 1.13 W at that corner's 9.7 V (1.17 W if taken at 10 V), and 1.08 W without the 5%. That is 0.13 W (13%) over the 1.0 W per channel, at the 10 V rail; from the input it is more by the LM51581's loss, for which this design gives no efficiency. With the Nucleo's assumed 0.6 W it is 1.73 W, 0.23 W over the budget's 1.5 W, before 3V3P's 0.18 W from 10 V and the converter's loss. By the spec's own sum (section 3.2: 5% margin, 82% flyback efficiency at 5 V), each 0.1 W more costs about 2.6 mA of output at 30 V from a 5 V source: 0.23 W takes the 5 V 1.5 A source's 0.14 A to about 0.13 A, and the 5 V 3 A source's 0.32 A to about 0.31 A. From 140 W, three channels' 0.23 W each is about 0.7 W, 0.5%, inside the firmware's trim of about 2%. On the same board the 10 V rail leaves 97.1 mA for the fan, against the 100 mA a 1 W fan needs (section 12; known open). `tests/test_hw_board.py`: `test_housekeeping_takes_at_most_1_w` holds the 1.13 W as a strict known open.

### 4.6 Linear stage, measurement and control

These follow the simulated circuit in [`linear.inc`](../../../simulation/models/linear.inc), which gives every loop value.

| Function | Choice |
|---|---|
| Regulator | LT3081 in TO-263-7 |
| Loop amplifiers | Three LTC2057HV in SO-8, from VAMP (MID_F or +9V3, whichever is higher, each through a BAT46WJ) and −5 V |
| DAC | DAC80502, strapped to start at zero. It and the reference run from their own rail, VDAC (5.21–5.35 V from a TLV76701 on +9V3), not from +5V. Q901, a BSP129 with its gate on −9V3, holds DAC_V at COM while the rails are down (section 12) |
| ADC | AD7124-4: OUT_SENSE, the output at the sockets, through 300 kΩ over 10 kΩ; IMON through 100 kΩ into 100 nF; the LT3081's temperature through 100 kΩ (R925); board temperature; and +5V and −5V through dividers on AIN4 and AIN5 (section 12). It runs from 3V3 (AVDD through 10 Ω), and takes its reference from the REF5025 on VDAC |
| Reference | REF5025, 3 ppm/°C, shared by DAC and ADC, on VDAC |
| Dividers | 0.1%, 10 ppm/°C, with firmware correction from the board temperature |
| Voltage sense | Two matched dividers, before and after the ballast, and a TMUX7219 analogue switch on VAMP. After the ballast, it senses at the output socket; 100 Ω from the ballast's output keeps the loop closed if that track opens |
| Ballast | 50 mΩ, 3 W |
| Output capacitors | 4.7 µF ceramic at the LT3081, and 22 µF, 40 mΩ, 50 V polymer (MA50V22M6X6) |
| Minimum load | 8 mA sink to −5 V, with a BCP56 in SOT-223 |
| Channel controller | STM32G474CBT6, LQFP-48. It reads MID, OUT, IMON and the transformer winding with its own fast ADC for control; the winding's divider is scaled for 84 V. Each pin that meets another part's output or an analog node does so through a series resistor, so no pin setting can harm the board. Other firmware states still can: a wrong gate rate (Ruling BG) and `HK_OFF` with RUN set (Ruling BD), section 12. The fast inputs have BAT54S clamps, and R913 (1 kΩ) bleeds 3V3 so that the clamps cannot lift it out of reset. IMON reaches the pin through 100 kΩ and 10 kΩ, so the loop's feedback node is not loaded (section 12) |
| Temperature | One sensor beside the LT3081 and one near the MOSFETs and T1 |
| Unfitted | A current amplifier (INA240A1) across the ballast, a common-mode choke at the output (bridged by two 0 Ω links), a spare pad pair beside each loop resistor and capacitor, and a 0–1 nF capacitor across the barrier |

**Output capacitor.** The simulated 27 µF, 30 mΩ part is not in stock in a 50 V surface-mount type.

| Option | Load-step deviation (limit 100 mV) | Other effect |
|---|---|---|
| 27 µF, 30 mΩ, as simulated | 77 mV | |
| **22 µF, 40 mΩ** | 82 mV; 89 mV if 20% low | Output falls faster. Other linear-stage tests still pass |
| 33 µF, 35 mΩ | 70 mV | 37.7 µF in total, over the 35 µF limit. The fall time would be about 150 ms, at its limit (hand estimate) |

The LT3081 model carries about 25% of uncertainty, so a real 22 µF could miss 100 mV. The 33 µF part uses the same 6.3 mm footprint, and the prototype can settle it.

### 4.7 Primary controller

A NUCLEO-G431KB plugs into a header. It runs from the 10 V rail, so the output keeps running when the PC is unplugged, and its own USB port gives the serial link and programming. It connects the input ground to the PC's ground.

It drives a fan header, the green, amber and red indicator, and reads the on/off button. Turning off also works through the RUN latch if it has hung.

As drawn (section 12):

- The Nucleo needs four changes by hand before it is fitted: remove the HW1 jumper, close SB8 and SB11, and open SB4 (`hardware/channel/pins.md`).
- Its VIN comes from 10 V through a low-leakage diode (BAS116), and the I²C pull-ups go to its own 3.3 V, so a Nucleo on its USB cannot power the unpowered board.
- The fan runs unless the Nucleo turns it off, so it also runs with no Nucleo fitted. A TMP709 thermostat on 3V3P, set to 60.5 °C, gives FAN_TEMP, which only the Nucleo reads.
- The button reaches the logic through a Schmitt buffer.
- PA4 (CN3-9, A3; no solder bridge ties it to another pin) reads the test jumper through R216, 1 MΩ, so a pin set high cannot select the saturation-test mode (Ruling BH). The jumper-fitted case stays open (section 4.4).

## 5. Transformer T1

| | |
|---|---|
| Core | Ferroxcube E32/6/20 with the PLT32/20/3.2 plate, in 3C95 (3C94 also suits) |
| Windings | Primary: 3 turns on each of layers 1 and 2. Secondary: 5 turns on each of layers 3 and 4 |
| Track width | 2.60 mm primary, 1.28 mm secondary, 0.2 mm between turns |
| Distance to the core | 0.5 mm primary, 1.0 mm secondary |
| Stack-up | JLCPCB JLC041622-7628: 1.6 mm, 4 layers, 2 oz on every layer |
| Gap | 0.14 mm of polyimide film under every leg (two layers of 0.07 mm tape) |
| Insulation to the core | A solid 0.5 mm insulating sheet between the board and the E half, and polyimide tape on the plate |
| Assembly | The E half sits on top, with the plate below. Held with tape, and glued only after measurement |

The ferrite counts as a conductor, so the barrier by way of the core is the primary's distance plus the secondary's: 0.5 + 1.0 = 1.5 mm, as the spec needs. The sheet is what keeps the 0.5 mm above the board, where the core would otherwise settle onto the primary. Below the board there is about 1.0 mm of air to the plate. With every tolerance at its worst that falls to about 0.8 mm, which is why the plate is taped. Between the windings there is 0.5 mm of board.

Calculated with a double Fourier series for the part inside the core, in [`planar.py`](../../../simulation/planar.py):

| | Expected | Worst tolerance | Limit |
|---|---|---|---|
| Primary inductance | 20.1 µH | 18.3–22 µH with the film ±10% | 20 µH ±10% |
| Leakage, seen from the primary | 0.36 µH | 0.40 µH | 0.40 µH |
| Capacitance between windings | 56 pF | 66 pF | 100 pF |
| Resistance at 90 °C | 68 mΩ and 231 mΩ | | |
| Flux density at 10 A | 0.28 T | with 22 µH | 0.32 T at 100 °C |

The worst leakage is exactly at its limit. Missing it does no damage: it only makes the clamp warmer and lowers efficiency.

The drawn footprint's copper, by a 2D estimate made in task 16, gives 0.377 µH nominal and about 0.415 µH at worst, against the 0.40 µH the models use. The estimate took cuts through the footprint's drawn copper and added what it found, 4.2%, to the calculated 0.362 µH; it was made in a scratch script that was not kept, and the basis of the worst case was not recorded. The clamp then takes 0.86 W of each part's 1.5 W (57%). This is for the owner to accept; tighter vias or a measurement in stage 1 settle it.

### 5.1 Efficiency

The flyback was simulated again with these resistances, the worst leakage and the 10 mΩ current resistor. These figures are now in the tested models (step 1 of section 7). Gate drive, core loss and part of the switching loss are not in the model. They should add 0.3–0.8 W, and the fuse, reverse protection, current resistor (R102) and input filter another 0.2–0.35 W. Both are hand estimates.

The simulated column is the flyback stage alone, from the drawn VIN net to MID. L101 and R102 are now in the model, before that net, and the tests check the input sheet's loss on its own against the 0.35 W above: the modelled L101 and R102, plus the fuse and the ideal diode at their worst hot figures. At 20 V the tests read 0.31 W for the input sheet, and 0.17 W at 28 V.

The simulation runs with the dead times the drawn interlock makes (section 4.4; Ruling AS): 272 ns from the gate's end to the rectifier's start and 211 ns from the rectifier's end to the gate's start, nominal, and 455 and 306 ns at worst. Before the interlock was drawn it ran with 50 ns, and read 90.1% at 20 V and 91.7% at 28 V. Q402's body diode carries for the difference: 0.24 W at 20 V nominal, 0.39 W at worst, against 0.04 W with 50 ns. The model's body diode drops 0.82–0.86 V at 2–4 A, against 0.70–0.72 V typical in the datasheet, so this side is pessimistic by about 0.04 W. The model leaves out the diode's reverse recovery, which by hand adds 0.03–0.06 W at 20 V and 0.04–0.08 W at 28 V; the expected column includes it.

Only this open-loop efficiency run (`tests/test_power_stage.py`) uses the drawn dead times. The interlock in `trips.inc` and the closed-loop simulations (`tests/test_channel.py`, `test_mid_loop.py`, `test_faults.py`, `test_parallel.py`) still use the model's own. The drawn interlock is checked on its own sheet (`tests/test_hw_trips_output.py`) and in `tests/test_trips.py`'s drawn case.

Efficiency is measured from the input socket to MID, with housekeeping power measured separately and subtracted, because the power budget already counts it separately.

| Input, at 30 V 1.5 A out | Simulated, nominal dead times (worst) | Expected, socket to MID, nominal (worst) | Target |
|---|---|---|---|
| 20 V | 89.7% (89.5%) | 87.8–88.6% (87.5–88.4%) | ≥ 88% |
| 28 V | 91.4% (91.1%) | 89.6–90.5% (89.3–90.3%) | ≥ 90% |

The expected column adds to the simulated input power the input sheet's loss as tested, the 0.3–0.8 W above and the reverse recovery.

| Input, at the source's limit | Simulated | The spec assumes |
|---|---|---|
| 4.5 V, 0.19 A out | 88.2% | 82% |
| 9 V, 0.72 A out | 87.1% | 87%. The missing losses take this to about 85.5%, covered by the 5% input margin |

**Neither target is still expected to be met with any margin.** At 20 V the expected range is 87.8–88.6% against 88%: it passes only if the losses the model leaves out are at the low half of their estimate. At 28 V it is 89.6–90.5% against 90%, the same. The flyback stage's own limits in the tests (90% and 91.5%) are missed at the nominal dead times; those tests are marked known open (section 10). The effect is in stage 2: with all three channels at full load, firmware would trim the total current by 1.5–2.8% instead of about 2%. The choice between that and a different rectifier turn-on is the owner's (section 10). I kept this T1 because the alternative gives up the low capacitance that keeps channels quiet. If the prototype falls short, the largest gains are in this order:

1. Lower leakage, from a thinner board (JLCPCB's 1.2 mm stack-up). Simulated at 28 V, this gives 92.9%, but about 100 pF between windings, which is at its limit.
2. A higher clamp voltage, with a 150 V MOSFET.

## 6. Board and floor plan

The board is **150 mm wide and 120 mm from front to back**, 4 layers. The 50 × 110 mm channel area is outlined on it, running front to back at one side. Everything beside it is for testing.

This fits the candidate Hammond 1455T1601, which takes a 160 mm wide board and is 160 mm long. About 35 mm remains at the front for a fan. The spec's temperature test needs that. For this test the leads leave through an open end panel.

The channel area:

```
  back (input)                                                       front (output)
  ┌──────────────────┬───────────────────────────────┬───────────────────────────────┐ ─┬─
  │ input capacitors │  digital isolator             │ MID capacitors   control and  │  │
  │ clamp   9 A trip ├───────────────────────────────┤ rectifier        measurement  │  │
  │ primary MOSFET   │  T1: core 32 × 20 mm,         │ bleed                         │ 50 mm
  │ 10 V rail        │  windings 32 × 46 mm          │ ripple filter    LT3081   OUT │  │
  │ housekeeping     ├───────────────────────────────┤ housekeeping                  │  │
  │ driver           │  T2, housekeeping transformer │ rails            output caps  │  │
  └──────────────────┴───────────────────────────────┴───────────────────────────────┘ ─┴─
  ◄──── 22 mm ──────►◄─────────── 46 mm ────────────►◄──────────── 42 mm ────────────►
   GNDP only                 the barrier runs                     COM only
                             through this strip
```

- **Barrier.** The primary connects at the back end of T1 and the secondary at the front. One straight barrier crosses the board, passing under the isolator, T1 and T2. About 9 mm is left on each side of T1 for the isolator and for T2. T2's body size must be checked against that before layout.
- **Area.** The first estimate was about 3,300 mm² of parts. **Parts go on both sides**: hot, tall and noise-critical parts on top, small passives and logic below. T1's stack-up already requires JLCPCB's standard assembly service, which allows this.
- **The drawn schematic does not fit as placed** (known open, for the owner before layout). Each sheet's parts were placed in a region by their side of the barrier, with their courtyards and the copper each part needs (`hardware/tools/fit.py`). The parts' share of each region's area, with the outer layers carrying the copper or the inner layers taking it:

  | Region | Area a side | Outer copper | Inner copper |
  |---|---|---|---|
  | Back (22 × 50 mm) | 1,100 mm² | 125% | 101% |
  | Middle (46 × 50 mm) | 2,300 mm² | 71% | 71% |
  | Front (42 × 50 mm) | 2,100 mm² | 222% | 137% |
  | Beside the channel area (test parts) | 12,500 mm² | 24% | 24% |

  Options: move the control and output-trips sheets' parts into the test area for the prototype; a longer front; heat copper on the inner layers; a wider board. Across the barrier strip, T1 (36.39 mm), T2 (9.5 mm with its margin) and the isolator (5.4 mm) need 51.29 mm of the 50 mm width. Options: a jogged barrier, a wider board, or an isolator in another package. Neither is a cost to stage 1, which runs on this larger test board; both matter for stage 2's 50 mm channel.
- **High-current loops.** Input capacitor, T1, MOSFET and current resistor form one tight loop; MID ceramics, T1 and rectifier form the other. No copper from other circuits passes under T1.
- **Quiet parts.** DAC, reference, ADC and loop amplifiers sit at the far end from the MOSFETs, on their own quiet ground area joined to COM at one point.
- **2 oz copper** needs at least 0.16 mm between tracks, so no part has a lead pitch below 0.5 mm.
- **Height.** The core rises 3.7 mm above the board and 4.4 mm below it. Feet are at least 8 mm tall.

**Beside the channel area:** input and output sockets, fuse, primary controller, button, indicator, fan header, load-step switch with terminals for its external resistor, programming header, coaxial output connector for noise, and labelled test points for every rail, trip input and gate.

### 6.1 Heat at full load

| Part | Heat |
|---|---|
| LT3081 | 3.0 W |
| T1 windings | 2.1 W |
| Clamp | 1.7 W |
| Housekeeping | 0.9 W |
| Rectifier snubber | 0.6 W |
| MOSFETs, gate drive, core | 0.5–1.1 W |
| Resistors, capacitors, inductor | 0.5 W |
| **Total** | **About 9.5 W** |

This needs airflow, as the spec already assumes for the enclosure. The LT3081 sits at the front and T1 in the middle, so they do not heat each other. Each gets copper on all layers of its own side, with vias beneath the LT3081. The fan blows along the 110 mm length from the front, so the LT3081 gets the coolest air.

At its worst steady case (MID 2.5 V above OUT, the most the firmware allows, at 1.5 A and the 8 mA sink) the LT3081 takes 3.77 W. At 55 °C ambient its junction is then 115.3 °C, 9.7 K under its 125 °C, on the datasheet's row for 225 mm² of copper on top and 2,500 mm² below (3081fc, Table 5). That backside copper does not fit the front region's bottom layer, so inner layers would have to carry it (section 6). The figure rests on the firmware keeping MID within 2.5 V of OUT; with a firmware fault at 1.5 A, only the part's own thermal limit holds it. This is one of the LT3081's named exceptions for the owner (section 12).

## 7. Order of work

| Step | What | Moves on when |
|---|---|---|
| 1. Update the simulation | Put T1's resistances, the current resistor and its inductance, blanking, new clamp, MID and output capacitors into the models. Add a case that removes the isolated rails at full MID. Run the full suite | All section 8 cases marked S in the spec pass |
| 2. Schematic | KiCad, with each block checked against the simulation and datasheets | Electrical rules clean, reviewed, stock checked again |
| 3. Layout | KiCad, starting with T1, the barrier and the two high-current loops | Design rules clean, barrier distances checked by rule, 3D fit of the core, reviewed |
| 4. **Owner approves** | Layout, parts list and JLCPCB's live quote | Approval in writing |
| 5. Order | Five boards, two of them assembled | |
| 6. Test | Section 7.1 | |

Board bring-up needs firmware: the simulated C control code, plus drivers for the timer, converters and serial link. It is planned separately while the boards are being made. It does not change the board, except that the pin assignment must be fixed, and checked against ST's tool, before layout.

### 7.1 Test order

Each step must pass before the next. Steps 1–3 need no firmware: jumpers on the test points can set the RUN latch and force each signal.

| Step | Boards | Test |
|---|---|---|
| 1. T1 alone | Bare spares, with cores | Inductance, leakage, capacitance and resistance against section 5. Adjust the film if needed |
| 2. Barrier | Bare spares, then assembled | 500 V DC for 1 minute |
| 3. Rails and trips | Assembled, T1's primary link open | Every rail from 4.5 to 29.4 V. Each trip by injecting its signal. Output stays below 1 V with the controllers blank, and with MID at 32 V while the isolated rails are removed |
| 4. Saturation and 9 A trip | Assembled | Saturation: single pulses to 12 A with the test jumper fitted, at room temperature and with the core warmed to 100 °C. On a worst-case board the 13 A backstop can end a pulse at about 11.8 A, so "pulses to 12 A" may read 11.8 A; that still passes the 0.32 T point. Trip: jumper removed, a short burst of pulses fed in at the GATE test point with MID shorted, so the current builds up to 9 A. This replaces the separate pulse fixture |
| 5. Open loop | Assembled | Fixed short pulses, low power, from a current-limited supply |
| 6. Closed loop | Assembled | Flyback, then linear stage, measuring phase margin at each corner |
| 7. Acceptance | Both | Section 8 of the spec |

The T1 primary link is a solder bridge, so the flyback can be disconnected while the rest of the board is tested.

## 8. Cost

JLCPCB's stock and prices were read from their parts pages on 2026-12-23, for every order code in [`bom.csv`](../../../hardware/channel/bom.csv), and their assembly price list on the same day. The bare boards' quote is from 2026-12-16 and was not read again. "Quote" means their live quote page; "estimate" is mine. As before, the basis is one order: five bare boards, two of them assembled.

The drawn board has 541 parts that JLCPCB fits, of 161 order codes (34 Basic, 127 Extended). By hand: T1's core, T2, the Nucleo and the four 4 mm sockets (J101 and J102 for the input, J1001 and J1002 for the output). JP401, the two net ties and the test points are bare copper. 29 places are drawn but not fitted.

| Item | Cost | Source |
|---|---|---|
| Five bare boards, 120 × 150 mm, this stack-up and 2 oz copper | $132 | Quote, 2026-12-16 |
| Parts for two boards: each order code bought as JLCPCB sells it (twice the board's quantity, plus their attrition, and at least their minimum) | $417 | Their prices |
| Assembly, two boards, standard service, both sides: setup $51.12, stencils $16.42, fixtures $16.42, feeder loading for 161 part types at $1.53 ($246.33), 3,064 SMT joints at $0.0016 ($4.90), 64 through-hole joints at $0.0164 and $3.58 of labour ($4.63), X-ray of about 20 leadless parts at $0.82 ($16.40), placement check $0.45 | About $357 | Their price list. Which parts they X-ray is my estimate |
| Delivery | $25–40 | Quote for bare boards, estimate assembled |
| UK VAT, 20% | About $190 | Estimate |
| **Two assembled boards and three bare** | **About $1,125, or £850 at $1.33 to £1** | |
| Cores, T2, two Nucleo boards, programmer, sockets, fan, tape | About £90 | Estimate |
| LCR meter | £90–130 | Needed for step 1 |
| Insulation tester, 500 V | About £70 | Needed for step 2 |
| Current-limited supply, 0–30 V 5 A | £0 if borrowed, otherwise about £80 | Needed for step 3 |
| Enclosure, fan and heater resistors | About £60 | Needed for step 7 |
| 5½-digit meter and electronic load | Borrow if possible. Not priced | Step 7. Accuracy cannot be confirmed without the meter, so that test may come last |

**In total, about £940 for the boards (£850 above and about £90 of parts fitted by hand), and £220–340 for tools and the enclosure, without the meter or electronic load.** The design's first estimate (2026-12-16) was £600, for about 75 part types; the drawn board has 161. Each board's parts cost about $208 in this order, with attrition, minimum orders and spares; one board's quantities at JLCPCB's price for 1 to 9 come to $189. The three loop amplifiers ($38), LT3081 ($16), DAC ($14) and ADC ($10) are about $78 of that. Feeder loading, $1.53 for every part type, is now the largest assembly cost.

The finished layout gives the exact figure. The order waits for the owner's approval of it.

### 8.1 Main parts, stock on 2026-12-23

"Each" is JLCPCB's price for 1 to 9.

| Part | JLCPCB number | Stock | Each | If it runs out |
|---|---|---|---|---|
| LT3081ER, TO-263-7 | C117395, C670320 | **33** and 12 | $15.81 | Buy elsewhere and send, or fit by hand |
| LTC2057HVIS8 | C679277 | 99 | $12.59 | Same. Three on each board |
| LT3032EDE-5 | C514419 | 75 | $8.70 | Adjustable LT3032, C117386, 126 in stock |
| DAC80502DRX | C2861168 | 208 | $13.60 | The second listing, C1880990, now has none. Buy elsewhere and send |
| AD7124-4BRUZ | C462194 | 6,000 | $10.04 | |
| REF5025IDGKR | C544628 | 675 | $2.49 | REF3425, with more drift |
| STM32G474CBT6 | C730123, C5270356 | 531 and 2,335 | $4.31 | |
| ISO7762FDBQR | C2877506 | 1,313 | $2.42 | ISO7741F and ISO7721F together |
| LM51581RTER | C5219219 | 2,673 | $2.52 | |
| BSC093N15NS5 | C454270 | 4,529 | $1.57 | Any 150 V, ≤ 12 mΩ part in the same package |
| BSC070N10NS5 | C534364 | 24,901 | $0.55 | Any 100 V, ≤ 10 mΩ part in the same package |
| EEHZA1H101P | C109086 | 3,886 | $0.80 | |
| EEHZC1H470P | C454346 | 574 | $0.61 | |
| MA50V22M6X6 | C46550474 | 44,186 | $0.19 | 33 µF, C48971039 |
| LTC6900IS5 | C689588 | **10** | $4.29 | The C grade, LTC6900CS5 (C117330, 7 in stock), tested from 0 to 70 °C only; or the LTC1799IS5 (C678789, 35 in stock), the same pins with R601 at 12 kΩ. Both are thin too, so buy elsewhere and send if they go |
| INA237AIDGSR | C2864837 | 10,615 | $1.85 | |
| LM2901AVQDRQ1 | C2878677 | 108 | $1.01 | LM2901AVQPWRQ1 (C133810, 2,341 in stock), a TSSOP on another land |

T2 and the cores come from DigiKey, Mouser or Farnell.

### 8.2 Other parts with thin stock, 2026-12-23

These had fewer than 1,000 in stock. Every order code not listed in section 8.1 or here had at least 1,000.

| Part | JLCPCB number | Stock | On each board |
|---|---|---|---|
| TMUX1101DBVR | C1852057 | 61 | 3 |
| CRGP2512F27R | C2075378 | 198 | 2 |
| SRF1280-470M | C3273529 | 426 | 1 |
| TPS3809K33DBVR | C61364 | 642 | 3 |
| SN74LVC1G0832DBVR | C206101 | 679 | 1 |
| RT0603BRE0711K5L, 11.5 kΩ 0.1% | C705803 | 910 | 1 |

## 9. Left to the builder

- Passive values not given by the simulation, test point positions, connector types, logic families, and the exact trip timing circuits, provided they meet section 4.4.
- How T1's layers are joined at the ends of the windings, within the 46 mm length.
- Which small parts go on the underside.
- The controller's pin assignment.

## 10. Risks

| Risk | Response |
|---|---|
| T1's windings are wrong, which would mean new boards | The Fourier calculation agrees with a simpler formula within about 10%, and covers JLCPCB's tolerances. Inductance is adjustable with film. Measured on spare boards before power is applied |
| Efficiency may miss both targets: 88% at 20 V and 90% at 28 V, socket to MID. The interlock's dead times (272 / 211 ns nominal, 455 / 306 ns at worst, against 50 ns) leave Q402's body diode carrying; section 5.1 expects 87.8–88.6% and 89.6–90.5% (Ruling AS) | The owner chooses. (1) Accept it: the dead times cost 0.21 W per channel at 20 V and 0.18 W at 28 V at full load, nominal (0.36 and 0.31 W at worst), 0.5–1.1 W for three channels; with all three at full load from 140 W the firmware trims the total by 1.5–2.8% instead of about 2% (spec section 3.2). (2) Turn the rectifier on from the winding voltage: a comparator on VSW starts RECT_DRV once the secondary has swung, so the dead time after the gate shrinks to tens of ns and about 0.3–0.6 point returns. It puts that one comparator in charge of "never overlap" after the gate: a false reading from ringing or a fault in it turns the rectifier on while the primary conducts. The tests keep the design limits as known open until then. Section 5.1 lists the further steps if the prototype falls short |
| Q402's reverse recovery, which the model leaves out, raises the rectifier's peak voltage: by hand 109–113 V at 28 V and about 112–116 V at 29.4 V, against 120 V (simulated without it: 105 V and 108.5 V) | Measured on the bench with the drawn dead times, at 28 V and full load. The snubber (68 Ω, 680 pF) has spare pads to change |
| The circuit does not fit 50 × 110 mm | Found before layout: as drawn it does not fit (section 6; back 125%, front 222% with outer copper, and the barrier strip 51.29 mm of 50 mm). The owner chooses among the options in section 6 before layout. The larger Hammond case is the fallback |
| The LT3081 is less stable than its model | Loop parts are 0603 or larger, with spare pads, so they can be changed by hand |
| Switching noise reaches the output through T1 and T2 | Measured. The unfitted barrier capacitor and a place for a common-mode choke at the output allow changes |
| Two-sided assembly hides parts under the core or near its plate | No parts or test points within 2 mm of the core's outline on either side |
| A main part sells out before ordering | Alternatives above, and stock is checked again at steps 2 and 4 |
| At 5 V the firmware does not allow for the input path's drop. With R102 in the model, a 5 V 3 A source's load step leaves the output at 29.89 V for about 20 ms (limit 30 ± 0.05 V). With the whole input path (33.37 mΩ: fuse, reverse protection and R102, worst case hot) it falls to 29.42 V, and the long-cable case shuts the channel down. The input hold cuts the duty when VIN falls more than 5% under its 50 ms average; MID sags, and the output setting, kept 1.7 V below MID, follows it. With the cable, the low-input shutdown (4.3 V) trips on the VIN read from the switch node, about 0.16 V below the drawn VIN under load. No hardware limit is reached | The firmware plan makes the input hold, the low-input shutdown and the 5 V power budget count the input path. These three cases are its acceptance tests: `test_full_voltage_from_every_source[5-3-0.319-60]` (marked known open, strictly, until then), and the same case and `test_full_voltage_through_a_long_cable` with the whole input path. The LM74700 regulates its drop to up to 29 mV, so the real path may be worse than 33.37 mΩ suggests |

## 11. Changes to the spec

| Section | Change |
|---|---|
| 3.6 | With the isolated supply lost, the output stays below 1 V. A channel with no power draws up to about 45 mA from a 30 V battery |
| 5, 5.1, 5.3 | T1 is printed in the channel board. Its core, turns and expected values are now fixed |
| 5.2 | MID capacitance is 300 µF. The efficiency measurement excludes housekeeping |
| 5.4 | Housekeeping power target is 1.0 W, from 0.8 W. At the drawn board's loads it is about 1.13 W at the 10 V rail (section 4.5; known open) |
| 5.5 | Output polymer capacitor is 22 µF, 40 mΩ |
| 5.6 | GATE crosses through a digital isolator, with logic and an ordinary driver on the input side |
| 7, 8.1 | T1 and the channel board are one step. The separate pulse fixture is dropped |
| 9.1 | Parts go on both sides, using JLCPCB's standard service |
| 10, 11 | T1's layout is no longer open, and its risk row is updated |

## 12. Changes made while drawing the schematic

| Change | Why | Tested in |
|---|---|---|
| Reverse protection is an ideal diode, an LM74700-Q1 driving an N-channel MOSFET, instead of a P-channel MOSFET | At 4.5 V in, a P-channel MOSFET's gate gets at most 4.5 V. No P-channel part of 40 V or more in stock gives its on-resistance at 4 V or less, and the path may lose only 0.35 W at 2.6 A. The LM74700's pump drives the gate at least 8 V above its source from 3.2 V | `tests/test_hw_input.py`: `test_mosfet_gate_drive_at_4v5`, `test_ideal_diode_wiring_rating_and_gate_clamp`, `test_input_path_loses_at_most_0w35` |
| The suppressor is 30 V (SMCJ30CA) instead of 33 V | A 33 V part breaks down at up to 40.6 V, which was above the INA226's 40 V before any current flowed. The 30 V part holds 42.4 V at 15 A, below the 50 V capacitors | `tests/test_hw_input.py`: `test_suppressor_stands_off_the_highest_input`, `test_suppressor_clamp_at_a_credible_surge_stays_inside_every_rating` |
| A 100 mΩ resistor (R101) is in series with the 100 µF capacitor | Bench leads switched onto the input's capacitors rang them to nearly twice the supply. Before R101, 29.4 V through 1.5 µH, 20 mΩ leads put 47.1 V on the monitor's pins. With R101, the worst over 0.5–5 µH leads is 40.9 V, on VIN | `tests/test_hw_input_surge.py`; its heat in `tests/test_hw_input.py`: `test_damping_resistor_runs_below_60_percent_of_its_rating`; the flyback with it in `tests/test_power_stage.py` |
| The input monitor is an INA237 instead of an INA226 | With 5 µH, 20 mΩ leads its pins reach 40.7 V, above the INA226's 40 V. The INA237 has the same pins and takes 85 V. Its registers differ, so the firmware must use the INA237's | `tests/test_hw_input.py`: `test_monitor_measures_after_fuse_and_mosfet`; `tests/test_hw_input_surge.py` |
| T2 uses two of its three windings: 1–6 as the primary and 3–4 as the secondary. 2–5 is left unconnected | Pads of neighbouring windings are only 0.78 mm apart, below the 1.5 mm across the barrier. Leaving 2–5 empty gives 2.63 mm | `tests/test_hw_housekeeping.py`: `test_t2_windings`, `test_only_t2_crosses_the_barrier` |
| One secondary makes both raw rails: a diode bridge gives +9.3 V and a charge pump on each end of the winding gives −9.3 V | With 2–5 unused there is no centre tap. A pump on only one end would put DC through the winding. With one on each end the mean winding current stays within 11 µA | `tests/test_hw_housekeeping.py`: `test_secondary_is_a_bridge_with_a_pump_on_each_end`; `tests/test_hw_housekeeping_rails.py` |
| The oscillator is an LTC6900, set by one resistor, instead of a Schmitt-trigger RC oscillator | The SN74LVC1G14's thresholds at 3.3 V vary so much that an RC oscillator's frequency spreads ±24% before the R and C tolerances, against ±10% allowed. The LTC6900 with a 1% resistor gives 794–874 kHz at worst | `tests/test_hw_housekeeping.py`: `test_oscillator_is_850_khz_within_10_percent` |
| The housekeeping oscillator and its logic run from their own TPS70933 on 10 V (VCLK) instead of from 3V3P | If 3V3P fell while 10 V stayed up, the clock could stop with one driver output high and put DC across T2. VCLK holds its range down to 3.4 V on 10 V, where the driver stops anyway | `tests/test_hw_housekeeping.py`: `test_vclk_comes_from_its_own_regulator_on_10v`, `test_vclk_load_is_small` |
| The flip-flop's Q and /Q drive the driver's inputs straight, and a retriggerable monostable (SN74LVC1G123, 1.65 kΩ and 1 nF) on the enable path stops the driver if the clock stops | A clock that stopped in either state held one output high and would saturate T2. The first fix, a capacitor and Schmitt buffer in each input, cut pulses short at the low corner, and the two inputs' tolerances made the halves unequal: the secondary then carried 79 mA DC. Now each half cycle is one clock period. The monostable's shortest window, 1.53 µs, outlasts the longest clock period, 1.26 µs, by 20%, so it never acts while the clock runs. The datasheet does not guarantee tw at 1 nF and gives no minimum Cext or note on accuracy, so the window comes from an assumed model (Figure 5-6's typical figure, with margin); on the bench, measure tw, with R602 as its trim. Its longest, 2.28 µs, keeps a stop inside T2's whole rating, and a restart straight after it too. Running, starting and commanded stops keep T2's flux inside 0.6 of its rating less the delays' spread, 14.91 µVs; a clock that stops is a fault, held inside 25.2 µVs less the spread, 24.99 µVs. With the worst 20 ns spread the start, while the rails charge, is held to 24.99 µVs too, and the settled flux to 14.91 µVs (section 4.5) | `tests/test_hw_housekeeping.py`: `test_one_flip_flop_drives_both_inputs_straight`, `test_detector_never_cuts_a_pulse_while_the_clock_runs`, `test_a_stopped_clock_stops_the_bridge_inside_t2s_rating`; `tests/test_hw_housekeeping_rails.py`: `test_unequal_half_cycles_keep_t2_inside_its_rating`, `test_winding_carries_no_dc`; `tests/test_hw_housekeeping_events.py`: `test_t2_stays_inside_its_volt_seconds`, `test_a_stopped_bridge_leaves_both_outputs_low` |
| The driver's enable comes from a second flip-flop, clocked on the clock's fall, with the monostable on its preset, a TPS3809 supervisor clearing the monostable, and a 3 kΩ pull-down, instead of a transistor from HK_OFF | Stops and starts now land halfway through a half cycle, where T2's flux is near zero. The supervisor holds the driver off until VCLK has been good for 120 ms. The pull-down holds it off whenever the logic is unpowered | `tests/test_hw_housekeeping.py`: `test_en_changes_only_halfway_through_a_half_cycle`, `test_en_is_low_whenever_the_logic_is_off`, `test_supervisor_holds_en_low_until_vclk_is_good`; `tests/test_hw_housekeeping_events.py`: `test_power_up_keeps_the_bridge_stopped_until_the_supervisor_lets_it_go`, `test_rails_recover` |
| 3.9 Ω (R617) is in series with T2's blocking capacitor. Each start still drives more than the driver's 0.3 A continuous rating: an accepted exception, not something the datasheet allows | From empty, without R617, each driver output reached 2.8 A at the start. 3.9 Ω is the largest E12 value that keeps both raw rails at 7.5 V or more at the low corner with R617 at its largest (1% and ±200 ppm/K, 3.99 Ω), because the rectifier's gate driver runs from +9.3 V (a ruling of the review); simulated, 7.59 V at the design's loads. At the board's summed loads +9.3 V falls to 7.44 V (known open, the last row). With it the start carries 0.79 A RMS over its first 0.3 ms, peaks at 1.35 A (the driver's 5 A peak rating is met; its 0.3 A continuous rating is not, which is the accepted exception), and its RMS over one bridge period stays above 0.3 A for 0.37 ms, at the high corner. That puts at most 1.8 mJ in the driver, about 3.6 K in its die (section 4.5 gives the sum). R617 takes at most 0.83 mJ, about 2.5 W for 0.3 ms; its 5 s overload of 2.5 times its rated voltage is 1.5 W, 7.6 J (Yageo RC_L V.12, p. 9). Running it dissipates at most 0.045 W of its 0.25 W. The capacitor's ring with T2 is damped, so a stop leaves no charge for the next start. On the bench: measure the driver's current and temperature at start, the outputs' overshoot and undershoot, whose length below −2 V must stay under 200 ns, the two half cycles' widths (within 20 ns of each other), and the monostable's tw (R602 is its trim). A soft start is the cure if the exception is not accepted | `tests/test_hw_housekeeping_rails.py`: `test_start_stays_inside_the_accepted_exception` (a guard on the exception; it fails with R617 shorted), `test_raw_rails_stay_inside_what_the_regulators_need`, `test_driver_current_stays_inside_its_ratings`, `test_series_resistor_runs_inside_its_rating`; `tests/test_hw_housekeeping_events.py`: `test_driver_current_stays_inside_its_pulsed_rating`, `test_stop_leaves_no_charge_to_restart_with` |
| The Nucleo needs four changes by hand before it is fitted: remove HW1, close SB8 and SB11, and open SB4 | The primary needs 18 signal pins, and the Nucleo-32 header has only 14 free as delivered. `hardware/channel/pins.md` lists the changes | `tests/test_hw_pins.py`: `test_primary_pins_on_free_nucleo_header_pins` |
| The bleed is two 27 Ω CRGP2512 parts in series, 54 Ω, instead of one 47 Ω part. Its limiter's timer is charged through a low-leakage switch (TMUX1101) only while the bleed is driven, and discharged through 30 MΩ (three 10 MΩ parts), so it counts the bleed's real on-time, not the request's average. The request reaches the gate only through a low-pass and a comparator with hysteresis, which also drives the switch | The old timer followed the request's average, so a fast request below its threshold, such as 4 ms in every 50 ms, kept one 47 Ω part at 2.197 W, above its 2 W rating, and its pulses were outside the datasheet's repeated-pulse curve. With 54 Ω each part takes 11.9 W at 35.5 V; the limiter bounds the on-time to 2.7% on average and to 0.49 s in any 10 s, inside the repeated-pulse curve's 12.7 W at 0.5 s. Driving the switch from the gate node was not enough: a request at 2 MHz held the gate between the MOSFET's threshold and the switch's, so the bleed conducted with nothing counted (22% and 25% duty: 10 ms conducted, 0 counted; 10.4 W in each part at 25%). With the low-pass and hysteresis the gate is never left half on; the bleed conducts at most 2 µs longer than counted each time it is driven, and each drive lasts 61 µs or more. The margin on that curve matters more than keeping 47 Ω, whose exact value is not critical. A MOSFET switch leaks up to 80 nA (2N7002, at 60 V), which through 30 MΩ would shorten the pulse below 150 ms; the TMUX1101 leaks 0.2 nA at most to 85 °C and 0.9 nA to 125 °C (3.3 V table). The rest after a pulse is now 13 s or more | `tests/test_hw_flyback.py`: `test_values_are_those_of_section_4_3`, `test_bleed_parts_take_the_longest_pulse_at_the_highest_mid`; `tests/test_hw_flyback_bleed.py`: every test, including `test_a_fast_request_never_leaves_the_bleed_half_on_or_uncounted`, `test_a_steady_level_keeps_the_bleed_within_its_ratings`, `test_a_slow_ramp_keeps_the_bleed_within_its_ratings`, `test_a_modulated_request_keeps_the_bleed_within_its_ratings`, `test_the_reviews_case_keeps_the_bleed_within_its_ratings`, `test_the_fastest_re_request_keeps_the_bleed_within_its_ratings`; with 54 Ω in `simulation/models/power.inc`: `tests/test_mid_loop.py`, `tests/test_channel.py`, `tests/test_faults.py`, `tests/test_parallel.py`, `tests/test_power_stage.py` |
| The flyback's efficiency is read from the drawn VIN net to MID, and the input sheet's loss has its own limit of 0.35 W. L101, R102 (10 mΩ) and C117 are in `simulation/models/power.inc`; C117 is taken at 1.97 µF, the capacitance left at 29.4 V on Samsung CL31B475KBHNNN's curve, because FH publishes none for the fitted part | The 90% and 91.5% limits were set on a model with no input-sheet parts, and section 5.1 counts the input sheet's loss separately. With R102 in the model, measuring from the source charged that loss twice: 89.91% at 20 V. Read at VIN, the flyback stage gives 90.09% at 20 V and 91.70% at 28 V; the input sheet loses 0.31 W at 20 V (L101 and R102 0.10 W, fuse 0.13 W, ideal diode 0.08 W) and 0.17 W at 28 V. C117's value moves no result: 2.87 µF, its figure at 20 V, gives the same to within 1e-6 | `tests/test_power_stage.py`: `test_full_load_ripple_and_efficiency`; with R102 and C117 in `simulation/models/power.inc`: `tests/test_channel.py`, `tests/test_parallel.py`, `tests/test_faults.py`, `tests/test_mid_loop.py` |
| `test_full_voltage_from_every_source[5-3-0.319-60]` is marked xfail (strict) and shown as Open on the results page | With R102 in the model the output reads 29.89 V 10–12 ms after the load step, against 30 ± 0.05 V (29.99 V without R102). MID had settled at 32.00 V by 49 ms, before the step at 60 ms. The firmware's input hold then holds MID at 31.59 V, and the output setting follows it down. With the whole input path (33.37 mΩ) the case reads 29.42 V and the long-cable case shuts down on the low-input check. This is a control-law matter for the firmware plan (section 10); nothing on the schematic changes | `tests/test_channel.py`: `test_full_voltage_from_every_source[5-3-0.319-60]` (xfail, strict); `tests/test_report.py`: `test_known_open_case_shows_its_value_and_reads_open`, `test_expected_failure_not_listed_by_name_is_a_failure`, `test_page_marks_the_known_case_open_with_its_note` |
| The 9 A trip is held to 7.5–10.3 A at worst at 1.61 A/µs (29.4 V into 18.3 µH), and to 10.3 A or less at 5 A/µs, instead of the plan's estimate of 8.3–9.7 A (Rulings AM and AR). The circuit is unchanged: a TLV3201 straight on R401, with about 30 ns of filtering. Its threshold is 85 mV, not the 90 mV of the first design (Ruling AN) | The TLV3201's offset with its common-mode term (±6.5 mV) is ±7.6% of 85 mV, and its delay spreads by 90 ns. With the drawn delays (130.7 ns from the comparator to the driver's output at worst) 90 mV would end the gate drive at 10.55 A at 5 A/µs, 0.25 A over the window's upper end. Without a preamplifier, 8.3–9.7 A cannot be met (Ruling AM). The new limits come from normal use and from T1. Normal use stops a single pulse at 6.8 A, and 7.5 A is 10% above that. The highest primary current simulated in normal running is 6.99 A, at the 20 V full-load step. T1 reaches 0.32 T at about 11.4 A with 22 µH, and 10.3 A is 10% below that. R401's own inductance, 1 nH, adds L di/dt to the sensed voltage, so the low end takes it and the high end does not (Ruling AR): 0.16 A earlier at 1.61 A/µs, 0.49 A at 5 A/µs. 5 A/µs comes only as T1 saturates, where an earlier trip is the safe side, so there the low end is reported, not limited. At worst: 7.64–9.63 A at 1.61 A/µs and 7.44–10.07 A at 5 A/µs, with the comparator's hysteresis (1.2 mV, typical only) taken as none at the low end. With the test jumper (limits 11.5–14.04 A and 11.5–14.5 A; 11.5 A passes T1's 0.32 T point at the largest inductance): 11.80–13.94 A and 11.61–14.38 A. An OPA837 ×10 preamplifier would narrow the window to about 8.5–9.5 A, at the cost of an amplifier and a clamp in the protection path | `tests/test_hw_trips_input.py`: `test_9a_trip_sums_are_inside_the_window`, `test_9a_trip_at_the_worst_case`, `test_13a_trip_sums_are_inside_the_window`, `test_13a_trip_with_the_test_jumper` |
| The 9 A trip is measured from R401's own return: the trips' reference senses its ground (GND_S) on ISENSE_RTN, its output capacitor returns there, and ISENSE_RTN meets GNDP on the trips sheet only through 10 Ω (R301), instead of a 0 Ω link at the comparator. ISENSE and ISENSE_RTN run as a pair of tracks from R401's sense pads, 50 mΩ each at most | With the link at the comparator, any difference between GNDP at R401 and at the comparator added straight to the 85 mV: 1 mV is 0.1 A. The reference's output is 2.5 V above its ground, so even with the link moved, the threshold divider passed 3.4% of that difference. Now 50 mV of difference, steady or as a step, moves the trip by 0.027 A at most. With the ISENSE_RTN track open the trip is 0.024 A later and stays inside 7.5–10.3 A. A link at R401 would make an open track stop the trip altogether | `tests/test_hw_trips_input.py`: `test_9a_trip_does_not_move_with_gndp_between_r401_and_u302`, `test_9a_trip_with_the_isense_rtn_track_open`, `test_peak_comparator_reads_isense_against_its_own_return`, and with −50 mV of offset, steady or as a step at the worst time, `test_on_time_limit` (4.304 µs at least against 4.3 µs) and `test_9a_trip_acts_no_sooner_than_150_ns_after_the_gate_rises` (154.0 ns against 150 ns) |
| TX_P reaches the Nucleo through an SN74LVC1G11 on 3V3P (U503, inputs joined), not straight from the isolator | The Nucleo's loader holds a pull-up on TX_P. With 3V3P off and the Nucleo on its own USB, that pull-up held the isolator's output above its absolute maximum and fed 3V3P through its clamp. U503's output has Ioff. With every controller pin on the `trips_input` and `link` sheets high, 221 µA can reach 3V3P, and R317 holds it at 0.49 V | `tests/test_hw_trips_input.py`: `test_controller_pins_cannot_power_3v3p`; `tests/test_hw_link.py`: `test_controller_pins_reach_only_parts_that_take_them_unpowered` |
| C319 and C320, 10 µF 50 V X5R (1210) from 3V3P to GNDP beside the supervisor U314 (Ruling AP) | The TPS3809 gives its power-up reset only for a supply rising at 15 µs/V or slower (SLVS228D p. 6, note 1). With 10V up, the TPS70933 restarts at up to 500 mA, and the least capacitance on 3V3P was 2.53 µF: 5.1 µs/V. The least is now 9.08 µF (each part less 10%, its DC bias and 15% for temperature), 18.2 µs/V. The most, 29.3 µF, is inside the 1.5–47 µF the TPS70933 is stable with (SBVS186H p. 14). With 10V up it then charges 3V3P in 0.19–0.48 ms, which may set its start-up instead of its 600 µs tSTR, and takes 97 µC from 10V's capacitors, a dip of about 1.7 V. From 10V's own start it draws about 62 mA while 10V soft-starts | `tests/test_hw_trips_input.py`: `test_3v3p_rises_no_faster_than_the_supervisor_is_given_for`, `test_run_latch_is_cleared_after_3v3p_rises` (49.5 µs, 10 ms and 1 s inside the datasheets; 17 µs and 1 µs as margin cases beyond them) |
| C321, not fitted, from the trips' reference output (VREF_P) to GNDP beside U301, the same part as C302 (Ruling AQ) | C302 returns to ISENSE_RTN, and U301's ground sense is there too. The datasheet gives no limit for its sense pin against its current pin, so the bench checks the output for ringing with C302 as fitted, and the 9 A threshold with a ground offset. C321 is a place to move C302 to | `tests/test_hw_trips_input.py`: `test_reference_is_its_own_and_decoupled` |
| The isolated side's level trips use an LM2901AV-Q1 (LM2901AVQDRQ1) instead of an LM339 | The comparator's offset is multiplied by 14 at MID and OUT, so it must be 5 mV or less over temperature. The LM339 gives 15 mV, the LM339B 5.5 mV, and the LM339A's 4 mV holds only from 0 to 70 °C (SLCS006Z). The LM2901AV gives 4 mV from −40 to 125 °C with the same pins. Its datasheet gives the offset at 0 V common mode only, with no CMRR figure, and its response time as typical only (1.3 µs); the trips are taken at 2.5 V with the same 4 mV, and the bench checks both. JLCPCB held 117 on 2026-12-21 (C2878677); the TSSOP LM2901AVQPWRQ1 (C133810) is the other source, on another land | `tests/test_hw_trips_output.py`: `test_comparator_is_the_a_grade_lm2901`, `test_fixed_trip_sums_are_inside_the_limits`, `test_fixed_trips_at_the_worst_case`, `test_adjustable_trip_sums_are_inside_the_limits`, `test_adjustable_trip_at_the_worst_case`, `test_each_trip_acts_within_5us` |
| The fourth comparator trips the latch when +9V3 falls under about 6.2 V | It was spare. The comparators' common-mode range closes at 2 V under their supply, so below about 4.5 V they could no longer see VREF_T; setting the latch first keeps a sagging +9V3 from hiding a fault | `tests/test_hw_trips_output.py`: `test_fixed_trips_are_wired`, `test_a_supply_sag_sets_the_latch` |
| The interlock's dead times are 267–476 ns after the gate and 74–182 ns before it, at worst, instead of the firmware's 50 ns | At least 100 ns at the primary MOSFET both ways, with the link at 40–90 ns, needs 228 ns and 53 ns at the RECT_DRV side, and timers to half of 3V3 spread by their parts. The first of these includes the rectifier's own 48–124 ns delay (the next row). The rectifier's body diode carries for the difference. At the MOSFETs the dead times are 272 ns after the gate and 211 ns before it with typical delays, and up to 455 and 306 ns; the flyback stage then reads 89.7% at 20 V and 91.4% at 28 V (89.5% and 91.1% at worst), against 90.1% and 91.7% with 50 ns and the limits of 90% and 91.5%. Known open for the owner (Ruling AS, section 10). The firmware can send its own dead times longer to match. `tests/test_trips.py`'s drawn case therefore sends the rectifier command at 3.9–5.8 µs instead of 3.6–5.9 µs | `tests/test_hw_trips_output.py`: `test_interlock_sums_allow_for_the_link`, `test_interlock_keeps_100ns_between_the_gate_and_the_rectifier`; `tests/test_trips.py` (drawn) |
| RECT_DRV waits 48–124 ns after the rectifier's request (an RC and a Schmitt buffer, with a TMUX1102 emptying the RC while there is no request), and the rectifier's hold and on-time ramp start from the request and the delayed request, not from RECT_DRV | The gate has priority, but a gate command can rise while a rectifier request is on its way: too late for the rectifier's hold to have stopped the gate and too early for the gate command to have stopped the request. In simulation a 5 ns rectifier command 10 ns before the gate's left 63 ns between them. The longest request such a race can leave is 33 ns with every delay at its most; RECT_DRV needs the request to have lasted longer, so the rectifier never sees one. Through the RC's resistor alone the capacitor took over 100 ns to run down after a long request, and a request again 90–120 ns later, with the gate's just after, drove the rectifier at once and left the gate 48 ns behind it (review of task 13); the switch empties it within 25 ns, before the gate can follow a new request. The rectifier's on-time is 48–124 ns shorter for it | `tests/test_hw_trips_output.py`: `test_rectifier_delay_outlasts_any_race`, `test_rectifier_delay_starts_from_empty`, `test_interlock_keeps_100ns_between_the_gate_and_the_rectifier`, `test_interlock_holds_for_requests_again`, `test_gate_and_rectifier_logic` |
| KILL is made from MID through 39 kΩ with a 10 V Zener and held low by two BSS138 in series, one switched by TRIP_OK and one by +5V | Section 4.4 asked for KILL from MID, held off. Two switches in series let either a set latch, a missing 3V3 (TRIP_OK then held low by 100 kΩ) or a missing +5V release it, with MID from 3 V up. For 3V3 this holds only once it is below about 0.15 V at Q702's gate; the ADC's clamps hold a lost 3V3 at 1.44 V while MID and OUT are up (Ruling BC, known open, below) | `tests/test_hw_trips_output.py`: `test_kill_is_made_from_mid_and_held_off`, `test_kill_is_high_while_a_logic_supply_is_missing`, `test_kill_is_low_while_running_and_clamped_when_high` |
| TRIP_PWM runs at 20 kHz and the threshold filter is two 470 µs RC stages; THR, which the channel controller reads, has its own 100 kΩ and 100 nF from the same gate | The section did not set them. 20 kHz and 470 µs + 470 µs keep the ripple at the comparator to 1.1 mV p-p (16 mV at the output) and a lost TRIP_PWM still trips within 1.2 ms. A separate branch keeps PB0's leakage out of the comparator's input. The primary controller's firmware must send 20 kHz | `tests/test_hw_trips_output.py`: `test_adjustable_trip_at_the_worst_case`; `tests/test_trips.py`: `test_lost_threshold_signal_trips` (drawn) |
| In `linear.inc`, the output clamp's PNP (Qvl) has 22 kΩ in its collector, and the current loop's zero resistor is 499 Ω instead of 500 Ω | With a battery holding OUT at 30 V and the amplifiers' supply at its floor (4.7 V then, 7.2 V since the next row), the PNP's gain would push tens of mA into the voltage amplifier's +IN, whose limit is 10 mA (LTC2057 2057f p. 2), and into the DAC. 22 kΩ holds it near 1.1 mA; in normal use the clamp carries microamps, so its 22 kΩ drop does not matter. 499 Ω is the E96 value | `tests/test_linear.py`, all cases |
| `linear.inc`'s amplifier supply is MID or +9V3, whichever is higher, each through a Schottky, with a floor of 7.2 V instead of 4.7 V. On the sheet it is VAMP, from MID_F through D807 and from +9V3 through D808 (BAT46WJ) | The sense switch needs 4.5 V at least (TMUX7219, SCDS407F p. 5); +5V less a Schottky left 4.52 V. And a Schottky from +5V leaks up to 44 µA at 60 °C (BAT46WJ p. 4), which through trips_output's 110 kΩ would hold a lost +5V up, the rail KILL reads. +9V3 is 7.5–10.2 V; less 0.35 V at 10 mA it gives 7.2 V. VAMP takes up to 5.8 mA (2057f p. 6, to 125 °C) from +9V3 while MID_F is under about 9 V | `tests/test_hw_linear.py`: `test_amplifier_supply`, `test_plus_5v_meets_nothing_that_could_hold_it_up`; `tests/test_linear.py`, all cases |
| Q802, a second BSP129 from SET to COM with its gate on −5V, and D809 (BAT46WJ) from −5V to COM | KILL rises when 3V3 or +5V is missing, not when only −5V is. Then the 8 mA sink stops, and the amplifiers, still powered, have only their output stages to hold SET. Q802 holds SET once −5V passes its threshold (−2.1 to −1.0 V). D809 holds a lost −5V at 0.35 V at most, which the amplifiers' 5.8 mA would otherwise lift. With only −5V lost the DACs keep their setting, as −5V feeds nothing else on this sheet; OUT then peaks at 0.38 V, with −5V falling through its own 10 µF (C616) and 1 kΩ or 100 kΩ of other load. With every rail lost and no KILL, the DACs at full scale and −5V falling through C616, the amplifiers still drive SET up and OUT reaches 29 V before Q802 takes SET back down, so KILL remains what holds SET | `tests/test_hw_linear.py`: `test_set_is_held_down_by_a_depletion_mosfet_while_minus_5v_is_missing`, `test_output_stays_below_1v_with_rails_lost`; `tests/test_linear.py` (drawn): `test_kill_transistor_is_what_holds_set_when_the_rails_are_lost` |
| The voltage sense switch is a TMUX7219 on VAMP and COM, with SENSE_SEL held low by 100 kΩ, instead of a low-voltage switch | The divider taps reach 5.0 V at 33 V, and a switch on +5V would be fed through its ESD diodes by them whenever +5V is lost, holding it up. VAMP is there whenever MID_F or +9V3 is. The 100 kΩ keeps the after-ballast divider in use when the controller is blank | `tests/test_hw_linear.py`: `test_sense_dividers_and_switch`, `test_imon_temp_and_sense_sel` |
| R840, 10 kΩ, from DAC_I to the current amplifier's +IN (ISET), as R820 already is for DAC_V | When −5V is lost or the amplifiers are unpowered, +IN can sit outside the supplies; 10 kΩ keeps the current from the DAC into it far under the LTC2057's 10 mA (2057f p. 2) | `tests/test_hw_linear.py`: `test_amplifiers_are_wired_as_linear_inc` |
| R806, 100 Ω from the ballast's output (OUT_B) to OUT_SENSE | If the OUT_SENSE track to the socket opens, the divider would see nothing and the loop would drive the output up. With R806 the divider's 0.5 mA sets the output 50 mV high instead | `tests/test_hw_linear.py`: `test_out_sense_falls_back_to_the_board_if_its_track_opens` |
| The output's return is its own port, OUT_RTN, joined to COM through R805; an unfitted common-mode choke (L801, DLW5BTM102) sits across OUT and OUT_RTN, bridged by R804 and R805 (0 Ω, 1206, 2 A). The output sheet must use OUT_RTN | Section 4.6 asked for a choke position bypassed by 0 Ω links. The return must pass through the choke's second winding, so it cannot be COM itself | `tests/test_hw_linear.py`: `test_common_mode_choke_place_is_bypassed` |
| R802, the 1.5 kΩ between the LT3081's SET pin and SET, is a 2512 of 1 W, and Q801 (KILL's BSS138BK) pulls SET down after it | With 30 V held on OUT by a battery, the LT3081's SET clamp (3081fc p. 4, note 6) passes (30 − 0.6) / 1.9 kΩ = 15.5 mA through R802 while SET is held: 0.36 W | `tests/test_hw_linear.py`: `test_kill_pulls_set_down_after_the_1k5`, `test_set_pin_resistor_takes_a_battery_on_the_output` |
| Each loop resistor and capacitor has an unfitted twin of the same size between the same nets | Spare pad pairs for tuning the loops on the bench | `tests/test_hw_linear.py`: `test_loop_parts_are_0603_or_larger_with_an_empty_pad_pair_beside` |
| In `hardware/lib/models.inc`, the BSP129's overdrive is written out in its channel current and the TMUX7219's switch conditions are smooth steps | A node for the overdrive and hard switch conditions made ngspice's matrix singular in the drawn circuit's current-limit and light-load cases. The results are unchanged | `tests/test_linear.py` (drawn): `test_current_limit_is_stable`, `test_light_load_does_not_hunt` |
| The fail-safe load's source resistor (R808, and `linear.inc`'s Rfs) is 91 Ω 1% in 1206 instead of 56 Ω, and Q803 (BSP129) needs 6 cm² of copper on its tab (OUT_B), a layout requirement noted on the sheet | A battery or source holding 33 V on the output while −5V is lost is a steady state. The BSP129's IDSS has no maximum (Rev 1.42 p. 2), so the current is bounded only by (gate − VGS(th)) / R: D809 lifts the gate to 0.35 V, VGS(th) is −2.1 V at 25 °C and moves −3.6 mV/K (fig. 10, p. 6). At 55 °C ambient (the case 30 K over a 25 °C room) with 6 cm² (70 K/W, p. 2), 56 Ω gave 53 mA, 1.6 W and Tj 167 °C, over the 150 °C maximum. 91 Ω (90.1 Ω at −1%) gives 31 mA, 0.94 W and Tj 121 °C, 29 K under it; on a minimal footprint it would be 169 °C. R808 takes 87 mW of 0.25 W. At the weak end (VGS(th) −1.0 V at 25 °C, −0.91 V at 0 °C; RDS(on) at VGS 0 at most 18–24 Ω over 0–55 °C, fig. 9; square law with K from RDS(on), below IDSS's 50 mA), with R808 at +1% and the LT3081's 5 mA, OUT is at most 0.72 V. From 30 V the output falls to 1 V in 37–62 ms after every rail is lost (simulated, typical K). At the pessimistic weak end Q803 draws 5.3–6.0 mA over 0–55 °C, and the LT3081's 5 mA still flows to the output from a charged MID, so the two 66 kΩ sense dividers do most of the work: from 30 V to 1 V takes 0.65–1.3 s with the output's most capacitance (31.6 µF) and 0.4–0.8 s with its least (19.6 µF), after which OUT settles at 0.72 V at most (a hand sum, square law). The change touches the model only while −5V is lost; in every other case the fail-safe MOSFET is off | `tests/test_hw_linear.py`: `test_fail_safe_load_at_its_strongest_stays_inside_q803s_ratings`, `test_fail_safe_load_at_its_weakest_holds_out_under_1v`, `test_q803s_copper_is_on_the_sheet`, `test_output_stays_below_1v_with_rails_lost`, `test_every_value_of_linear_inc_is_drawn_between_the_same_nets`; `tests/test_linear.py`: the lost-rails cases (both fixtures) |
| `SDA` and `SCL` are pulled up on the primary sheet, 4.7 kΩ each to the Nucleo's own 3.3 V (CN3-14), instead of R103 and R104 to 3V3P on the input sheet (Ruling AW) | With the board unpowered and the Nucleo on its USB, pull-ups to 3V3P would carry the bus's high level into 3V3P. The INA237's SDA and SCL take −0.3 to 6 V whatever its supply is, and 5 mA at most (SBOSA20A p. 3): 3.6 V through 4.7 kΩ is 0.77 mA | `tests/test_hw_input.py`: `test_i2c_is_pulled_up_on_the_primary_sheet_only`; `tests/test_hw_primary.py`: `test_i2c_is_pulled_up_to_the_nucleos_own_3v3` |
| The DAC80502 and the REF5025 run from their own rail, VDAC, 5.21–5.35 V from a TLV76701 on +9V3 (U905, 56 kΩ over 10 kΩ, 0.1%), instead of from +5V | With an external 2.5 V reference and gain 2, the DAC needs VDD at least twice VREFIO, 5.0025 V (SBAS793A p. 4), and its output must reach 4.55 V within 0.3 V of VDD. +5V is 4.83–5.17 V. On +9V3 the DAC and its reference also do not depend on −5V, and they keep their setting while +5V decays | `tests/test_hw_control.py`: `test_dac_rail_holds_vrefio_under_half_vdd`, `test_dac_and_reference_do_not_need_minus_5v` |
| Q901, a BSP129 with its gate on −9V3, shorts DAC_V to COM while the rails are down | A battery holding OUT at 33 V with the channel off pushes about 1 mA into DAC_V through the linear sheet's clamp. The unpowered DAC's VOUTA takes at most VDD + 0.3 V (SBAS793A p. 4). Q901 holds DAC_V under 40 mV, and is off once −9V3 is below −7.5 V | `tests/test_hw_control.py`: `test_dac_v_is_shunted_while_the_rails_are_lost` |
| The STM32's fast inputs (MID, OUT, VSW) each have a BAT54S to COM and 3V3, and R913 (1 kΩ) bleeds 3V3 to COM. OUT's divider is 47.5 kΩ over 4.53 kΩ (4.14 kΩ source, read at 92.5 cycles) | With 3V3 at 0, the clamps feed 3V3 from the dividers. A battery on OUT then lifts 3V3 to 0.55 V; with MID's capacitors still at 35 V as well, to 1.33 V, under BOR0's 1.60 V, so the STM32 stays in reset (each clamp taken at 0.15 V, hot and at low current) | `tests/test_hw_control.py`: `test_3v3_is_not_lifted_by_the_clamps`, `test_adc_inputs_are_clamped_inside_their_ratings` |
| VSW's divider is scaled for 84 V: MID at 35 V plus 29.4 V in through T1's 10:6, read while the switch is on | The brief's "VSW from 29.4 V in" read as the drain while the switch conducts. Its 120 V ringing peak passes 2.8 mA into the clamp through 42 kΩ | `tests/test_hw_control.py`: `test_fast_inputs_reach_80_to_95_percent_of_full_scale` |
| The AD7124-4 reads OUT_SENSE, the output at the sockets, through 300 kΩ over 10 kΩ (0.1%, 10 ppm/K); +5V and −5V through dividers on AIN4 and AIN5, −5V from VREF and clamped (Ruling R) | OUT_SENSE is the voltage the user sees. 33 V gives at most 1.07 V, inside ±1.25 V at gain 2. A lost −5V held at +0.35 V by D809 reads 1.96 V and pushes 54 µA through D809 | `tests/test_hw_control.py`: `test_adc_inputs_are_inside_its_limits_at_33v_and_2a`, `test_supply_loads` |
| The Nucleo's VIN comes from 10V through a BAS116 (D201), and FAN's pull-up (R209, 10 kΩ) from 3V3P through another (D206), so the fan runs without the Nucleo; FAN_TEMP is pulled up to the Nucleo's own 3.3 V | A Schottky leaks up to 150 µA (PMEG6020ER at 25 °C); the BAS116 at most 80 nA at 150 °C. With the board unpowered and the Nucleo on its USB, 10V rises 2.4 mV at most and 3V3P 0.54 V at most with every Nucleo pin high at 3.6 V | `tests/test_hw_primary.py`: `test_nucleo_runs_from_10v_through_a_low_leakage_diode`, `test_fan_runs_unless_the_nucleo_turns_it_off`, `test_3v3p_and_10v_are_not_lifted_by_a_nucleo_on_its_usb` |
| A TMP709 (U202) on 3V3P, set to 60.5 °C (57.5–63.5 °C, 10 °C hysteresis), gives FAN_TEMP; only the Nucleo reads it | The fan already runs whenever the Nucleo is not there to stop it, so the thermostat need not drive the gate; firmware turns the fan on when FAN_TEMP falls | `tests/test_hw_primary.py`: `test_thermostat_is_read_by_the_nucleo` |
| IMON reaches PB15 through 100 kΩ into 10 nF (IMON_RC), clamped there by two BAS116s to COM and VREF, then 10 kΩ to the pin; the AD7124's branch is 100 kΩ into 100 nF. Both were 10 kΩ, and IMON's clamp a BAT54S (review round 1) | IMON is the current loop's feedback node, Rimon = 1 kΩ in `linear.inc`. The 10 kΩ branches pulled its impedance to 0.831 of Rimon with 3.3° of phase above their corners; the 100 kΩ ones hold it within 0.980 and 0.36° at any frequency, with `linear.inc` unchanged. The BAT54S's leakage has no hot maximum; the BAS116s give 80 nA at 150 °C, and all leakage into Rimon is 0.32 mV, 1.6 mA of output current. PB15 stays under 3.45 V; 10 kΩ keeps a PB15 set high from driving the clamp into VREF | `tests/test_hw_control.py`: `test_imon_feedback_node_is_not_loaded`, `test_a_pin_set_wrongly_harms_nothing` |
| Every STM32 pin that meets another part's output or an analog node does so through a resistor: REG_TEMP 22 kΩ, BOARD_TEMP and VREF 10 kΩ, RX, TRIPPED, BOOT0 and SPI_MISO (the AD7124's DOUT, now ADC_DOUT) 1 kΩ, with 100 kΩ holding BOOT0 low at the pin (review round 1) | Design section 1: no firmware state may damage the board, and firmware may set any pin as an output. Set high or low, a pin now drives at most 3.43 mA into a logic output, lifts the LT3081's TEMP pin to 0.61 V, and to 0.67 V with the AD7124 driving AIN2 high as well once R925 is 100 kΩ (inside 80% of OUT + 1 V; it was 1.05 V with 10 kΩ, task 16), and moves VREF by 12.7 ppm at most. The slow channels are read at 640.5 cycles, whose 33 kΩ limit the 22 kΩ meets | `tests/test_hw_control.py`: `test_firmware_cannot_set_a_pin_against_another_part`, `test_a_pin_set_wrongly_harms_nothing`, `test_series_resistors_keep_the_readings` |
| The ST-LINK header follows UM1075 Table 5 for the ST-LINK/V2-ISOL: grounds on 3, 5, 12, 18 and 20 only, pins 4, 6, 8, 10, 11, 13, 14, 16, 17 and 19 open (review round 1) | Pins 10 and 14 are the ISOL's SWIM lines; grounding them, as Table 4's even pins were, would short them | `tests/test_hw_bench.py`: `test_debug_header_fits_an_st_link` |
| The load step's gate comes from an SN74LV1T34 on +5V (U1001, 4.73 V at least), with 1 MΩ holding the gate at COM, instead of from LOAD_STEP through 100 Ω (review round 1) | The NTMFS5C628NL's on-resistance is specified at VGS 4.5 V at the least; 3V3 gives 3.25 V. LOAD_STEP's 100 kΩ pull-down keeps the driver's output low with the controller blank, in reset or unpowered, and the 1 MΩ keeps the gate low with +5V gone. R1001, from the driver to the gate, is 220 Ω (final review; it was 100 Ω): the gate's charge then draws 16.5–23.9 mA at its peak, inside the SN74LV1T34's 25 mA continuous output current (SCLS743E p. 5); with 100 Ω it was up to 52.6 mA | `tests/test_hw_bench.py`: `test_load_step_is_off_by_default` |
| The fan's MOSFET is an AO3416 instead of an AO3400A (review round 1) | Without the Nucleo the gate gets 2.08 V at least. The AO3400A's on-resistance is specified only from 2.5 V; the AO3416's from 1.8 V (34 mΩ), and its 20 V takes the fan's 10.8 V | `tests/test_hw_primary.py`: `test_fan_runs_unless_the_nucleo_turns_it_off` |
| BUTTON_N comes from a Schmitt buffer (U203, SN74LVC3G17 on 3V3P) through 200 Ω; the button's 1 kΩ and 100 nF now sit on BUTTON_RC, with its own 100 kΩ pull-up (review round 1) | The RC's 10 ms edge reached U313, an SN74LVC1G11 that takes 10 ns/V at most. The buffer gives 9.9 ns/V at worst into 50 pF, at U313 and at the Nucleo's PA1, and the release is still seen 5.1–11.5 ms after the contacts open. The 200 Ω keeps PA1, if set as an output, to 18.3 mA against the buffer, inside its 20 mA | `tests/test_hw_primary.py`: `test_button_is_debounced_to_button_n`, `test_3v3p_and_10v_are_not_lifted_by_a_nucleo_on_its_usb` |
| R431, 2.2 kΩ from +5V to COM on the flyback sheet (task 16 review) | With +5V lost and 3V3 up, the clamps of U404 (the bleed's comparator, on +5V) pass about 38 µA into +5V from BLEED_REF and the request, and held it at 0.67 V. Q703 then stays on and KILL does not rise. Q703 may sink 12.4 µA at most (KILL from MID at its 3 V low case through 39 kΩ, to the linear sheet's 2.5 V), so its gate must stay below 0.146 V: the BSS138LT1G's least threshold, 0.5 V at 1 mA, taken 0.75 of that hot, less 0.120 V for each decade of current below 1 mA. R431 holds +5V at 0.079 V and the gate at 0.072 V. It costs 2.37 mA on +5V. The comparator's network is unchanged | `tests/test_hw_board.py`: `test_kill_rises_with_a_rail_lost`; `tests/test_hw_flyback.py`, `tests/test_hw_flyback_bleed.py` |
| R402 and R406, the gate resistors, are 2.2 Ω pulse proof 1206 (Vishay CRCW12062R20FKEAHP) instead of 0603 (task 16 review) | The driver gives typical output resistances only, so each resistor is taken to absorb all its gate's energy: 78 mW and 83 mW at 200 kHz, above 60% of an 0603's 0.1 W. The 1206 is rated 0.25 W on the standard footprint, and its continuous-pulse curve allows 400 W at 1 µs against the 49 W, 8 ns peaks | `tests/test_hw_board.py`: `test_no_part_takes_more_than_60_percent_of_its_power_rating`, `test_gate_resistors_stand_their_pulses` |
| R925, from REG_TEMP to the AD7124's AIN2, is 100 kΩ instead of 10 kΩ (task 16 ruling 1) | Firmware may set PA5 high (through R934, 22 kΩ) while a mis-set AD7124 drives AIN2 (IOUT or VBIAS) to AVDD. With 10 kΩ both together lifted the LT3081's TEMP pin to 1.05 V above an output at 0 V, against its 1 V rating; with 100 kΩ, 0.67 V, inside 80%. The reading: the AD7124's 4.9 nA across 101.7 kΩ is 0.5 mV, 0.25 °C, and R925 with C924 (100 nF) is a 10 ms filter instead of 1 ms | `tests/test_hw_control.py`: `test_reg_temp_stays_inside_80_percent_with_pa5_and_ain2_high`, `test_adc_reads_reg_temp_through_its_filter`; `tests/test_hw_board.py`: `test_no_part_stands_more_than_80_percent_of_its_voltage_rating` |
| Known open (Ruling BC, for the owner): KILL with only 3V3 lost | 3V3's regulator stopping while MID and OUT are up leaves 3V3 held at 1.44 V by the ADC clamps and VREF. Guaranteed there: the STM32 is in reset (BOR0, 1.60 V at least), the primary gate is off (the ISO7762F's VCC2 is under its 1.7 V UVLO, so GATE_P takes its low default; on the way down GATE_P is undetermined while 3V3 is between 2.25 and 1.7 V, at every housekeeping stop with RUN set: a known open of its own, Ruling BD, the next row), the trip latch sets while 3V3 still falls through 1.65 V (0.25 ms at least from the TPS3809's threshold, against its 10 µs), and the DAC, on VDAC, keeps its codes unless a 24-edge frame arrives. Not guaranteed: at 1.44 V the latch is under its 1.5 V data retention, so TRIP_OK may turn Q702 back on and KILL may fall; the rectifier's driver may read RECT_DRV (up to 1.44 V) as high, which would hold MID's 0.36 J across T1's secondary (a known open of its own); the bleed may turn on, which only empties MID inside its one-pulse rating. In the falling-3V3 case only the primary clamp bounds MID (the next row gives the figures). If KILL does not rise, the loops hold the output at the DAC's last setpoint until MID's capacitors discharge. The cures (a threshold part at Q702's gate, or clamps that cannot feed 3V3; a load on 3V3 heavy enough, about 40 Ω and 85 mA, is more than the housekeeping rail can carry) are the owner's choice, with the fit | `tests/test_hw_board.py`: `test_a_lost_3v3_on_its_own`, `test_kill_rises_with_a_rail_lost[3V3]`, `test_a_lost_3v3_leaves_the_rectifier_off` and `test_a_falling_3v3_keeps_mid_inside_its_ratings` (strict xfails) |
| Known open (Ruling BD, for the owner): MID while 3V3 falls | The ISO7762F's outputs are not determined while its isolated supply is between 2.25 and 1.7 V (SLLSER1H p. 29, note 1). **Reach.** Every housekeeping stop with the input side powered and RUN set passes through that window: `HK_OFF` from the primary firmware as well as a failed regulator. If the primary firmware clears RUN before it sets `HK_OFF`, the gate is off throughout. That is a firmware rule guarding a hardware hazard, and it does not cover a failed regulator. **Likelihood.** Through the window the trip latch and the gates are inside their supply range and the isolator's input is held low, so harm needs the isolator's output to toggle by itself. The datasheet does not exclude it; it is physically unlikely. With the STM32 running and 3V3's whole load at 100 mA the window lasts about 0.36 ms (0.48 ms at 76 mA; 3V3 holds 66 µF at most). The review's 0.14 ms did not reproduce. With almost nothing drawn it lasts about 33 ms with the regulator lost and 29 ms with `HK_OFF` (near the longest, not a strict bound). **Effect.** If GATE_P toggles then, the input side by itself gives a pulse at each rise: each ends at the on-time limit or the 9 A trip. From zero current a pulse stores 0.532 mJ. The isolated trips cannot reach the primary. MID at its least is 316 µF; from 35.5 V it passes the LT3081's 40 V (IN–OUT, IN–SET) after 101 pulses (0.50 ms at 200 kHz, or any rate above 3.5 kHz through a 29 ms window) and its capacitors' 50 V after 368. In the 0.36 ms window, 73 pulses take it to about 38.8 V. **Bound.** Only the primary clamp then bounds MID: about 80 V nominal (48 V × 10/6), and 83 V with both SMCJ20A at their highest breakdown (24.5 V at 1 mA, Littelfuse SMCJ datasheet p. 2), more at high current or hot. It holds only while the clamp survives the throughput. Q402 then sees about 132 V of its 150 V before the leakage spike; Q403, the bleed's 60 V MOSFET, is past its rating; and an LT3081 with more than 40 V across it may pass MID to the sockets, a hazard to what is connected, not only damage to the board. **Options.** A definite loss of the isolator's supply (a supervisor that pulls it below 1.7 V fast, or an isolator determined down to its UVLO); sensing MID from the input side, which stops RUN above about 38 V; or a crowbar on MID that needs no supply. A least off-time or a limit on pulse rate does not bound MID here, as a 200 kHz train is full power into an unloaded MID: it is Ruling BG's option. This, KILL with 3V3 lost, the rectifier with 3V3 lost and the test jumper's repeated pulse are one decision: what the board does when the isolated 3.3 V is lost, and how the input side protects itself | `tests/test_hw_board.py`: `test_a_falling_3v3_keeps_mid_inside_its_ratings` (strict xfail, its figures recorded; it first checks the drawn circuit a cure would change: what drives `GATE_DRV` and `GATE_SRC`, the isolator's part number, and that nothing on the input side senses MID) |
| Known open (Ruling BG, for the owner): nothing limits how often the gate may pulse | Each input-side trip ends a pulse, and none limits how soon the next starts. The 9 A trip is blanked for the first 157–302 ns of each pulse, so a `GATE_P` train of pulses shorter than that passes it whole. **Figures.** On the drawn sheet, with R401 held above the trip, trains of 150 ns on and 150 ns off, or 180 ns on and 140 ns off, reach `GATE_DRV` at 49–56% duty, against 3.2% (shortest blanking) and 6.1% (longest) at 200 kHz. In the power stage's models, 500 ns on and off at 1 MHz into an empty MID takes the primary to 12.9 A and 22.0 A at the two blanking corners, against the 10.3 A window and T1's 11.4 A point, and the clamp to 20.9 W and 69.0 W, 10–34 W in each SMCJ20A against its 1.5 W; at 200 kHz it is 10.16–10.25 A and about 1.25 W in each. R405, the rectifier snubber's resistor, takes C·V²·f: 0.97 W at 200 kHz and 4.86 W at 1 MHz, against 60% of its 2 W, which holds up to 247 kHz. Every rating and budget in `tests/test_hw_board.py` assumes 200 kHz, which only firmware holds. **Reach.** A wrong HRTIM period on the channel controller, by firmware alone; and an isolator output that toggles by itself (the falling-3V3 window, Ruling BD). **Options.** A least period on the input side: after each accepted rise of `GATE_SRC`, `GATE_DRV` cannot rise again for about 4 µs (firmware's period is 5 µs). At its tolerance corners it must not cut a normal 200 kHz pulse, so at its longest it must end before the next rise. Or a least off-time, or a limit on pulse rate or count. It shares parts and decisions with Ruling BD, and the regions it would go in already overflow, so the input side's self-protection is decided once, before layout. No circuit change in this plan | `tests/test_hw_trips_input.py`: `test_at_200_khz_the_blanking_ends_each_pulse`, `test_no_gate_train_passes_more_than_the_200_khz_case` (strict xfail); `tests/test_power_stage.py`: `test_at_200_khz_the_primary_stays_inside_the_trip_window`, `test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings` (strict xfail); `tests/test_hw_board.py`: `test_snubber_resistor_at_200_khz_by_c_v2_f`, `test_snubber_resistor_at_a_wrong_gate_rate` (strict xfail); each xfail records its figures |
| R216, 1 MΩ 0603, between `TEST_FITTED` and the Nucleo's PA4 (CN3-9, A3), which now meets `TEST_FITTED_IN` (Ruling BH) | PA4 met `TEST_FITTED` directly, so primary firmware that set it as an output, high, selected the saturation-test mode without the jumper: the 13 A trip, the 10 µs on-time limit and `TEST_PULSE`. Through 1 MΩ against R314 (100 kΩ to GNDP), PA4 at the Nucleo's 3.6 V lifts `TEST_FITTED` to 0.34 V at most, under the 0.8 V VIL of each of its four readers (SN74LVC1G02, SN74LVC1G0832, TMUX1101, TMUX1102). With the jumper fitted and PA4 an input, its 150 nA of leakage through R216 leaves the pin at 2.78 V, above 0.7 × 3.6 V = 2.52 V. PA4 is A3 alone, with no solder bridge to another pin (UM2397 Table 11) | `tests/test_hw_primary.py`: `test_nucleo_cannot_select_the_test_mode` |
| Known open (beside Ruling BD, for the owner): a repeated test pulse with the jumper fitted | With the jumper fitted the input side takes `TEST_PULSE` from the primary controller, with the 13 A trip (11.5–14.5 A) and the 10 µs limit (9.2–10.8 µs), and nothing limits how often it repeats; the isolated MID trip cannot reach the primary. From the sheet's values (T1 18.3–22 µH, taken as linear, to the trip or the on-time limit) each pulse stores 1.2–2.3 mJ, and MID's 316–573 µF goes from empty past 40 V after 110 pulses at least, and past 50 V after 172–591. The review's 1.5–1.9 mJ and 260–480 pulses did not reproduce exactly; these bounds are wider. Bench rule: single pulses only, with MID watched. The cure is shared with Ruling BD: MID sensed from the input side | `tests/test_hw_board.py`: `test_a_repeated_test_pulse_keeps_mid_inside_its_ratings` (strict xfail, its figures recorded) |
| Named exception (for the owner to accept): the bleed resistors' repeated pulses | R409 and R425 (CRGP2512, 27 Ω each) are within 60% of their 2 W on average. When firmware asks for the bleed as often as the limiter allows, each takes 11.9 W at 35.5 V for up to 0.49 s in any 10 s, 94% of the repeated-pulse curve's 12.7 W at 0.5 s: inside the datasheet, but above the 60% the board's other parts keep. No circuit change in this plan | `tests/test_hw_flyback_bleed.py`: `test_the_fastest_re_request_keeps_the_bleed_within_its_ratings` and the other waveform tests (each pulse held to the curve) |
| Named exceptions on the LT3081 (Rulings BA, BE and BB, for the owner to accept) | Its pin pairs are checked against every pair in 3081fc p. 2's table. Six cannot meet 80% of their 40 V, with MID at or below 35.5 V, its trip (a MID above that, as in Rulings BD and BG, is not covered): IN–OUT 35.5 V (89%), with the output shorted while MID is at its highest; OUT above IN 33.326 V (83%), a battery or source holding OUT at the OUT trip's 33.25 V with MID lost, which the part is made to take (p. 22); OUT above IMON and above TEMP, 33.326 V (83%); IN–SET 35.5 V (89%) and SET above IN 34.213 V (86%) (Ruling BE). The SET figures rest on the SET clamp's 400 Ω, which the datasheet gives without a tolerance. Its junction reaches 115.3 °C at 3.77 W and 55 °C (section 6.1). Ruling BB: an IC's supply pins are judged against the recommended operating range at the rail's highest, not against 80% of the absolute maximum | `tests/test_hw_board.py`: `test_lt3081_exceptions_keep_their_figures` (each figure exact and still over 80%, so a change either way is seen), `test_lt3081_junction_stays_under_its_limit`, `test_no_part_stands_more_than_80_percent_of_its_voltage_rating` |
| Known for the owner (Ruling AU): the SET clamp's steady current with a battery on an unpowered channel | With up to 33 V held on OUT and the channel off, KILL holds SET at COM and the LT3081's SET clamp carries a steady 17.1 mA at 7.4 V. That is inside its ±25 mA and ±10 V (3081fc p. 2), and p. 22 allows it, but note 6 speaks of transient overloads only. R802 (1.5 kΩ) is the approved design's and `linear.inc`'s value. Options: accept; ask Analog Devices; or raise R802 to 4.7 kΩ (6.4 mA) or 6.8 kΩ (4.5 mA) with the loop simulations redone. It also drains a battery left connected | `tests/test_hw_board.py`: `test_lt3081_set_pin_current_is_inside_80_percent`; `tests/test_hw_linear.py`: `test_set_pin_resistor_takes_a_battery_on_the_output` |
| Housekeeping simulated at the board's summed loads (task 16 ruling 1) | 3V3 105 mA (the STM32G474 at 125 °C with its peripherals), +5V 5 mA, −5V 15.5 mA and 22.5 mA straight from +9V3, each about 5% over the board's sums, at both corners. The driver, T2, the rectifiers and R617 stay inside their ratings, and the bridge then draws 106.6 mA from 10V, which leaves 97 mA for the fan. Known open: +9V3 falls to 7.44 V at the low corner, against the 7.5 V the rectifier's gate driver needs (7.55 V at the sums without the 5%); the start's RMS stays above 0.3 A for 0.455 ms at the high corner, against the accepted 0.42 ms; and the fan is left 97 mA, against the 1 W fan the header is for | `tests/test_hw_housekeeping_rails.py`: `test_board_loads_stay_inside_every_rating`, `test_board_loads_keep_both_raw_rails_at_7v5`, `test_board_loads_start_inside_the_accepted_exception`; `tests/test_hw_board.py`: the budget tests, `test_10v_leaves_room_for_the_fan`. The three known-open ones are strict xfails that record their figures (7.44 V, 0.455 ms, 97.1 mA) and fail if a figure moves either way |
| Known open (Ruling BF, for the owner): housekeeping's input power at the board's loads | Section 4.5 estimated 0.92 W per channel at the design's loads and set 1.0 W. At the board's summed loads, with 5% added (the row above), the bridge, its driver and VCLK take 116.9 mA from 10 V at the low corner: 1.13 W at 9.7 V, 1.08 W without the 5%, before the LM51581's loss. With the Nucleo's assumed 0.6 W that is 0.23 W over the 1.5 W the power budget assumes. The cost is output current from small sources: about 0.13 A instead of 0.14 A at 30 V from 5 V 1.5 A, and 0.31 A instead of 0.32 A from 5 V 3 A (section 4.5); from 140 W it is inside the firmware's trim. Options: accept, and count the measured figure in the budget; lighter loads on the isolated rails, the largest being the STM32G474's 76.4 mA on 3V3 (its 125 °C figure with its peripherals), the linear sheet's 14.5 mA on −5V (amplifiers 5.8 mA, the 8 mA sink), the output trips' 10 mA on 3V3, the rectifier's gate drive, 8.4 mA from +9V3, and the isolator's 7.5 mA on 3V3; or a different limit for stage 1. No circuit change in this plan | `tests/test_hw_board.py`: `test_housekeeping_takes_at_most_1_w` (strict xfail, 1.13 W recorded). Figures from `tests/test_hw_housekeeping_rails.py` (`BOARD`, `BOARD_10V`) and `tests/test_hw_board.py` (`LOADS`, `HOUSEKEEPING_10V`, `VCLK_LOAD`, `NUCLEO`) |

# Stage 1 simulation results

One complete 30 V, 1.5 A channel was simulated in ngspice, with the values of the [channel board](../superpowers/specs/2026-12-16-channel-board-design.md), running the same C control code that the hardware will run. Two channels were also simulated in parallel. This page gives the results and the part values to design the hardware with. The limits come from the [specification](../superpowers/specs/2026-12-15-upsu-design.md).

A simulation only shows what its models contain. These do not include layout, magnetic core loss, temperature, or tolerance in every part.

## Results

Where a test has several cases, the table shows the worst one. `simulation/report.py` writes it. This table joins runs from three days, each made after the last change to the models it uses: the whole suite on 2026-12-21, on 2026-12-22 the closed-loop channel tests, after the linear model's amplifier-supply and output-clamp changes but before its fail-safe resistor became 91 Ω (which acts only with −5V lost, a case those tests do not run), then the MID loop, fault and parallel tests, after all three; and the linear model's own tests on 2026-12-23. No model has changed since.

<!-- table begins -->

271 tests passed, 0 failed, 0 skipped, 3 known open.

| Test | Measured | Limit | Result | Margin | |
|---|---|---|---|---|---|
| Full voltage | 5 V, 1.5 A source: output at 0.12 A | 29.95 to 30.05 V | 29.99 V | 0.0406 V | Pass |
| Full voltage | 5 V, 3 A source: output at 0.29 A | 29.95 to 30.05 V | 29.89 V | -0.0598 V | **Open** |
| Full voltage | 9 V, 3 A source: output at 0.58 A | 29.95 to 30.05 V | 29.99 V | 0.0435 V | Pass |
| Full voltage | 15 V, 3 A source: output at 1.00 A | 29.95 to 30.05 V | 29.99 V | 0.0445 V | Pass |
| Full voltage | 20 V, 3 A source: output at 1.35 A | 29.95 to 30.05 V | 29.99 V | 0.0435 V | Pass |
| Full voltage | Lowest input, from 5 V, 1.5 A | ≥ 4.5 V | 4.67 V | 0.168 V | Pass |
| Full voltage | From 5 V, 1.5 A through 0.25 Ω of cable: output at 0.12 A | 29.95 to 30.05 V | 29.99 V | 0.0398 V | Pass |
| Full voltage | Time to reach 30 V, from 5 V, 1.5 A | ≤ 125 ms | 105 ms | 19.64 ms | Pass |
| Full voltage | Time to reach 30 V, from 20 V, 3 A | ≤ 24 ms | 14.5 ms | 9.5 ms | Pass |
| Corner stability | Phase margin, worst of all corners | ≥ 45° | 58.11° | 13.11° | Pass |
| Corner stability | Phase margin, MID capacitance −23% to +32% | ≥ 45° | 62.86° | 17.86° | Pass |
| Corner stability | MID ripple where pulses are skipped | ≤ 50 mV | 12.44 mV | 37.56 mV | Pass |
| Load step | Deviation, 0.75 to 1.5 A | ≤ 100 mV | 81.81 mV | 18.19 mV | Pass |
| Load step | Time to within 15 mV | ≤ 100 µs | 13.69 µs | 86.31 µs | Pass |
| Load step | Overshoot, 1.5 to 0.75 A | ≤ 100 mV | 75.79 mV | 24.21 mV | Pass |
| Output shorted at 30 V | Settled current, 1.0 A limit | 0.95 to 1.05 A | 0.999 A | 0.0495 A | Pass |
| Output shorted at 30 V | Settled current, 1.5 A limit | 1.43 to 1.57 A | 1.5 A | 0.074 A | Pass |
| Output shorted at 30 V | Output after the short is removed | 29.95 to 30.05 V | 29.99 V | 0.041 V | Pass |
| Output shorted at 30 V | Highest MID | ≤ 35 V | 32.11 V | 2.89 V | Pass |
| 30 V to 0.5 V, no load | Fall time | ≤ 150 ms | 104 ms | 45.61 ms | Pass |
| 30 V to 0.5 V, no load | Highest input, from 20 V | ≤ 20.5 V | 19.95 V | 0.549 V | Pass |
| Source overload at 5 V | Lowest input | ≥ 4.5 V | 4.93 V | 0.426 V | Pass |
| Source overload at 5 V | Input current | ≤ 1.5 A | 0.471 A | 1.03 A | Pass |
| Efficiency, 30 V at 1.5 A | From 20 V, flyback VIN to MID | ≥ 90 % | 89.73 % | -0.265 % | **Open** |
| Efficiency, 30 V at 1.5 A | From 28 V, flyback VIN to MID | ≥ 91.5 % | 91.38 % | -0.119 % | **Open** |
| Input sheet loss, 30 V at 1.5 A | From 20 V: L101, R102, fuse and reverse protection | ≤ 0.35 W | 0.311 W | 0.039 W | Pass |
| Input sheet loss, 30 V at 1.5 A | From 28 V: L101, R102, fuse and reverse protection | ≤ 0.35 W | 0.17 W | 0.18 W | Pass |
| Primary clamp | Heat at full power, worst of 9 V, 20 V and 29.4 V in | ≤ 1.8 W | 1.63 W | 0.165 W | Pass |
| Isolated rails lost | Highest output, MID at 32 V and nothing connected | ≤ 1 V | 0.498 V | 0.502 V | Pass |
| Wrong voltage | Highest output, 3.3 V set and 4.13 V trip | ≤ 4.63 V | 4.15 V | 0.485 V | Pass |
| Wrong voltage | Output afterwards | ≤ 0.5 V | -0.0265 V | 0.527 V | Pass |
| Wrong voltage | Highest output, with the trip reset also held | ≤ 4.63 V | 4.15 V | 0.485 V | Pass |
| Firmware halted | Highest MID when the load is removed | ≤ 36 V | 35.05 V | 0.948 V | Pass |
| Firmware halted | Highest output when the load is removed | ≤ 33.5 V | 30.14 V | 3.36 V | Pass |
| Firmware halted | Primary current, gate or rectifier stuck on | ≤ 10 A | 8.44 A | 1.56 A | Pass |
| Firmware halted | Primary MOSFET voltage, same | ≤ 80 V | 69.34 V | 10.66 V | Pass |
| Firmware halted | Reverse rectifier current, same | ≤ 1 A | 8.77e-05 A | 1 A | Pass |
| Two in parallel | Deviation, 1.5 to 3 A | ≤ 200 mV | 98.21 mV | 102 mV | Pass |
| Two in parallel | Output 100 ms later | 11.97 to 12.03 V | 11.98 V | 0.0138 V | Pass |
| Two in parallel | Difference between the currents, 100 ms later | ≤ 200 mA | 13.62 mA | 186 mA | Pass |
| Two in parallel | Output after one channel trips | ≤ 0.5 V | -0.112 V | 0.612 V | Pass |
| LT3081 model | Load-step dip of the part alone, ratio to the datasheet | 0.9 to 1.1 | 1.06 | 0.0358 | Pass |
| LT3081 model | Dropout, ratio to the datasheet | 0.9 to 1.1 | 1 | 0.0997 | Pass |
| LT3081 model | Short-circuit current at 30 V, ratio to the datasheet | 0.9 to 1.1 | 0.993 | 0.0927 | Pass |

**Open**, Full voltage, 5 V, 3 A source: output at 0.29 A: with R102 in the model, the firmware's input hold acts on the load step's 7.4% fall of VIN and MID sags to 31.6 V, so the output setting, kept 1.7 V below MID, falls with it for about 20 ms; handed to the firmware plan.

**Open**, Efficiency, 30 V at 1.5 A, From 20 V, flyback VIN to MID: the interlock on the channel board makes the dead times, 272 ns after the gate and 211 ns before it at nominal (455 and 306 ns at worst), and Q402's body diode carries for them; at the worst pair the stage reads 89.48%; no timer can reach the limit, so the choice is the owner's (Ruling AS).

**Open**, Efficiency, 30 V at 1.5 A, From 28 V, flyback VIN to MID: the interlock on the channel board makes the dead times, 272 ns after the gate and 211 ns before it at nominal (455 and 306 ns at worst), and Q402's body diode carries for them; at the worst pair the stage reads 91.15%; no timer can reach the limit, so the choice is the owner's (Ruling AS).

<!-- table ends -->

## How far the LT3081 model can be trusted

The plan was to check our LT3081 model against Analog Devices' own in LTspice. That model turned out to be idealised, so the datasheet decides instead, as the specification says.

| LT3081 alone | Datasheet, typical | Our model | LTspice |
|---|---|---|---|
| Dropout at 1.5 A | 1.23 V | 1.23 V | 0.54 V |
| Current limit with 30 V across it | 0.42 A | 0.42 A | 2.0 A |
| 0.5 to 1.5 A step, 2.2 µF | 170 mV dip, 220 mV rise | 208 mV | 40 mV |
| Same, no output capacitor | 280 mV dip, 350 mV rise | 229 mV | 40 mV |

- LTspice gives 38 mV for our own load step, against 77 mV for the linear stage in ngspice. The higher figure is the one to design with. It carries about 25% of uncertainty, because our model is symmetrical and the real part is not.
- LTspice is too optimistic to confirm that the voltage and current loops are stable. The prototype must do that, so leave room to change the loop parts.
- LTspice gives 9.8 µV RMS of output noise, 10 Hz to 100 kHz, at 5 V and 1.5 A. The LT3081's own 27 µV may be missing from that. The DAC, its reference and the switching ripple are not included.

## Values for the hardware

### Transformer T1

| | Value | From |
|---|---|---|
| Turns ratio, primary to secondary | 0.6:1 | Specification |
| Primary inductance | 20 µH ±10% | Simulated at 20 µH |
| Saturation | ≥ 10 A, at 100 °C | The 9 A cycle-by-cycle limit, plus its delay |
| Winding resistance | 68 mΩ primary, 231 mΩ secondary | The printed transformer's values |
| Primary current at full power, from 20 V | 6.4 A peak, 3.8 A RMS | `test_stress_on_parts` |
| Secondary current, same | 4.1 A peak, 2.2 A RMS | same |
| Leakage inductance, seen from the primary | ≤ 0.4 µH (2%) | Simulated at 0.4 µH. More leakage heats the clamp in proportion |
| Capacitance between windings | ≤ 100 pF | Simulated at 100 pF |

### Flyback

| Part | Value | Stress |
|---|---|---|
| MID capacitor, polymer or low-ESR electrolytic | 300 µF, 9.3 mΩ, 50 V. The loop stays stable from 231 to 396 µF (−23% to +32%) | 1.5 A RMS |
| MID capacitor, ceramic | 12 µF left at 32 V | 0.4 A RMS |
| Input capacitors | 100 µF, 30 mΩ, and 15 µF of ceramic left at 29.4 V, all 50 V. Before R102 and L101, C117: 4.7 µF taken as 1.97 µF at 29.4 V, from an equivalent part's curve | |
| Primary clamp | Two 20 V suppressors in series, with a fast diode, from the drain to the input. It clamps at about 48 V | 1.65 W in all, at full power from 20 V |
| Current resistor | 10 mΩ with 1 nH, in the primary's source | |
| Primary MOSFET | 100 V, 10 mΩ | 69 V from 20 V, 79 V from 29.4 V |
| Rectifier MOSFET | 150 V, 10 mΩ | 87 V from 20 V, 108 V from 29.4 V |
| Rectifier snubber | 68 Ω and 680 pF | |
| MID bleed | 54 Ω (two 27 Ω parts in series), switched | 19 W at 32 V and 23 W at 35.5 V, for 160–231 ms; a hardware limiter keeps it on 2.7% of the time at most |

The clamp is the hottest small part. Each suppressor loses up to about 0.8 W, so it needs a package that can lose that continuously. Lower leakage is the best way to cool it.

### Linear stage

| Part | Value |
|---|---|
| Ripple filter | 1 µH with 100 Ω across it; ceramic with 22 µF left at 32 V; 47 µF, also at 32 V, in series with 0.2 Ω |
| Ballast | 50 mΩ |
| Output capacitors | 4.7 µF ceramic at the LT3081, taken as 2.5 µF at 30 V; 22 µF, 40 mΩ polymer at the terminals |
| SET pin | 4.7 nF to ground, after 1.5 kΩ from the pin |
| Voltage loop | 56 kΩ and 10 kΩ divider; 560 pF and 36 kΩ feedback; Schottky diode to SET |
| Current loop | IMON into 1 kΩ, amplified by 12.5; 10 nF and 500 Ω feedback from 10 kΩ; signal diode to SET |
| Amplifiers | Three LTC2057HV. The voltage loop has two clamps and the current loop has one |
| Fail-safe load | A depletion MOSFET with 91 Ω in its source, held off by the −5 V rail. It loads the output only when that rail is lost, and then takes 7.7 to 16.1 mA over the MOSFET's threshold range in the model, and up to 31 mA at the part's worst (channel board design, section 12) |

The full circuit is in [`linear.inc`](../../simulation/models/linear.inc) and, for LTspice, `linear_ref.asc`.

### Hardware trips

| Trip | Level | Acts |
|---|---|---|
| MID too high | 35 V | Latches |
| Output too high, fixed | 33 V | Latches |
| Output too high, adjustable | 1.1 × setting + 0.5 V, or fixed by the user | Latches |
| Primary current | 9 A, ignored for the first 150 ns of each pulse (157–302 ns at worst on the channel board as drawn) | Each pulse |
| Primary switch on too long | 4.6 µs | Each pulse |
| Rectifier on too long, or its current at zero | 4.9 µs | Each pulse |

The primary's trips end each pulse but do not limit how often the gate pulses. They hold at up to the firmware's 200 kHz, and that rate is the firmware's: a faster gate train is not limited (known open, channel board design section 12, Ruling BG).

The latching trips must act within 5 µs, including comparator, filter and latch. Reset is a rising edge that acts for about 7 µs, and a fault that is present overrides it. The simulation uses a 0.3 µs filter and a 0.5 µs latch, and acts in 0.8 µs. The adjustable threshold needs a 1 ms filter, so that it decays and trips if its signal stops.

## What fell compared with the first results

These margins fell by more than a third.

- Primary MOSFET voltage with a drive stuck on: from 16.5 V to 10.7 V of margin, because the clamp rose from 42 V to 48 V.
- Phase margin over the MID capacitor's tolerance: from 27.5° to 17.9°. The tested range also changed, from −30% to +20% to −23% to +32%.
- Efficiency, now read from the flyback's drawn VIN to MID, with the dead times of the interlock as drawn on the channel board, misses its limits by 0.27 points at 20 V and 0.12 points at 28 V. These two rows are known open, for the owner to decide (Ruling AS, channel board design section 10).

The fall time improved, from 126 ms to 104 ms. The output capacitor is smaller (22 µF, not 27 µF), so it has less charge to lose.

## What the simulation changed

The first ten changes are corrected in the specification. The last two come from the channel board.

| Change | Reason |
|---|---|
| Output capacitors: 4.7 µF ceramic and a polymer one (22 µF, 40 mΩ on the channel board, which gives 82 mV) | The load step missed its limit, 113 mV against 100 mV |
| 4.7 nF on SET, a Schottky diode, and clamps on the loop amplifiers | The output hunted by ±0.24 V at light load, because the LT3081 cannot sink current |
| 1.5 kΩ in series with the SET pin | A trip with voltage on the output would have exceeded the pin's ratings |
| A third amplifier for IMON, and a faster current loop | A 1000 µF load charged at 0.7 A with a 1.0 A limit |
| The controller cuts its demand if the input suddenly falls by 5% | A weak source collapsed while MID recharged after a load step |
| The primary controller must measure the input too | The isolated side can read it only during long enough pulses |
| The low-input cut-off moves from 4.5 V to 4.3 V | The channel must work at 4.5 V, with ripple |
| The trip reset acts only on its rising edge, and not while a fault is present | Faulty firmware could hold reset on and disable every latching trip |
| The trip threshold starts again from the present setting at turn-on | After a higher setting, it could let the output turn on into a battery it should refuse |
| The power budget includes the linear stage's own 8 mA | The smallest sources were slightly overdrawn. Available currents fall by 8 mA |
| Firmware: the controller now allows for the secondary winding's 231 mΩ, and can correct for more | With that resistance, the flyback stayed below its target voltage at low output voltage and full current, for example into a short. The direct test is `test_full_current_into_a_low_mid_reaches_its_target`. The 1.5 A short-circuit case is the kind of event that would have shown it |
| A fail-safe load on the output when the isolated supplies are lost | Without it, MID held an open output at 8.5 V. With it, the output stays below 0.50 V (0.32 V with the first 56 Ω source resistor) |

## For the owner to know

- From the weakest source (5 V, 1.5 A) the output takes about 105 ms to reach 30 V, because MID's capacitors charge first. From 60 W it takes about 15 ms.
- A channel that is turned off draws about 15 mA from a 12 V battery left on its output, and 27 mA from 30 V.
- If the isolated supplies are lost with MID at 32 V, the output stays below 0.50 V (limit 1 V). The fail-safe load then takes 7.7 to 16.1 mA in the model, and up to 31 mA at the part's worst, which a battery on the output must supply. With the supplies present it takes under 100 µA.
- Two channels in parallel take up to 100 ms to share evenly after a load change, because the trim moves only 5 mV every 10 ms. Meanwhile one channel can sit at its current limit. The output voltage stays within its limits throughout. A faster trim is a firmware change.

## Not covered

- The primary controller's own input measurement, and its control of the gate driver, are not simulated.
- The phase margins were measured through a finer MID reading (a 4 V range) than the real one (40 V), and with the input and power limits off. With the real range, the test signal at light load is too small to read. On the prototype, use a larger test signal in discontinuous conduction: too small a signal gave wrong figures here at first, and repeated runs now agree within about 2°.
- At 4.5 V in, 24 V out and 8 mA, the MID loop crosses over at about 140 Hz, where nearby outputs cross at 600 to 900 Hz. It is stable, but slower. The cause is not known, so check it on the prototype.
- Only a step from 0.75 to 1.5 A and back was simulated, not smaller or larger steps.
- The efficiency rows are the flyback stage alone, from its drawn VIN to MID. The input sheet's loss is a row of its own: L101 and R102 as modelled, with the fuse and reverse protection from their worst-case resistances, 0.31 W at 20 V. From the source, through the modelled L101 and R102, the model gave 89.9% at 20 V with the firmware's 50 ns dead times, before the interlock was drawn. Gate drive, core loss and part of the switching loss (0.3–0.8 W by hand estimate) are still outside the model.

Noise, accuracy, temperature, efficiency including core loss, and the housekeeping supply are measured on the prototype.

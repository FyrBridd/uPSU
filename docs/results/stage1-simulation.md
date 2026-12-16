# Stage 1 simulation results

One complete 30 V, 1.5 A channel was simulated in ngspice, running the same C control code that the hardware will run. Two channels were also simulated in parallel. This page gives the results and the part values to design the hardware with. The limits come from the [specification](../superpowers/specs/2026-12-15-micro-triple-bench-psu-design.md).

A simulation only shows what its models contain. These do not include layout, magnetic core loss, temperature, or tolerance in every part.

## Results

Where a test has several cases, the table shows the worst one. `simulation/report.py` writes it.

<!-- table begins -->

210 tests passed, 0 failed, 0 skipped.

| Test | Measured | Limit | Result | Margin | |
|---|---|---|---|---|---|
| Full voltage | 5 V, 1.5 A source: output at 0.12 A | 29.95 to 30.05 V | 29.99 V | 0.0406 V | Pass |
| Full voltage | 5 V, 3 A source: output at 0.29 A | 29.95 to 30.05 V | 29.99 V | 0.0428 V | Pass |
| Full voltage | 9 V, 3 A source: output at 0.58 A | 29.95 to 30.05 V | 29.99 V | 0.0435 V | Pass |
| Full voltage | 15 V, 3 A source: output at 1.00 A | 29.95 to 30.05 V | 29.99 V | 0.0445 V | Pass |
| Full voltage | 20 V, 3 A source: output at 1.35 A | 29.95 to 30.05 V | 29.99 V | 0.0436 V | Pass |
| Full voltage | Lowest input, from 5 V, 1.5 A | ≥ 4.5 V | 4.58 V | 0.084 V | Pass |
| Full voltage | From 5 V, 1.5 A through 0.25 Ω of cable: output at 0.12 A | 29.95 to 30.05 V | 29.99 V | 0.0398 V | Pass |
| Full voltage | Time to reach 30 V, from 5 V, 1.5 A | ≤ 125 ms | 105 ms | 19.59 ms | Pass |
| Full voltage | Time to reach 30 V, from 20 V, 3 A | ≤ 24 ms | 14.66 ms | 9.34 ms | Pass |
| Corner stability | Phase margin, worst of all corners | ≥ 45° | 68.75° | 23.75° | Pass |
| Corner stability | Phase margin, MID capacitance −30% to +20% | ≥ 45° | 72.45° | 27.45° | Pass |
| Corner stability | MID ripple where pulses are skipped | ≤ 50 mV | 10.72 mV | 39.28 mV | Pass |
| Load step | Deviation, 0.75 to 1.5 A | ≤ 100 mV | 77.29 mV | 22.71 mV | Pass |
| Load step | Time to within 15 mV | ≤ 100 µs | 14.85 µs | 85.15 µs | Pass |
| Load step | Overshoot, 1.5 to 0.75 A | ≤ 100 mV | 72.03 mV | 27.97 mV | Pass |
| Output shorted at 30 V | Settled current, 1.0 A limit | 0.95 to 1.05 A | 0.999 A | 0.0495 A | Pass |
| Output shorted at 30 V | Output after the short is removed | 29.95 to 30.05 V | 29.99 V | 0.0411 V | Pass |
| Output shorted at 30 V | Highest MID | ≤ 35 V | 32.09 V | 2.91 V | Pass |
| 30 V to 0.5 V, no load | Fall time | ≤ 150 ms | 126 ms | 24.34 ms | Pass |
| 30 V to 0.5 V, no load | Highest input, from 20 V | ≤ 20.5 V | 19.95 V | 0.549 V | Pass |
| Source overload at 5 V | Lowest input | ≥ 4.5 V | 4.91 V | 0.406 V | Pass |
| Source overload at 5 V | Input current | ≤ 1.5 A | 0.466 A | 1.03 A | Pass |
| Wrong voltage | Highest output, 3.3 V set and 4.13 V trip | ≤ 4.63 V | 4.14 V | 0.487 V | Pass |
| Wrong voltage | Output afterwards | ≤ 0.5 V | -0.0104 V | 0.51 V | Pass |
| Wrong voltage | Highest output, with the trip reset also held | ≤ 4.63 V | 4.14 V | 0.488 V | Pass |
| Firmware halted | Highest MID when the load is removed | ≤ 36 V | 35.05 V | 0.947 V | Pass |
| Firmware halted | Highest output when the load is removed | ≤ 33.5 V | 30.13 V | 3.37 V | Pass |
| Firmware halted | Primary current, gate or rectifier stuck on | ≤ 10 A | 8.59 A | 1.41 A | Pass |
| Firmware halted | Primary MOSFET voltage, same | ≤ 80 V | 63.48 V | 16.52 V | Pass |
| Firmware halted | Reverse rectifier current, same | ≤ 1 A | 8.94e-05 A | 1 A | Pass |
| Two in parallel | Deviation, 1.5 to 3 A | ≤ 200 mV | 93.89 mV | 106 mV | Pass |
| Two in parallel | Output 100 ms later | 11.97 to 12.03 V | 11.98 V | 0.0138 V | Pass |
| Two in parallel | Difference between the currents, 100 ms later | ≤ 200 mA | 13.62 mA | 186 mA | Pass |
| Two in parallel | Output after one channel trips | ≤ 0.5 V | -0.112 V | 0.612 V | Pass |
| LT3081 model | Load-step dip of the part alone, ratio to the datasheet | 0.9 to 1.1 | 1.06 | 0.0358 | Pass |
| LT3081 model | Dropout, ratio to the datasheet | 0.9 to 1.1 | 1 | 0.0997 | Pass |
| LT3081 model | Short-circuit current at 30 V, ratio to the datasheet | 0.9 to 1.1 | 0.993 | 0.0927 | Pass |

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
| Primary current at full power, from 20 V | 5.9 A peak, 3.4 A RMS | `test_stress_on_parts` |
| Secondary current, same | 3.8 A peak, 2.0 A RMS | same |
| Leakage inductance, seen from the primary | ≤ 0.4 µH (2%) | Simulated at 0.4 µH. More leakage heats the clamp in proportion |
| Capacitance between windings | ≤ 100 pF | Simulated at 100 pF |

### Flyback

| Part | Value | Stress |
|---|---|---|
| MID capacitor, polymer or low-ESR electrolytic | 330 µF, 10 mΩ, 50 V. The loop stays stable from −30% to +20% | 1.3 A RMS |
| MID capacitor, ceramic | 12 µF left at 32 V | 0.4 A RMS |
| Input capacitors | 100 µF, 30 mΩ, and 15 µF of ceramic left at 29.4 V, all 50 V | |
| Primary clamp | 42 V suppressor from the drain to the input, through a fast diode | 1.4 W at full power from 20 V |
| Primary MOSFET | 100 V, 10 mΩ | 63 V from 20 V, 72 V from 29.4 V |
| Rectifier MOSFET | 150 V, 10 mΩ | 87 V from 20 V, 108 V from 29.4 V |
| Rectifier snubber | 68 Ω and 680 pF | |
| MID bleed | 47 Ω, switched | 22 W at 32 V, for a few tens of milliseconds |

The clamp is the hottest small part. Use a package that can lose 1.5 W continuously, and treat lower leakage as the best way to cool it.

### Linear stage

| Part | Value |
|---|---|
| Ripple filter | 1 µH with 100 Ω across it; ceramic with 22 µF left at 32 V; 47 µF, also at 32 V, in series with 0.2 Ω |
| Ballast | 50 mΩ |
| Output capacitors | 4.7 µF ceramic at the LT3081, taken as 2.5 µF at 30 V; 27 µF, 30 mΩ polymer at the terminals |
| SET pin | 4.7 nF to ground, after 1.5 kΩ from the pin |
| Voltage loop | 56 kΩ and 10 kΩ divider; 560 pF and 36 kΩ feedback; Schottky diode to SET |
| Current loop | IMON into 1 kΩ, amplified by 12.5; 10 nF and 500 Ω feedback from 10 kΩ; signal diode to SET |
| Amplifiers | Three LTC2057HV. The voltage loop has two clamps and the current loop has one |

The full circuit is in [`linear.inc`](../../simulation/models/linear.inc) and, for LTspice, `linear_ref.asc`.

### Hardware trips

| Trip | Level | Acts |
|---|---|---|
| MID too high | 35 V | Latches |
| Output too high, fixed | 33 V | Latches |
| Output too high, adjustable | 1.1 × setting + 0.5 V, or fixed by the user | Latches |
| Primary current | 9 A | Each cycle |
| Primary switch on too long | 4.6 µs | Each cycle |
| Rectifier on too long, or its current at zero | 4.9 µs | Each cycle |

The latching trips must act within 5 µs, including comparator, filter and latch. Reset is a rising edge that acts for about 7 µs, and a fault that is present overrides it. The simulation uses a 0.3 µs filter and a 0.5 µs latch, and acts in 0.8 µs. The adjustable threshold needs a 1 ms filter, so that it decays and trips if its signal stops.

## What the simulation changed

These are corrected in the specification.

| Change | Reason |
|---|---|
| Output capacitors: 4.7 µF ceramic and 27 µF polymer | The load step missed its limit, 113 mV against 100 mV |
| 4.7 nF on SET, a Schottky diode, and clamps on the loop amplifiers | The output hunted by ±0.24 V at light load, because the LT3081 cannot sink current |
| 1.5 kΩ in series with the SET pin | A trip with voltage on the output would have exceeded the pin's ratings |
| A third amplifier for IMON, and a faster current loop | A 1000 µF load charged at 0.7 A with a 1.0 A limit |
| The controller cuts its demand if the input suddenly falls by 5% | A weak source collapsed while MID recharged after a load step |
| The primary controller must measure the input too | The isolated side can read it only during long enough pulses |
| The low-input cut-off moves from 4.5 V to 4.3 V | The channel must work at 4.5 V, with ripple |
| The trip reset acts only on its rising edge, and not while a fault is present | Faulty firmware could hold reset on and disable every latching trip |
| The trip threshold starts again from the present setting at turn-on | After a higher setting, it could let the output turn on into a battery it should refuse |
| The power budget includes the linear stage's own 8 mA | The smallest sources were slightly overdrawn. Available currents fall by 8 mA |

## For the owner to know

- From the weakest source (5 V, 1.5 A) the output takes about 105 ms to reach 30 V, because MID's capacitors charge first. From 60 W it takes about 15 ms.
- A channel that is turned off draws about 15 mA from a 12 V battery left on its output, and 27 mA from 30 V.
- Two channels in parallel take up to 100 ms to share evenly after a load change, because the trim moves only 5 mV every 10 ms. Meanwhile one channel can sit at its current limit. The output voltage stays within its limits throughout. A faster trim is a firmware change.

## Not covered

- The primary controller's own input measurement, and its control of the gate driver, are not simulated.
- The phase margins were measured through a finer MID reading (a 4 V range) than the real one (40 V), and with the input and power limits off. With the real range, the test signal at light load is too small to read. On the prototype, use a larger test signal in discontinuous conduction: too small a signal gave wrong figures here at first, and repeated runs now agree within about 2°.
- At 4.5 V in, 24 V out and 8 mA, the MID loop crosses over at about 140 Hz, where nearby outputs cross at 600 to 900 Hz. It is stable, but slower. The cause is not known, so check it on the prototype.
- Only a step from 0.75 to 1.5 A and back was simulated, not smaller or larger steps.

Noise, accuracy, temperature, efficiency including core loss, and the housekeeping supply are measured on the prototype.

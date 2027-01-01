# Stage 1 simulation results

One complete 30 V, 1.5 A channel was simulated in ngspice, with the values of the [channel](../superpowers/specs/2026-12-16-channel-board-design.md) as drawn on its [module](../superpowers/specs/2026-12-24-channel-module-design.md), running the same C control code that the hardware will run. The input filter in front of the channel (L101, R102 and C117) is the later base board's. Two channels were also simulated in parallel. This page gives the results and the part values to design the hardware with. The limits come from the [specification](../superpowers/specs/2026-12-15-upsu-design.md).

A simulation only shows what its models contain. These do not include layout, magnetic core loss, temperature, or tolerance in every part.

## Results

Where a test has several cases, the table shows the worst one. `simulation/report.py` writes it. The table is from one complete set of runs from 2026-12-31 to 2027-01-01, made in parts, with the same models throughout. Four of the 52 known-open cases are rows of the table. The other 48 are gate trains: 30 of the primary's peak current in a burst, 11 of its MOSFET's voltage, 4 of the clamp's heat, 2 of MID's top with its trip failed, and 1 of the peak current at 200 kHz. On 2027-01-01, after those runs, four known-open cases were added to the hardware tests and run with their file: the output with every isolated rail lost and KILL not held (`test_output_with_every_rail_lost_and_kill_not_held`). They are not in the table or its counts. With them the hardware tests have 57 known-open cases, 53 from the full run and these four. On the same day 20 cases of the primary's peak current at 200 kHz, with a load and at the high corner, were added to the simulation tests and run with the four cases from before (`test_at_200_khz_the_primarys_peak_with_a_load_and_at_the_high_corner`). 18 of them are known open and two pass. They are not in the table or its counts either. With them the simulation tests have 70 known-open cases. Two earlier sets of failures on a loaded machine had lost their error text: eight cases of `tests/test_hw_trips_output.py` in one run, and two of `tests/test_channel.py` in another. On 2027-01-01 six cases of the first file, the two tests whose names were kept (`test_interlock_keeps_100ns_between_the_gate_and_the_rectifier` and `test_gate_stays_off_after_3v3p_dips_until_reset`), were run three times more and passed each time. The two channel cases were run once more: one passed and the other, the long cable, was known open as recorded. The cause of the earlier failures was not found. See Hardware trips, below, and the [channel design](../superpowers/specs/2026-12-16-channel-board-design.md), section 12.

<!-- table begins -->

387 tests passed, 0 failed, 0 skipped, 52 known open.

| Test | Measured | Limit | Result | Margin | |
|---|---|---|---|---|---|
| Full voltage | 5 V, 1.5 A source: output at 0.12 A | 29.95 to 30.05 V | 29.99 V | 0.0406 V | Pass |
| Full voltage | 5 V, 3 A source: output at 0.29 A | 29.95 to 30.05 V | 29.8 V | -0.147 V | **Open** |
| Full voltage | 9 V, 3 A source: output at 0.58 A | 29.95 to 30.05 V | 29.99 V | 0.0435 V | Pass |
| Full voltage | 15 V, 3 A source: output at 1.00 A | 29.95 to 30.05 V | 29.99 V | 0.0445 V | Pass |
| Full voltage | 20 V, 3 A source: output at 1.35 A | 29.95 to 30.05 V | 29.99 V | 0.0435 V | Pass |
| Full voltage | Lowest input, from 5 V, 1.5 A | ≥ 4.5 V | 4.68 V | 0.176 V | Pass |
| Full voltage | From 5 V, 1.5 A through 0.25 Ω of cable: output at 0.12 A | 29.95 to 30.05 V | 1.88 V | -28.07 V | **Open** |
| Full voltage | Time to reach 30 V, from 5 V, 1.5 A | ≤ 125 ms | 105 ms | 19.64 ms | Pass |
| Full voltage | Time to reach 30 V, from 20 V, 3 A | ≤ 24 ms | 14.49 ms | 9.51 ms | Pass |
| Corner stability | Phase margin, worst of all corners | ≥ 45° | 57.72° | 12.72° | Pass |
| Corner stability | Phase margin, MID capacitance −23% to +32% | ≥ 45° | 62.54° | 17.54° | Pass |
| Corner stability | MID ripple where pulses are skipped | ≤ 50 mV | 12.87 mV | 37.13 mV | Pass |
| Load step | Deviation, 0.75 to 1.5 A | ≤ 100 mV | 81.82 mV | 18.18 mV | Pass |
| Load step | Time to within 15 mV | ≤ 100 µs | 13.7 µs | 86.3 µs | Pass |
| Load step | Overshoot, 1.5 to 0.75 A | ≤ 100 mV | 75.82 mV | 24.18 mV | Pass |
| Output shorted at 30 V | Settled current, 1.0 A limit | 0.95 to 1.05 A | 0.999 A | 0.0495 A | Pass |
| Output shorted at 30 V | Settled current, 1.5 A limit | 1.43 to 1.57 A | 1.5 A | 0.074 A | Pass |
| Output shorted at 30 V | Output after the short is removed | 29.95 to 30.05 V | 29.99 V | 0.041 V | Pass |
| Output shorted at 30 V | Highest MID | ≤ 35 V | 32.11 V | 2.89 V | Pass |
| 30 V to 0.5 V, no load | Fall time | ≤ 150 ms | 104 ms | 45.61 ms | Pass |
| 30 V to 0.5 V, no load | Highest input, from 20 V | ≤ 20.5 V | 19.95 V | 0.549 V | Pass |
| Source overload at 5 V | Lowest input | ≥ 4.5 V | 4.93 V | 0.427 V | Pass |
| Source overload at 5 V | Input current | ≤ 1.5 A | 0.471 A | 1.03 A | Pass |
| Efficiency, 30 V at 1.5 A | From 20 V, flyback VIN to MID | ≥ 90 % | 89.39 % | -0.606 % | **Open** |
| Efficiency, 30 V at 1.5 A | From 28 V, flyback VIN to MID | ≥ 91.5 % | 91.1 % | -0.405 % | **Open** |
| Input sheet loss, 30 V at 1.5 A | From 20 V: L101, R102, fuse and reverse protection | ≤ 0.35 W | 0.309 W | 0.0408 W | Pass |
| Input sheet loss, 30 V at 1.5 A | From 28 V: L101, R102, fuse and reverse protection | ≤ 0.35 W | 0.17 W | 0.18 W | Pass |
| Primary clamp | Heat at full power, worst of 9 V, 20 V and 29.4 V in | ≤ 1.8 W | 1.78 W | 0.0228 W | Pass |
| Isolated rails lost | Highest output, MID at 32 V, nothing connected and KILL up | ≤ 1 V | 0.498 V | 0.502 V | Pass |
| Wrong voltage | Highest output, 3.3 V set and 4.13 V trip | ≤ 4.63 V | 4.15 V | 0.485 V | Pass |
| Wrong voltage | Output afterwards | ≤ 0.5 V | -0.0265 V | 0.527 V | Pass |
| Wrong voltage | Highest output, with the trip reset also held | ≤ 4.63 V | 4.15 V | 0.485 V | Pass |
| Firmware halted | Highest MID when the load is removed | ≤ 36 V | 35.05 V | 0.947 V | Pass |
| Firmware halted | Highest output when the load is removed | ≤ 33.5 V | 30.14 V | 3.36 V | Pass |
| Firmware halted | Primary current, gate or rectifier stuck on | ≤ 10 A | 8.44 A | 1.56 A | Pass |
| Firmware halted | Primary MOSFET voltage, same | ≤ 80 V | 69.35 V | 10.65 V | Pass |
| Firmware halted | Reverse rectifier current, same | ≤ 1 A | 8.76e-05 A | 1 A | Pass |
| Two in parallel | Deviation, 1.5 to 3 A | ≤ 200 mV | 98.22 mV | 102 mV | Pass |
| Two in parallel | Output 100 ms later | 11.97 to 12.03 V | 11.98 V | 0.0138 V | Pass |
| Two in parallel | Difference between the currents, 100 ms later | ≤ 200 mA | 13.62 mA | 186 mA | Pass |
| Two in parallel | Output after one channel trips | ≤ 0.5 V | -0.112 V | 0.612 V | Pass |
| LT3081 model | Load-step dip of the part alone, ratio to the datasheet | 0.9 to 1.1 | 1.06 | 0.0358 | Pass |
| LT3081 model | Dropout, ratio to the datasheet | 0.9 to 1.1 | 1 | 0.0997 | Pass |
| LT3081 model | Short-circuit current at 30 V, ratio to the datasheet | 0.9 to 1.1 | 0.993 | 0.0927 | Pass |

**Open**, Full voltage, 5 V, 3 A source: output at 0.29 A: with R102 in the model, the firmware's input hold acts on the load step's 7.4% fall of VIN and MID sags to 31.5 V, so the output setting, kept 1.7 V below MID, falls with it for about 20 ms (the 7.4%, 31.5 V and 20 ms are read from runs; no test holds them); handed to the firmware plan.

**Open**, Full voltage, From 5 V, 1.5 A through 0.25 Ω of cable: output at 0.12 A: at 0.43 µH, the highest leakage modelled for T1, the firmware's low-input shutdown at 4.3 V acts as the load arrives: it reads the input from T1's winding, about 0.2 V low, while the input itself stays above 4.47 V (both read from a run; the test holds only 4.3 V for the input); marginal: in trial runs that no test holds, it passed with one of three ADC noise seeds; handed to the firmware plan.

**Open**, Efficiency, 30 V at 1.5 A, From 20 V, flyback VIN to MID: the interlock on the channel board makes the dead times, 267 ns after the gate and 226 ns before it at nominal (454 and 328 ns at worst), and Q402's body diode carries for them; at the worst pair the stage reads 89.13%; no timer can reach the limit, so the choice is the owner's (Ruling AS).

**Open**, Efficiency, 30 V at 1.5 A, From 28 V, flyback VIN to MID: the interlock on the channel board makes the dead times, 267 ns after the gate and 226 ns before it at nominal (454 and 328 ns at worst), and Q402's body diode carries for them; at the worst pair the stage reads 90.86%; no timer can reach the limit, so the choice is the owner's (Ruling AS).

<!-- table ends -->

## How far the LT3081 model can be trusted

The plan was to check our LT3081 model against Analog Devices' own in LTspice. That model turned out to be idealised, so the datasheet decides instead, as the specification says.

| LT3081 alone | Datasheet, typical | Our model | LTspice |
|---|---|---|---|
| Dropout at 1.5 A | 1.23 V | 1.23 V | 0.54 V |
| Current limit with 30 V across it | 0.42 A | 0.42 A | 2.0 A |
| 0.5 to 1.5 A step, 2.2 µF | 170 mV dip, 220 mV rise | 208 mV | 40 mV |
| Same, no output capacitor | 280 mV dip, 350 mV rise | 229 mV | 40 mV |

- LTspice gives 38 mV for our own load step, against 77 mV for the linear stage in ngspice, read with the first 27 µF output capacitor (82 mV with the 22 µF one as drawn). The test holds only the 100 mV limit. The higher figure is the one to design with. It carries about 25% of uncertainty, because our model is symmetrical and the real part is not.
- LTspice is too optimistic to confirm that the voltage and current loops are stable. The prototype must do that, so leave room to change the loop parts.
- LTspice gives 9.8 µV RMS of output noise, 10 Hz to 100 kHz, at 5 V and 1.5 A. The LT3081's own 27 µV may be missing from that. The DAC, its reference and the switching ripple are not included.

## Values for the hardware

The currents, voltages and heat given below as stress are read from the runs. The tests hold their limits, not these figures. Two are recorded figures that a test does hold: the clamp's 1.776 W and its worse part's 0.932 W.

### Transformer T1

| | Value | From |
|---|---|---|
| Turns ratio, primary to secondary | 0.6:1 | Specification |
| Primary inductance | 20 µH ±10% | Simulated at 20 µH |
| Saturation | ≥ 10 A, at 100 °C | The 9 A cycle-by-cycle limit, plus its delay |
| Winding resistance | 68 mΩ primary, 231 mΩ secondary | The printed transformer's values |
| Primary current at full power, from 20 V | 6.4 A peak, 3.8 A RMS, at 0.325 µH of leakage, where they are highest | `test_stress_that_rises_as_the_leakage_falls` |
| Secondary current, same | 4.2 A peak, 2.2 A RMS | same |
| Leakage inductance, seen from the primary | ≤ 0.43 µH (2.15%) | Simulated at 0.43 µH, the modelled worst case for the copper as drawn. The first target was 0.4 µH (2%). More leakage heats the clamp in proportion; less raises the peaks of the primary's current, so some cases also run at 0.325 µH, the modelled floor |
| Capacitance between windings | ≤ 100 pF | Simulated at 100 pF |

### Flyback

| Part | Value | Stress |
|---|---|---|
| MID capacitor, polymer or low-ESR electrolytic | 300 µF, 9.3 mΩ, 50 V. The loop stays stable from 231 to 396 µF (−23% to +32%) | 1.5 A RMS |
| MID capacitor, ceramic | 12 µF left at 32 V | 0.4 A RMS |
| Input capacitors | 100 µF, 30 mΩ, and 15 µF of ceramic left at 29.4 V, all 50 V. Before R102 and L101, C117: 4.7 µF taken as 1.97 µF at 29.4 V, from an equivalent part's curve | |
| Primary clamp | Two 20 V suppressors in series, with a fast diode, from the drain to the input. It clamps at about 49 V | 1.78 W in all, at full power from 20 V |
| Current resistor | 10 mΩ with 1 nH, in the primary's source | |
| Primary MOSFET | 100 V, 10 mΩ | 69 V from 20 V, 78 V from 29.4 V |
| Rectifier MOSFET | 150 V, 10 mΩ | 88 V from 20 V, 109 V from 29.4 V, at 0.325 µH of leakage |
| Rectifier snubber | 68 Ω and 680 pF | |
| MID bleed | 54 Ω (two 27 Ω parts in series), switched | 19 W at 32 V and 23 W at 35.5 V, for 160–231 ms; a hardware limiter keeps it on 2.7% of the time at most |

The clamp is the hottest small part. At 0.43 µH the two suppressors lose 1.776 W between them, against a limit of 1.8 W. They do not share it equally: at the worst split of their breakdown voltages one takes 0.932 W, over its limit of 0.9 W (60% of its rating). That is known open, for the owner (channel design, section 12). Lower leakage cools the clamp, but it raises the primary's peak current.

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
| Fail-safe load | A depletion MOSFET with 91 Ω in its source, held off by the −5 V rail. It loads the output only when that rail is lost, and then takes 7.7 to 16.1 mA over the MOSFET's threshold range in the model (worked out from the model; no test holds it), and up to 31 mA at the part's worst (a hand sum; channel design, section 12) |

The full circuit is in [`linear.inc`](../../simulation/models/linear.inc) and, for LTspice, `linear_ref.asc`.

### Hardware trips

| Trip | Level | Acts |
|---|---|---|
| MID too high | 35 V | Latches |
| MID too high, seen from the input side (the MID watcher) | 35.7–38.3 V | Clears RUN, within 205 µs by an estimate (channel board design, section 4.4) |
| Output too high, fixed | 33 V | Latches |
| Output too high, adjustable | 1.1 × setting + 0.5 V, or fixed by the user | Latches |
| Primary current | 9 A, ignored for the first 150 ns of each pulse (158–317 ns at worst as drawn) | Each pulse |
| Primary switch on too long | 4.6 µs | Each pulse |
| Rectifier on too long, or its current at zero | 4.9 µs | Each pulse |

The primary's trips end each pulse, and a least gate period limits how often the gate may pulse. At the firmware's 200 kHz they hold the current inside the trip's own 10.3 A window, with nominal parts and no load, but for one case: with leakage at its modelled floor of 0.325 µH and the longest blanking, a gate train into an empty MID reaches 10.62 A (known open). With 2.2 A and the bleed on MID it reaches 10.82 A at that leakage and 10.30 A, 1 mA over, at 0.43 µH. With T1 and the trip at their worst every case is over, with a load or without: 10.55 to 11.14 A, and 11.13 A at 0.43 µH. These cases were added and run after the full run (known open). A faster gate train is held to one pulse each 4.10 µs. The longest pulses at that rate pass T1's 11.4 A point. How far depends also on the own inductance of R401, the primary's current-sense resistor, which is between none and 1 nH; nominal parts here means 1 nH. They reach 12.49 A with nominal parts (R401 at 1 nH) and leakage at 0.325 µH. With T1 and the trip at their worst they reach 13.07 A at 0.325 µH (R401 with no inductance) and 11.89 A at 0.43 µH, the highest leakage modelled (R401 at 1 nH). Into a load near the LT3081's current limit they take one clamp part to 2.63 W of its 1.5 W. A train started again each time the MID watcher stops it takes 1.88 W there at 1 A. With the MID trip failed, the watcher stops the longest pulses with MID at 40.02 V at the most, against 40 V, at the corner that charges MID fastest; its delay is mostly an estimate, 192 µs for its reference against a pass mark of 180 µs, so the first board is expected to miss 40 V by a little unless the part is faster than its typical plot (known open; all in the [channel design](../superpowers/specs/2026-12-16-channel-board-design.md), section 12).

The latching trips must act within 5 µs, including comparator, filter and latch. Reset is a rising edge that acts for about 7 µs, and a fault that is present overrides it. The simulation uses a 0.3 µs filter and a 0.5 µs latch, and acts in 0.8 µs. The circuit as drawn acts in 1.7 to 2.2 µs. Both are read from runs; the tests hold the 5 µs. The adjustable threshold needs a 1 ms filter, so that it decays and trips if its signal stops.

## What fell compared with the first results

These margins fell by more than a third. The older figures are from earlier runs, and no test holds them.

- Primary MOSFET voltage with a drive stuck on: from 16.5 V to 10.6 V of margin, because the clamp rose from 42 V to 49 V.
- Phase margin over the MID capacitor's tolerance: from 27.5° to 17.5°. The tested range also changed, from −30% to +20% to −23% to +32%.
- Efficiency, read from the flyback's drawn VIN to MID with the dead times of the interlock as drawn, misses its limits by 0.61 points at 20 V and 0.40 points at 28 V. It missed them by 0.27 and 0.12 points before T1's leakage rose from 0.40 to 0.43 µH in the model. These two rows are known open, for the owner to decide (Ruling AS, channel design section 10).
- Clamp heat: from 0.17 W to 0.02 W of margin, because of the same rise in leakage.
- Full voltage through a long cable, from 5 V, 1.5 A: it passed at 0.40 µH and is known open at 0.43 µH, for the firmware plan.

The fall time improved, from 126 ms to 104 ms. The output capacitor is smaller (22 µF, not 27 µF), so it has less charge to lose.

## What the simulation changed

The figures under Reason are from the runs that led to each change. No test holds them now. The first ten changes are corrected in the specification. The last two come from the channel's circuit as drawn.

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
| A fail-safe load on the output when the isolated supplies are lost | Without it, MID holds an open output at 9.5 V. With it, the output reads 0.49 to 0.53 V in the runs with every rail lost (0.32 V with the first 56 Ω source resistor). The tests hold only the 1 V limit. These runs take KILL as up; without it the limit is known open (`test_output_with_every_rail_lost_and_kill_not_held`) |

## For the owner to know

- From the weakest source (5 V, 1.5 A) the output takes about 105 ms to reach 30 V, because MID's capacitors charge first. From 60 W it takes about 15 ms.
- A channel that is turned off draws about 15 mA from a 12 V battery left on its output, and 20 to 25 mA from 30 V. These are read from runs; the tests hold 20 mA and 30 mA.
- If the isolated supplies are lost with MID at 32 V, the output reads 0.49 to 0.53 V in the runs, over the MOSFET's threshold range: 0.49 to 0.51 V with the stage 1 model, and 0.49 to 0.53 V with the circuit as drawn. The tests hold only the 1 V limit. These runs take KILL as rising when the rails go and staying up, which is not guaranteed after a housekeeping stop. With KILL low throughout, and the DACs taken as stepping to full scale, the output goes from 0 V to 26.2–29.0 V and is under 1 V again after 35–64 ms: known open (`test_output_with_every_rail_lost_and_kill_not_held`; channel design, section 12). By hand, the worst case is 0.72 V (channel design, section 12). The fail-safe load then takes 7.7 to 16.1 mA in the model, and up to 31 mA at the part's worst by hand, which a battery on the output must supply. With the supplies present it takes under 100 µA.
- Two channels in parallel take up to 100 ms to share evenly after a load change, because the trim moves only 5 mV every 10 ms. Meanwhile one channel can sit at its current limit. The output voltage stays within its limits throughout. A faster trim is a firmware change.

## Not covered

- The primary controller's own input measurement, and its control of the gate driver, are not simulated.
- The phase margins were measured through a finer MID reading (a 4 V range) than the real one (40 V), and with the input and power limits off. With the real range, the test signal at light load is too small to read. On the prototype, use a larger test signal in discontinuous conduction: too small a signal gave wrong figures here at first, and repeated trial runs, which no test holds, agree within about 2°.
- At 4.5 V in, 24 V out and 8 mA, the MID loop crosses over at about 150 Hz, where nearby outputs cross at 640 to 920 Hz (read from the runs; the test holds only the phase margin). It is stable, but slower. The cause is not known, so check it on the prototype.
- Only a step from 0.75 to 1.5 A and back was simulated, not smaller or larger steps.
- The efficiency rows are the flyback stage alone, from its drawn VIN to MID. The MID watcher's rest current, 0.74 mA at the most, is on MID and counts as a loss: 0.04 to 0.06 points. The input sheet's loss is a row of its own: L101 and R102 as modelled, with the fuse and reverse protection from their worst-case resistances, 0.31 W at 20 V. From the source, through the modelled L101 and R102, the model gave 89.9% at 20 V with the firmware's 50 ns dead times, in an earlier run, before the interlock was drawn; no test holds it. Gate drive, core loss and part of the switching loss (0.3–0.8 W by hand estimate) are still outside the model.

Noise, accuracy, temperature, efficiency including core loss, and the housekeeping supply are measured on the prototype.

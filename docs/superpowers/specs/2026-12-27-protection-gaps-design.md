# μPSU channel module: protection gaps, design

Date: 2026-12-27, revised 2026-12-28 with the owner's answers on section 5.1's two limits. Status: approved by the owner 2026-12-28.

This is step 2 of [the module design](2026-12-24-channel-module-design.md)'s order of work (its section 11). It decides what the module does about each item that [the channel design](2026-12-16-channel-board-design.md) lists as known open (its section 12), and describes the circuit changes that close them. The changes are made on the module's schematic, before layout. The channel design stays the authority for what the channel's circuits do; this document changes the parts of it named in section 12 below.

Decisions marked **D** were made by the owner. Everything else is proposed. Figures called "first sums" are mine, worked by hand from the drawn values; the plan's tests replace each with a figure held to datasheet limits.

## 1. What this is and why

The module's schematic was drawn with a list of gaps left open on purpose, each held by a test that records its figure. They fall in four groups:

1. **The input side cannot protect itself from the isolated side.** A wrong gate rate from firmware; MID pumped up while the isolated 3.3 V falls; KILL not rising with 3.3 V lost; the rectifier possibly held on with 3.3 V lost; a repeated test pulse. The worst outcome is MID past 40 V, where the LT3081 may pass it to the output sockets.
2. **Two supplies starting and stopping.** VIN alone lifting the primary MOSFET's gate; 10 V arriving as a step; 10 V sagging.
3. **The connectors.** `RUN` and `TX_P` meet the primary controller with no resistor, and the isolated side has one COM pin.
4. **Sums slightly over their limits.** The switches' discharge peaks, the bleed's turn-off, the lost-`TRIP_PWM` time, housekeeping's start and power, the efficiency limits, one clamp part's heat and the ring over the 9 A trip's window.

The design's own rule is that no state of the firmware can harm the board or what is connected to it. Groups 1 to 3 break that rule today. The pin table also freezes at layout, so the connector items cannot wait.

### Goals

- **Hardware closes groups 1 to 3, whatever the firmware does (D).** No fix is a firmware rule or a bench rule.
- MID stays under 40 V with the isolated side unable to stop the primary, from any cause, listed or not.
- Each fix is held by a test on datasheet limits, as the rest of the board is. Each known-open test it closes becomes an ordinary passing test.
- In group 4, what a small change closes cleanly is closed. What only a measurement can close is left open, with the measurement named.

### Non-goals

- The two items that depend on T1's leakage, the clamp part's heat and the ring over the trip window, stay open until the leakage is measured on bare boards (D).
- Layout, the base board and firmware. This document sets what each must meet where a fix reaches it.
- Protection against a second fault on top of the first. Each fix covers its hazard with the rest of the board working as drawn.

### What would make this a failure

- A fix that stops a healthy channel: a normal 200 kHz pulse cut, or RUN cleared in normal use.
- A fix that works only while the firmware behaves.
- A limit loosened to make a fix pass, or a new sum that rests on a typical figure without saying so.
- A new path across the barrier that does not meet the barrier's distances.

## 2. Constraints

| Constraint | Value |
|---|---|
| Bar | Hardware closes groups 1 to 3 (D) |
| Part types | The cap of 110 may rise as the fixes need (D). This design raises it to 112: `U` from 29 to 30 |
| Module length | May rise as needed (D). 129.20 mm today; the goal is 125 mm and the limit stays 150 mm |
| Barrier | As the channel design: 70 V DC working, 500 V DC test, 1.5 mm along a surface, 0.4 mm through the board |
| Existing limits | None moves. A test that states a limit is not edited; a test that names a part or a sheet follows the drawing |
| Supplies on the isolated side | A fix that must work with the isolated 3.3 V lost may not depend on it |
| Connectors | Spare pins: inlet 9, 10 and 13; outlet 8 and 9. The table freezes at layout |
| Spending | Nothing is ordered until the owner approves the finished layout and a live quote |

## 3. Approaches considered

The choice that shaped the design was how MID is bounded when the isolated side cannot stop the primary.

| Approach | Trade-off | Outcome |
|---|---|---|
| **A. One watcher across the barrier.** A shunt reference on MID drives an optocoupler, which clears RUN on the input side | Bounds MID directly, from any cause. Needs no isolated supply. Its sums rest on datasheet limits. Two new part types and a second part across the barrier | **Chosen by the owner (D)** |
| B. Cure each cause. The supervisor pulls the isolator's supply through its undetermined window; one test pulse for each press of the button | No new part type. Covers only the causes on today's list | Dropped |
| C. Read MID through T1, as the reflected voltage on the primary MOSFET's drain | No new type and no barrier part. The window is 21.3–24 V on a ringing waveform that exists only in the model, and a false trip stops the channel | Dropped |

Smaller choices, each mine:

| Gap | Chosen | Dropped, and why |
|---|---|---|
| Gate rate | The on-time ramp also times a least period, at a level of its own (section 5.1) | A second timer of its own: more parts for the same limit. A least off-time: at 200 kHz the off-time is as short as 0.75 µs, so it cannot limit the rate. A monostable (SN74LVC1G123): its width spreads by about ±20%, and the window is ±10% |
| KILL and the rectifier with 3.3 V lost | A comparator on +5V that says when 3V3 is bad (section 7.1) | Clamps that cannot feed 3V3: the rail still passes through the unguaranteed band on its way down. A load on 3V3: 85 mA, more than housekeeping can carry. The supervisor's own output: it is not defined below 1.1 V |
| VIN alone lifting the gate | A Schottky diode from the gate to the 10 V rail (section 5.3) | A lower gate resistor: 470 Ω costs about 0.1 W from 10 V. More gate capacitance: the same loss. A transistor clamp: it conducts on every gate edge |
| 10 V sagging | A supervisor on 10 V that clears RUN (section 5.2) | Stopping the gate without clearing RUN: the gate would chatter at the threshold and restart by itself |
| The watcher's optocoupler | A logic-output part with a rated common-mode immunity, supplied from 3V3P (section 6) | A phototransistor part: slow, its speed only typical, and no rating against COM stepping at each switching edge, so it could clear RUN in normal use |
| One COM pin | A second COM pin (section 8) | A resistor on every base board: a rule the base must then keep, and the resistor carries the output's return if the three return pins open |

## 4. The gaps and what closes each

| Item (channel design, section 12, unless another place is named) | What closes it | Section |
|---|---|---|
| Nothing limits the gate rate (Ruling BG) | Least gate period on the input side | 5.1 |
| MID while 3V3 falls (Ruling BD) | MID watcher; least gate period | 6, 5.1 |
| A repeated test pulse | MID watcher; least gate period | 6, 5.1 |
| KILL with only 3V3 lost (Ruling BC) | "3V3 bad" comparator turns KILL's hold-down off | 7.1 |
| The rectifier with 3V3 lost | "3V3 bad" holds the rectifier's driver off | 7.1 |
| VIN alone may lift the gate | Diode from the gate to the 10 V rail | 5.3 |
| A step on 10 V outruns U609 | One more 10 µF on VCLK | 5.4 |
| A sagging 10 V leaves the gate half driven | Supervisor on 10 V clears RUN | 5.2 |
| `RUN` and `TX_P` with no resistor | 470 Ω in series with each | 5.5 |
| One COM pin (`hardware/base/README.md` and the carrier's R1204; no known-open test) | Outlet pin 9 becomes COM | 8 |
| U305's discharge peak | Series resistance, in the ramp's rework | 5.1 |
| U720's discharge peak | Two 10 Ω in series | 7.2 |
| The bleed turns off slowly | A gate driver for the bleed | 7.2 |
| A lost `TRIP_PWM` trips late at the slow end | A faster first filter stage | 7.2 |
| U709 and U716's discharge peaks; the efficiency limits; housekeeping's rail, start and power; the clamp part; the ring over the window | Stay open, each with what closes it | 9 |

What the board then does when the isolated 3.3 V is lost, in one place: the output is killed from MID and the rectifier is held off, both without 3V3. The isolator may still give the input side gate pulses through its undetermined window; they come no faster than the least period, and if MID reaches about 37.4 V the watcher clears RUN.

## 5. Input side

### 5.1 Least gate period

Today the on-time ramp (C304) starts at each rise of `GATE_SRC` and is emptied at its fall. So each pulse is limited, but the next may start at once, and a train of pulses shorter than the blanking passes the 9 A trip whole.

**Change.** The ramp is started by a gate rise that is accepted, and then runs on whatever `GATE_SRC` does. One more comparator reads the same ramp at a level of its own, the period level, a little under the on-time limit's. The ramp is emptied once it has passed the period level and the gate's pulse is over. A rise is accepted only when the ramp has been emptied. So one ramp times the blanking, the on-time limit and the least period, and no second timer is needed.

**What it must do:**

- **Floor.** Accepted rises are at least 4.05 µs apart without the test jumper: the 247 kHz to which R405 stays inside 60% of its rating. With the jumper they are at least 9.2 µs apart.
- **Ceiling.** A train whose period is 4.90 µs or more is never cut: after an accepted rise whose pulse is 4.25 µs or shorter, the ramp is ready again within 4.85 µs, with every tolerance at its worst. 4.90 µs is the firmware's 5.0 µs on the channel controller's own oscillator at 2% fast; the controller has no crystal (`hardware/channel/pins.md`). The plan reads the oscillator's limit from ST's datasheet.
- First sums for the two: the period level at 4.44 µs nominal, 4.29–4.60 µs with the ramp's tolerances; up to 0.21 µs less between rises when a rise is accepted with the ramp just under the blanking level, so 4.08 µs at the least; up to 0.22 µs to empty the ramp, so 4.82 µs at the most. The margins are thin: about 1% at each end.
- A rise that comes early is dropped whole. It is not delayed and not shortened, and it does not restart or shorten the timer. The gate then waits for the next rise that finds the timer ready.
- One gate pulse for each accepted rise. Once the gate has fallen, for any cause, it stays low until the next accepted rise. This holds for a fall inside the blanking too.
- A rise may be accepted only with the ramp under the blanking level, so that a short cycle cannot follow a cycle.
- A rise at the edge of readiness may go either way. Both outcomes must be safe: accepted with the ramp empty, or dropped.
- `GATE_SRC` held high gives one pulse, ended at the on-time limit as today, and no other until it has fallen and risen again.
- Unchanged: the blanking (150 ns at least, 157–302 ns as drawn), the on-time limit (4.3–4.9 µs; 9.2–10.8 µs with the jumper), the 9 A trip's window, and RUN stopping the gate at once.
- U305's peak current stays under 285 mA from the highest level the ramp can reach, by resistance in series with it. The blanking's divider changes with it to keep the 150 ns. This closes U305's own known-open item.

**How.** One more TLV3201 with its divider, and flip-flops and gates of types the module has (SN74LVC1G74, SN74LVC1G0832, SN74LVC1G11, SN74LVC1G04), around the ramp, its comparators and the stop latch that are there. My count is about six more packages. The exact logic is the builder's, proved in the sheet's simulation against the list above before it is drawn in full.

**What it costs.** The gate's path gains one or two logic delays, about 8–16 ns on the rise and about 8 ns on the fall (first sums). The fall's share is added to the interlock's sum A, which today needs 228.1 ns against 263.7 ns at the least; the interlock's 100 ns limit does not move. A dropped pulse leaves the rectifier commanded with no current; the zero-current stop that is there ends it, and a test shows it.

**The tests of this item, and two limits (D).**

- *The 1 MHz train.* With the fix one 500 ns pulse passes in each period of 4.05 µs or more. `test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings` and the snubber's test at a wrong rate become ordinary passing tests.
- *The sheet's duty test (D).* `test_no_gate_train_passes_more_than_the_200_khz_case` says that no train may pass more gate than the 200 kHz case does. No least period under 5 µs can meet that as written: at the floor a train passes up to 5 / 4.05 = 1.235 times as much. The limit becomes the 200 kHz case's duty times 1.235, with the floor and the ceiling above tested beside it. The owner accepted this change of limit.
- *The longest pulses at the least period (D: judged by the clamp part's pulse rating).* A train whose period sits at the least period, with long pulses, into an empty MID, is a new worst case. It is harder on the clamp than the 200 kHz case by the ratio of the rates, up to 1.235. The 200 kHz case has the worse clamp part at 1.47 W of its 1.5 W at T1's modelled worst leakage, so this one is near 1.7–1.8 W there (scaled, not simulated). It is a burst: it lasts the few milliseconds MID takes to charge, after which the MID trip or the watcher stops the gate, and it cannot come again until MID has been emptied. The 1.5 W is what the part can lose without end. The owner's decision is that the burst is judged as a pulse, by the part's own pulse ratings (Littelfuse SMCJ series, revised 11/20/15). The form below is mine:
  - *Each burst.* The worse part's energy over the whole burst, from its first pulse until the gate stops, stays under what the peak-pulse-power curve allows for one pulse of the burst's length (Fig. 2, p. 3: 1.5 kW at 1 ms, about 0.5 kW at 10 ms, where the curve ends), taken at 60%, the derating curve's figure for a junction that starts at 150 °C (Fig. 3, p. 4). A burst longer than 10 ms is held to the 10 ms figure, about 3 J. First sum: 1.8 W for 4 ms is 7 mJ, against about 2 J.
  - *Each clamp pulse.* Its peak power in one part stays under the same curve at 1 µs, its shortest (about 28 kW, 17 kW at 60%). First sum: about 0.3 kW for about 0.1 µs.
  - *Bursts that repeat.* The pulse rating is for a pulse that does not repeat (the datasheet's note 1). So the worse part's mean power over a whole repeat, from one burst's start to the next's, with the bursts coming as fast as the board can empty MID and with the load that makes it worst, stays inside the 1.5 W. The 1.5 W also holds every case that a load can sustain. If some load takes the mean past 1.5 W, the item comes back to the owner.
  - The test records each figure and its share of the rating, so the margin is on record. For information only, the datasheet's typical thermal curve (Fig. 6, about 0.35 °C/W at 10 ms) puts the junction's rise in one burst under 1 K.
  - Today's 200 kHz test keeps its 1.5 W, which it meets. The primary's peak in the new case is expected as at 200 kHz, 10.1–10.5 A against 10.3 A: that part is held as a strict known-open with the ring item of section 9.

**Firmware.** The channel controller's period must not be set shorter than 5.0 µs, or pulses are dropped. That is a loss of power, not a hazard.

### 5.2 RUN gets two more causes to clear

Today U313 clears the RUN latch for the button, `RUN_OFF` and a low 3V3P. Its three inputs are used. One more SN74LVC1G11 after it adds two causes:

- **MID over its limit**, from the watcher's optocoupler (section 6), through a filter of about 1 µs and one of the two spare Schmitt buffers of U105.
- **10 V low.** A TPS3809K33, a type the module has, on a divider from the 10 V rail. It must act between 6.13 V, under which the MOSFET's gate is no longer fully driven, and 9.7 V, the lowest 10 V in normal use, with every tolerance. First sum: 7.1–8.0 V. It releases 120 ms or more after 10 V returns, as U314 does for 3V3P. Below about 3 V on the rail the supervisor's own output is not defined; the gate driver's own lockout, 3.45 V at the least, already holds the gate there.

Clearing RUN turns the gate off, sets the isolated side's trip latch through `OUTPUT_ENABLE`, and shows on `RUN`, which the primary controller reads. Only a new rising edge of `RUN_SET` sets it again, and not while a cause holds it clear.

### 5.3 VIN alone cannot lift the gate

With the 10 V rail at 0 V the gate driver has no supply, and only R404 (10 kΩ) holds Q401's gate while VIN rises. A Schottky diode of a type the module has (BAT46WJ) goes from the gate to the 10 V rail. With the rail at 0 V it holds the gate one diode drop above it. The charge goes into the rail's own capacitors on the module, 57 µF, which it cannot lift. With the rail up, the gate never exceeds it and the diode does nothing.

It must hold the gate under 1.10 V, the limit that is there, with VIN rising at 5.5 V/µs. First sum: the current through the MOSFET's reverse-transfer capacitance is about 5 mA at most, where the diode drops under 0.5 V.

### 5.4 A step on 10 V

One more 10 µF 50 V 1210 capacitor, the kit's, on VCLK beside C625. VCLK's least capacitance goes from 3.64 µF to about 10.9 µF, so the fastest rise goes from 7.28 µs/V to about 21.7 µs/V, against the 15 µs/V the supervisor needs (first sum, on the same capacitance figures as 3V3P's). The regulator's output range, 1.5–47 µF, and the dip that both regulators' start makes on the 10 V rail are checked with it.

### 5.5 `RUN` and `TX_P`

A 470 Ω resistor, a value of the kit, in series with each, on the module between the logic and the connector's pin. U310 stays on U311's side of `RUN`'s resistor, so a controller pin driven high by mistake cannot enable the gate. With two outputs opposed, at most 7.7 mA flows. Against the 5.1 kΩ pull-down that the controller may have on `RUN`'s pin, the pin still reads 2.96 V, above the 2.52 V it needs (first sum).

## 6. Across the barrier: the MID watcher

**What it does.** When MID passes its limit, RUN is cleared on the input side. On the isolated side it takes its power from MID itself, so it works with every isolated rail lost.

**Circuit.** A divider from MID to COM feeds the reference pin of a shunt reference of the TL431 kind. Its cathode draws current from MID through series resistors, the optocoupler's LED and 10 V Zener diodes of the type the module has. The Zeners keep the reference's cathode inside its 36 V rating and take part of the heat. A resistor across the LED carries the reference's own current, so the LED stays dark below the limit. The optocoupler has a logic output and is supplied from 3V3P on the input side; its output feeds section 5.2.

**What it must do:**

- It never trips at or below 35.6 V: the isolated MID trip's highest level, 35.27 V, what one more pulse adds, 0.05 V, and a margin.
- RUN is cleared before MID passes 40 V, at the fastest rise the input side can give once the least period is in, without and with the test jumper. First sums: about 10 V/ms without the jumper and about 15 V/ms with it, into MID's least 316 µF; a trip level of 37.4 V nominal, 35.6–38.2 V with a 0.5% reference, 0.1% divider resistors and the reference's shift with its cathode voltage; so about 100 µs from the level to the gate's last pulse, of which the parts are expected to need about a tenth.
- At rest it takes at most 1 mA from MID, about 30 mW. The flyback's efficiency is already under its limit by more than that (section 9).
- Its parts stay inside 60% of their ratings with MID held at the trip level, and inside their absolute ratings at 50 V.
- **The optocoupler** has a logic output, a supply range that takes 3V3P, a rated common-mode immunity of 20 kV/µs or more, and datasheet limits for its LED threshold current and its delay. The barrier capacitor C504 is not assumed fitted, so COM may step against GNDP at every switching edge, and a plain phototransistor part has no rating for that. It meets the barrier: 500 V DC or more, and 1.5 mm or more between its two sides along the surface.
- The LED's current at the trip is at least twice the highest threshold current the optocoupler's datasheet gives.
- The optocoupler's output passes a filter of about 1 µs and a Schmitt buffer before it reaches the latch, so a spike at a switching edge cannot clear RUN.
- With 3V3P off the optocoupler's output is not defined; nothing on the input side runs then.

**The two new part types** are the shunt reference and the optocoupler. The builder picks each by JLCPCB's stock.

**What rests on typical figures.** A shunt reference's speed is given as a typical value. The delay sum carries a labelled allowance for it, and the trip level and its delay are measured on the first board (section 9).

**The test jumper.** With the jumper fitted the watcher stops repeated pulses as it stops any other cause. The rule of single pulses with MID watched (channel design, section 4.4) stays as good practice; it is no longer what keeps MID safe.

## 7. Isolated side

### 7.1 When 3V3 is bad

Today KILL rises with 3V3 lost only once 3V3 is under about 0.15 V. With MID and OUT up, the ADC's clamps hold a lost 3V3 at 1.43 V. There the trip latch is under its retention voltage and may release KILL, and the rectifier's driver may read `RECT_DRV` as high.

**Change.** One more TLV3201, on +5V, compares 3V3 with a level between 1.7 V, under which the logic's outputs are no longer guaranteed, and 2.87 V, above which the supervisor has not yet set the trip latch. First choice: the trips' 2.5 V reference. Its output, "3V3 bad", does two things:

- It turns off Q703, one of the two transistors that hold KILL low, through one more BSS138 on Q703's gate. KILL then rises from MID, as it does today when +5V is lost.
- It drives the spare inverting input of U402, the rectifier's driver, which is tied to COM today. The rectifier's gate is then low whatever `RECT_DRV` does.

**What it must do:**

- With 3V3 anywhere from 0 V to the comparator's level, and +5V up, KILL rises with MID from 3 V up, and the rectifier's gate stays low.
- With +5V lost, nothing changes from today: Q703 is off and KILL rises; the rectifier's driver follows `RECT_DRV`, and with +9V3 lost too it has no supply.
- In normal use it changes nothing: the comparator's level is under the supervisor's, so "3V3 bad" can only change while the trip latch is already held set.
- +5V and the comparator's inputs cannot power 3V3, and 3V3 cannot power +5V, by the same count as the sheet's other parts.

### 7.2 Three smaller fixes

- **U720's discharge peak.** Two 10 Ω resistors in series with the switch that empties the rectifier's on-time ramp, with R725 moved to the switch's side of them, as the channel design's row gives it. The on-time limit's most goes from 4.826 to 4.858 µs, of 4.9 µs.
- **The bleed's turn-off.** One more UCC27517A between U404 and the bleed MOSFET's gate, as the row gives it. The bleed then conducts at most 2 µs longer at each turn-off, the figure its sums allow.
- **A lost `TRIP_PWM`.** The first stage of the threshold's filter gets a smaller resistor of the kit, so that with every part at its slow end the trip comes inside 1.2 ms (1.332 ms today). The threshold stays within ±(2% + 100 mV) with the larger ripple. First sum: 3.4 kΩ in place of 4.7 kΩ.

## 8. The connectors

Outlet pin 9, a spare beside the COM pin, becomes a second COM pin. An open COM pin is then harmless without any part on the base. R1204, the 220 Ω resistor that covered it on the carrier, leaves the carrier, and with it the case where the output's return could go through it. One spare pin remains on the isolated side and three on the input side.

The resistors of section 5.5 are on the module and change no pin.

## 9. What stays open, and what closes each

| Item | Figure today | What closes it |
|---|---|---|
| One clamp part's heat | 0.932 W of 0.9 W | T1's leakage, measured on bare boards (D). 0.41 µH or less brings it inside. Otherwise a third clamp part or a higher clamp voltage, as the channel design's row gives; a position for the third part is drawn now, closed in copper |
| The ring over the 9 A trip's window | Up to 11.01 A of 10.3 A | The same measurement (D). The cases with T1 and the trip both at their worst are over at any leakage; they come back to the owner with the measured figure |
| The longest pulses at the least period: the primary's peak | Expected as at 200 kHz, 10.1–10.5 A of 10.3 A (not simulated) | Simulated in the plan; then the same measurement as the ring. The clamp in this case is judged by its pulse rating (D, section 5.1) and is expected to pass by a wide margin, so it is not on this list unless the plan's simulation says otherwise |
| U709 and U716's discharge peaks | 913 mA of 285 mA, for about 1 ns | The cure spends dead time, and dead time A rests on assumed delays. A is measured on the first board; then the resistors are fitted or the item is accepted. Their positions are drawn now, closed in copper, to be cut if they are fitted |
| The efficiency limits | 89.4% of 90%, 91.2% of 91.5% | Measured on the first board. This design adds a few nanoseconds of dead time and about 30 mW |
| +9V3 at the board's loads | 7.44 V of 7.5 V | Measured on the first board at its real loads |
| Housekeeping's start | 0.455 ms of 0.42 ms | The same |
| Housekeeping's input power | 1.13 W of 1.0 W | The same; then the owner accepts the figure or the loads are cut |
| The watcher's trip level and delay | New | Measured on the first board: the level inside 35.6–38.2 V, the delay inside its allowance |

Each keeps its strict known-open test, so a figure that moves either way fails. The positions closed in copper add no part type and nothing to fit.

## 10. How it is checked

- **Each known-open test that a fix closes** is turned into an ordinary test first and seen to fail on the drawn sheets; the fix then makes it pass. The tests are the ones the channel design's rows name.
- **The least period**, on the sheet's simulation: trains at 1 MHz and above, the trains of today's test (150 ns on and off, 180 ns on and 140 ns off), trains of 4.90 µs and 5.0 µs period with 4.25 µs pulses at every tolerance corner with none of their pulses cut, the least time between accepted rises at every corner, a rise swept across the edge of readiness, `GATE_SRC` held high, pulses shorter than the blanking, and the same with the test jumper.
- **The power stage** with the least period in: the 1 MHz train; and the longest pulses at the least period into an empty MID, run until the gate stops, for the burst's energy and each pulse's peak against the clamp part's pulse rating, and repeated with a load across the range the output can take, for the mean against 1.5 W.
- **The watcher**, by sums on datasheet limits for its level, its parts' stress and the barrier; and in simulation with the reference and the optocoupler modelled at their limits: MID driven up at the fastest rise stays under 40 V, without and with the jumper.
- **3V3 bad**: 3V3 stepped and swept from 0 V to its normal level with +5V up and with +5V lost.
- **The supplies**: the tests for VIN alone, a 10 V step and a sagging 10 V, as written.
- **The joined netlist**: no module output meets a controller pin directly; an open COM pin with the second one in place.
- **The caps**: the cap test at `U` 30 and 112 in all, changed first.
- **The fit**: the fit tool's length with the new parts, against the 150 mm limit.
- **Limits unchanged**, checked in each task's diff, as in the module design.
- **Full runs at the end**: `make JOBS=2 test-hardware`, `make test-unit`, and the simulation tests that read the changed sheets. At most four simulations at once on this machine, two if it is loaded.
- **Documents**: the parts lists, the schematic PDFs, and the changes in section 12.

## 11. Size and cost

- **Part types**: 112, two more. About £1.40 for each at every assembly order.
- **Parts**: about 14 small integrated circuits and transistors and about 30 resistors, capacitors and diodes, nearly all of types the module has. A few pounds a module (my estimate); the live quote decides.
- **Length**: my estimate is 4–7 mm more, to about 133–136 mm. The fit tool gives the figure once the parts are drawn. Over 150 mm the design comes back to the owner.
- **Power**: about 30 mW from MID for the watcher, and the logic's microamps.

## 12. Changes to earlier documents

- **Channel design, section 4.4**: the gate's rate, the test jumper, KILL and "While 3V3 falls" are rewritten to what this design does. Section 4.3's bleed and section 4.5's VCLK follow.
- **Channel design, section 12**: each row named in section 4 above gets its outcome and its tests; the rows of section 9 above say what closes them.
- **Module design**: section 5's connector counts (one spare on the isolated side), section 6's length, section 12's cost, and section 15's risk rows. The row that calls the two leakage items "settled before layout" becomes "open until the leakage is measured on bare boards" (D).
- **`hardware/channel/connectors.csv`, `pins.md` and the carrier**: outlet pin 9, and R1204 removed.
- **Channel design, section 7.1** (the test order): T1's leakage on a bare board, the watcher's level and delay, dead time A, and the housekeeping figures are added to what is measured.

## 13. Left to the builder

- The exact logic of the least period, inside section 5.1's list.
- The part numbers of the shunt reference and the optocoupler, and every value this document gives as a first sum.
- Whether the comparator of section 7.1 takes its level from the trips' reference or from a divider on +5V.
- The models of the two new parts for the simulation.
- References, sheet placement, and how the work is split into tasks.

## 14. Risks

| Risk | What is done about it |
|---|---|
| The least period's floor and ceiling have about 1% of margin each, on first sums | It is proved in simulation first, at every tolerance corner. If the two cannot both be met, the builder says so before drawing more. The fallbacks then come back to the owner: a snubber resistor with more rating lowers the floor, and a crystal for the channel controller raises the ceiling |
| The watcher's level is reached in normal use | 0.3 V between the isolated trip's highest level and the watcher's lowest, a small filter at the reference, and the level measured on the first board |
| COM steps against GNDP at each switching edge and the optocoupler answers it | A part with a rated common-mode immunity, the filter and the Schmitt buffer; the trip is watched in normal running on the first board |
| The optocoupler's LED weakens with age | The LED driven at twice its highest threshold current |
| The added gate delay costs efficiency or dead-time margin | Counted in the interlock's sums; the efficiency is measured on the first board |
| The module grows past what the 160 mm case takes | The limit stays 150 mm; the 220 mm case is the agreed fallback |
| A second part across the barrier weakens it | The barrier's distances are checked by rule in layout, the optocoupler included |
| A fix interacts with a start or stop that was never simulated | The supply tests of the module design are run again with the fixes in |

## As built (2026-12-31)

The text above is as the owner approved it. This section lists where the drawn sheets, or the figures worked out from them, differ from it. It decides nothing. The channel design's section 12 has the full rows. Each test named holds its limit; the figure beside it is what the test's sum or simulation gives. "Known open" means that the limit is not met: a strict test records the figure and fails if it moves.

| Section | As built | Tests |
|---|---|---|
| 5.1, least period | Two passed rises are 4.0986 µs apart at the least by the sums (floor 4.05 µs) and 4.23 µs simulated. A rise is passed again 4.78 µs after a passed one by the sum and 4.82 µs at the most simulated, with 50 mV stepping on GNDP (ceiling 4.85 µs). With the test jumper the least is 9.6566 µs (9.2 µs). The ceiling's sum takes a typical 10 pF of the switch, so it is a sum and not a bound | `test_timer_sums_are_inside_their_windows`, `test_accepted_rises_are_at_least_the_floor_apart`, `test_the_ramp_is_ready_within_4_85_us` |
| 5.1, what it costs | The gate's path gains up to 22.0 ns on the rise and 6.2 ns on the fall, where the first sums gave 8–16 and 8 ns. So the interlock's sum A needs 234.3 ns, not 228.1, against the same 263.7 ns at the least. Ten more packages do it (U317–U326), not about six; no test holds that count | `test_hw_common_holds_the_drawn_least_period`, `test_interlock_sums_allow_for_the_link` |
| 5.1, blanking | The input side's blanking is 158–317 ns, where the text has 157–302 ns. The 150 ns holds for rises 4.90 µs or more after the one before | `test_timer_sums_are_inside_their_windows`, `test_a_train_at_the_ceiling_keeps_its_blanking` |
| 5.1, the rectifier's blanking | "150 ns at least" is true of the rectifier's blanking too only if its ramp has been emptied. After a gate pulse shorter than 188 ns (by sum; the test holds 200 ns) it is not. Known open: 47.0 ns after almost no pulse, and 131.6 and 116.4 ns after firmware's shortest, 100 ns, at `GATE_OUT` and at `GATE_CMD` | `test_the_blanking_after_a_short_gate_pulse` |
| 5.1, one burst | The worse clamp part takes up to 8.74 mJ in a burst and up to 358 W at a pulse's peak (simulated), where the first sums gave 7 mJ and about 0.3 kW. Both are far inside the pulse rating, as the next row says. The tests hold the rating and record these two figures without holding them | `test_a_burst_at_the_least_period_stays_inside_the_clamps_pulse_rating` |
| 5.1, the longest pulses | The burst passes the clamp's pulse rating by a wide margin (0.48% of the energy, 2.1% of the power), for a junction that starts at up to 150 °C; the part's curve gives nothing above that. But with the bleed on and 1.8 or 2.2 A drawn MID never charges, and the worse clamp part takes 2.63 or 2.39 W without end, over the 1.5 W; so does a train started again at once at 1.0 A (1.88 W) and 1.8 A (2.64 W). The primary peaks at up to 13.07 A, over T1's 11.4 A point. All known open | `test_a_burst_at_the_least_period_stays_inside_the_clamps_pulse_rating`, `test_repeated_bursts_keep_the_clamp_inside_its_continuous_rating`, `test_bursts_restarted_at_once_keep_the_clamp_inside_its_continuous_rating`, `test_the_primarys_peak_in_a_burst_at_the_least_period` |
| 5.2, 10 V low | The supervisor acts at 7.71–8.23 V, where the first sum gave 7.1–8.0 V | `test_a_sagging_10v_never_leaves_the_gate_half_driven` |
| 5.3 | The diode, D404, is an ES1D, the clamp's type, not a BAT46WJ. A BAT46WJ may leak 600 µA at 100 V and 85 °C, its hottest figure, which would lift the gate to 6.1 V through R404. With the ES1D the gate stays at 0.916 V as VIN rises alone, and its leakage lifts it by 1.017 V, both of 1.10 V | `test_vin_alone_cannot_lift_the_gate`, `test_the_gate_diodes_leakage_cannot_lift_the_gate` |
| 5.5 | Opposed outputs carry 7.79 mA at the most (first sum 7.7). `RUN` reads 2.788 V at the least (first sum 2.96), with the controller's pull-down taken 20% low, which is assumed. "Cannot enable the gate" is shown with 3V3P at 3 V or more | `test_opposed_outputs_stay_inside_their_ratings`, `test_run_still_reads_high_through_its_resistor`, `test_a_controller_pin_driven_high_cannot_enable_the_gate` |
| 6 | The watcher acts at 35.70–38.29 V. Its delay is taken as 205 µs, not about 100 µs, because the shunt reference's response is estimated at 192 µs from a typical plot. MID then reaches 41.92 V by the sum (42.13 V with the jumper) and 40.02 V at the worst corner simulated (39.92 V with the jumper). MID under 40 V is known open until the response is measured: 83.5 µs or less holds the sum, 78.3 µs with the jumper too; 180 µs or less (190 µs) holds every corner simulated. The estimate is over both marks, so without the jumper the watcher is expected to miss 40 V by a little, unless the part is faster than the typical plot | `tests/test_hw_watcher.py`, `test_run_is_cleared_before_mid_passes_40_v`; `test_mid_driven_up_stays_under_40_v`; `test_mid_stays_under_40_v_at_the_references_pass_mark` |
| 6, MID's fastest rise | Simulated, 17.7 V/ms without the test jumper and 18.7 V/ms with it from an empty MID, where the first sums gave about 10 and 15 V/ms. From 35.6 V up it is 9.18 and 8.81 V/ms at the corner that charges MID fastest | `test_mid_rises_no_faster_than_recorded`, `test_mid_rises_slower_over_35_6_v_than_from_empty` |
| 6 | The optocoupler is rated for 20 kV/µs, as asked, but the primary drain's modelled edges are faster over 1 ns. Known open until measured | `test_the_drains_fastest_edge_is_inside_the_optocouplers_immunity` |
| 7.1 | `V3_BAD` holds KILL up and the rectifier off with 3V3 anywhere under its level and +5V in its range. Four cases are known open: until it answers a step of 3V3 (KILL up to 860 µs late, the rectifier's gate up to 843 µs); KILL with +5V resting between 0.160 and 3.10 V; a housekeeping stop, in which +5V crosses that band and may come to rest in it; and the rectifier with +5V under 2.75 V | `test_3v3_anywhere_under_its_level_keeps_kill_up_and_the_rectifier_off`; `test_a_step_of_3v3_leaves_kill_and_the_rectifier_to_the_logic`, `test_kill_with_3v3_bad_and_5v_resting_part_way`, `test_kill_while_both_rails_fall_together`, `test_the_rectifier_with_3v3_bad_and_5v_too_low` |
| 7.1, +5V lost | "Nothing changes from today" is true of what KILL and the rectifier's driver do, with +5V lost and at rest, but one margin is smaller: Q703's gate is at 0.101 V, where it was at 0.070 V, against the 0.146 V allowed. Both are near-nominal; with each resistor at its own worst end it is 0.104 V, by a script that no test holds. "With +9V3 lost too it has no supply" takes U604 as passing nothing from +9V3. If it goes on conducting after a housekeeping stop, both rails may rest at up to 1.39 V, and then only the driver's own lockout holds the rectifier's gate | `test_kill_rises_with_a_rail_lost`, `test_with_5v_lost_nothing_changes`; the 1.39 V, `test_kill_while_both_rails_fall_together` (known open) |
| 7.2, the filter | The first stage's resistor is 3.01 kΩ + 1 kΩ, not 3.4 kΩ. A lost `TRIP_PWM` raises KILL at 1.193 ms of 1.2 ms with the parts at their slow end | `test_a_lost_threshold_signal_trips_at_the_worst_case` |
| 9, the ring | Up to 11.09 A of 10.3 A, where the text has 11.01 A. With the blanking at 317 ns two more cases are over, both at 0.325 µH of leakage with VIN returning at a pulse: the ring with nominal parts on the carrier's network, 10.33 A; and the current as the drive ends with T1 and the trip at their worst, 10.42 A. All known open | `test_vin_returning_meets_the_9a_trip` (`RING_RECORDED`, `ENDS_RECORDED`) |
| 9, the 200 kHz train | Firmware's normal rate from an empty MID. With nominal parts and no load 10.62 A of 10.3 A at 0.325 µH and the longest blanking, and inside otherwise. With 2.2 A and the bleed on MID 10.82 A, and 10.301 A at 0.43 µH. With T1 and the trip at their worst every case is over: 10.55–11.14 A, 11.13 A at 0.43 µH. All known open, and under T1's 11.4 A | `test_at_200_khz_the_primary_stays_inside_the_trip_window`, `test_at_200_khz_the_primarys_peak_with_a_load_and_at_the_high_corner` |
| 9, efficiency | 91.10% of 91.5% at 28 V, where the text has 91.2%. At 20 V it is 89.39% of 90%, as in the text. Both known open. The test holds that they are under the limits; the figures are the results page's | `test_efficiency_meets_the_design_limits`; `docs/results/stage1-simulation.md` |
| 11, parts | 71 more fitted parts (522 to 593): 16 integrated circuits and one transistor, where the estimate was about 14, and 54 resistors, capacitors and diodes, where it was about 30 | No test: counted from `hardware/channel/bom.csv` at commit `b9ece33` and as it is now |
| 11 | 112 part types of 112, 593 fitted parts by the parts list, and 135.61 mm with the heat copper on inner layers | `test_part_types_stay_under_the_cap`; `tests/test_hw_board.py`, the length; the count of fitted parts is `hardware/channel/bom.csv`'s and no test holds it |

# μPSU channel module: design

Date: 2026-12-24. Status: approved by the owner on 2026-12-24, with the button's debounce kept beside the button (section 4) and the case's figures read from Hammond's drawings (section 6). The schematics were drawn by 2026-12-26: sections 6 and 12 give the length and the cost that came of them. The [protection gaps design](2026-12-27-protection-gaps-design.md) has since changed the circuits: the connector counts, the length, the part types and the risks below are as drawn on 2026-12-30.

This turns the single-channel test board into a plug-in module that the finished instrument reuses. It revises [the channel board design](2026-12-16-channel-board-design.md) ("the channel design" below) and takes in [the cost-down revision](2026-12-23-channel-board-cost-down-design.md) ("the cost-down"). The channel design stays the authority for what the channel's circuits do. This document changes which board each circuit is on, the board's shape, and how it is tested.

Decisions marked **D** were made by the owner. Everything else is proposed.

## 1. What this is and why

The drawn test board came to about £850, and about £740–750 after the cost-down. All of that would have been spent on an interim board: the finished instrument was to be a new three-channel board. The owner cannot justify that for a board that is thrown away (D).

So the channel becomes a **module** (D): a small board that holds one channel and plugs into another board. For testing, that other board is a cheap **carrier** soldered by hand. In the finished instrument it is the **base board**, which holds everything the channels share. Two modules are built now. If they pass their tests without a board change, they are CH1 and CH2 of the finished instrument.

### Goals

- A module holds only the circuits that are unique to one channel. Anything the channels can share is on the base board (D).
- Two modules and their carriers cost clearly less than the cost-down board, and the modules are not interim.
- The module's outline, its two connectors and its height above the base are fixed now, so that the base board and the case can be designed later without changing the module.
- Everything the channel design's test order measures can still be measured, with one module on one carrier.
- The cost-down's changes are made in the same pass.

### Non-goals

- The base board: USB-C, USB PD, the shared 10 V converter, input protection and monitoring, the primary controller, FTDI chip, relays, panels. It gets its own design.
- CH3, the 6 V 3 A module. It will use the same outline and connectors.
- The protection gaps the schematic's review left open (the gate's pulse rate, MID while the isolated 3.3 V falls, KILL with 3.3 V lost, a repeated test pulse). They keep their own design, straight after this one and before layout, as the cost-down already said.
- Layout. This document sets what the layout must meet.
- Keeping the modelling tools used for T1 (section 8). They were a throwaway study.

### What would make this a failure

- A module that works only on the carrier: it needs something from the carrier that the base board cannot give in the case.
- A connector pin left open, a missing base, or the supplies arriving in a different order, lets the gate run or puts a voltage on the output.
- The module passes its tests but cannot be reused, because its outline, connector positions or height do not fit the case.
- A limit is loosened to make the move or a cheaper part pass.

## 2. Constraints

| Constraint | Value |
|---|---|
| Case | Hammond 1455U1601BK (191 × 66 × 160 mm outside) is the target; 1455U2201BK (191 × 66 × 220 mm) is the fallback (D). Both are the same extrusion, for a board 186 mm wide in slots. Front and rear panels will be circuit boards (D) |
| Controls and connectors | Every button, indicator, socket and outside connector is on the base board or its panel boards (D). The module has none |
| Stack | The module sits flat above the base board on pin headers (D) |
| Module width | 56 mm (section 6) |
| Module length | 125 mm or less is the goal, for the 160 mm case. 150 mm is the limit |
| Assembly | JLCPCB fits the module, through-hole parts included (D, 2026-12-23). T1's core and T2 are fitted by hand, as before. The carrier is through-hole only and soldered by hand (D) |
| Test supplies | A bench supply gives the input, and a second bench output gives 10 V (D) |
| Isolation, input range, protection, ambient | As the channel design, section 2 |
| Spending | Nothing is ordered until the owner approves the finished layout and a live quote |

## 3. Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| A stripped test board with only the core loop | About £550–600 by a rough count, and none of it reused | Dropped by the owner |
| Straight to the three-channel board | About £1,500–1,700 for the minimum two, on a design whose transformer, noise and heat have never been built | Dropped |
| **Module stacked above a base board on pin headers** | Cheapest connectors. The test carrier is a small copy of the final base. The shared circuits fit under the modules. The module's top face is about 19 mm above the case's floor | **Chosen by the owner** |
| Module end to end between a rear and a front board | Lower, with air on both sides. Needs right-angle connector pairs, two extra boards, supports for the modules and the deeper case | Dropped |
| Module soldered down by plated edges | Cannot be unplugged, and edge plating costs extra | Dropped |
| One-piece three-channel board later, from the same layout block | The cheapest finished product, but the two test boards are thrown away | Dropped: it is the cost the owner ruled out |

## 4. What goes where

The schematic already has the right seam: the `channel` sheet against the `input`, `primary` and `bench` sheets. The table gives where each circuit ends up.

| Circuit | Now | Module | Carrier (testing) | Base board (later) |
|---|---|---|---|---|
| Flyback, T1, clamp, rectifier, MID, bleed, ripple filter | Channel | Yes | | |
| Housekeeping driver, T2, isolated rails | Channel | Yes | | |
| Isolator and its buffers | Channel | Yes | | |
| Input-side trips, blanking, on-time limit, RUN latch | Channel | Yes | | |
| Isolated-side trips, linear stage, DAC, ADC, channel controller | Channel | Yes | | |
| The flyback's own input ceramics | Channel (flyback sheet) | Yes | | |
| 10 V reservoir: the 47 µF hybrid capacitor and a 10 µF ceramic | Input sheet | Yes: section 5 | | |
| 3V3P regulator (from 10 V) | Input sheet | Yes: my call, below | | |
| Test jumper, its warning light, and the 1 MΩ that lets the controller read it | Primary sheet | Yes: my call, below | | |
| Button's input buffer, with hysteresis, and its pull-up | Primary sheet | Yes: below | | |
| Button's debounce resistor and capacitor | Primary sheet | No (D) | With the button | With each button |
| 10 V converter | Input sheet | No (D) | Second bench output | One, shared |
| Reverse protection, input monitor and its sense resistor | Input sheet | No (D) | None (D) | One set |
| Input filter inductor, bulk capacitor and its damping resistor | Input sheet | No | Through-hole bulk capacitor and resistor | One set |
| Input suppressor | Input sheet | No | One through-hole part: my call, section 7 | One |
| Sockets and fuse | Input sheet | No | Yes | Fuse; USB-C in place of sockets |
| Primary controller | Primary sheet | No | Nucleo | One |
| Button, indicators | Primary sheet | No | One button, one three-colour indicator | One of each for each channel, as the spec asks |
| Fan driver and thermostat | Primary sheet | No | Fan header on 10 V, always on | One |
| Output sockets, coaxial output, load step, debug header | Bench sheet | No | Yes | Sockets and relays |

Three small parts stay on the module although something like them is shared. The first two are my calls:

- **The 3V3P regulator stays on the module.** It is one small regulator of a type the module already uses for the housekeeping clock. Made from the module's own 10 V, the trip logic's supply rises and falls with the gate driver's, which is how every start and stop was checked. Brought from the base on its own pin, it could be present without 10 V or missing with it, and each of those cases would need checking. This departs from "anything shared moves", so it is the owner's to overrule.
- **The test jumper stays on the module**, with its warning light. The saturation test mode must not be selectable from a connector pin: a pin can be driven by firmware, and the mode raises the current trip. The controller still only reads the jumper, through 1 MΩ.
- **The button is debounced beside the button, and the module only receives it** (D). The switch, its series resistor and its capacitor are on the carrier, and later on the base beside each channel's button. The module keeps the pull-up to 3V3P and a buffer with hysteresis. The buffer is there because the RUN latch's logic needs a fast, clean edge whatever the base sends, the same treatment the controller's other signals already get. This is the present circuit, split at the connector. The primary controller reads the debounced line on its own board through a series resistor, large enough that a pin wrongly set as an output cannot hold the line high against a pressed button.

The circuits that leave are not thrown away. Their drawings, scripts and tests (reverse protection, suppressor, input monitor, 10 V converter, fan driver, thermostat) move to `hardware/base/`. They are the start of the base board's design and are not in this order. A test that stands alone keeps passing. Where a circuit ran from 3V3P, it is drawn against a 3.3 V rail of the base's own, which that design will supply. A test that needs the whole board is dropped, with a line in `hardware/base/` saying what it checked.

The known-open items that belong to the circuits that leave (the fan's share of the 10 V rail, housekeeping's draw as seen from the input) move with them. The module's own housekeeping draw at its 10 V pins, 1.13 W against 1.0 W, stays a known-open item of the module.

## 5. The two connectors

Two 2.54 mm two-row pin headers on the module's underside, pins down: one at the back end in the input side's area, one at the front end in the isolated side's area. The carrier and the base carry the matching sockets. No pin of one connector is in the other's side of the barrier.

**Input-side connector, ground GNDP, 26 pins:**

| Pins | Signal | Notes |
|---|---|---|
| 4 | VIN | 4.5–29.4 V. At most 3 A a module in normal use; the pins are rated 3 A each |
| 6 | GNDP | |
| 2 | 10V | 9.7–10.3 V at the pins, the window every check already assumes. The module draws up to about 0.15 A and keeps its own reservoir |
| 1 each | RUN_SET, RUN_OFF, HK_OFF, BOOT0_P, RX_P, TRIP_PWM_P, TEST_PULSE | From the primary controller |
| 1 each | RUN, TX_P, TEST_FITTED | To the primary controller. RUN and TX_P through 470 Ω each on the module; TEST_FITTED through the module's 1 MΩ, so the pin is the net `TEST_FITTED_IN` |
| 1 | BUTTON | The debounced button line: a switch to GNDP through its resistor, with its capacitor. The module pulls it up |
| 3 | Spare | Not connected on the module |

**Isolated-side connector, ground COM, 16 pins:**

| Pins | Signal | Notes |
|---|---|---|
| 3 | OUT | 1.5 A now; three pins leave room for CH3's 3 A |
| 3 | OUT_RTN | |
| 1 | OUT_SENSE | Joined to OUT at the output socket, on the carrier or base. The module holds it if the pin is open, as now |
| 2 | COM | Pins 9 and 10, so the board keeps its isolated-side ground with either open (protection gaps design, section 8) |
| 1 each | +5V, 3V3 | For the load-step driver and the debug probe. A few milliamps |
| 1 each | LOAD_STEP, NRST, SWCLK, SWDIO | |
| 1 | Spare | Not connected on the module |

Rules for both:

- **Every signal the module receives whose resting level `pins.csv` gives as low or high has that resistor on the module**, as `pins.md` already requires of the receiving side. With a pin open or no base fitted, the gate is off and the output is off. The debug pins rest at any level, as now.
- **A signal from the primary controller reaches the module's logic only through a part that passes no current with its supply off**, as now, so a controller that is powered alone cannot lift 3V3P.
- **Either supply alone is safe.** VIN and 10 V now come from two sources. With VIN alone nothing runs. With 10 V alone, housekeeping and the controllers run and the flyback has nothing to switch. Both cases, and both orders of arrival and removal, leave the gate off or harmless and the output below 1 V. **Two parts of this are not held.** The output below 1 V rests on KILL staying up as the isolated rails go, which is not guaranteed (known open in the channel design's section 12, `test_output_with_every_rail_lost_and_kill_not_held`). The other is the primary's current when VIN returns, and is known open in the channel design's section 12, where the parts that hold the rest have their rows: a diode on the MOSFET's gate for VIN alone, 10 µF more on VCLK for a step of 10 V, and a supervisor on 10 V that clears RUN as it sags. (Two cases are outside those sums: VIN rising with 10 V held part of the way up, and a short on 10 V.) When VIN returns with the gate commanded, the primary's current rings over the trip's window.
- **10 V may arrive as a step or as a slow ramp.** The converter gave a 4.7 ms soft start; a bench output or the base may not. The start cases are run with 10 V rising in 10 µs, in 4.7 ms and in 100 ms. The module's reservoir on 10 V is what the 3V3P regulator's start draws on, as now.
- Modules are fitted and removed with the power off.
- One table, `hardware/channel/connectors.csv`, gives each pin's number, signal and direction. The module, the carrier and later the base are all drawn from it.

## 6. Outline, stack and case

**The case, from Hammond's drawings of the 1455U1601 and 1455U2201** (supplied by the owner):

| Figure | Value |
|---|---|
| Inside width at the slots' floors | 186.48 ±1.20 mm, for a 186 mm board |
| Inside width between the slot ribs' tips | About 181.5 mm. Not dimensioned; measured from the drawing's own geometry |
| Inside height | 61.48 ±0.61 mm |
| Slots | 2.0 mm wide with 1.5 mm ribs, so 3.5 mm apart, up both walls. The lowest is about 5 mm above the inside floor (measured from the drawing) |
| Length | 160.00 or 220.00 mm, ±0.50 mm |
| End panel | 191.00 × 66.00 mm, 1.63 mm thick, so a 1.6 mm circuit board replaces it directly. Four countersunk holes, 4.19 mm, on 181.50 × 58.02 mm centres |

**Width: 56 mm.** Three modules sit side by side between the ribs' tips, with 2 mm between them and 3 mm to each rib: 178 mm. That leaves 3.5 mm at the drawing's nominal width and 2.3 mm at its narrowest. At 56 mm, T1 (36.4 mm), T2 (9.5 mm) and the isolator (5.4 mm) fit across the barrier strip with 4.7 mm spare, which closes that known-open item. The MID watcher's optocoupler (4.2 mm) has since joined them: 55.49 mm of the 56 mm, 0.51 mm spare.

**Length: 125 mm is the goal.** With the 10 V converter gone, the connectors added, and the heat copper of the MOSFETs and the LT3081 carried on inner layers, the fit tool's figures come to about 120–135 mm at this width. That is at the edge of the goal, and the layout decides. Up to 150 mm is accepted, and then the case is the 1455U2201BK. **As drawn, the fit tool gives 135.61 mm: 10.61 mm over the goal, inside the limit.** That is with the heat copper on inner layers; with it on the outer layers the sum is 172.68 mm, over the limit, and stays known open.

**Stack:**

```
                 parts up to 15 mm tall
   ┌───────────────── module, 1.6 mm ─────────────────┐
   │ input side  │      T1       │  isolated side     │
   └──╥──────────────────▄▄▄──────────────────╥───────┘
      ║ header      core, 4.4 mm below        ║ header      11 mm
   ═══╩══════════════ base or carrier ════════╩════════
   back                                              front
```

- Board to board: 11 mm, a standard header in a standard 8.5 mm socket.
- Parts on the module's underside: 2.5 mm at most, except T1's core. The base may then carry parts up to 6 mm under the core and 8 mm elsewhere.
- Parts on the module's top: 15 mm at most. The tallest now is 10.5 mm.
- With the base board in the lowest slot, about 5 mm above the floor, the module's top face is about 19 mm up and a 15 mm part reaches about 34 mm, of the 60.9 mm the case has at its lowest. A 40 mm fan fits.
- **Supports.** Four holes for M3, one near each corner. Each pillar is nylon, or metal that touches only its own side's ground. Their positions and the two connectors' positions go into one drawing that the carrier and the base both use.
- **Airflow.** Front to back along the module's length, as the channel design assumed. The LT3081 stays at the front and T1 in the middle.

The floor plan keeps the channel design's order: input side at the back, T1, T2 and the isolator across the barrier in the middle, isolated side at the front. The fit tool is changed to the module's outline. Its test passes when every region fits inside 150 mm of length, and it records the length reached and whether the 125 mm goal is met. The fit's known-open items then either close or are recorded again against the new outline.

## 7. Test carrier

One carrier for each module: a two-layer board with through-hole parts only, soldered by hand (D).

| On the carrier | Notes |
|---|---|
| The two sockets for the module, four pillars | From `connectors.csv` and the position drawing |
| 4 mm sockets for the input, and a fuse | As the channel design |
| 4 mm sockets or a terminal for 10 V | From the second bench output, set to 10.0 V |
| A 0.5 A fuse and a one-way suppressor of about 13 V on the 10 V input | My call. As drawn, the suppressor is a zener that turns on a MOSFET (Q1101), which holds 10 V under 13.8 V by the test's sums at 1 A and at 3 A. A setting too high, or a reversed lead, blows the fuse only if the supply can give about 1 A, twice the fuse's rating, which opens it within 5 s. With a current limit under about 1 A the fuse may never open, and Q1101, which has no heat sink, carries the current until it overheats. So set 10.0 V before connecting, and switch off if 10 V is over 10.5 V. The builder checks the clamped level against the lowest absolute maximum of the parts on 10 V |
| One suppressor across the input, after the fuse | A one-way 30 V part. It clamps the ringing of bench leads, which the surge checks assumed, and it conducts if the leads are reversed, so the fuse blows. There is no other reverse protection (D) |
| Bulk capacitor with a series resistor | Damps the bench leads' ringing, as R101 and C101 did |
| Nucleo header | Powered from 10 V through a diode, as now. No I²C, fan or thermostat pins are used, so the pin list is drawn again. Fewer hand changes to the Nucleo is a goal |
| Button with its debounce resistor and capacitor, three indicators | The Nucleo reads the button's line through a series resistor. Indicators straight from the Nucleo's pins |
| Fan header | On 10 V, always on |
| Output sockets, coaxial output | OUT_SENSE joins OUT at the socket |
| Load-step switch and terminals for its resistor | A through-hole logic-level MOSFET |
| Debug header | The same 20-pin pinout |
| Test points | For each connector signal |

Nodes inside the module that the test order probes (the gate, the trips, the rails) keep test pads on the module's top, reachable with the module on its carrier.

Reversed input leads are a bench error. The carrier makes one survivable, not allowed: with a bench supply limited below the fuse's rating the fuse does not blow, and the module sits at about −1 V until the leads are corrected. No test is added for it.

No input current is measured on the carrier (D). Efficiency is measured with the bench supply's readings and a meter. The power-budget firmware is tested with the base board.

## 8. T1: what the modelling changes

A throwaway study on 2026-12-24 compared `simulation/planar.py` with three other models: OpenMagnetics, a 2D finite-element solution in GetDP, and a 3D leakage solution. Its notes are outside the repository. The board's windings do not change.

| Figure | `planar.py` | Study | What changes |
|---|---|---|---|
| Primary inductance with 0.14 mm film | 20.1 µH | 21.0 to 23.1 µH; one unvalidated figure of 25–27 µH | The film, below |
| Leakage, ideal turns | 0.36 µH | 0.362 µH | Nothing |
| Leakage, copper as drawn | 0.36 µH, 0.40 worst | About 0.39 µH, 0.43 worst | The models' worst case becomes 0.43 µH |
| Capacitance between windings | 56 pF | 57.8 pF | Nothing |
| Winding loss above the DC figure | Not modelled | 5–10%, 0.11–0.19 W | Recorded |
| Core loss | Not modelled | 0.02–0.06 W typical | Recorded |

- **Film.** The film under the core's legs is chosen by measurement: the primary must read 20 µH ±10% before the core is glued. Expect 0.16–0.18 mm, not 0.14 mm; start at 0.17 mm. This is step 1 of the test order already, now with a stated pass mark. It matters because at 25 µH or more the core could reach 0.32 T inside the current trip's 7.5–10.3 A window. Held to 18–22 µH, the channel design's figure of 11.4 A stands.
- **Leakage.** The cases that use the worst leakage are run again at 0.43 µH, and the bench pass mark for T1's leakage becomes 0.43 µH. **The clamp is then at its limit.** The test allows the two clamp parts 1.8 W between them, 60% of their rating. At 0.40 µH they lost 1.635 W at 20 V in; at 0.43 µH they lose 1.776 W, simulated, so 0.02 W is left. Efficiency at full load falls by 0.2–0.3 points, to 89.4% at 20 V and 91.1% at 28 V, and is already a known-open item. **One clamp part may pass its own limit.** The two are in series, and the SMCJ20A's breakdown is 22.2–24.5 V (Littelfuse, p. 2), so at the worst split one takes 24.5 / 46.7 of the 1.776 W: 0.932 W, over its 0.9 W. It is a known-open item for the owner. **The highest leakage is not the worst case for the primary's current**, so VIN returning and the gate trains are also tested at a modelled floor, 0.325 µH: `planar.py`'s figure for ideal turns at the least board tolerance. The study puts the drawn copper above ideal turns, and no low-tolerance figure for the drawn copper exists. The current as the drive ends stays inside 7.5–10.3 A at both, but for one case at the floor, 10.42 A, which fails its limit (channel design, section 12). The ring's highest instant does not. With VIN returning and nominal parts it is 10.26 A at most at 0.43 µH, and at the floor over 10.3 A in five of eight cases, 10.67 A at most; at the high corner it is over at both, up to 10.79 A and 11.09 A. A 200 kHz gate train into an empty MID gives 10.23 A at 0.43 µH and 10.62 A at the floor, with nominal parts and no load; with a load, or at the high corner, up to 11.13 A and 11.14 A. Each case over 10.3 A is a known-open item (channel design, section 12). **One more known-open item, for the firmware.** From 5 V, 1.5 A through 0.25 Ω of cable, the firmware's low-input shutdown (4.3 V, on a reading about 0.2 V under the true input) now acts as the load arrives, and the output falls (`tests/test_channel.py`). It is marginal: with other ADC noise in the model it passes or fails. Its cause is known, the input path's drop that the firmware does not allow for (channel design, section 10), and it goes to the firmware plan.
- **This is new knowledge about T1, not a change to the design**, so the cost-down's rule against worsening a known-open figure does not reject it. The figures that move are recorded again and reported. No limit is edited. If the clamp passes 1.8 W, it becomes a known-open item for the owner, to be settled with the protection gaps before layout; the likely fixes are a third clamp part or a higher clamp voltage.
- **`planar.py`** keeps its inductance formula, with a note beside it giving the finite-element figures. Its core constant, 8,750 nH, is Ferroxcube's figure for this E core on this plate in 3C95 (data handbook, 2013 pages, p. 357), and stays. The 7,690 nH that the study read is for two E cores (p. 356).
- **Left as drawn:** the gap under every leg, and the secondary's distance from the legs. Both alternatives modelled were 6–13% worse in loss.

## 9. The cost-down, taken in

The cost-down's sections 6 and 7 apply to the module as written: its rules, its resistor and capacitor kits, and its part changes. Approving this document approves them. What differs:

- **Caps on part types fitted by JLCPCB, for the module:**

  | Class | Cost-down cap | Leaves the module | Module cap | If every change passes |
  |---|---|---|---|---|
  | Resistors | 42 | The input damper | 41 | 39 |
  | Capacitors | 18 | The 10 V converter's soft-start part | 17 | 16 |
  | Integrated circuits | 33 | Ideal-diode controller, input monitor, 10 V converter, thermostat | 29 | 29 |
  | Transistors | 9 | Fan switch | 8 (now 9, below) | 8 |
  | Diodes, inductors, connectors and the rest | 24 | Suppressor, two indicator colours, two inductors, four connectors, fuse holder, button; two pin headers arrive | 15 | 15 |
  | **Total** | **126** | | **110** | **107** |

  The transistors' cap is 9 since the capacitor kit: the one merge left, a single BSS138 type, does not pass (channel design, section 12). The other caps stood, the total among them, until the protection gaps design: the MID watcher's two parts, a shunt reference and an optocoupler, take the cap for integrated circuits from 29 to 30, and the total from 110 to 112. As drawn the module has 41 resistors, 17 capacitors, 30 integrated circuits, 9 transistors and 15 others: 112 of 112 (`tests/test_hw_parts.py`: `test_part_types_stay_under_the_cap`).
- Three of the cost-down's riskiest changes concerned the 10 V converter and the input damper. They leave with those parts.
- The load step's driver is a carrier part now, so that change is dropped.
- The cost-down's rule that known-open figures must not get worse stands. The fit is judged against the new outline (section 6).

## 10. How it is checked

- **The cap test** of the cost-down, at the module's caps, written first.
- **A partition test.** The module's netlist holds no part from the circuits section 4 moves off it. Every connector pin the module receives, whose resting level is low or high, has its resistor on the module.
- **A joined netlist.** The module and the carrier, joined pin for pin through `connectors.csv`, give one netlist. The board-level tests that need both sides of a connector (which controller pin reaches which part, and whether a powered controller can lift an unpowered rail) run on it.
- **Supplies.** A test for each case in section 5: VIN alone, 10 V alone, each order of arrival and removal, and 10 V's three rise times.
- **The simulated input network stays as it is**, as the stand-in for the base board, so the recorded results keep their meaning. Two cases are added with the carrier's network (bulk capacitor and series resistor, no inductor, the header pins): the bench leads' surge, and closed-loop stability at 4.5 V input and full power.
- **Connector current.** Each power pin carries at most half its rating at the module's worst current.
- **Existing tests, limits unchanged.** A test that names a part or a sheet follows the drawing. A test that states a limit is not edited. Each task's review checks this in the diff.
- **The fit**, as section 6.
- **T1**, as section 8: the cases that use the worst leakage, run again.
- **Full runs at the end**: `make JOBS=2 test-hardware`, `make test-unit`, and the simulation tests that read the changed sheets. At most two jobs at once on this machine.
- **Documents.** The parts list, the schematic PDFs of the module and the carrier, and the changes in section 13.

## 11. Order of work

| Step | What | Moves on when |
|---|---|---|
| 1. This design | Module schematic with the cost-down, carrier schematic, connector table, fit tool, T1's figures | Section 10 passes; the owner has seen the schematics |
| 2. Protection gaps | Their own design and plan, on the module's schematic | The owner decides each; the fixes pass |
| 3. Layout | Module first, starting with T1, the barrier and the two high-current loops. Then the carrier | Design rules clean, barrier distances checked by rule, 3D fit of the stack, reviewed |
| 4. **Owner approves** | Layout, parts list and JLCPCB's live quote | Approval in writing |
| 5. Order | Five bare modules, two of them assembled. Five bare carriers | |
| 6. Test | The channel design's section 7.1, with a module on a carrier | |
| 7. Base board and case | Their own design | |

The channel design's test order stands. Its step 3, "every rail from 4.5 to 29.4 V", now covers the module's rails with 10 V supplied. The 10 V converter's own test moves to the base board.

## 12. Cost

One order: five bare modules, two assembled. **A count from JLCPCB's prices and stock pages of 2026-12-26, not a quote.** The module has **110 part types** fitted by JLCPCB: 41 resistors, 17 capacitors, 28 integrated circuits, 9 transistors and 15 others. All 110 pages could be read.

| Item | Drawn board, 2026-12-23 | Module, estimated 2026-12-24 | Module, counted 2026-12-26 | How it is counted |
|---|---|---|---|---|
| Five bare boards | £99 | About £60 | About £60 ($80) | Not read again: the quote of 2026-12-16, scaled by area to 56 × 125 mm |
| Assembly, fixed part | £83 | £83 | £83 ($110.56) | Setup $51.12, stencils $16.42, fixtures $16.42, 2,956 SMT joints at $0.0016, 88 through-hole joints at $0.0164 and $3.58 of labour, X-ray of 10 leadless parts at $1.64 (which parts is my estimate), placement check $0.45 |
| Feeder loading | £186 for 162 types | About £125 | £127 ($168.30) | 110 types at $1.53 |
| LT3081, LTC2057, DAC, ADC, for two | £116 | £116 | £117 ($155.00) | JLCPCB's prices |
| All other parts, for two | £198 | About £135 | £151 ($200.70) | Each code bought as JLCPCB sells it: two modules' quantity plus their attrition, and at least their minimum |
| Delivery | £24 | £24 | £24 ($32) | Estimate |
| VAT, 20% | £141 | About £109 | £112 ($149.31) | Estimate |
| **Total** | **About £850** | **About £650** | **About £675 ($896)** | |

The pounds are at $1.33 to £1, as in the earlier counts. At the European Central Bank's reference rates of 2026-12-24 ($1.2775 to £1) the $896 is **about £700**, and the drawn board's $1,125 about £880.

The count is about £20 over the estimate, most of it ordinary parts.

**As drawn on 2026-12-30** the module has 112 part types and 593 fitted parts by its parts list (110 and 522 when the table was counted). Two more types are about $3.06 (£2.30) of feeder loading an order at the table's rate. The 71 more parts, their joints and the two new parts' prices are not counted: JLCPCB's live quote decides.

Three parts have fewer than 50 in stock on 2026-12-30: the LTC6900IS5 (9), the DAC80502DRX (22) and the LT3081ER (33, and 6 on a reel). The order needs two of each. The alternatives, and every other part with thin stock, are in the channel design, sections 8.1 and 8.2. They are not drawn.

Beside the order: five bare carriers, about £10 with delivery. Through-hole parts for two carriers, about £30–40. The parts fitted by hand (cores, T2, sockets, two Nucleo boards) are about £90, as before.

What the money buys has changed more than the total: it was to be the price of an interim board, and is now the price of two of the finished instrument's three channels, if they pass without a board change. A first board often needs one. A second issue would then be of the module alone, and the carrier and the base are not touched.

## 13. Changes to earlier documents

| Document | Change |
|---|---|
| Spec, section 2 | Stage 1 is two channel modules on test carriers. Stage 2 is the base board, the third module and the case |
| Spec, section 3.5 | The case is the Hammond 1455U1601BK, or the 1455U2201BK if the module needs the length. Each channel has 56 mm of width |
| Spec, sections 5.1 and 5.6 | The input unit and the primary controller are on the carrier now and the base board later |
| Channel design, section 2 | Channel area and height, as section 2 here |
| Channel design, sections 4.1 and 4.7 | Input circuits and the primary controller leave the board, as section 4 here |
| Channel design, section 5 | T1's film, and its leakage limit of 0.43 µH, as section 8 here |
| Channel design, sections 6, 7 and 8 | Board, order of work and cost, as sections 6, 11 and 12 here |
| Cost-down, sections 7 and 8 | Caps and expected result, as sections 9 and 12 here |

## 14. Left to the builder

- The pin order within each connector, inside section 5's counts and rules.
- The carrier's through-hole part numbers.
- How the drawing scripts and tests are split between `hardware/channel/`, `hardware/carrier/` and `hardware/base/`.
- The primary controller's new pin list, and which of the Nucleo's hand changes it still needs.
- The order of the work and how it is split into tasks.
- The cost-down's own list (its section 10).

## 15. Risks

| Risk | What is done about it |
|---|---|
| The module needs a board change after testing, so the two modules are not reused | Accepted. The change is then to a 56 × 125 mm board, not to the instrument |
| The module comes out longer than 125 mm | The 220 mm case is the agreed fallback |
| The width between the ribs' tips is measured from the drawing, not dimensioned on it | 2.3 mm of margin at the narrowest. A bought case is measured before the base board is laid out |
| Two supplies in place of one bring a start or stop that was never checked | Section 5's rules and their tests. A fast rise of VIN alone, 10 V arriving as a step and 10 V sagging are held since the protection gaps design. VIN returning is still known open: the primary's current rings over the trip's window. VIN rising with 10 V held part of the way up, and a short on 10 V, are not covered (channel design, section 12) |
| T1's worst leakage puts the clamp at 1.776 W of its 1.8 W, and one of its parts, at their worst split, over 0.9 W; at the modelled floor of its leakage, 0.325 µH, the primary's current rings to 10.67 A with nominal parts and 11.09 A at the high corner, over 10.3 A | Section 8: known open until the leakage is measured on bare boards (D). A position for a third clamp part is drawn, closed in copper. The cases with T1 and the trip both at their worst stay over at any leakage tried, and come back to the owner with the measured figure |
| Header pins add resistance and inductance in the input path | The flyback's own ceramics stay on the module; the pins carry at most half their rating |
| The fit depends on inner layers carrying the heat copper | The layout's thermal check, as the channel design's section 6.1. The case now has height for a heat sink on the LT3081 if copper is not enough |
| The base board later needs a signal the connectors lack | Three spare pins on the input side and one on the isolated side |
| The saving is smaller than counted | The cap test fixes the part count. The money follows the live quote, which the owner approves before anything is ordered |

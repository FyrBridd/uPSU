# μPSU channel board: cost-down revision of the schematic

Date: 2026-12-23. Status: approved with the [channel module design](2026-12-24-channel-module-design.md) on 2026-12-24, which takes it in (its section 9), and carried out on the module's schematic by 2026-12-26. The [channel board design](2026-12-16-channel-board-design.md), section 12, records what was made and what was dropped. Sections 7 and 8 here give the module's caps and result; the rest is as it was approved.

This revises the schematic drawn from [the channel board design](2026-12-16-channel-board-design.md) ("the design" below). That document stays the authority for what the board does. This one changes which parts do it.

## 1. What this is and why

The drawn board came to about £850 for five bare boards with two assembled, and about £90 more for the parts fitted by hand. The owner expected that sort of money for the finished triple supply, not for the first test board, and asked for:

- far fewer BOM line items: near-duplicate parts merged, and circuits (logic above all) adjusted to share parts;
- cheaper parts wherever one does the same job.

The owner chose the middle of three approaches (section 5): tidy the part list and make cost-driven circuit changes, but keep the precision parts. They also chose to keep parts on both sides of the board and to let JLCPCB fit the through-hole parts.

The design's first estimate was £600 for about 75 part types. The drawn board has 162. The difference is what this revision goes after.

## 2. Where the money goes

Prices as read from JLCPCB on 2026-12-23 (design section 8). One order: five bare boards, two assembled.

| Item | Cost | Does this revision change it? |
|---|---|---|
| Five bare boards | $132 | No |
| Assembly, fixed part: setup for two sides, stencils, fixtures, X-ray, joints | $110 | No |
| Assembly, feeder loading: $1.53 for each of 162 part types | $248 | **Yes**: it follows the number of part types |
| Parts: LT3081, three LTC2057HV, DAC80502, AD7124-4, for two boards | $154 | No (kept on purpose) |
| Parts: everything else, for two boards, with minimum orders and spares | $263 | **Yes** |
| Delivery | about $32 | No |
| UK VAT, 20% | about $188 | Follows the rest |
| **Total** | **about $1,125, £850** | |

Three facts set what is possible:

1. **About £390 is fixed** before any part other than the precision ones is placed: boards, set-up, delivery, the precision parts, and VAT on them.
2. **Basic or Extended makes no difference to the fee on this board.** T1's stack-up needs JLCPCB's Standard assembly service (design section 6), and that service charges $1.53 for every part type, Basic or Extended. A Basic part helps only when it is cheaper to buy. The count of part types is what matters, as the owner said.
3. **Minimum orders waste money on parts used once.** The resistors needed for two boards cost $9.50; the order charges $25, because 34 of the 67 resistor types are used once and most are sold in twenties.

So this revision can act on about £450 of the £850: the feeder fees and the ordinary parts.

## 3. Goals, non-goals, and what would make this a failure

### Goals

- At most **126 part types** fitted by JLCPCB, from 162, and 121 if every change passes (section 6 gives the count by class). A test holds the number, so it cannot creep back.
- Ordinary parts for two boards at about **$210**, from $263.
- The board behaves as before. Every limit the tests hold today still holds, with the same limit.

### Non-goals

- A change to the LT3081, the LTC2057HV amplifiers, the DAC80502, the AD7124-4, the REF5025 or the loop values in `linear.inc`. Accuracy and noise are not traded.
- A change to T1, T2, the flyback's power parts or the board's stack-up.
- The open protection items and the fit (section 9). They are decided next, on the smaller part list.
- One-sided placement, or the owner fitting parts by hand beyond those the design already lists.

### What would make this a failure

- A trip, a timing window or a rating that passes only because its limit was moved.
- A cheaper part whose datasheet does not cover the board's temperature range or the figure the circuit relies on.
- A part count that is met by leaving out a function.
- A known-open item made worse (design section 12 lists them).

## 4. Constraints

- JLCPCB assembly, Standard service, both sides, with JLCPCB fitting the through-hole parts (the owner's choice, 2026-12-23).
- 2 oz copper: no lead pitch under 0.5 mm (design section 6).
- Every part is read from the maker's datasheet for the figures the circuit uses, over −40 to 125 °C where the present sums go that far. Second-source copies of TI logic and switches (UMW and similar) are not used in a trip or timing path: their datasheets do not give the worst-case figures the sums need.
- Each new order code is in stock at JLCPCB on the day it is chosen, with the stock recorded in `bom.csv` as now.
- The schematic stays drawn by the scripts in `hardware/channel/draw/`, and checked from its netlist by the tests, as now.
- The owner's LTspice files are not touched.

## 5. Approaches considered

| | Approach | Estimate for the same order | Trade-off |
|---|---|---|---|
| A | Tidy only: one package per value, merge near-equal values and duplicate makers. No circuit is recalculated | About £800 | Safe and quick, but it leaves most one-off values and every dear ordinary part |
| **B** | **A, plus circuit changes for cost: dividers and timers rebuilt from a small kit of values, cheaper switches where leakage allows, logic gates merged, cheaper packages. The precision parts stay** | **About £740** | **Each changed circuit is recalculated and its tests rerun. Chosen by the owner** |
| C | B, plus cheaper precision parts: other amplifiers, DAC or ADC | About £650–690 | Accuracy, drift and noise have to be proved again. The LTC2057HV, LT3081 and DAC80502 are what the supply's specification rests on |

My first estimate for B was £650–700. Counting part by part gives about £740, because the fixed costs and the precision parts leave less to act on than I assumed (section 2). Section 8 gives the sum.

Two larger steps were looked at and left out:

- **A synchronous-rectifier controller IC in place of the discrete interlock and zero-current logic.** After B's cheaper switches it would save about $8 a board and six part types, and it would take the rectifier out of the firmware's hands. Not worth it.
- **Another oscillator for housekeeping.** The LTC6900 costs $4.29 and JLCPCB has ten. But the clock must stay within about ±5% or T2's flux limit after a stop and restart is passed (24.4 of 24.99 µVs by the sum, design section 4.5). A comparator oscillator from parts already on the board gives about ±6.5%. It stays, with the alternatives the design already lists.

## 6. The changes

### 6.1 Rules for every sheet

1. **One package for each value.** A second package only where voltage, power or pulse rating needs it, with the reason beside the part in its script.
2. **A value already on the board before a new one.** A new order code needs a reason written beside it.
3. **Two or three parts instead of a new value** where a divider or timer needs a value outside the kit: series or parallel of kit values, adding at most two placements for a value.
4. **Limits do not move.** A window worked out in a script or a document may move inside its limit; the limit in the test stays. If a change cannot be made to pass, it is dropped and the old part stays.
5. **Known-open figures do not get worse.** One that gets better is recorded again; one that gets worse rejects the change. The one exception is the fit (section 9).

### 6.2 Resistors: from 67 types to at most 42

Every resistor's job was read from its sheet's script (not simulated). If every change below passes, 39 types remain; with the three riskiest left out, 42. The cap is 42.

- **General 1% values, ten:** 10 Ω, 100 Ω, 470 Ω, 2.2 kΩ, 4.7 kΩ, 10 kΩ, 22 kΩ, 100 kΩ, 1 MΩ, 10 MΩ. Pull-ups, pull-downs, LED, gate and filter resistors move to the nearest of these.
- **1 kΩ, one part.** All fifteen 1 kΩ places take the 0.1% part already on the board. Wherever a precise 10 kΩ is needed, the 10 ppm part already on the board serves.
- **Thresholds and timers:** about ten 0.1% values instead of seventeen. A value outside the kit is made from two or three kit parts where the result is within the circuit's own margin.
- **These keep their values**, because their windows have under 1% of margin and no pair lands inside it: the MID and OUT trip dividers, the isolated 3.3 V regulator's divider, the bleed timer's 432 kΩ and 4.7 MΩ, and the loop values with no pair (R808, R830).
- **The matched 10 ppm dividers** (10 kΩ, 56 kΩ, 300 kΩ) stay.
- **Power, pulse and voltage parts** stay, with one 10 mΩ type instead of two: the INA237's 1206 part becomes the four-terminal 2512 already used at the primary MOSFET.

The price is about 35 more small parts on the board (section 9, the fit).

Tried last and dropped first, because each sits close to a limit:

1. R304 (5.76 kΩ) from three parts: with the test jumper fitted it alone sets the 13 A level, which has 0.7% of margin.
2. R602 (1.65 kΩ) from three parts: the stopped-clock timer has 1.2% of margin.
3. R101 (100 mΩ, the input capacitor's damper) as two 50 mΩ parts: the 50 mΩ part's pulse rating has to be read first.

### 6.3 Capacitors: from 26 types to at most 18

Read the same way: 16 types if every change passes, 18 with the two riskiest left out. The cap is 18.

- **One 100 nF for decoupling** (0603, 50 V X7R). The 0805 copy goes unless a place needs its voltage rating; the 1206 C0G part stays for the bleed timer.
- **One package each** for 4.7 µF (1206, 50 V) and 10 µF (1210, 50 V).
- **10 nF and 1 nF in C0G only**, as already on the board; the X7R copies go.
- **Timing and loop capacitors keep their values**: 100 pF, 560 pF, 1 nF, 2.2 nF, 3.9 nF, 4.7 nF, and the 680 pF snubber part.
- **The three bulk types stay**: 100 µF and 47 µF hybrids, and the 22 µF output polymer.
- One-off values (33 pF, 220 nF, 22 µF 0805) are made from kit parts where the circuit allows. About 8 more placements.

Tried last and dropped first:

1. C108 (470 nF, the 10 V converter's compensation) as two 1 µF in series: the loop was swept to 517 nF only, so the sweep is run again.
2. C107 (47 nF, the 10 V converter's soft start) as two 100 nF in series: the start takes 5.0 ms instead of 4.7 ms, so the power-up tests are run again.

### 6.4 Integrated circuits and semiconductors

| Now | Becomes | Why it is safe | Saves in the order | If it fails |
|---|---|---|---|---|
| TLV76701DRVR, the DAC's 5.28 V regulator: $4.29 each, sold in fives ($21.47) | **TLV76701DGNR**, the same regulator in an 8-lead package: $0.85, no minimum (C3752401, 1,763 in stock) | Same silicon and figures; only the footprint changes | $19.80 | — |
| TMUX1102 ×3 and TMUX1101 ×2 that empty a timing capacitor each cycle (U305, U720, U726, U709, U716): $1.79 and $2.73 each | **Dropped (2026-12-26).** The 9 Ω figure holds only with 0 V at the switch's input; over the signal range it is 25 Ω at most in this package at 3 V (SCES424O pp. 7–8), and the least dead time after the gate then misses its limit. U709, U716 and U726 are TMUX1102 instead, U305 and U720 stay TMUX1102, and the TMUX1101 is gone (channel board design, section 12). The proposal was: **SN74LVC1G3157DCKR**, a one-pole changeover switch: $0.07 (C38663, 60,036 in stock). One throw replaces a TMUX1102, the other a TMUX1101, so no inverter is added | These five work against 0.75–3 kΩ and 100 pF–2.2 nF, where its ±1 µA of leakage is under 0.2%. To COM it is 9 Ω at most at 3 V (the TMUX: 9.8 Ω) and turns on in 2.5–7.6 ns (the TMUX: 22 ns at most), specified to 125 °C in this package; its 17.3 pF when on is three times the TMUX's and counts against the 100 pF timers (TI SCES424O pp. 6–9). Each timer is recalculated with these figures, and the part gets a model in `hardware/lib/models.inc`. Its select input has no Ioff figure, so it is used only where the select comes from the same 3.3 V rail | $21 | That timer keeps its TMUX |
| TMUX1101 on the bleed timer (U405): $2.73, 61 in stock | **TMUX1102** driven from an inverter on `BLEED_DRV` | The bleed timer charges through 432 kΩ and 30 MΩ, so it needs nanoamp leakage: a TMUX stays. One type instead of two, and the thin-stock one goes | $2 and one type | Keep the TMUX1101 |
| TMUX1102 on the 9 A threshold and the on-time divider (U306, U307) | Stay | A microamp into the threshold's divider (about 3.7 kΩ) would move the 85 mV trip by about 4% | — | — |
| SN74LVC1G02 (U315), used once | **SN74LVC1G11 and an SN74LVC1G04**: `OUTPUT_ENABLE_P` = RUN and not `TEST_FITTED` | Both signals are steady levels; no timing rests on this gate | One type | Keep U315 |
| SN74LV1T34 (U1001), the load step's 5 V gate drive, used once | **UCC27517A** on +9V3, as at the two flyback gates | Its input takes 3.3 V logic, and a floating input holds its output low (SLUSBQ0C pp. 1, 6). A test-area part | One type | Keep U1001 |
| BSS138LT1G ×2 (KILL) and BSS138BK ×1 (SET pull-down) | **One BSS138**, whichever passes both sums | The KILL thresholds and the SET pull-down are recalculated with the one part's figures | One type | Keep both |

After these: 33 IC types from 35, and 9 transistor types from 10. The diodes (12 types), inductors (4), connectors (5), fuse holder, ferrite and button (1 each) stay as they are.

| Class | Now | Cap | If every change passes |
|---|---|---|---|
| Resistors | 67 | 42 | 39 |
| Capacitors | 26 | 18 | 16 |
| Integrated circuits | 35 | 33 | 33 |
| Transistors | 10 | 9 | 9 |
| Diodes, inductors, connectors and the rest | 24 | 24 | 24 |
| **Total** | **162** | **126** | **121** |

### 6.5 What stays, and why

- **The precision parts and references**: section 3.
- **LT3032-5** ($8.70): the owner's choice for the ±5 V rails, for its noise. A positive and a negative regulator in its place would save about $15 in the order, add a part type, and put more noise on the amplifiers' supply.
- **LTC6900**: section 5.
- **TLV3201 ×9 and TLV3501**: the 9 A trip and the zero-current detector need their speed; the others share the type.
- **SN74LVC1G0832** (U308): it is in the gate's path. Building it from AND gates and inverters adds four parts and their delays to the interlock's sums.
- **SN74LVC1G04 in the interlock** (U707, U714) and on the clock (U608): their delays are in the timing sums.
- **SN74LVC1G123**, the clock-stop monostable.
- **Three LED colours**: green, amber and red are the indicator the owner asked for; the amber one costs about £1.50.
- **TMP709 thermostat** (U202). A second MCP9700A read by the Nucleo would save one type, about £2, but it moves the 60.5 °C level from a part into firmware that does not exist yet.
- **Fuse holder, ideal diode, INA237, the hybrid capacitors, the power MOSFETs and inductors.**

## 7. How it is checked

- **The caps are the module's now:** 112 part types in all: 41 resistors, 17 capacitors, 30 integrated circuits, 9 transistors and 15 others (channel module design, section 9). They were 110 and 29 until the MID watcher's two parts (protection gaps design, section 6). The transistors' cap was 8 and became 9 by the rule in the next point but one: the single BSS138 does not pass. The module stood at 110 when this revision was done, with 28 integrated circuits, and is at 112 with 30. This document's caps, 126 in all, were for the single-channel board.
- **A cap on part types.** A new test in `tests/test_hw_parts.py` counts the fitted order codes in `bom.csv` and fails above the cap, in total and for resistors and capacitors separately. It is written first, at this document's caps, and fails at 162.
- **When a change fails.** The limit wins over the cap (my call): the change is dropped and the old part stays (rule 4). The builder then looks once for another merge that makes up the count, starting with the cuts not yet taken. If there is none, the cap in the test is set to the count reached, and the miss is reported to the owner with its cost: about £1.40 a part type. The cap never rises for any other reason.
- **Existing tests, limits unchanged.** A test that names a part or a value follows the drawing. A test that states a limit is not edited. The review of each task checks this in the diff.
- **Known-open items** keep their recorded figures inside the tolerance the tests already give them (rule 5).
- **A netlist comparison**, sheet by sheet and independent of the drawing, shows that only the intended parts changed. The tool used for the first schematic was a working file and is not in the repository; it is written again here, under `hardware/tools/`.
- **Models.** Each new part gets a model in `hardware/lib/models.inc` from its datasheet's worst-case figures, as the present parts have.
- **Full runs at the end**: `make JOBS=2 test-hardware`, `make test-unit`, and the simulation tests that read the changed sheets. At most two jobs at once on this machine.
- **Documents.** `bom.csv`, the schematic PDF, the design's cost section (8, 8.1, 8.2) with prices and stock read again for every order code, and a row in the design's section 12 for each change.

Carried in from the last review, as the first edits (wording only, no verdict changes):

- The design's section 12 rows on the falling 3.3 V (found by their wording; near lines 486, 523 and 528): the clamp bounds MID's reflection at 83 V at 1 mA and about 89 V at 10 A, with Q402 at 132–138 V; "the review's 0.14 ms did not reproduce" becomes the window's range, 0.14–0.36 ms.
- `tests/test_hw_trips_input.py`, near lines 362 and 585: the isolator's unpowered output is undetermined and held by R501, not low by the datasheet.
- `tests/test_hw_board.py`, near lines 1573–1575, with the same correction.
- The inputs that read `TEST_FITTED` leak into R314 and R216; their leakage is counted, and R314 falls to about 22 kΩ if the sum needs it.

## 8. Expected result

**What came of it, on the module:** 110 part types fitted (112 since the protection gaps design), and about £675 for five bare modules with two assembled at this document's $1.33 to £1, or about £700 at the rate of 2026-12-24. This is a count from JLCPCB's prices of 2026-12-26, not a quote (channel module design, section 12). Part of the fall is circuits that moved to the base board, not cost-down.

The estimate below was for the single-channel board, before the module.

| | Now | After |
|---|---|---|
| Part types fitted by JLCPCB | 162 | 121–126 |
| Feeder loading | $248 | $185–193 |
| Ordinary parts, two boards | $263 | about $210 |
| Order before VAT | $939 | about $820–830 |
| **With VAT** | **about £850** | **about £740–750** |

The parts saving is the regulator's package ($20), the five cheaper switches ($21), about $10 of resistors and capacitors no longer bought in minimum lots for one place, and a few dollars from the merged logic. The hand-fitted parts (about £90) and the tools do not change.

What would take more off, each for the owner to decide and none in this revision:

- **Cheaper precision parts** (approach C): perhaps £50–90, against proving accuracy and noise again.
- **Fewer assembled boards.** JLCPCB's order page has offered two or five; I have not confirmed that one is possible. If it is, the second board's parts are about £110.
- **The bare boards**, $132 for five: set by T1's stack-up and 2 oz copper. A live quote at layout may differ.

## 9. Not in this revision

These are the owner's decisions from the schematic's hand-over. They change what the board does, so they get their own design straight after this one, on the smaller part list:

- **Nothing limits how often the gate may pulse** (Ruling BG).
- **MID while the isolated 3.3 V falls, and a repeated test pulse** (Ruling BD); **KILL and the rectifier's driver with 3.3 V lost** (Ruling BC).
- **The fit**: the back and front regions overflow, and the barrier strip is 1.29 mm too wide.

Two things here bear on them.

- Any circuit added for them is to use part types already on the board. The cap in section 7 leaves no room for new ones.
- **This revision trades part types for placements.** About 35 to 43 more 0603 parts go on the board, some 150–190 mm² of the 11,000 mm² in the channel area's regions, so the overflowing regions' figures rise by a few points. That is accepted here, against rule 5: the fit is measured again (`hardware/tools/fit.py`), its recorded figures are updated, and the rise is reported. The test board has room beside the channel area; the cost falls on stage 2's 50 mm channel, where the fit is already to be decided.

## 10. Left to the builder

- The exact kit of resistor and capacitor values, inside the counts and rules of section 6.
- Which BSS138.
- The order of the sheets, and how the work is split into tasks.
- Which further merges to take beyond this document's lists.

## 11. Risks

| Risk | What is done about it |
|---|---|
| A cheaper switch moves an interlock or blanking window past its limit | Each timer is recalculated and its tests rerun; a timer that fails keeps its TMUX |
| A rebuilt divider lands a threshold outside its window | Rule 4: the limit stays, the change is dropped |
| JLCPCB's stock or price of a new part changes before the order | Stock is read again at layout, as for every part |
| The saving is smaller than estimated | The cap test fixes the part count; the money follows the live quote, which the owner approves before anything is ordered |

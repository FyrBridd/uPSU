# Channel Module Schematic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A checked schematic of the channel as a plug-in module with fewer part types, a checked schematic of its through-hole test carrier, and the shared circuits parked for the base board.

**Architecture:** The drawn board is split at its existing seam. The `channel` sheets stay and gain two small edge sheets that hold the connectors. The sockets, Nucleo and bench parts are drawn again as a through-hole carrier, and the input converter, protection and fan circuits move unchanged to `hardware/base/`. A joined netlist of module and carrier keeps the board-level tests working. Then the cost-down's part merges are made on the module's sheets, and T1's modelled figures go into the models.

**Tech Stack:** ngspice 45.2, Python 3 with pytest, KiCad 10.0.8 (the `kicad/kicad:10.0` Docker image, already on this machine).

**Spec:** `docs/superpowers/specs/2026-12-24-channel-module-design.md` ("the design"). It takes in sections 6 and 7 of `docs/superpowers/specs/2026-12-23-channel-board-cost-down-design.md` ("the cost-down") and revises `docs/superpowers/specs/2026-12-16-channel-board-design.md` ("the channel design"). The product specification is `docs/superpowers/specs/2026-12-15-upsu-design.md` ("the spec").

**What this plan covers:** step 1 of the design's section 11. Later plans, each with its own design where the table says so:

| Later | Why it waits |
|---|---|
| Protection gaps (own design) | The owner decides each; it works on this plan's schematic |
| Layout of module and carrier, up to the owner's approval of layout and quote | Needs the finished parts list and Task 9's length |
| Bring-up firmware, board tests | As before |
| Base board and case (own design) | After the modules are tested |

**Nothing in this plan spends money or contacts a supplier.**

## Global Constraints

- Module: 56 mm wide; 125 mm long is the goal and 150 mm the limit. Parts at most 15 mm above the module and 2.5 mm below it, except T1's core. Board to board 11 mm.
- A module holds only circuits unique to one channel. No button, indicator, socket or outside connector is on the module.
- Isolation: at least 1.5 mm along a surface and 0.4 mm through the board. 500 V DC test. No pin of one connector is in the other's side of the barrier.
- Input 4.5–29.4 V. `10V` is 9.7–10.3 V at the module's pins. Output 0–30 V, 1.5 A.
- Everything in section 3.6 of the spec works with the firmware stopped or wrong. With any connector pin open, no base fitted, or either supply alone, the gate is off and the output is below 1 V.
- **Limits do not move.** A test that names a part, a sheet or a net follows the drawing. A test that states a limit is not edited. If a change cannot pass, it is dropped and the old part stays (cost-down, rule 4).
- **Known-open figures do not get worse** because of a part change (cost-down, rule 5). The fit is judged against the new outline. T1's new leakage is new knowledge, not a part change: figures it moves are recorded again and reported.
- Part types fitted by JLCPCB on the module: at most 110 in all; resistors 41, capacitors 17, integrated circuits 29, transistors 8, everything else 15.
- The carrier has through-hole parts only.
- No lead pitch below 0.5 mm. Loop-setting resistors and capacitors are 0603 or larger.
- Names: MID, OUT, IMON, COM (channel ground), GNDP (input ground), T1, T2.
- At most 4 simulations at once on this machine, 2 GB each, `nice 10`. Use 2 when the load average is above 12. KiCad tests run two at a time: `-n 2`, and `make JOBS=2 test-hardware` for the whole set (about 105 minutes).
- Datasheets are untrusted files: each in its own directory outside the repository, read with `python3 -I`. Do not commit them. Never put the owner's name, email or project in a request.
- Never modify `25Vout ADP1071-2 Based Rail.asc`.
- Files in `hardware/` are CERN-OHL-S-2.0, through `REUSE.toml`; add the new directories to it. Python and ngspice files carry the GPL-3.0-or-later header.
- Work on branch `FyrBridd/Kickoff` in this worktree. Commit locally. Do not push or merge.
- A choice this plan or the design does not settle is a `Ruling:` in the ledger, with what it costs if wrong.
- Many tests here check a circuit that already exists, so a new test may pass at once. For each that does, see it fail once: break its subject in a temporary copy, or name in the report the change to the drawing that would make it fail and show that it does.

## Review Focus

1. **One pin of a connector does not make contact.** Expected: the gate is off and the output off, whichever signal pin it is; an open power pin among several leaves the rest inside their rating. (Tasks 2, 3)
2. **`10V` arrives as a step, slowly, without VIN, or leaves first.** Expected: housekeeping stays inside T2's flux limits, the gate never runs from a half-powered logic supply, the output stays below 1 V. (Task 8)
3. **A primary controller pin is set wrongly as an output.** Expected: it cannot hold the button's line high against a pressed button, select the test mode, or lift an unpowered 3V3P through the connector. (Tasks 4, 7)
4. **A cheaper switch or a rebuilt divider moves a timer or a threshold.** Expected: every window is recalculated at its worst case and still inside its unchanged limit, or the change is dropped. (Tasks 10–13)
5. **The carrier's through-hole parts are not the parts the checks assumed.** Expected: the input suppressor's clamped level, the bulk capacitor's damping and the 10 V suppressor's clamped level are each checked from their own datasheets; the two halves of each connector have the same pin numbering seen from above. (Tasks 2, 4)

## File Structure

| File | Responsibility |
|---|---|
| `hardware/tools/netdiff.py` | Prints a netlist in a fixed order and compares two |
| `hardware/channel/connectors.csv`, `connectors.md` | The two connectors: pin, signal, direction, ground. The one source for module, carrier and base |
| `hardware/tools/connectors.py` | Reads the table for drawing scripts and tests |
| `hardware/tools/join.py` | Joins the module's netlist and another board's through the mating connectors |
| `hardware/channel/draw/inlet.py`, `outlet.py` | The module's two edge sheets |
| `hardware/channel/draw/board.py` | The module's top sheet |
| `hardware/carrier/` | The test carrier: `draw/carrier.py`, `carrier.kicad_sch`, `bom.csv`, KiCad project files as `hardware/channel/` has |
| `hardware/base/` | Parked for the base board: `draw/input.py`, `draw/cooling.py`, their sheets, and `README.md` |
| `hardware/tools/fit.py` | The module's length from its parts |
| `hardware/tools/bom.py` | Parts lists of the module and the carrier |
| `tests/test_hw_inlet.py`, `test_hw_outlet.py`, `test_hw_carrier.py`, `test_hw_cooling.py`, `test_hw_connectors.py`, `test_hw_join.py`, `test_hw_supplies.py` | New checks |
| `tests/test_hw_input.py`, `test_hw_input_surge.py` | Keep their names; they read `hardware/base/input.kicad_sch` |
| `tests/test_hw_primary.py`, `test_hw_bench.py` | Deleted in Task 6, after every check in them has a new home |

### The sheets

```
hardware/channel/board.kicad_sch                the module
├─ inlet.kicad_sch            J101, 3V3P regulator, 10 V reservoir, button receiver, test jumper   refs 1xx
├─ channel.kicad_sch          unchanged: trips_input, flyback, link, housekeeping, trips_output, linear, control
└─ outlet.kicad_sch           J1001                                                                refs 10xx

hardware/carrier/carrier.kicad_sch              through-hole only
   input side: J1101 (mates J101), sockets, fuse, suppressors, bulk capacitor, Nucleo, button, indicators, fan header   refs 11xx
   isolated side: J1201 (mates J1001), output sockets, coaxial output, load step, debug header                          refs 12xx

hardware/base/input.kicad_sch                   reverse protection, suppressor, monitor, filter, 10 V converter
hardware/base/cooling.kicad_sch                 fan driver, thermostat
```

A part that moves between sheets takes the next free reference in its new sheet's hundred, with its old reference in a comment beside it in the script. A part that stays on its sheet keeps its reference.

### Nets at the connectors

`connectors.csv` has one row for each pin: `connector,pin,signal,direction,ground`. `connector` is `inlet` or `outlet`. `direction` is as the module sees it: `power`, `in`, `out`, `both` or `spare`.

| Connector | Signals (pins) |
|---|---|
| `inlet`, 2 × 13, GNDP | `VIN` (4), `GNDP` (6), `10V` (2); in: `RUN_SET`, `RUN_OFF`, `HK_OFF`, `BOOT0_P`, `RX_P`, `TRIP_PWM_P`, `TEST_PULSE`, `BUTTON`; out: `RUN`, `TX_P`, `TEST_FITTED_IN`; spare (3) |
| `outlet`, 2 × 8, COM | power: `OUT` (3), `OUT_RTN` (3), `COM`, `+5V`, `3V3`; in: `OUT_SENSE`, `SWCLK`, `NRST`; both: `SWDIO`; out: `LOAD_STEP`; spare (2) |

`BUTTON` is the debounced button line: the switch, its series resistor and its capacitor are on the carrier; the pull-up to 3V3P and the buffer that makes `BUTTON_N` are on the module. The pin the design calls TEST_FITTED is the net `TEST_FITTED_IN`, the controller's side of the module's 1 MΩ, as that net is named now; `TEST_FITTED` itself stays inside the module. `3V3P` does not leave the module. On the carrier the Nucleo's pins carry the names in `pins.csv`; `SDA`, `SCL`, `FAN` and `FAN_TEMP` are no longer used, and the row that read `BUTTON_N` reads `BUTTON_READ`, the button line through a series resistor.

---

### Task 1: Netlist comparison

**Files:**
- Create: `hardware/tools/netdiff.py`
- Test: `tests/test_hw_tools.py`

**Interfaces:**
- Produces: `netdiff.dump(nl: netlist.Netlist) -> str`: one line for each part, sorted by reference: reference, value, mpn, lcsc, footprint, fitted or not, then `pin=net` for each pin in pin order. `netdiff.diff(a: netlist.Netlist, b: netlist.Netlist) -> list[str]`: one line for each part added, removed or changed, naming what changed. Command: `.venv/bin/python hardware/tools/netdiff.py SHEET > FILE` writes a dump; `netdiff.py FILE SHEET` prints the difference between a saved dump and a sheet as it is now, and exits 1 if there is any.

- [ ] **Step 1: Write the failing tests**, with two temporary sheets as the other tool tests build them: `test_dump_is_the_same_for_the_same_sheet_drawn_twice`; `test_diff_names_a_changed_value`, `test_diff_names_a_part_moved_to_another_net`, `test_diff_names_an_added_and_a_removed_part`; `test_diff_of_a_sheet_with_itself_is_empty`. Net names that KiCad invents for unnamed nets differ between runs: a dump names such a net by the lowest `reference.pin` on it.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_tools.py`. Expected: the five new tests FAIL, `netdiff` not found.
- [ ] **Step 3: Write `netdiff.py`.**
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Save a dump of every sheet as it is now** to the plan's workspace, `before/<sheet>.txt`, for `board`, `channel` and the ten sheets. Later tasks compare against these.
- [ ] **Step 6: Commit** `feat(hw): compare two netlists`

### Task 2: Connector table and controller pins

**Files:**
- Create: `hardware/channel/connectors.csv`, `hardware/channel/connectors.md`, `hardware/tools/connectors.py`
- Modify: `hardware/channel/pins.csv`, `hardware/channel/pins.md`, `REUSE.toml`
- Test: `tests/test_hw_connectors.py` (no KiCad), `tests/test_hw_pins.py`

**Interfaces:**
- Produces: `connectors.Pin(connector: str, pin: int, signal: str, direction: str, ground: str)`; `connectors.read(path=CHANNEL / "connectors.csv") -> list[Pin]`; `connectors.signals(connector: str) -> dict[str, list[int]]`, signal to its pin numbers. `PIN_RATING = 3.0` (A, a 2.54 mm header pin).

- [ ] **Step 1: Write the failing tests** in `tests/test_hw_connectors.py`:
  - `test_pin_counts_are_the_designs`: `inlet` has 26 pins and `outlet` 16, numbered 1 to n with none missing; the count of each signal equals the table under "Nets at the connectors" above.
  - `test_each_ground_has_its_own_connector`: every `inlet` row has ground `GNDP`, every `outlet` row `COM`.
  - `test_directions`: each signal's direction equals that table; a spare has no other use.
  - `test_power_pins_carry_at_most_half_their_rating`: `VIN` 3.0 A, `GNDP` 3.15 A, `10V` 0.15 A, `OUT` and `OUT_RTN` 3.0 A (CH3's current), each divided by its pin count, is at most `PIN_RATING / 2`. With one pin of a group open, the rest stay at or under `PIN_RATING`.
  - `test_power_and_ground_pins_are_not_all_at_one_end`: for `VIN` and `OUT`, a `GNDP` or `OUT_RTN` pin is adjacent (the next pin number, or the facing pin of the other row) to at least one pin of the group.
  - `test_connectors_md_states_the_numbering_rule`: `connectors.md` contains the sentence "Seen from above, pin 1 of the module's header is over pin 1 of the socket."
- [ ] **Step 2: Change `tests/test_hw_pins.py` first.** `PRIMARY_NEEDS` loses `SDA`, `SCL`, `FAN` and `FAN_TEMP`, and `BUTTON_N` becomes `BUTTON_READ`: fourteen signals. The same for `GPIO["primary"]`, `test_primary_functions_do_their_jobs` and `LOADER_AGAINST_SAFE`.
- [ ] **Step 3: Run** `.venv/bin/pytest -q tests/test_hw_connectors.py tests/test_hw_pins.py`. Expected: FAIL.
- [ ] **Step 4: Write the table, the reader and `connectors.md`.** The pin order is yours, inside the tests. `connectors.md` gives the table's meaning, the numbering rule (both halves are drawn as seen from above; the module's header is fitted through the board with its pins down, so its footprint is not mirrored), and that the positions of the connectors and the four M3 holes are fixed by the layout.
- [ ] **Step 5: Change the primary rows of `pins.csv` and `pins.md`.** Fourteen signals fit the Nucleo-32's fourteen free header nets. Assign them so that as few as possible of the hand changes in `pins.md` (HW1, SB8, SB11, SB4) are still needed, and list the ones that remain. `BUTTON_READ` keeps `safe` `high`.
- [ ] **Step 6: Run** the command of Step 3. Expected: PASS.
- [ ] **Step 7: Commit** `feat(hw): the module's two connectors and the primary controller's new pins`

### Task 3: `inlet` and `outlet` sheets

Circuit: sections 4 and 5 of the design. Both sheets are drawn alone here and wired into the module in Task 6.

`inlet`: J101; the 3V3P regulator with its enable divider and capacitors, as on the `input` sheet now; the 10 V reservoir (one 47 µF hybrid and one 10 µF ceramic, new parts of the types the converter's output uses; the converter keeps its own); the button's pull-up and buffer (the `primary` sheet's U203 with R214, driving `BUTTON_N` as now); the test jumper with its warning light, the divider that makes `TEST_FITTED`, and the 1 MΩ that the controller reads it through. `VIN` goes from J101 straight to the flyback's ceramics. `outlet`: J1001 only.

**Files:**
- Create: `hardware/channel/draw/inlet.py`, `outlet.py`, `hardware/channel/inlet.kicad_sch`, `outlet.kicad_sch`
- Modify: `hardware/lib/parts.csv` (two pin headers), `tests/erc.py`
- Test: `tests/test_hw_inlet.py`, `tests/test_hw_outlet.py`

**Interfaces:**
- Consumes: `connectors.read()`.
- Produces: sheet ports named exactly as the connector signals, plus `3V3P`, `BUTTON_N` and `TEST_FITTED` between `inlet` and the channel. `erc.DRIVEN` names the `inlet` sheet as the driver of `GNDP`, `10V` and `3V3P`.

- [ ] **Step 1: Write the failing tests.** Move, do not rewrite, each existing test that covers a part arriving here: the regulator's (`tests/test_hw_input.py`, near line 509), the button buffer's and the test jumper's (`tests/test_hw_primary.py`, near lines 166, 208, 233, 351, 374, 464), with their limits unchanged. Add:
  - `test_every_pin_goes_where_the_table_says` (both sheets): each connector pin's net is its row's signal; spares are not connected.
  - `test_received_signals_rest_at_their_safe_level` (`inlet`): every `in` signal whose `safe` in `pins.csv` is `low` or `high` has a resistor of at most 100 kΩ to that level on the module (on `inlet`, or on the channel sheet that receives it), or at most 4.7 kΩ where `pins.md` requires it.
  - `test_button_line_open_reads_released`: with `BUTTON` open, the pull-up holds the buffer's input above its highest rising threshold.
  - `test_button_edge_needs_no_help_from_the_base`: the buffer's output edge into `BUTTON_N`'s load meets the 10 ns/V limit the present test states.
  - `test_reservoir_holds_10v_through_3v3ps_start`: the present `test_3v3p_charging_does_not_reset_housekeeping`, on this sheet's parts.
  - `test_test_mode_cannot_be_selected_from_a_pin`: the `TEST_FITTED_IN` pin driven to 3.6 V lifts `TEST_FITTED` to less than 0.8 V, as the present test states; no connector pin reaches `TEST_J`.
  - `test_no_shared_part_is_here`: no LM74700, INA237, LM51581, SMCJ30CA, fuse, socket, inductor, AO3416 or TMP709 on either sheet.
  - `test_outlet_has_only_the_connector`.
  - ERC of each sheet alone, through `erc.alone`.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_inlet.py tests/test_hw_outlet.py`. Expected: FAIL, no such sheet.
- [ ] **Step 3: Add the two headers to `parts.csv`** (2 × 13 and 2 × 8, 2.54 mm, through-hole, from JLCPCB's catalogue with stock noted), then draw the sheets.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(hw): the module's inlet and outlet sheets`

### Task 4: Carrier

Circuit: section 7 of the design. Through-hole parts only. Part numbers are yours; record each datasheet's figures beside the part in the script, as the other scripts do.

**Files:**
- Create: `hardware/carrier/draw/carrier.py`, `hardware/carrier/carrier.kicad_sch`, project files
- Modify: `hardware/lib/parts.csv`, `REUSE.toml`
- Test: `tests/test_hw_carrier.py`

**Interfaces:**
- Consumes: `connectors.read()`, `pins.csv`.
- Produces: J1101 and J1201, sockets whose pin n carries the signal of the module's pin n. Net names equal the connector signals.

- [ ] **Step 1: Write the failing tests.** Port each check of `tests/test_hw_bench.py` and each Nucleo, button and indicator check of `tests/test_hw_primary.py` that still applies, limits unchanged; say in the commit which were ported and which no longer apply, with the reason. Add or keep:
  - `test_every_part_is_through_hole`.
  - `test_sockets_mate_the_table`: J1101 and J1201 pin by pin against `connectors.csv`.
  - `test_nucleo_pins_follow_pins_csv`.
  - Input: from the socket, the fuse comes first; a one-way suppressor after it, stand-off at least 29.4 V, whose clamped level at the lead-surge current stays at or under what `tests/test_hw_input_surge.py` allows on `VIN`, and which conducts forward at the fuse's rating without exceeding its own surge rating before the fuse opens; a bulk capacitor rated at least 50 V with a series resistor.
  - `test_bench_leads_do_not_overstress_vin`: the surge case of `tests/test_hw_input_surge.py` (29.4 V through 0.5–5 µH leads of 20 and 50 mΩ) with this board's capacitor, resistor and suppressor and the module's ceramics, against that file's limits.
  - 10 V input: a fuse of 0.5 A and a one-way suppressor whose stand-off is at least 10.3 V and whose clamped level at the current that opens the fuse is under the lowest absolute maximum of any module part on `10V` (name the part in the test).
  - The Nucleo's supply from `10V` through a diode stays inside its 7–12 V at 9.7 V.
  - Button: pressed, `BUTTON` is under the module buffer's lowest falling threshold; released, the capacitor charges through the module's pull-up and the line crosses the highest rising threshold between 5 and 20 ms after release, as now.
  - `test_a_wrong_output_cannot_hold_the_button_high`: with the Nucleo's pin at 3.6 V through its series resistor and the button pressed, `BUTTON` stays under the lowest falling threshold. With the pin at 0 V and the button released, the line reads pressed (the safe direction).
  - Indicators: each within the pin's current limit. Fan header on `10V`. A test point for each connector signal.
  - `OUT_SENSE` joins `OUT` only at the output socket. Coaxial output and debug header as the bench sheet's tests state.
  - Load step: a through-hole MOSFET whose on-resistance is specified at the gate voltage it gets; `LOAD_STEP` open, low or its supply missing leaves it off.
  - ERC with no errors, each warning listed with its reason.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_carrier.py`. Expected: FAIL.
- [ ] **Step 3: Draw the carrier.**
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(hw): the through-hole test carrier`

### Task 5: Park the shared circuits

**Files:**
- Create: `hardware/base/draw/input.py` (from `hardware/channel/draw/input.py`, less the 3V3P regulator with its divider and capacitors, and less the sockets, whose net becomes a port), `hardware/base/draw/cooling.py` (the fan driver and thermostat from `primary.py`), their sheets, `hardware/base/README.md`
- Modify: `tests/test_hw_input.py`, `tests/test_hw_input_surge.py`, `REUSE.toml`
- Test: `tests/test_hw_cooling.py`

For this one task the old `input` and `primary` sheets still exist in `hardware/channel/`; Task 6 removes them.

- [ ] **Step 1:** Point `tests/test_hw_input.py` and `test_hw_input_surge.py` at `hardware/base/input.kicad_sch`. Move the fan's and the thermostat's tests from `tests/test_hw_primary.py` to `tests/test_hw_cooling.py`. Where a circuit ran from 3V3P it now runs from a port named `3V3B`; a test that needed 3V3P's own regulator or the Nucleo is dropped, with a line in `hardware/base/README.md` saying what it checked. The names other tests import from `tests/test_hw_input.py` stay importable.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_input.py tests/test_hw_input_surge.py tests/test_hw_cooling.py`. Expected: FAIL, no such sheets.
- [ ] **Step 3: Draw the two sheets.** `README.md`: what is parked here, that it is not built or ordered, the dropped tests, the two known-open items that move here (the fan's share of the 10 V rail, housekeeping's draw as seen from the input), and that the converter's loop must be checked again with each module's 57 µF reservoir added to its output.
- [ ] **Step 4: Run** the same command. Expected: PASS. `netdiff` of each parked circuit against `before/input.txt` and `before/primary.txt` shows only the parts that left and `3V3P` renamed.
- [ ] **Step 5: Commit** `feat(hw): park the input converter, protection and cooling for the base board`

### Task 6: The module's top sheet and its board-level tests

**Files:**
- Modify: `hardware/channel/draw/board.py`, `channel.py` (ports only), `hardware/tools/bom.py`, `tests/test_hw_board.py`, `tests/test_hw_trips_input.py`, `tests/test_hw_control.py`, `tests/erc.py`
- Delete: `hardware/channel/draw/input.py`, `primary.py`, `bench.py`, their sheets, `tests/test_hw_primary.py`, `tests/test_hw_bench.py`
- Create: `hardware/carrier/bom.csv`

**Interfaces:**
- Produces: `hardware/channel/board.kicad_sch` is the module: `inlet`, `channel`, `outlet`. `bom.py channel` and `bom.py carrier` write each board's `bom.csv`; `bom.rows(nl)` and `bom.text(nl)` keep their signatures.

- [ ] **Step 1: Change `tests/test_hw_board.py` first.** `NET_TABLE`, `RAILS`, `NODES`, `CROSSINGS`, `IC_LEVELS`, `IC_PAIRS`, `LOADS`, `CLAMPS`, `NO_VOLTAGE_RATING`, `VOLTAGE_FIGURES`, `POWER_FIGURES` and `FAIL_SAFE` lose every entry whose part or net left the module and gain the inlet's and outlet's. No limit changes. Add `test_no_shared_circuit_is_on_the_module`: the module's netlist has none of the part numbers of design section 4's "No" rows, and no button, socket or outside connector: `J101` and `J1001` are its only connectors besides the test jumper, and the jumper's warning light is its only LED. The two known-open items that moved to the base (`FAN_OPEN`, and the input-side part of housekeeping's draw) leave this file; `HOUSEKEEPING_RECORDED` stays at 1.1339 W. The tests that need the Nucleo or the bench parts (among the rail loads, the crossings and the fail-safe list) move to a new file, `tests/test_hw_join.py`, as they stand, each skipped with the reason "needs the joined netlist".
- [ ] **Step 2: Check that nothing is lost.** List every test in `tests/test_hw_primary.py` and `tests/test_hw_bench.py` with its new home (`tests/test_hw_inlet.py`, `test_hw_carrier.py`, `test_hw_cooling.py` or `test_hw_join.py`) or the reason it no longer applies. Put the list in the task's report. A test with no home and no reason stops the deletion.
- [ ] **Step 3: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py`. Expected: FAIL.
- [ ] **Step 4: Redraw the top sheet, delete the old sheets and their tests, and write both parts lists.**
- [ ] **Step 5: Compare.** `netdiff` of each of the seven channel sheets against its `before/` dump is empty. For the module as a whole against `before/board.txt`, every difference is a part that left, a part that moved to `inlet`, or a connector.
- [ ] **Step 6: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py tests/test_hw_inlet.py tests/test_hw_outlet.py tests/test_hw_trips_input.py tests/test_hw_link.py tests/test_hw_control.py`. Expected: PASS, with the same known-open items as before less the two that moved. The fit's known-open cases stay as they are in this task, with sheets 1 and 10 counted in the regions they were.
- [ ] **Step 7: Commit** `feat(hw): the channel board becomes the module`

### Task 7: Module and carrier joined

**Files:**
- Create: `hardware/tools/join.py`
- Test: `tests/test_hw_join.py`, `tests/test_hw_tools.py`

**Interfaces:**
- Produces: `join.join(module: netlist.Netlist, other: netlist.Netlist, mates: dict[str, str]) -> netlist.Netlist`. `mates` maps a module connector's reference to the other board's, as `{"J101": "J1101", "J1001": "J1201"}`. Pin n of one is joined to pin n of the other, and the joined net takes the module's name. The two connectors of each pair are left out of the result's parts. A reference used on both boards, or a net name used on both that the connectors do not join (other than through a joined net), raises `ValueError`.

- [ ] **Step 1: Write the failing tests for `join`**, on temporary sheets: two nets joined through a pin take the module's name; an unjoined net keeps its own; a clash of references raises; a clash of unjoined net names raises.
- [ ] **Step 2: Write the failing tests on the real boards** in `tests/test_hw_join.py`. The file already holds skipped tests that were set aside for the joined netlist; complete those and remove their skips. The module is `hardware/channel/board.kicad_sch`, the carrier `hardware/carrier/carrier.kicad_sch`, mated as `{"J101": "J1101", "J1001": "J1201"}`:
  - `test_a_powered_nucleo_cannot_power_3v3p`: the present sum (`tests/test_hw_trips_input.py::test_controller_pins_cannot_power_3v3p` and the sums in `hardware/channel/draw/trips_input.py`), over the joined netlist, against the same 243 µA and 0.54 V.
  - `test_every_signal_between_supplies_passes_a_part_that_blocks`: the present `CROSSINGS` check, with the carrier's supplies (`NUC_VIN`, `NUC_3V3`) added.
  - `test_each_controller_pin_meets_what_pins_csv_says`: the primary rows of `pins.csv` against the joined netlist.
  - `test_rails_carry_the_carriers_loads_too`: `+5V` and `3V3` with the load step's driver and the debug probe, against the regulators' present limits.
  - `test_load_step_is_off_without_its_signal_or_supply`.
- [ ] **Step 3: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_join.py tests/test_hw_tools.py`. Expected: FAIL.
- [ ] **Step 4: Write `join.py`.**
- [ ] **Step 5: Run** the same command. Expected: PASS.
- [ ] **Step 6: Commit** `feat(hw): board-level checks across the connectors`

### Task 8: Two supplies

**Files:**
- Modify: `tests/test_hw_housekeeping_events.py`, `simulation/models/power.inc` (parameters only), `tests/test_mid_loop.py`
- Test: `tests/test_hw_supplies.py`

- [ ] **Step 1: Write the failing tests** in `tests/test_hw_supplies.py`:
  - `test_nothing_joins_10v_or_3v3p_to_vin`: on the module, no part has one pin on `VIN` and another on `10V` or `3V3P`, and no integrated circuit supplied from `10V` or `3V3P` has a pin on `VIN`.
  - `test_vin_alone_cannot_lift_the_gate`: with `10V` at 0 V and `VIN` rising at the fastest rate the carrier's surge case gives, the primary MOSFET's largest reverse-transfer capacitance times that rate, into the gate's resistance to GNDP at its largest, stays under half the MOSFET's lowest threshold.
  - `test_ten_volts_alone_switches_nothing`: with `VIN` at 0 V no net of the isolated side is fed except through T2; the flyback's `GATE_DRV` may run and MID stays at 0 V (from the netlist: T1's primary is the only path from the input side's power nets to MID).
  - `test_10v_leaving_first_stops_the_gate_before_the_logic_fails`: as `10V` falls with `VIN` held at 29.4 V, the gate driver's lockout, at its lowest falling threshold, acts while 3V3P is still above the trip logic's supervisor threshold at its highest plus the regulator's dropout. If the datasheets do not give this margin, record it as a known-open item with the figures and go on.
  - `test_vin_returning_meets_the_9a_trip`: with `10V` present, `VIN` stepping from 0 to 29.4 V and the gate commanded at the on-time limit, every pulse ends inside the 7.5–10.3 A window (the present per-pulse case of `tests/test_power_stage.py`, started from `VIN` at 0 V).
- [ ] **Step 2: Parametrise `tests/test_hw_housekeeping_events.py`** over `10V` rising in 10 µs, 4.7 ms and 100 ms. All six tests run at each; their limits do not change.
- [ ] **Step 3: Add the carrier's input network** as a second set of parameters for `simulation/models/power.inc`: no filter inductor, the header pins' resistance and inductance, the carrier's bulk capacitor and series resistor. The present set stays the default, as the stand-in for the base board. Add `test_carrier_input_is_stable` to `tests/test_mid_loop.py`: the present lowest-input closed-loop case with the carrier's set, against the same margins.
- [ ] **Step 4: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_supplies.py tests/test_hw_housekeeping_events.py` and `nice -n 10 .venv/bin/pytest -q -n 2 tests/test_mid_loop.py`. Expected: the simulated cases FAIL for want of their fixtures; the parametrised cases run. A netlist test that passes at once is shown to fail once, as the constraints say.
- [ ] **Step 5: Make them pass** by completing the tests' fixtures and models. No circuit change is expected. If a case fails on the circuit, it is a finding: stop the task, record it with its figures, and do not change a limit.
- [ ] **Step 6: Run** both commands again. Expected: PASS.
- [ ] **Step 7: Commit** `test(hw): either supply alone, either order, any rise of 10 V`

### Task 9: Fit to the module's outline

**Files:**
- Modify: `hardware/tools/fit.py`, `tests/test_hw_board.py`

**Interfaces:**
- Produces: `fit.WIDTH = 56.0`, `fit.GOAL = 125.0`, `fit.LIMIT = 150.0`, `fit.T1_LENGTH = 46.0` (mm). `fit.Length(back: float, middle: float, front: float, total: float)`. `fit.length(nl, copper: str = "inner") -> Length`. `fit.report` keeps its signature; its regions are `back`, `middle` and `front` only.

How a length is found. Sheet 1 goes to the back and sheet 10 to the front. In each region, the parts that must be on top (tall, loop, hot, magnetic) go on top; the rest go below until the two sides are equal, then are shared. The region's length is its fuller side's area divided by `WIDTH`. The middle is at least `T1_LENGTH`. The two headers and T1's core take both sides. Four M3 holes with a 6 mm keep-out circle each take both sides, two at the back and two at the front. `EXTRA` stays 1.4.

- [ ] **Step 1: Write the failing tests.** `test_module_fits_its_length`: `fit.length(nl, "inner").total <= fit.LIMIT`. `test_strip_fits_the_width`: T1, T2 and the isolator across the barrier, 51.29 mm, is at most `fit.WIDTH`; it is no longer known open. `test_no_part_is_too_tall`: 15 mm on top, 2.5 mm below, except T1's core. `test_fit_counts_every_part_once` stays. Remove `FIT_OPEN`, `FIT_RECORDED`, `STRIP_OPEN` and the region cases they guarded.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py -k "fit or strip or tall"`. Expected: FAIL, no `fit.length`.
- [ ] **Step 3: Change `fit.py`.**
- [ ] **Step 4: Run** the same command. Expected: PASS. Put in the ledger: the three regions' lengths and the total, by both ways of counting copper, and whether the 125 mm goal is met. If the total by `inner` is over 150 mm, make that test a strict known-open item with the figure and report it; do not change the limit.
- [ ] **Step 5: Commit** `feat(hw): the fit, as the module's length at 56 mm wide`

### Task 10: Cost-down, input side: cap test, switches and logic

Changes: cost-down section 6.4's rows for U305 (to SN74LVC1G3157DCKR), U405 (TMUX1101 to a TMUX1102 with an inverter on `BLEED_DRV`) and U315 (to an SN74LVC1G11 and an SN74LVC1G04). Its section 6.1 rules bind. The row for U1001 is dropped: that part is on the carrier.

**Files:**
- Modify: `hardware/channel/draw/trips_input.py`, `flyback.py`, `hardware/lib/parts.csv`, `pinouts.csv`, `models.inc`, the symbol library, `tests/test_hw_parts.py`, `tests/test_hw_trips_input.py`, `tests/test_hw_flyback_bleed.py`, `tests/test_hw_board.py`, `docs/superpowers/specs/2026-12-16-channel-board-design.md`

**Interfaces:**
- Produces: `CAPS = {"R": 41, "C": 17, "U": 29, "Q": 8, "other": 15, "total": 110}` and `fitted_types(bom_path) -> dict[str, int]` in `tests/test_hw_parts.py`, counting fitted order codes of `hardware/channel/bom.csv` by the first letters of their references (`R`, `C`, `U`, `Q`; anything else is `other`).

- [ ] **Step 1: The carried-in corrections**, wording only, from the cost-down's section 7 ("Carried in from the last review"): four items. No verdict changes.
- [ ] **Step 2: Write the cap test**, `test_part_types_stay_under_the_cap`: every class and the total at or under `CAPS`. Run it. Expected: FAIL at about 141 types. Mark it a strict known-open item, "until Task 13", so that the suite stays green between tasks.
- [ ] **Step 3: For each change:** add the new part to the library with its pin map from the datasheet and a worst-case model; change the tests that name the old part; recalculate every timer or threshold the part is in, at its worst case, against the limit already in the test; then change the script. A change that cannot pass is dropped, with a `Ruling:`.
- [ ] **Step 4: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_input.py tests/test_hw_flyback.py tests/test_hw_flyback_bleed.py tests/test_hw_parts.py`. Expected: PASS, the cap test still known open.
- [ ] **Step 5: Compare.** `hardware/tools/netdiff.py` of each changed sheet against a dump saved at the start of this task shows only the parts named above. Add a row to the channel design's section 12 for each change made.
- [ ] **Step 6: Commit** `feat(hw): cheaper switches and merged logic on the input side`

### Task 11: Cost-down, isolated side: switches, one BSS138, the regulator's package

Changes: cost-down section 6.4's rows for U720, U726, U709 and U716 (to SN74LVC1G3157DCKR), the two BSS138 types (to one, whichever passes both the KILL thresholds and the SET pull-down), and TLV76701DRVR (to TLV76701DGNR). U306 and U307 stay.

**Files:**
- Modify: `hardware/channel/draw/trips_output.py`, `linear.py`, `control.py`, the library files, `tests/test_hw_trips_output.py`, `tests/test_hw_linear.py`, `tests/test_hw_control.py`, `tests/test_hw_board.py`, the channel design's section 12

- [ ] **Step 1: For each change:** add the new part to the library with its pin map from the datasheet and a worst-case model, if it is not there yet; change the tests that name the old part; recalculate every timer or threshold the part is in, at its worst case, against the limit already in the test; then change the script. The interlock's and the rectifier's timing sums take the new switch's on-resistance, leakage and delay at their worst. A change that cannot pass is dropped, with a `Ruling:`.
- [ ] **Step 2: Compare.** `hardware/tools/netdiff.py` of each changed sheet against a dump saved at the start of this task shows only the parts named above.
- [ ] **Step 3:** Add a row to the channel design's section 12 for each change made.
- [ ] **Step 4: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_output.py tests/test_hw_linear.py tests/test_hw_control.py`. Expected: PASS.
- [ ] **Step 5: Run the simulations of the drawn sheets** that read these parts: `nice -n 10 .venv/bin/pytest -q -n 2 -m kicad tests/test_trips.py tests/test_linear.py`. Expected: PASS.
- [ ] **Step 6: Commit** `feat(hw): cheaper switches, one BSS138 and a cheaper regulator package on the isolated side`

### Task 12: Cost-down: resistors

The kit: cost-down section 6.2. The part-by-part choices are in `.superpowers/sdd/cost-down-notes/passives-study.md`, sections 1 and 3 (a working file outside the repository's history; if it is missing, section 6.2 is the authority and the choices are yours). Its rows for R101, R102, R107, R110, R215 and R1001 no longer apply: those parts left the module. R304 and R602 from three parts are tried last and dropped first.

**Files:**
- Modify: every script in `hardware/channel/draw/`, `hardware/lib/parts.csv`, each sheet's test file, `tests/test_hw_board.py`, the channel design's section 12

- [ ] **Step 1: Sheet by sheet**, input side first: change the tests that name a value, recalculate each divider, timer and pull against the limit already in its test, then change the script. One package for each value; a second only with its reason beside the part.
- [ ] **Step 2: After each sheet, run** its own test file with `-n 2`. Expected: PASS. A change that cannot pass is dropped, with a `Ruling:`.
- [ ] **Step 3: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py tests/test_hw_parts.py`. Expected: PASS; resistor types at most 41.
- [ ] **Step 4: Compare.** `hardware/tools/netdiff.py` of each sheet against a dump saved at the start of this task shows only resistors changed, added in series or parallel, or renamed. Put the count of resistor types and of added placements in the ledger.
- [ ] **Step 5: Commit** `feat(hw): resistors from one kit`

### Task 13: Cost-down: capacitors, and the cap closes

The kit: cost-down section 6.3 and the study's section 2. Its rows for C107 and C108 no longer apply.

**Files:**
- Modify: every script in `hardware/channel/draw/`, `hardware/lib/parts.csv`, each sheet's test file, `tests/test_hw_board.py`, `tests/test_hw_parts.py`, the channel design's section 12

- [ ] **Step 1: Sheet by sheet**, input side first: change the tests that name a value, recalculate what the capacitor sets against the limit already in its test, then change the script. One package for each value; a second only with its reason beside the part. Timing and loop capacitors keep their values.
- [ ] **Step 2: After each sheet, run** its own test file with `-n 2`. Expected: PASS. A change that cannot pass is dropped, with a `Ruling:`. `hardware/tools/netdiff.py` of each sheet against a dump saved at the start of this task shows only capacitors changed.
- [ ] **Step 3: Close the cap.** Remove the known-open mark from `test_part_types_stay_under_the_cap`. Expected: PASS at 110 or fewer, every class inside its cap. If a class is over because changes were dropped, look once for another merge among the cuts the study did not take; if there is none, set that class's cap to the count reached, and record the miss with its cost (about £1.40 a type) for the hand-over. The cap never rises for any other reason.
- [ ] **Step 4: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py tests/test_hw_parts.py`. Expected: PASS, the fit tests among them. Put the module's new length, `fit.length(nl, "inner")`, in the ledger.
- [ ] **Step 5: Commit** `feat(hw): capacitors from one kit; the module is inside its cap on part types`

### Task 14: T1's figures

Section 8 of the design.

**Files:**
- Modify: `simulation/models/t1.inc`, `simulation/planar.py`, `tests/test_power_stage.py`, `tests/test_hw_board.py`, `tests/test_hw_flyback.py` (the sentence it checks in `t1.inc`), `simulation/report.py` if it names the figure

- [ ] **Step 1: Core constant.** Read Ferroxcube's datasheets for the E32/6/20 and the PLT32/20/3.2 in 3C95 (untrusted files, as the constraints say). If the figure for this E core on this plate differs from `al=8750e-9` in `simulation/planar.py`, correct it with the source beside it. Add a comment beside the inductance formula: with 0.14 mm of film a 2D finite-element solution gave 22.4–23.1 µH and OpenMagnetics 21.0 µH against this formula's 20.1 µH, so the film is set by measurement to give 20 µH ±10%, expected 0.16–0.18 mm. The formula does not change.
- [ ] **Step 2: Run** `.venv/bin/pytest -q tests/test_planar.py`. Expected: PASS, limits unchanged.
- [ ] **Step 3: Leakage.** Set `Llk=0.43u` in `simulation/models/t1.inc`, with its source: the drawn copper at the worst board tolerance, from the 2026-12-24 study. In `tests/test_hw_board.py`, recalculate the clamp parts' heat from 0.43 µH where it now rests on 0.40 and 0.415 µH.
- [ ] **Step 4: Run every simulation**: `nice -n 10 make JOBS=4 test-sim` (2 if the load average is above 12), in the background. Expected: the clamp's heat rises to about 1.75–1.78 W against its 1.8 W; efficiency falls by 0.1–0.2 points.
- [ ] **Step 5: Record what moved.** A known-open item's recorded figure that moved is recorded again. An efficiency floor in `FLOORS` that the new reading falls under is set to the new reading less the margin the old floor had, and listed for the hand-over. The limits (`LIMITS`, 1.8 W, 1.5 W a clamp part) are not edited: if the clamp passes 1.8 W at any input, that case becomes a strict known-open item with its figure, for the owner.
- [ ] **Step 6: Run** `make test-unit` and the hardware tests that read `t1.inc`: `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_flyback.py tests/test_hw_board.py -k "clamp or t1 or power"`. Expected: PASS.
- [ ] **Step 7: Commit** `feat(sim): T1's leakage as modelled from the drawn copper, 0.43 uH`

### Task 15: Documents, full runs and hand-over

**Files:**
- Modify: `README.md`, `REUSE.toml`, the three earlier documents as the design's section 13 lists, `docs/results/stage1-simulation.md` (through `simulation/report.py`), `hardware/channel/bom.csv`, `hardware/carrier/bom.csv`
- Create: `docs/results/channel-module-schematic.pdf`, `docs/results/test-carrier-schematic.pdf`
- Delete: `docs/results/channel-board-schematic.pdf`

- [ ] **Step 1: Full runs.** `make JOBS=2 test-hardware` in the background (about 105 minutes), then `make test-unit`. Expected: PASS, with the known-open items listed in the ledger and no other.
- [ ] **Step 2: Prices and stock.** Read JLCPCB's price and stock again for every order code of the module, and name an alternative for any part with fewer than 50 in stock. Update the design's section 12 with the real count of part types and the cost that follows from it, marked as a count and not a quote.
- [ ] **Step 3: Documents.** Make each change in the design's section 13. Export both schematics as PDFs. Regenerate the simulation results page. Update the README's status and folder table.
- [ ] **Step 4: Commit** `docs: module and carrier schematics, parts lists and cost`
- [ ] **Step 5: Hand over to the owner:** both PDFs; the count of part types and the cost; the module's length and whether the 125 mm goal is met; every change that was dropped and why; every known-open item, new, moved or closed; the clamp's heat at 0.43 µH; which hand changes the Nucleo still needs. The protection gaps' design starts after they have looked at it.

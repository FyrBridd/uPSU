# Protection Gaps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The channel module's schematic with its protection gaps closed in hardware, each fix held by a test on datasheet limits, and the items that only a measurement can close left open with that measurement named.

**Architecture:** The changes are made in the module's drawing scripts, sheet by sheet, each behind tests written first. On the input side the on-time ramp also times a least gate period, and the RUN latch gets two more causes to clear. A watcher across the barrier (shunt reference on MID, logic-output optocoupler) clears RUN when MID passes its limit. On the isolated side a comparator on +5V says when 3V3 is bad. The power stage's models take the least period and the watcher, and the tests that were known open become ordinary tests.

**Tech Stack:** ngspice 45.2, Python 3 with pytest, KiCad 10.0.8 (the `kicad/kicad:10.0` Docker image, already on this machine).

**Spec:** `docs/superpowers/specs/2026-12-27-protection-gaps-design.md` ("the design"). It changes parts of `docs/superpowers/specs/2026-12-16-channel-board-design.md` ("the channel design") and `docs/superpowers/specs/2026-12-24-channel-module-design.md` ("the module design").

**What this plan covers:** step 2 of the module design's section 11. Layout, bring-up firmware, the base board and the case are later plans.

**Nothing in this plan spends money or contacts a supplier.** Reading public catalogue and datasheet pages is allowed.

## Global Constraints

- **Hardware closes each gap of groups 1 to 3, whatever the firmware does.** No fix is a firmware rule or a bench rule.
- **Limits do not move.** A test that states a limit is not edited; a test that names a part, a sheet or a net follows the drawing. The owner approved exactly two changes, both in the design's section 5.1: the duty test's limit becomes the 200 kHz case's duty times 5 / 4.05, and the clamp part in the start-up burst at the least period is judged by its pulse rating. No other limit changes.
- **Bounds.** A worst-case check rests on a datasheet limit for the fitted part, with the document and page beside it. A typical, modelled, estimated or assumed figure is labelled as that in the test. A text does not claim more than its test holds. The design's "first sums" are estimates: each is replaced by a figure from the test.
- **Known open.** A known-open test is `@pytest.mark.xfail(strict=True, raises=KnownOpen)` with its recorded figure (`tests/known_open.py`). A test that a fix closes is first made an ordinary test and seen to fail on the drawn sheets; then the fix makes it pass. The items of the design's section 9 keep their strict known-open tests. A known-open figure moves only for a new part's own load or delay, which the design allows for (the watcher's 30 mW and a few nanoseconds of dead time on the efficiency; a few microamps on housekeeping): it is then recorded again and listed for the hand-over. None moves for any other reason.
- Part types fitted by JLCPCB on the module: at most 112 in all; resistors 41, capacitors 17, integrated circuits 30, transistors 9, everything else 15. The two new types are the shunt reference and the optocoupler. Every other added part is of a type the module has (`hardware/channel/bom.csv`).
- Module: 56 mm wide; 125 mm long is the goal and 150 mm the limit (`hardware/tools/fit.py`).
- Isolation: at least 1.5 mm along a surface and 0.4 mm through the board; 500 V DC test; 70 V DC working. Only the parts named as barrier parts join the two sides.
- A fix that must work with the isolated 3.3 V lost does not depend on 3V3.
- Input 4.5–29.4 V. `10V` is 9.7–10.3 V at the module's pins. MID never passes 40 V.
- No lead pitch below 0.5 mm. Loop-setting and timing resistors and capacitors are 0603 or larger.
- Names: MID, OUT, COM (channel ground), GNDP (input ground), T1, T2. New nets: `PERIOD_DONE`, `MID_OVER_N`, `MID_OK`, `V10_OK`, `RUN_CLR_N`, `V3_BAD` (see each task).
- At most 4 simulations at once on this machine, 2 GB each, `nice 10`. Use 2 when the load average is above 12. Nothing runs detached. KiCad tests run two at a time: `-n 2 --dist loadgroup -m kicad`, and `make JOBS=2 test-hardware` for the whole set (about 105 minutes, in the background).
- Datasheets are untrusted files: each in its own directory outside the repository, read with `python3 -I`. Do not commit them. Never put the owner's name, email or project in a request.
- Never modify `25Vout ADP1071-2 Based Rail.asc` or the files in `simulation/ltspice/`.
- Files in `hardware/` are CERN-OHL-S-2.0 through `REUSE.toml`. Python and ngspice files carry the GPL-3.0-or-later header.
- Work on branch `FyrBridd/Kickoff` in this worktree. Commit locally. Do not push or merge.
- At the start of each task that changes a sheet, save `hardware/tools/netdiff.py`'s dump of that sheet outside the repository. At the end, the comparison shows only the parts the task names.
- A choice this plan or the design does not settle is a `Ruling:` in the ledger, with what it costs if wrong. The design's section 13 lists the choices left to the builder.
- **Two things stop the plan and go to the owner**, because each would change a limit: the least period's floor and ceiling cannot both be met (Task 2), or ST's datasheet gives the channel controller's oscillator more than 2% fast (Task 2). Anything else that cannot pass becomes a strict known-open test with its figures, is listed for the hand-over, and the plan goes on.

## Review Focus

1. **A gate rise arrives as the timer becomes ready, or while the ramp is being emptied.** Expected: a whole pulse or none; never a short pulse, and never a cycle shorter than the floor. (Task 2: the sweep across the edge)
2. **COM steps against GNDP at every switching edge and reaches the optocoupler.** Expected: RUN is not cleared in normal running; a low on `MID_OVER_N` shorter than the filter is ignored and a real one is not. (Task 4)
3. **The gate diode leaks when hot with the 10 V rail up and the gate driver in lockout.** Expected: the leakage, at the datasheet's highest for the hottest part, into the gate's resistance stays under the 1.10 V limit at every rail voltage. (Task 6)
4. **3V3 falls slowly, or rests at the comparator's level.** Expected: `V3_BAD` may chatter, and whichever way it reads, KILL is up or the trip latch is held set, and the rectifier's gate is never pulsed on by the chatter. (Task 5)
5. **10 V rests at the supervisor's threshold, or rises slowly through the band where the supervisor's output is not defined.** Expected: RUN is cleared once and stays clear until a new edge of `RUN_SET`; the gate does not chatter; below the supervisor's valid range the gate driver's lockout holds the gate. (Task 6)

## File Structure

| File | Responsibility in this plan |
|---|---|
| `hardware/lib/parts.csv`, `pinouts.csv`, `models.inc`, `upsu.kicad_sym`, `upsu.pretty/` | The two new parts: order code, pin map, worst-case model, symbol, footprint. A bridged solder jumper for the positions closed in copper |
| `hardware/channel/draw/trips_input.py` | Least period (period comparator, cycle logic, ramp's series resistance); RUN's new causes |
| `hardware/channel/draw/inlet.py` | The filter and spare Schmitt buffer for the watcher's signal; the 10 V supervisor; `RUN`'s and `TX_P`'s resistors at the connector |
| `hardware/channel/draw/link.py` | The watcher: divider, shunt reference, Zeners, optocoupler |
| `hardware/channel/draw/trips_output.py` | "3V3 bad"; U720's resistors; `TRIP_PWM`'s filter; positions for U709's and U716's resistors |
| `hardware/channel/draw/flyback.py` | U402's inverting input; the gate diode; the bleed's gate driver; a position for a third clamp part |
| `hardware/channel/draw/housekeeping.py` | One more 10 µF on VCLK |
| `hardware/channel/draw/outlet.py`, `board.py`, `channel.py` | Outlet pin 9; the new nets between sheets |
| `hardware/channel/connectors.csv`, `connectors.md`, `pins.md`, `hardware/base/README.md`, `hardware/carrier/draw/carrier.py` | The second COM pin; R1204 removed; what firmware must know |
| `simulation/models/trips.inc`, `simulation/circuits/gate_rate.cir` | The least period and the watcher in the power stage's models |
| `tests/test_hw_watcher.py` | New: the watcher's sums and its simulation |
| `tests/test_hw_trips_input.py`, `test_hw_trips_output.py`, `test_hw_board.py`, `test_hw_supplies.py`, `test_hw_join.py`, `test_hw_link.py`, `test_hw_inlet.py`, `test_hw_flyback.py`, `test_hw_flyback_bleed.py`, `test_hw_parts.py`, `test_hw_carrier.py`, `test_hw_connectors.py`, `test_power_stage.py`, `hw_common.py` | Changed with the sheets they read |

### The new nets

| Net | Side | Meaning |
|---|---|---|
| `PERIOD_DONE` | GNDP | High once the ramp has passed the period level (trips_input) |
| `MID_OVER_N` | GNDP | The optocoupler's output: low while MID is over the watcher's level (link → inlet) |
| `MID_OK` | GNDP | `MID_OVER_N` after its filter and U105's spare Schmitt buffer: high in normal use (inlet → trips_input) |
| `V10_OK` | GNDP | The 10 V supervisor's output: high with 10 V inside its range (inlet → trips_input) |
| `RUN_CLR_N` | GNDP | The RUN latch's clear: U313's output AND `MID_OK` AND `V10_OK` (trips_input) |
| `V3_BAD` | COM | High while 3V3 is under the comparator's level and +5V is up (trips_output → flyback) |

Every new signal that a trip acts on gets a test point, as the sheets' tests require. If the chosen optocoupler's output is high with its LED lit, one SN74LVC1G04 turns it, with a `Ruling:`.

---

### Task 1: The cap, and the two new parts in the library

Design sections 2, 6 and 11. No sheet changes.

**Files:**
- Modify: `tests/test_hw_parts.py`, `hardware/lib/parts.csv`, `hardware/lib/pinouts.csv`, `hardware/lib/models.inc`, `hardware/lib/upsu.kicad_sym`, `hardware/lib/upsu.pretty/` (only if KiCad's own libraries lack the symbol or footprint)

**Interfaces:**
- Produces: `CAPS = {"R": 41, "C": 17, "U": 30, "Q": 9, "other": 15, "total": 112}` in `tests/test_hw_parts.py`. Two keys in `parts.csv`, named in the ledger: the shunt reference and the optocoupler, each with a subcircuit in `models.inc` whose limits are named parameters with the nominal as default, as the library's other models are. A key `sj_bridged` for KiCad's `Jumper:SolderJumper_2_Bridged`, not fitted and not counted as a type.

- [ ] **Step 1: Change `CAPS`** to the values above. Run `.venv/bin/pytest -q tests/test_hw_parts.py -k cap`. Expected: PASS at 110 of 112.
- [ ] **Step 2: Choose the two parts** from JLCPCB's public catalogue, 50 or more in stock, with an alternative named for each in `parts.csv`.
  - Shunt reference, TL431 kind: 2.5 V reference at 0.5% or better over the datasheet's whole table; cathode rated 36 V or more; a datasheet maximum for the reference pin's current, for the reference's shift with cathode voltage, and for the least cathode current that regulates.
  - Optocoupler: logic output; a supply range that takes 3.0–3.6 V; common-mode immunity 20 kV/µs or more as a datasheet minimum; datasheet maxima for the LED's threshold current and for both delays; isolation rated 500 V DC or more; 1.5 mm or more between its two sides' pads along the surface; lead pitch 0.5 mm or more.
  - If no stocked part meets a line, record what is missing as a `Ruling:` with the nearest part and what the gap costs; do not relax the line silently.
- [ ] **Step 3: Write the failing tests** by adding both parts to `parts.csv` and `pinouts.csv` with the datasheet's document, revision and page. The library's own tests then run on them: pin table, symbol pins, footprint pads, pitch, pad one. Run `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_parts.py`. Expected: FAIL for the new rows until the symbols and footprints exist.
- [ ] **Step 4: Add** the symbols, the footprints and the two models. Each model takes the datasheet's limits as parameters: the reference's voltage, reference-pin current and cathode-voltage shift; the optocoupler's LED threshold and forward voltage, its delays and its output levels. The reference's speed is a typical figure and is labelled so in the model.
- [ ] **Step 5: Run** the same command. Expected: PASS.
- [ ] **Step 6: Commit** `feat(lib): a shunt reference and a logic-output optocoupler; the cap is 112`

### Task 2: Least gate period

Design section 5.1. This is the plan's hardest task and it goes first: if its floor and ceiling cannot both be met, the plan stops here.

**Files:**
- Modify: `hardware/channel/draw/trips_input.py`, `tests/test_hw_trips_input.py`, `tests/hw_common.py`, `hardware/channel/pins.md`, `tests/test_hw_trips_output.py` (the interlock's delay table), `tests/test_power_stage.py` (`test_shim_dead_times_are_the_drawn_interlocks`, if the drawn delays move), the channel design's sections 4.4 and 12

**Interfaces:**
- Produces, in `tests/test_hw_trips_input.py`: `FLOOR = {False: 4.05e-6, True: 9.2e-6}` (s between accepted rises, without and with the test jumper), `CEILING = 4.90e-6`, `READY_BY = 4.85e-6`, `RATE_ALLOWANCE = 5 / 4.05`. In `tests/hw_common.py`: `LEAST_PERIOD = (least, most)`, the time between accepted rises at the sheet's corners, without the jumper, and `LEAST_PERIOD_TEST` with it; `GATE_PATH_ADDED = (rise, fall)`, the most delay the new logic adds to the gate. A test in `tests/test_hw_trips_input.py` keeps the three equal to the drawn sheet's figures. Task 3 reads them.

- [ ] **Step 1: The oscillator.** Read ST's datasheet for the STM32G474 (untrusted file) for the internal 16 MHz oscillator's accuracy over the module's temperature range. Put the figure in the test file with document and page. `CEILING` must be at most 5.0 µs divided by one plus that figure. If the datasheet gives more than 2% fast, stop and report to the owner.
- [ ] **Step 2: Write the failing tests**, all on the sheet's simulation at every tolerance corner (`corner`, `run` and `train_duty` are there):
  - `test_accepted_rises_are_at_least_the_floor_apart`: for trains of 150 ns on and off, 180 ns on and 140 ns off, 500 ns on and off, 250 ns on and off, and `GATE_SRC` pulsed as fast as the model allows, every two successive rises of `GATE_DRV` are `FLOOR` or more apart. Without and with the jumper.
  - `test_a_train_at_the_ceiling_is_never_cut`: trains of 4.90 µs and 5.0 µs period with 4.25 µs pulses, 20 periods: every pulse reaches `GATE_DRV`, none shortened by more than the path's own delay.
  - `test_the_ramp_is_ready_within_4_85_us`: after an accepted rise whose pulse is 4.25 µs or shorter, a rise at `READY_BY` is accepted.
  - `test_an_early_rise_is_dropped_whole`: a rise before the timer is ready gives no gate pulse, does not restart or shorten the timer, and the next rise that finds the timer ready is accepted.
  - `test_one_gate_pulse_for_each_accepted_rise`: once `GATE_DRV` has fallen, for the 9 A trip, the on-time limit, RUN, or a fall of `GATE_SRC` inside the blanking, it stays low until the next accepted rise.
  - `test_a_rise_at_the_edge_of_readiness_is_safe_either_way`: a rise swept across the edge of readiness and across the emptying of the ramp, in steps of 1 ns, gives a whole pulse or none; the cycle that follows is never shorter than `FLOOR`.
  - `test_gate_src_held_high_gives_one_pulse`: one pulse, ended at the on-time limit, and no other until it has fallen and risen again.
  - `test_no_gate_train_passes_more_than_the_200_khz_case`: its known-open mark is removed and its limit becomes the 200 kHz case's duty times `RATE_ALLOWANCE` (the owner's change). `TRAIN_DUTY` goes.
  - `test_timer_sums_are_inside_their_windows` gains the period level's sum: least time between accepted rises at least `FLOOR`, most time to ready at most `READY_BY`, by the method the on-time's sum uses.
  - In `SWITCHED_CAPACITORS`, the ramp's case loses its known-open mark: U305's peak from the highest level the ramp can reach is under the limit that is there.
  - The tests that are there keep their limits: the blanking (150 ns at least), the on-time limit (4.3–4.9 µs; 9.2–10.8 µs with the jumper), the 9 A and 13 A windows, RUN stopping the gate.
- [ ] **Step 3: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_input.py`. Expected: the new tests FAIL (no period level; a 300 ns train passes at about 50% duty; U305 at 676 mA), the old ones pass.
- [ ] **Step 4: Draw it.** One more TLV3201 with its divider from `VREF_P` reads the ramp at the period level and gives `PERIOD_DONE`. Flip-flops and gates of the module's types (SN74LVC1G74, SN74LVC1G0832, SN74LVC1G11, SN74LVC1G04) make the cycle: the ramp starts at an accepted rise and runs on; it is emptied once it has passed the period level and the gate's pulse is over; a rise is accepted only with the ramp under the blanking level. Resistance in series with U305 keeps its peak under the limit, and the blanking's divider is trimmed to keep the 150 ns. The exact logic is yours. Every recovery, set-up and pulse-width figure it relies on is checked against the part's datasheet in a test.
- [ ] **Step 5: Run** the same command. Expected: PASS. If the floor and the ceiling cannot both be met at every corner, stop: report the figures to the owner with the design's two fallbacks (a snubber resistor with more rating lowers the floor; a crystal for the channel controller raises the ceiling). Do not draw a compromise.
- [ ] **Step 6: The interlock.** Add the new logic's delays to the gate's path in `tests/test_hw_trips_output.py`'s delay table and in the sums of `test_interlock_sums_allow_for_the_link`. Run `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_output.py -k interlock` and `.venv/bin/pytest -q tests/test_power_stage.py -k shim`. Expected: PASS against the unchanged 100 ns. If the dead time no longer passes, that is a finding for the hand-over as a strict known-open test; the limit does not move.
- [ ] **Step 7: Documents.** The channel design's section 4.4 ("How often the gate may pulse") and its section 12 rows for Ruling BG and for U305's peak say what was built, with the figures from the tests. `hardware/channel/pins.md` says that the channel controller's period must not be under 5.0 µs or pulses are dropped.
- [ ] **Step 8: Commit** `feat(hw): a least gate period on the input side; U305's peak inside its rating`

### Task 3: The power stage with the least period

Design section 5.1, "The tests of this item", and section 10.

**Files:**
- Modify: `simulation/models/trips.inc`, `simulation/circuits/gate_rate.cir`, `tests/test_power_stage.py`, `tests/test_hw_board.py`, `tests/hw_common.py`, the channel design's section 12

**Interfaces:**
- Consumes: `hw_common.LEAST_PERIOD`, `LEAST_PERIOD_TEST`, `GATE_PATH_ADDED` (Task 2).
- Produces: `trips` in `trips.inc` takes `tperiod` (s, default the sheet's nominal least period): a rise of `gate_in` sooner than `tperiod` after the last accepted rise is dropped whole. `gate_rate(on, period, blanking, leakage, *, tperiod=..., iload=0.0, mid_trip=True, watch=None, watch_delay=0.0, stop=RATE_RUN) -> dict` in `tests/test_power_stage.py`; with `mid_trip=False` the isolated side's MID trip is off, and with `watch` set the gate stops for good `watch_delay` after MID first passes `watch` volts. Its measures gain `e_clamp` (J, the clamp's energy over the run), `p_pulse` (W, the clamp's highest instantaneous power), `t_stop` (s, the gate's last fall) and `mid_slope` (V/s, MID's fastest rise over any 100 µs). In `tests/hw_common.py`: `MID_RISE_MAX = {False: ..., True: ...}` (V/s, simulated, without and with the test jumper), kept within 5% by a test. Task 4 reads it.

- [ ] **Step 1: Write the failing tests** in `tests/test_power_stage.py`:
  - `test_the_models_least_period_is_the_drawn_sheets`: `trips.inc`'s default and the values the tests pass are `hw_common.LEAST_PERIOD`'s.
  - `test_a_1_mhz_gate_train_keeps_the_power_stage_inside_its_ratings`: the known-open mark and `FAST_RECORDED` go; with `tperiod` at its least, the primary's peak is at most `WINDOW` and the worse clamp part at most `CLAMP_PART_W`, at each leakage and blanking.
  - `test_a_burst_at_the_least_period_stays_inside_the_clamps_pulse_rating`: 4.25 µs pulses at the least period from an empty MID, `mid_trip=False`, run until the watcher's highest level and longest delay stop the gate (placeholders from the design until Task 4 gives its figures: 38.2 V, 20 µs). The worse part's energy, `e_clamp * CLAMP_SHARE`, is at most `pulse_joules(t_stop)`; `p_pulse * CLAMP_SHARE` is at most the curve's 1 µs figure times `PULSE_DERATE`. The test notes each as a share of its rating.
  - `pulse_joules(seconds) -> float` with `PULSE_KW`, points read from Fig. 2 of the Littelfuse SMCJ datasheet (revised 11/20/15, p. 3; single die; read from a graph, so each taken on the low side and said so), joined by straight lines on logarithmic axes, times `PULSE_DERATE = 0.6` (Fig. 3, p. 4, a junction starting at 150 °C), times the length. A burst longer than 10 ms takes the 10 ms figure. `test_pulse_joules_follows_the_curve`: 1.5 kW at 1 ms gives 0.9 J; 20 ms gives the 10 ms figure.
  - `test_repeated_bursts_keep_the_clamp_inside_its_continuous_rating`, for `iload` of 0, 0.5, 1.0 and 1.8 A (the LT3081's current limit at its most, from its datasheet; correct the figure if the datasheet's is higher) and with the bleed's current added: the worse part's energy in one burst, divided by the burst's length plus the time that load takes to empty MID's least capacitance from the level the burst ended at, is at most `CLAMP_PART_W`. A load that holds MID below the watcher's level for the whole run is a sustained case: there the mean over the last 50 µs is held to `CLAMP_PART_W`.
  - `test_the_primarys_peak_in_a_burst_at_the_least_period`: against `WINDOW`. Where it passes, it is a strict known-open case with its recorded figure, beside the 200 kHz case's (`TRAIN_RECORDED`), for the same measurement of T1's leakage.
  - `test_mid_rises_no_faster_than_recorded`: `mid_slope` for the hardest train the least period allows, without the jumper and with it (pulses to the jumper's on-time limit at `LEAST_PERIOD_TEST`), within 5% of `hw_common.MID_RISE_MAX`.
  - `test_a_dropped_gate_pulse_leaves_the_rectifier_harmless`: gate requests at twice the rate the least period allows, with the rectifier commanded after each as the controller does. After a dropped pulse the rectifier's conduction is ended by the zero-current stop that is there; the secondary's reverse current, both drains and MID stay inside the limits this file already holds for them.
  - `test_at_200_khz_the_primary_stays_inside_the_trip_window` keeps its limits and still passes.
- [ ] **Step 2: In `tests/test_hw_board.py`**, `test_snubber_resistor_at_a_wrong_gate_rate` loses its known-open mark: at the rate of `LEAST_PERIOD`'s least, R405 stays inside 60% of its rating.
- [ ] **Step 3: Run** `nice -n 10 .venv/bin/pytest -q -n 4 tests/test_power_stage.py` and `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py -k snubber`. Expected: the new and changed tests FAIL (no `tperiod`; 1 MHz still passes the window).
- [ ] **Step 4: Change `trips.inc` and `gate_rate.cir`.** The other circuits that include `trips.inc` run at 200 kHz and must read as before.
- [ ] **Step 5: Run** the same commands, then `nice -n 10 make JOBS=4 test-sim` in the background (2 if the load average is above 12). Expected: PASS; no recorded figure of another test moves. If the burst or the repeats pass their limit, that case becomes a strict known-open test with its figures, for the owner, as the design's section 5.1 says.
- [ ] **Step 6: Record** in the ledger the burst's energy and length, both shares of the rating, the worst repeated mean and its load, and `MID_RISE_MAX`. Update the channel design's section 12 row for Ruling BG with them.
- [ ] **Step 7: Commit** `feat(sim): the power stage with a least gate period; the start-up burst against the clamp's pulse rating`

### Task 4: The MID watcher, and RUN cleared by it

Design sections 5.2 (first cause) and 6.

**Files:**
- Create: `tests/test_hw_watcher.py`
- Modify: `hardware/channel/draw/link.py`, `inlet.py`, `trips_input.py`, `channel.py`, `board.py`, `tests/hw_common.py`, the model file that holds MID's load and the test that holds `FLOORS`, `tests/test_hw_link.py`, `test_hw_inlet.py`, `test_hw_trips_input.py`, `test_hw_board.py`, `test_power_stage.py`, the channel design's sections 4.4 and 12

**Interfaces:**
- Consumes: the two library parts (Task 1); `hw_common.MID_RISE_MAX`, `LEAST_PERIOD`, `LEAST_PERIOD_TEST` (Tasks 2 and 3); `gate_rate(..., mid_trip=False, watch=, watch_delay=)` (Task 3).
- Produces: nets `MID_OVER_N`, `MID_OK`, `RUN_CLR_N`. One more SN74LVC1G11 on trips_input whose output `RUN_CLR_N` drives U311's clear: its inputs are U313's output, `MID_OK`, and a third tied to 3V3P until Task 6. In `tests/test_hw_watcher.py`: `WATCH_NEVER = 35.6` (V), `MID_MAX = 40.0` (V), `REST_A = 1e-3`; `level(nl, s) -> float` (the trip level at corner `s`); `delay(nl) -> float` (s, from MID at the level to the gate's last fall, at the most). In `tests/hw_common.py`: `WATCH_LEVEL = (least, most)` (V) and `WATCH_DELAY` (s), kept equal to `level` and `delay` by a test in `tests/test_hw_watcher.py`, so that `tests/test_power_stage.py` needs no netlist.

- [ ] **Step 1: Write the failing tests** in `tests/test_hw_watcher.py` (sums on the joined netlist of `board.kicad_sch`, at datasheet limits):
  - `test_the_watcher_never_trips_at_or_below_35_6_v`: `level(nl, -1) >= WATCH_NEVER`, with the reference's tolerance, its reference-pin current through the divider, its shift with cathode voltage and the divider's tolerance and drift all against it. `WATCH_NEVER` is itself checked against the isolated MID trip's highest level in `tests/test_hw_trips_output.py` plus what one more pulse adds.
  - `test_run_is_cleared_before_mid_passes_40_v`, without and with the test jumper: `level(nl, 1) + MID_RISE_MAX[test] * delay(nl) <= MID_MAX`. `delay` sums the reference's response (typical, a labelled allowance of ten times the datasheet's typical figure), the optocoupler's longest delay, the filter at its slowest, U105, the new AND, U311, U310, the gate driver, and one least period for the pulse already begun.
  - `test_the_watcher_takes_at_most_1_ma_at_rest`: from MID at 35.3 V.
  - `test_the_watchers_parts_stay_inside_their_ratings`: each part inside 60% of its power and voltage ratings with MID held at `level(nl, 1)`, and inside its absolute ratings with MID at 50 V; the reference's cathode inside its rating at both.
  - `test_the_led_gets_twice_its_threshold_current`: at `level(nl, 1)`, with the LED's forward voltage at its most, the Zeners at their most and the series resistors at their most.
  - `test_the_led_is_dark_below_the_level`: the reference's own current at its most, through the resistor across the LED, stays under the LED's forward voltage at its least.
  - `test_the_optocoupler_meets_the_barrier`: rated isolation, pad-to-pad distance from its footprint, common-mode immunity at least 20 kV/µs.
  - `test_the_optocoupler_runs_from_3v3p_and_is_decoupled`.
  - `test_the_watcher_needs_no_isolated_rail`: none of its parts has a pin on 3V3, +5V, -5V or +9V3.
  - `test_the_drains_fastest_edge_is_inside_the_optocouplers_immunity`: the primary MOSFET's drain is the fastest node that can move COM against GNDP with C504 unfitted; its fastest slew in the power stage's simulations (a modelled figure, labelled) is under the optocoupler's rated immunity.
- [ ] **Step 2: Write the failing tests on the sheets.**
  - `tests/test_hw_trips_input.py`: `test_run_latch_is_set_by_an_edge_and_cleared_by_button_run_off_and_supervisor` follows the drawing: the clear is `RUN_CLR_N`, and `MID_OK` is one of its causes. New, on the sheet's simulation with the inlet's filter and buffer included: `test_mid_over_clears_run_until_a_new_edge`; `test_a_spike_shorter_than_the_filter_cannot_clear_run` (a low on `MID_OVER_N` of a third of the filter's shortest time constant leaves RUN set; one of three times its longest clears it); `test_mid_over_held_low_refuses_run_set`.
  - `tests/test_hw_inlet.py`: `MID_OVER_N` rests high through a pull-up of at most 100 kΩ if the optocoupler's output is open; U105's second gate is no longer spare.
  - `tests/test_hw_link.py` and `tests/test_hw_board.py` (`test_only_the_barrier_parts_join_the_two_sides`, `CROSSINGS`): the optocoupler is a barrier part; nothing else new joins the sides.
  - `tests/test_hw_board.py`: `test_a_falling_3v3_keeps_mid_inside_its_ratings` and `test_a_repeated_test_pulse_keeps_mid_inside_its_ratings` lose their known-open marks and state the limit: MID at most 40 V.
  - `tests/test_power_stage.py`: `test_mid_driven_up_stays_under_40_v`, without and with the jumper: the hardest train the least period allows, `mid_trip=False`, `watch=WATCH_LEVEL[1]`, `watch_delay=WATCH_DELAY`: MID's peak is under 40 V. The placeholders of Task 3's burst test are replaced by these two figures.
  - The efficiency tests: the watcher's rest current is added to MID's load in the models they read. A reading that moves is recorded again; a floor in `FLOORS` that the new reading falls under is set to the reading less the margin the old floor had, and listed for the hand-over. `LIMITS` is not edited.
- [ ] **Step 3: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_watcher.py tests/test_hw_trips_input.py tests/test_hw_inlet.py tests/test_hw_link.py tests/test_hw_board.py -k "watcher or run or mid or barrier or cross or rest"`. Expected: FAIL, no watcher drawn.
- [ ] **Step 4: Draw it**, as the design's section 6 gives the circuit: the divider from MID to COM, the shunt reference, the series resistors, the LED and the 10 V Zeners (BZT52C10), the resistor across the LED, the optocoupler on 3V3P; then the pull-up, the filter of about 1 µs and U105's spare buffer on the inlet; then the new AND on trips_input. C504 is not assumed fitted. Values are yours, from the tests.
- [ ] **Step 5: Run** the same command, then `nice -n 10 .venv/bin/pytest -q -n 4 tests/test_power_stage.py -k "mid or burst or repeated"`. Expected: PASS.
- [ ] **Step 6: Documents.** The channel design's section 4.4 (the test jumper, "While 3V3 falls") and its section 12 rows for Ruling BD and the repeated test pulse say what was built. Put the level's range and the delay in the ledger; they are measured on the first board (Task 9 adds them to the test order).
- [ ] **Step 7: Commit** `feat(hw): a watcher across the barrier clears RUN before MID passes 40 V`

### Task 5: When 3V3 is bad

Design section 7.1.

**Files:**
- Modify: `hardware/channel/draw/trips_output.py`, `flyback.py`, `channel.py`, `tests/test_hw_trips_output.py`, `tests/test_hw_flyback.py`, `tests/test_hw_board.py`, the channel design's sections 4.4 and 12

**Interfaces:**
- Produces: net `V3_BAD`, a port of trips_output and of flyback. One more TLV3201 supplied from +5V; one more BSS138 that pulls Q703's gate to COM while `V3_BAD` is high; U402's inverting input on `V3_BAD` instead of COM.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_hw_trips_output.py`: `test_3v3_bad_reads_between_1_7_and_2_87_v` (the comparator's level with its reference or divider, its offset and its hysteresis at their limits: above 1.7 V, under which the logic's outputs are not guaranteed, and under 2.87 V, the supervisor's lowest threshold); `test_3v3_bad_is_supplied_from_5v_and_decoupled`; `test_5v_and_3v3_cannot_power_each_other_through_3v3_bad` (by the count the sheet's other parts use).
  - `tests/test_hw_board.py`: `test_kill_rises_with_a_rail_lost` loses its known-open mark for 3V3; `test_a_lost_3v3_on_its_own` and `test_a_lost_3v3_leaves_the_rectifier_off` lose theirs. New, simulated on the joined sheets: `test_3v3_anywhere_under_its_level_keeps_kill_up_and_the_rectifier_off`, with +5V up and 3V3 held at 0, 0.15, 1.0, 1.43, 1.7 V and the comparator's highest level, and stepped from its normal level to each: KILL rises with MID from 3 V up and the rectifier's gate stays under the MOSFET's least threshold whatever `RECT_DRV` does. `test_3v3_resting_at_the_level_never_pulses_the_rectifier`: 3V3 swept through the level at 1 V/s and at 1 V/ms, both ways: the rectifier's gate does not rise while the trip latch is held set, and KILL is never low unless the supervisor has released. `test_with_5v_lost_nothing_changes`: Q703 is off and KILL rises; the rectifier's driver follows `RECT_DRV`, so its inverting input rests low against the driver's own pull-up at its strongest.
  - `tests/test_hw_flyback.py`: U402's inverting input reads `V3_BAD`'s high level as high (2.4 V at most needed) and its low level as low (1.0 V at least), with the comparator's output levels at their limits on +5V at its least.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_output.py tests/test_hw_flyback.py tests/test_hw_board.py -k "3v3 or kill or rect"`. Expected: the new tests FAIL; the three that lost their marks fail with their recorded figures.
- [ ] **Step 3: Draw it.** First choice for the level is the trips' 2.5 V reference; a divider on +5V is the other. Whichever passes Step 1 is a `Ruling:`.
- [ ] **Step 4: Run** the same command, then the whole of the three files. Expected: PASS.
- [ ] **Step 5: Documents.** The channel design's section 4.4 (KILL) and its section 12 rows for Ruling BC and the rectifier with 3V3 lost.
- [ ] **Step 6: Commit** `feat(hw): with 3V3 bad, KILL rises and the rectifier is held off`

### Task 6: Two supplies

Design sections 5.2 (second cause), 5.3 and 5.4.

**Files:**
- Modify: `hardware/channel/draw/inlet.py`, `trips_input.py`, `flyback.py`, `housekeeping.py`, `tests/test_hw_supplies.py`, `tests/test_hw_inlet.py`, `tests/test_hw_trips_input.py`, `tests/test_hw_housekeeping.py`, `tests/test_hw_housekeeping_events.py`, the channel design's sections 4.5 and 12, `hardware/channel/pins.md`

**Interfaces:**
- Consumes: the new AND's third input (Task 4).
- Produces: net `V10_OK`, from one more TPS3809K33 on a divider of `10V`, to the AND's third input. A BAT46WJ from Q401's gate (anode) to `10V` (cathode). One more 10 µF 50 V 1210 on VCLK.

- [ ] **Step 1: Write the failing tests** in `tests/test_hw_supplies.py`:
  - `test_vin_alone_cannot_lift_the_gate`, `test_a_10v_step_cannot_outrun_the_clock_supervisor` and `test_a_sagging_10v_never_leaves_the_gate_half_driven` lose their known-open marks. Their limits (1.10 V, 15 µs/V, 6.13 V) are not edited.
  - `test_the_10v_supervisor_acts_between_6_13_and_9_7_v`: its threshold on the rail, with the TPS3809K33's threshold range, the divider's tolerance and drift, and the part's own supply current at its most through the divider's upper arm.
  - `test_the_10v_supervisor_is_valid_before_the_drivers_lockout_ends`: the rail at which the supervisor's supply reaches the 1.1 V from which its output is defined is under 3.45 V, the gate driver's lockout at its least.
  - `test_the_10v_supervisor_releases_120_ms_after_10v_returns`: from the datasheet's shortest delay, as U314's test does for 3V3P.
  - `test_the_10v_supervisors_pins_stay_inside_their_ratings` with the rail at 10.3 V, and its output's high level inside what the AND's input takes with 3V3P at 0 V.
  - `test_10v_resting_at_the_threshold_clears_run_once` (sheet simulation: 10 V ramped down through the threshold at 1 V/s with 20 mV of 100 kHz ripple, RUN set before): RUN is cleared, `GATE_DRV` has no edge afterwards, and RUN stays clear after 10 V returns until a new edge of `RUN_SET` that comes after the supervisor's release. `test_10v_rising_slowly_never_drives_the_gate_half_on`: 10 V ramped up from 0 at 1 V/s with `RUN_SET` toggling: `GATE_DRV` has no edge until 10 V is above 6.13 V and the supervisor has released.
  - `test_the_gate_diodes_leakage_cannot_lift_the_gate`: the BAT46WJ's reverse current at the datasheet's highest for the hottest it gets on the module, into Q401's gate resistance to GNDP at its largest, with the rail anywhere from 0 to 10.3 V and the driver not driving: under 1.10 V. `test_the_gate_never_passes_the_10v_rail_through_the_diode`: with the rail up the diode is reverse biased at every gate level the driver gives.
  - `test_vclk_stays_inside_the_regulators_output_range`: 1.5–47 µF effective with the added capacitor at its tolerances and bias.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_supplies.py`. Expected: the three that lost their marks FAIL with their recorded figures (1.57 V, 7.28 µs/V, 3.45 V); the new ones fail for want of the parts.
- [ ] **Step 3: Draw the three changes.** If the diode's leakage cannot pass, try the module's other small diodes in the same test; if none passes both the leakage and the 1.10 V, the item stays a strict known-open test with both figures, for the owner.
- [ ] **Step 4: Run** the same command, then `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_inlet.py tests/test_hw_trips_input.py tests/test_hw_housekeeping.py tests/test_hw_housekeeping_events.py tests/test_hw_housekeeping_rails.py`. Expected: PASS; the dip that both regulators' start makes on the 10 V rail stays inside its test's limit with the added capacitor; housekeeping's known-open figures do not get worse.
- [ ] **Step 5: Documents.** The channel design's section 4.5 (VCLK) and its section 12 rows for the three items. `pins.md`: RUN cannot be set for 120–280 ms after 10 V returns.
- [ ] **Step 6: Commit** `feat(hw): VIN alone, a 10 V step and a sagging 10 V are closed in hardware`

### Task 7: The connectors

Design sections 5.5 and 8.

**Files:**
- Modify: `hardware/channel/connectors.csv`, `connectors.md`, `pins.md`, `hardware/channel/draw/inlet.py`, `link.py` or `trips_input.py` (wherever `RUN` and `TX_P` leave their logic), `outlet.py`, `hardware/carrier/draw/carrier.py`, `hardware/carrier/bom.csv`, `hardware/base/README.md`, `tests/test_hw_join.py`, `test_hw_connectors.py`, `test_hw_outlet.py`, `test_hw_inlet.py`, `test_hw_carrier.py`, `test_hw_trips_input.py`, the channel design's section 12, the module design's section 5

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_hw_join.py`: `test_no_module_output_meets_a_controller_pin_directly` loses its known-open mark; `DIRECT_RECORDED` goes. `test_opposed_outputs_stay_inside_their_ratings`: with the controller's pin driven against the module's output, 3.6 V across the series resistor at its least gives a current inside both parts' absolute ratings. `test_run_still_reads_high_through_its_resistor`: against the 5.1 kΩ pull-down the controller may have, at the limits of both, the pin is above the controller's high level in `pins.csv`.
  - `tests/test_hw_trips_input.py`: `test_a_controller_pin_driven_high_cannot_enable_the_gate`: U310 reads RUN from U311's side of the resistor.
  - `tests/test_hw_connectors.py` and `tests/test_hw_outlet.py`: outlet pin 9 is `COM`, `power`; one spare is left on the outlet.
  - `tests/test_hw_join.py`: `test_load_step_is_off_with_the_com_pin_open` runs for each COM pin open in turn with the other in place, with no resistor from COM to OUT_RTN; `test_the_resistor_from_com_to_out_rtn_carries_next_to_nothing` follows the drawing and goes with R1204. `tests/test_hw_carrier.py` follows the carrier.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_join.py tests/test_hw_connectors.py tests/test_hw_outlet.py tests/test_hw_inlet.py tests/test_hw_carrier.py`. Expected: FAIL.
- [ ] **Step 3: Change** the table, the module's scripts (470 Ω in series with `RUN` and with `TX_P`, on the module between the logic and the pin) and the carrier (pin 9 joined to COM, R1204 removed).
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Documents.** `hardware/base/README.md` no longer asks the base for a resistor from COM to OUT_RTN. The module design's section 5 (connector counts) and the channel design's section 12 row for `RUN` and `TX_P`.
- [ ] **Step 6: Commit** `feat(hw): resistors on RUN and TX_P; a second COM pin`

### Task 8: Three smaller fixes, and two positions

Design sections 7.2 and 9.

**Files:**
- Modify: `hardware/channel/draw/trips_output.py`, `flyback.py`, `hardware/tools/netlist.py`, `tests/test_hw_trips_input.py` (`SWITCHED_CAPACITORS`), `tests/test_hw_trips_output.py`, `tests/test_hw_flyback_bleed.py`, `tests/test_hw_flyback.py`, `tests/test_hw_board.py`, `tests/test_trips.py` if it names the filter's value, `simulation/models/trips.inc` if it holds the filter's value, the channel design's sections 4.3 and 12

- [ ] **Step 1: Write the failing tests.**
  - U720: in `SWITCHED_CAPACITORS` its case loses its known-open mark. The rectifier's on-time limit keeps its test and its 4.9 µs.
  - The bleed: `test_the_bleed_turns_off_within_what_its_sums_allow` loses its mark; `TURN_OFF_RECORDED` goes. `test_the_bleeds_driver_is_supplied_and_rests_off`: with its supply absent, or its input open, the bleed's gate is under the MOSFET's least threshold. The limiter's tests in the same file keep their limits.
  - `TRIP_PWM`: `test_a_lost_threshold_signal_trips_at_the_worst_case` loses its mark and holds 1.2 ms. The threshold's accuracy test keeps its ±(2% + 100 mV) with the larger ripple.
  - Positions: `test_the_positions_closed_in_copper_change_no_net`: a bridged solder jumper (`sj_bridged`) with an unfitted footprint across it, in series with U709's and with U716's switch and with the clamp's two parts; read as closed, the sheets' nets are the nets before. `test_the_positions_add_no_fitted_part`: none is in `bom.csv`'s fitted rows.
- [ ] **Step 2: Run** `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_trips_input.py tests/test_hw_trips_output.py tests/test_hw_flyback_bleed.py tests/test_hw_flyback.py -k "switch or bleed or threshold or position or on_time"`. Expected: the three that lost their marks FAIL with their recorded figures; the position tests fail.
- [ ] **Step 3: Draw them.** Two 10 Ω in series with U720, R725 moved to the switch's side of them. One more UCC27517A between U404 and the bleed MOSFET's gate. A smaller resistor of the kit in the first stage of the threshold's filter (3.4 kΩ first). The three positions. `netlist.py` reads a bridged jumper as closed, if it does not yet.
- [ ] **Step 4: Run** the whole of the four files, then `nice -n 10 .venv/bin/pytest -q -n 4 tests/test_trips.py`. Expected: PASS. U709's and U716's cases stay known open at 913 mA, unchanged.
- [ ] **Step 5: Documents.** The channel design's section 4.3 (the bleed) and its section 12 rows for the three fixes; the rows for U709 and U716 and for the clamp part name their positions.
- [ ] **Step 6: Commit** `feat(hw): U720's peak, the bleed's turn-off and a lost TRIP_PWM inside their limits; positions for two later fixes`

### Task 9: The fit, documents, full runs and hand-over

Design sections 9 to 12.

**Files:**
- Modify: `tests/test_hw_board.py` (only what the fit and the board-level counts need), `README.md`, the channel design (sections 7.1 and 12), the module design (sections 5, 6, 12, 15), `docs/results/stage1-simulation.md` (through `simulation/report.py`), `hardware/channel/bom.csv`, `hardware/carrier/bom.csv`, `docs/results/channel-module-schematic.pdf`, `docs/results/test-carrier-schematic.pdf`

- [ ] **Step 1: The fit and the counts.** Run `.venv/bin/pytest -q -n 2 --dist loadgroup -m kicad tests/test_hw_board.py tests/test_hw_parts.py`. Expected: PASS; part types at most 112 with every class inside its cap. Put `fit.length(nl, "inner")` in the ledger. Over 150 mm the fit's test becomes a strict known-open case with the figure, for the owner; the limit does not move.
- [ ] **Step 2: Every known-open test left** is one of the design's section 9 or was known open before this plan and is not named by the design. List them in the ledger with their figures beside the figures before the plan; none is worse. A test this plan was to close and did not is listed with its reason.
- [ ] **Step 3: Full runs.** `make JOBS=2 test-hardware` in the background (about 105 minutes), then `nice -n 10 make JOBS=4 test-sim` in the background, then `make test-unit`. Expected: PASS, with the known-open items of Step 2 and no other.
- [ ] **Step 4: Stock.** Read JLCPCB's stock again for the two new order codes and every type whose count on the module grew; name an alternative for any with fewer than 50.
- [ ] **Step 5: Documents**, as the design's section 12 lists: the channel design's section 7.1 gains T1's leakage on a bare board, the watcher's level and delay, dead time A and the housekeeping figures; its section 12 rows of the items that stay open say what closes each. The module design's section 6 (length), section 12 (cost, as a count and not a quote) and section 15, where the row that calls the two leakage items "settled before layout" becomes "open until the leakage is measured on bare boards". Both parts lists, both schematic PDFs, the simulation results page, the README's status. `reuse lint` passes.
- [ ] **Step 6: Commit** `docs: protection gaps closed on the module's schematic`
- [ ] **Step 7: Hand over to the owner:** each gap and the test that now holds it; the least period's floor and ceiling with their margins; the watcher's level and delay; the burst's share of the clamp's pulse rating and the worst repeated mean; the count of part types and the module's length; every `Ruling:` with what it costs if wrong; every known-open item, closed, left or new; the two chosen parts and their alternatives. Layout is the next plan.

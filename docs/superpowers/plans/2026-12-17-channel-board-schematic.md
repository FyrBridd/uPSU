# Channel Board Simulation Update and Schematic Implementation Plan

> **Notes added in Task 17.** The input monitor became the INA237, not the INA226 named below (design section 12). The drawing scripts in `hardware/channel/draw/` are not deleted in this plan (Ruling BI, final review). They stay until the owner has opened the project in the KiCad GUI and the decisions from the hand-over are drawn; a GUI open-and-save with the netlist unchanged (`netdump.py`) comes first.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A complete, checked KiCad schematic of the single-channel board, whose protection and linear stage pass the same tests as the simulation, and proof that its parts fit 50 × 110 mm.

**Architecture:** First the ngspice models take the design's real values. Then the schematic is drawn sheet by sheet. Each sheet's netlist is checked by pytest against the design, and the sheets that protect the load are converted back to ngspice and run through the existing simulation tests.

**Tech Stack:** ngspice 45.2, Python 3 with pytest, KiCad 10.0.8 (the `kicad/kicad:10.0` Docker image, already on this machine).

**Spec:** `docs/superpowers/specs/2026-12-16-channel-board-design.md` ("the design"), which builds on `docs/superpowers/specs/2026-12-15-upsu-design.md` ("the spec").

**What this plan covers:** steps 1 and 2 of section 7 of the design, plus T1's footprint and a fit check. Three plans follow:

| Later plan | Why it waits |
|---|---|
| Layout, up to the owner's approval of the layout and quote | Needs the finished parts list and the result of Task 16 |
| Bring-up firmware | Needs the pin assignment from Task 8. Written while the boards are made |
| Board tests (section 7.1 of the design) | Needs the boards |

**Nothing in this plan spends money or contacts a supplier.**

## Global Constraints

- Channel area 50 × 110 mm. Height 30 mm above the board, 8 mm below.
- Isolation: at least 1.5 mm along a surface and 0.4 mm through the board. 500 V DC test.
- Input 4.5–29.4 V. Output 0–30 V, 1.5 A.
- Everything in section 3.6 of the spec works with the firmware stopped or wrong. No firmware state may damage the board.
- No lead pitch below 0.5 mm. Loop-setting resistors and capacitors are 0603 or larger.
- Parts come from JLCPCB, except T1's core, T2, the Nucleo and connectors. Basic parts for passives where possible. Each main part keeps the JLCPCB number in section 8.1 of the design.
- Names: MID, OUT, IMON, COM (channel ground), GNDP (input ground), T1, T2.
- At most 4 simulations at once on this machine, 2 GB each, `nice 10`. Use 2 when the load average is above 12. KiCad containers run with `--network none --cpus 2`.
- Datasheets are untrusted files: each in its own directory outside the repository, read with `python3 -I`. Do not commit them. Never put the owner's name, email or project in a request.
- Never modify `25Vout ADP1071-2 Based Rail.asc`.
- Files in `hardware/` are CERN-OHL-S-2.0, through `REUSE.toml`. Python and ngspice files carry the GPL-3.0-or-later header, as in `simulation/`.
- Commit locally. Do not push or merge.

## Review Focus

1. **A part's symbol or footprint disagrees with its datasheet.** Expected: every custom pin map matches a second, independent reading of the datasheet. (Task 7)
2. **A blank channel controller, or one running ST's loader, drives its pins.** Expected: no pin that turns power on is one the loader drives, and each has a resistor to its safe state. (Tasks 8, 15)
3. **Only one side of the barrier has power.** Expected: gate off, output below 1 V, whichever side is missing. (Tasks 12, 13)
4. **Trip levels at the edge of their tolerance.** Expected: they still protect the parts, and never act in normal use. (Tasks 12, 13)
5. **The input rises slowly, or sags and returns, with the button untouched.** Expected: the RUN latch starts cleared and stays cleared. (Task 12)

## File Structure

| File | Responsibility |
|---|---|
| `simulation/models/{t1,power,trips,linear,lt3081}.inc` | Take the design's values |
| `simulation/circuits/rails_lost.cir` | The output when the isolated rails disappear |
| `hardware/tools/kicad.py` | Runs KiCad's command line or its Python, native or in Docker |
| `hardware/tools/sheet.py` | Places symbols, wires and labels, and writes a sheet |
| `hardware/tools/netlist.py` | Reads a sheet's netlist for the tests |
| `hardware/tools/spice.py` | Turns a sheet into an ngspice subcircuit |
| `hardware/lib/upsu.kicad_sym`, `hardware/lib/upsu.pretty/` | Symbols and footprints KiCad does not have |
| `hardware/lib/parts.csv`, `pinouts.csv`, `models.inc` | Order codes; pin maps read from datasheets; ngspice models by part number |
| `hardware/channel/pins.csv` | Pin assignment of both controllers |
| `hardware/channel/*.kicad_sch` | The schematic |
| `hardware/channel/draw/*.py` | One drawing script for each sheet. Kept after this plan (Ruling BI); removed only once the owner's decisions are drawn and the project has been saved from the KiCad GUI with the netlist unchanged |
| `tests/test_hw_*.py` | Checks, marked `kicad` |

### The sheets

```
board.kicad_sch
├─ input.kicad_sch          sockets, protection, 10 V and 3.3 V     refs 1xx   shared
├─ primary.kicad_sch        Nucleo, button, indicator, fan, test    refs 2xx   shared
├─ bench.kicad_sch          output sockets, load step, debug port   refs 10xx  prototype only
└─ channel.kicad_sch        copied three times in stage 2
   ├─ trips_input.kicad_sch   9 A, on-time, blanking, RUN latch     refs 3xx
   ├─ flyback.kicad_sch       T1, MOSFETs, MID, bleed               refs 4xx
   ├─ link.kicad_sch          digital isolator                      refs 5xx
   ├─ housekeeping.kicad_sch  T2, ±5 V, 3.3 V                       refs 6xx
   ├─ trips_output.kicad_sch  interlock, rectifier, latched trips   refs 7xx
   ├─ linear.kicad_sch        LT3081, loops, fail-safe load         refs 8xx
   └─ control.kicad_sch       STM32, DAC, ADC, reference, sensors   refs 9xx
```

### Nets between sheets

Every sheet uses exactly these names. `GNDP`, `VIN`, `10V` and `3V3P` are global. All others are hierarchical labels, so that three copies of the channel stay separate. This includes `COM` and every isolated supply: **no global power symbols on the isolated side.**

| Net | From → to | Meaning |
|---|---|---|
| `VIN`, `10V`, `3V3P` | input → all input-side sheets | Filtered input; supplies |
| `RUN_SET`, `RUN_OFF` | primary → trips_input | Rising edge sets the RUN latch; high clears it |
| `BUTTON_N` | primary → trips_input | Low clears the RUN latch directly |
| `HK_OFF` | primary → housekeeping | High stops T2's driver |
| `TEST_PULSE`, `TEST_FITTED` | primary ↔ trips_input | Saturation test pulse; high while the test jumper is fitted |
| `RUN`, `OUTPUT_ENABLE_P` | trips_input → primary; → link | Latch state; RUN and no test jumper |
| `TX_P`, `RX_P`, `TRIP_PWM_P`, `BOOT0_P` | link ↔ primary | Input side of the link. TX is channel to primary |
| `GATE_P` | link → trips_input | GATE, input side |
| `GATE_DRV`, `ISENSE` | trips_input ↔ flyback | Driver input; 10 mV/A |
| `TX`, `RX`, `TRIP_PWM`, `BOOT0`, `OUTPUT_ENABLE` | link ↔ control, trips_output | Isolated side of the link |
| `GATE_CMD`, `RECT_CMD`, `TRIP_RESET` | control → trips_output | Firmware's requests |
| `GATE_OUT` | trips_output → link | GATE after the isolated-side trips |
| `RECT_DRV` | trips_output → flyback | Rectifier driver input |
| `BLEED_CMD` | control → flyback | Bleed request |
| `TRIPPED`, `KILL` | trips_output → control; → linear | Latch state; pulls SET to zero |
| `THR` | trips_output → control | Filtered trip threshold, 1/14 of the output voltage, so 2.5 V is 35 V |
| `VSW` | flyback → trips_output, control | Rectifier drain |
| `MID`, `OUT`, `OUT_SENSE` | power nets | `OUT_SENSE` is a separate track from the output socket |
| `+9V3`, `-9V3`, `+5V`, `-5V`, `3V3` | housekeeping → isolated sheets | Isolated supplies |
| `DAC_V`, `DAC_I`, `SENSE_SEL` | control → linear | As in `linear.inc` |
| `SDA`, `SCL` | input ↔ primary | INA226 |
| `SWDIO`, `SWCLK`, `NRST`, `LOAD_STEP` | control ↔ bench | Debug port; load-step request |
| `IMON`, `REG_TEMP`, `VREF` | linear → control; control → linear | `VREF` is the 2.5 V measurement reference |

---

### Task 1: T1 and the flyback at their real values

**Files:**
- Modify: `simulation/models/t1.inc`, `simulation/models/power.inc`, `simulation/circuits/flyback_closed.cir:21`, `simulation/models/channel.inc:8`, `simulation/cosim/shim.c:492`
- Test: `tests/test_power_stage.py`, `tests/test_mid_loop.py`

**Interfaces:**
- Produces: `.subckt t1 … Lm=20 Isat=10 Lsat=2 Llk=0.4u n=1.6667 Rpri=68m Rsec=231m Cw=66p`; `.subckt power … cmid=300u rsh=10m lsh=1n`. `ipri` stays 1 V/A, and is now the voltage across the current resistor and its inductance, divided by `rsh`.

- [ ] **Step 1: Change the tests**

```python
@pytest.mark.parametrize("vin,least", [(20, .90), (28, .915)])
def test_full_load_ripple_and_efficiency(vin, least):
    """What the models leave out should cost a further 1 to 2%. See section 5.1 of the board design."""
    m = open_loop(vin, {20: .5138, 28: .4235}[vin], 1.5)
    assert m["ripple_mid"] <= .050 and m["efficiency"] >= least

# in test_stress_on_parts
    assert m["p_clamp"] <= 1.8   # shared by two suppressors in SMC packages
    assert m["isn_rms"] ** 2 * 68 <= 1.0   # half the snubber resistor's 2 W rating
```

`open_loop(vin, duty, iload)` is a helper that runs `flyback_open` and returns its measurements. Give `test_open_loop_flyback` and `test_stress_on_parts` new duties that bring MID to 32 V: 0.5138 at 20 V, 0.4110 at 29.4 V. Find those for 4.5 V and 9 V. Keep the 80 V and 120 V limits: trial runs gave 78 V and 108 V at 29.4 V. In `test_mid_loop.py` the nominal becomes 300 µF and `c_scale` becomes `[.77, 1.32]`, which keeps the same range, 231–396 µF.

- [ ] **Step 2: Run them and see them fail**

Run: `nice -n 10 .venv/bin/pytest -q -n 2 tests/test_power_stage.py`
Expected: FAIL, because the old models reach MID at other duties.

- [ ] **Step 3: Put the values into the models**

T1 resistances in series with each winding. Clamp `Vz` 47, so that it clamps at 48 V. `Rmid` 9.3m. The shunt carries the MOSFET's source current, including the discharge of its own capacitance. `c_f` in the shim is 312e-6. Change both "isolated gate driver" comments to "the gate signal crosses the digital isolator".

- [ ] **Step 4: Run the tests**

Run: `nice -n 10 .venv/bin/pytest -q -n 2 tests/test_power_stage.py tests/test_mid_loop.py`
Expected: PASS. If a loop corner falls below 45°, stop and report it. Do not change the limit.

- [ ] **Step 5: Commit** `feat(sim): use the printed transformer's values`

### Task 2: Blanking for the 9 A trip

**Files:**
- Modify: `simulation/models/trips.inc`
- Test: `tests/test_trips.py`, `tests/test_power_stage.py`

**Interfaces:**
- Consumes: `lsh` from Task 1.
- Produces: `.subckt trips … tblank=150n`. The ports do not change.

- [ ] **Step 1: Write the failing tests**

```python
def test_turn_on_spike_does_not_end_the_pulse():
    """The current resistor's inductance adds up to 8 A for the first 100 ns."""
    m = trips(WIDTH, gate="PULSE(0 1 1u 10n 10n 2.5u 5u)", ipri="PULSE(0 12 1.03u 5n 5n 100n 5u)")
    assert m["width"] == pytest.approx(2.5e-6, abs=.05e-6)

def test_current_already_high_at_turn_on_is_still_stopped():
    m = trips(WIDTH, gate="PULSE(0 1 1u 10n 10n 2.5u 5u)", ipri="12")
    assert 150e-9 <= m["width"] <= 300e-9
```

`WIDTH` is the measurement text that `test_peak_current_limit` already uses, moved to a shared name.

- [ ] **Step 2: Run** `.venv/bin/pytest -q tests/test_trips.py -k "spike or already_high"`. Expected: the spike test FAILS with a width near 0.1 µs.
- [ ] **Step 3: Implement.** The peak-current comparator is ignored until the gate timer `tg` passes `tblank` plus the 30 ns output delay.
- [ ] **Step 4: Run** `nice -n 10 .venv/bin/pytest -q -n 2 tests/test_trips.py tests/test_faults.py`. Expected: PASS, with `ipri_pk` in `test_stuck_drive` still ≤ 10 A.
- [ ] **Step 5: Commit** `feat(sim): blank the current trip at turn-on`

### Task 3: New output capacitor, and loss of the isolated rails

**Files:**
- Create: `simulation/circuits/rails_lost.cir`
- Modify: `simulation/models/linear.inc`, `simulation/models/lt3081.inc`, `simulation/ltspice/README.md`
- Test: `tests/test_linear.py`

**Interfaces:**
- Produces: `.subckt linear mid out com dac_v dac_i sense_sel kill imon t_lost=1e9 iq=1.1m failsafe=1`. At `t_lost` seconds the 8 mA sink and the amplifiers' supplies disappear, and the fail-safe load connects. `.subckt lt3081 … iq=1.1m` is the current that always flows to the output.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize("failsafe,ok", [(1, True), (0, False)])
def test_output_stays_off_when_the_isolated_rails_are_lost(failsafe, ok):
    """MID holds 32 V in 300 uF and nothing is connected to the output. The LT3081 passes its
    worst-case 5 mA. Without the fail-safe load the output would rise, so the test checks that too."""
    m = sim.run("rails_lost", None, dict(failsafe=failsafe, iq="5m")).meas
    assert (m["vout_pk"] < 1.0) == ok
```

The circuit starts at 0 V set, loses the rails at 1 ms and raises `kill` 10 µs later. It runs for 1 s and measures `vout_pk` from 1 ms.

- [ ] **Step 2: Run** `.venv/bin/pytest -q tests/test_linear.py -k rails`. Expected: FAIL, unknown parameter.
- [ ] **Step 3: Implement.** The fail-safe load is a depletion MOSFET with 56 Ω in its source: about 0.3 V at 5 mA, limiting near 20–25 mA. `Co2` becomes `22u` and `Ro2` `40m`. The LTspice README says that its circuit still has the earlier 27 µF part.
- [ ] **Step 4: Run** `nice -n 10 .venv/bin/pytest -q -n 2 tests/test_linear.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(sim): model the fail-safe load and the new output capacitor`

### Task 4: Full simulation run and results page

**Files:**
- Modify: `docs/results/stage1-simulation.md`, `simulation/report.py`

- [ ] **Step 1:** Add report rows for efficiency at 20 V and 28 V, clamp heat, and "Isolated rails lost: highest output", limit 1 V. Add their cases to `tests/test_report.py` in its existing style.
- [ ] **Step 2:** Run `.venv/bin/python simulation/report.py` in the background. It takes about two hours.
Expected: exit status 0 and "0 failed, 0 skipped".
- [ ] **Step 3:** Update "Values for the hardware" and "Changes" in the results page to the new values. Name any margin that fell by more than a third.
- [ ] **Step 4: Commit** `docs: results with the channel board's values`

If a spec limit fails here, stop. The design has to change before anything is drawn.

### Task 5: KiCad tools

**Files:**
- Create: `hardware/tools/kicad.py`, `hardware/tools/sheet.py`, `hardware/tools/netlist.py`, `tests/test_hw_tools.py`
- Modify: `Makefile`, `tests/conftest.py`, `REUSE.toml`, `.gitignore`, `README.md`, `simulation/report.py`

**Interfaces:**
- Produces:

```python
# kicad.py
def cli(*args: str, cwd: Path) -> str            # kicad-cli 10; raises KicadError with its output
def script(path: Path, *args: str, cwd: Path)    # Python with pcbnew
def erc(sheet: Path) -> list[Violation]          # Violation(type, severity, description, where)

# sheet.py, all positions in mm on a 1.27 grid
class Sheet:
    def __init__(self, title: str, paper: str = "A3")
    def part(self, lib: str, ref: str, value: str, at, rot=0, mirror=None, unit=1, part: str = "", dnp=False) -> Placed
    #   part: key in parts.csv, which supplies footprint, MPN and LCSC. Placed["pin name or number"] is the pin's position
    def wire(self, *points); def junction(self, at); def no_connect(self, at)
    def local(self, net, at, rot=0); def port(self, net, at, rot=0, shape="passive"); def power(self, net, at)
    def child(self, file: str, at, size, ports: list[str]); def note(self, text, at, size=1.27)
    def save(self, path: Path)

# netlist.py
class Part(NamedTuple): ref: str; value: str; mpn: str; lcsc: str; footprint: str; dnp: bool; pins: dict[str, str]
class Netlist:
    parts: dict[str, Part]
    def one(self, mpn: str) -> Part              # exactly one fitted part whose MPN starts with this
    def net(self, name: str) -> set[tuple[str, str]]   # (ref, pin). Raises if the short name is ambiguous
    def on(self, part: Part, pin_name: str) -> str     # net on a named pin
    def between(self, a: str, b: str) -> list[Part]    # fitted two-pin parts joining two nets
    def value(self, a: str, b: str) -> float           # the single part between them, in ohms, farads or henries
def read(sheet: Path) -> Netlist
```

- [ ] **Step 1: Write the failing tests** for a two-resistor divider drawn with `Sheet`:

```python
def test_drawn_divider_reads_back(tmp_path):
    nl = netlist.read(divider(tmp_path))         # VIN - 10k - TAP - 4k7 - COM
    assert nl.value("VIN", "TAP") == 10e3 and nl.value("TAP", "COM") == 4.7e3
    assert {ref for ref, _ in nl.net("TAP")} == {"R1", "R2"}

def test_erc_reports_an_unconnected_pin(tmp_path): ...   # R1 alone, one pin open: "pin_not_connected"
def test_values(): assert [si(v) for v in ("4k7", "100n", "0R01", "10m", "1u", "2.2uH")] == [4700, 1e-7, .01, .01, 1e-6, 2.2e-6]
def test_same_local_name_on_two_sheets_is_refused(tmp_path): ...  # net() raises KeyError naming both
```

- [ ] **Step 2: Run** `.venv/bin/pytest -q tests/test_hw_tools.py`. Expected: FAIL, no module.
- [ ] **Step 3: Implement.** A trial has shown that this works: write format version 20250114 with each library symbol embedded, then `kicad-cli sch upgrade`. Run Docker with the caller's user ID and `HOME=/tmp`. A native `kicad-cli` of version 10 or later is used if present.
- [ ] **Step 4:** Mark modules that import `netlist` or `kicad` as `kicad` in `conftest.py`. Add `make test-hardware`. `test-unit`, `test` and `report.py` leave `kicad` tests out, and the README says so.
- [ ] **Step 5: Run** `make test-hardware && make test-unit`. Expected: PASS.
- [ ] **Step 6: Commit** `feat(hw): draw and check KiCad sheets from Python`

### Task 6: Run a drawn sheet in ngspice

**Files:**
- Create: `hardware/tools/spice.py`, `hardware/lib/models.inc`
- Test: `tests/test_hw_spice.py`

**Interfaces:**
- Consumes: `Netlist`.
- Produces: `spice.subckt(nl: Netlist, name: str, ports: list[str]) -> str`. R, C and L come from their values. Every other fitted part needs a subcircuit in `models.inc` named after its MPN prefix, with pins in number order. A fitted part with no model raises `KeyError`; nothing is left out silently. DNP parts are left out.

- [ ] **Step 1: Write the failing tests:** a drawn 10 kΩ, 100 nF and TLV3201 comparator switches at 1.0 ms ± 2% when its input steps to 1 V and its reference is 0.632 V; a sheet containing an unmodelled part raises `KeyError` with the part's name.
- [ ] **Step 2: Run** `.venv/bin/pytest -q tests/test_hw_spice.py`. Expected: FAIL, no module.
- [ ] **Step 3: Implement.** Logic models use analogue sources with the datasheet's typical delay and an RC output, 0 to their supply. With no supply the output is 0 V through 1 MΩ. Comparators include their datasheet delay and offset as parameters. Add models as later tasks need them.
- [ ] **Step 4: Run again.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(hw): simulate a drawn sheet`

### Task 7: Parts library

**Files:**
- Create: `hardware/lib/upsu.kicad_sym`, `hardware/lib/upsu.pretty/`, `hardware/lib/parts.csv`, `hardware/lib/pinouts.csv`, `hardware/channel/sym-lib-table`, `hardware/channel/fp-lib-table`
- Test: `tests/test_hw_parts.py`

**Interfaces:**
- Produces: `parts.csv` with columns `key,mpn,lcsc,symbol,footprint,description,max_v,max_w,alternative,height_mm`. Later tasks refer to parts by `key`. `pinouts.csv` with columns `mpn,package,pin,name,datasheet,page`.

KiCad's libraries have no symbol for: LT3081, LTC2057HV, AD7124-4, REF3425, LM51581, BSC093N15NS5, UCC27517A, TLV3201, TPS560430X, T1, T2 and the NUCLEO-G431KB. Check the others' pin maps as well.

- [ ] **Step 1: Write the failing tests**
  - Every part with a symbol in `upsu.kicad_sym`, and every main part in section 8.1 of the design, has rows in `pinouts.csv`.
  - Symbol pin numbers and names equal `pinouts.csv`, and the footprint's pad numbers equal the symbol's pin numbers.
  - Every row of `parts.csv` has an order code, or `by hand` in `lcsc`, and its footprint file exists.
  - No footprint has a lead pitch below 0.5 mm, unless it is listed as fitted by hand.
- [ ] **Step 2: Run.** Expected: FAIL, no files.
- [ ] **Step 3:** Build `pinouts.csv` from the datasheets, with a page number for each part.
- [ ] **Step 4:** Draw the symbols and footprints. Pins are grouped by function: inputs left, outputs right, supplies top, grounds bottom. Dimensions come from the datasheet's recommended land pattern. KiCad's own footprints are used wherever they match.
- [ ] **Step 5: Second reading.** Someone who has not seen `pinouts.csv` (a fresh subagent, if available) reads each datasheet again and writes their own table. Compare the two with a script. Resolve each difference from the datasheet.
- [ ] **Step 6: T2's size.** Record the 760301105's body, pad positions and height. Würth's site refuses automated downloads, so use a distributor's drawing. If it is wider than 9 mm across the board, report it: the floor plan has to change.
- [ ] **Step 7: Run** `.venv/bin/pytest -q tests/test_hw_parts.py`. Expected: PASS.
- [ ] **Step 8: Commit** `feat(hw): symbols, footprints and order codes`

### Task 8: Controller pins

**Files:**
- Create: `hardware/channel/pins.csv`, `hardware/channel/st/STM32G474C(B-C-E)Tx.xml`, `LICENSES/BSD-3-Clause.txt`
- Modify: `REUSE.toml`
- Test: `tests/test_hw_pins.py`

**Interfaces:**
- Produces: `pins.csv` with columns `board,pin,signal,function,safe,loader`. `board` is `channel` or `primary`. `signal` is a name from the net table, or a local one given here. `safe` is `low`, `high` or `any`. `loader` says what ST's loader does with the pin, from AN2606.

| Channel controller needs | Function |
|---|---|
| GATE_CMD, RECT_CMD | Two outputs of one HRTIM timer |
| VSW, MID, OUT, IMON (scaled) | Fast ADC inputs. VSW and MID on different ADCs, so that they can be read together |
| THR, 2.5 V reference check | ADC inputs |
| TX, RX | USART2 on PA2 and PA3, which ST's loader listens to |
| DAC and ADC chips | One SPI, two chip selects, ADC data-ready |
| Temperature sensors | Two ADC inputs or I²C |
| BLEED_CMD, TRIP_RESET, SENSE_SEL, LOAD_STEP, TRIPPED | GPIO. TRIPPED is able to interrupt |
| BOOT0 | PB8 |
| SWD, NRST | PA13, PA14, PG10 |

| Primary controller needs | Function |
|---|---|
| TX_P, RX_P | A USART that is not the one wired to the Nucleo's USB |
| TRIP_PWM_P, FAN, TEST_PULSE | Timer outputs. TEST_PULSE can give one pulse of 0.1–10 µs |
| RUN_SET, RUN_OFF, HK_OFF, BOOT0_P, three indicator colours | GPIO outputs |
| RUN, BUTTON_N, TEST_FITTED, fan temperature fallback | GPIO inputs |
| INA226 | I²C |

- [ ] **Step 1: Write the failing tests**
  - Each channel pin's `function` is a signal that ST's XML lists for that pin. No pin is used twice, and every signal above is present.
  - `GATE_CMD`, `RECT_CMD`, `BLEED_CMD`, `TRIP_RESET` and `LOAD_STEP` have `safe` = `low`, and are not on a pin whose `loader` value is an output.
  - Each primary pin exists on the Nucleo-32 header, and is not used by its USB serial link, debugger or crystal.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3:** Fetch the XML from ST's `STM32_open_pin_data` repository on GitHub. Fill in the table from it, AN2606 and the Nucleo-32 manual UM2397.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(hw): assign the controller pins`

### How each sheet is drawn (Tasks 9 to 15)

Each of these tasks creates `hardware/channel/draw/<sheet>.py`, the `.kicad_sch` file it writes, and `tests/test_hw_<sheet>.py`. Each task has the same steps, so only the circuit and its tests are given below.

- [ ] **Step 1:** Write the tests listed for the sheet, reading values and nets through `netlist.read`.
- [ ] **Step 2:** Run them. Expected: FAIL, no such sheet.
- [ ] **Step 3:** Calculate the values the design leaves open. Show the sum in a comment in the drawing script, with the datasheet and page it comes from.
- [ ] **Step 4:** Draw the sheet. Draw real circuits with wires, not a list of labelled parts: signals run left to right, supplies at the top, and each block has a title. Every supply pin has its datasheet's decoupling. Every signal in the trips has a test point.
- [ ] **Step 5:** Run the tests. Expected: PASS. Run ERC on the sheet. Expected: only unconnected-port messages.
- [ ] **Step 6:** Export the sheet to SVG, open it in a browser, and look at it. Fix overlapping text, hidden values and crossing wires.
- [ ] **Step 7:** Commit the script, sheet and tests: `feat(hw): draw the <sheet> sheet`.

All tolerance checks use the worst case of resistor, capacitor, reference, offset and threshold tolerances together.

### Task 9: `input` sheet

Circuit: section 4.1 of the design. INA226 address pins to GNDP. The fan and Nucleo run from `10V`.

**Tests**
- From socket to `VIN`, in order: fuse, P-channel MOSFET, filter. The 33 V suppressor is after the fuse. The MOSFET is rated ≥ 40 V, its gate is clamped to within its gate rating at 29.4 V, and at 4.5 V it still has the gate voltage its on-resistance is specified at.
- Fuse, MOSFET, INA226 resistor and filter together lose ≤ 0.35 W at 2.6 A.
- 10 V rail, calculated from the fitted values: 10 V ± 3%, 0.3 A at 4.5 V in. Peak switch current ≤ 85% of the LM51581's minimum limit, switch voltage ≤ 80% of 83 V at 29.4 V. Loop phase margin ≥ 45° by the datasheet's equations at 4.5 V and 29.4 V.
- The 3.3 V regulator takes 10 V, and no net from the primary controller reaches its enable pin.

### Task 10: `housekeeping` sheet

Circuit: section 4.5 of the design.

**Tests**
- The oscillator gives 850 kHz ± 10% at the worst case. Both driver inputs come from the Q and /Q of one flip-flop, so the bridge is at 50%.
- T2 sees ≤ 25.2 V·µs × 0.6 at the lowest frequency and 10.3 V. A capacitor in series with T2's primary blocks DC.
- `HK_OFF` high holds both driver inputs at the same level. It has a resistor to `GNDP`, so the driver runs with no controller fitted.
- `+5V` and `-5V` come from the LT3032-5. The four resistors for the adjustable type are DNP, or 0 Ω where the datasheet needs a link.
- The TPS560430X runs from `+9V3`. Every part on `+9V3` or `-9V3` is rated for ≥ 14 V.
- Nothing except T2 connects to both sides of the barrier.

### Task 11: `flyback` sheet

Circuit: section 4.3 of the design. T1's symbol has its winding terminals and phase dots. The current resistor has separate sense connections.

**Tests**
- Values as in section 4.3: T1, both MOSFETs, 10 mΩ, two SMCJ20A and one ES1D in series from drain to `VIN`, 68 Ω and 680 pF, three EEHZA1H101P on `MID`.
- T1 polarity: with the dots as drawn, the rectifier blocks while the primary MOSFET is on.
- Capacitors on `VIN` and `MID` are rated 50 V. Those on T1's drains are C0G, ≥ 200 V.
- The snubber resistor is rated ≥ 2 W: it loses 0.9 W at 29.4 V in.
- Each driver's input and each MOSFET gate has a resistor to its own ground. Each driver output has its gate resistor.
- **Bleed limiter**, through `spice.subckt` with `BLEED_CMD` held high: one pulse of 150–250 ms, then off for at least 1 s and until the request has gone low. With a 126 ms request the bleed stays on throughout. The bleed resistor's datasheet allows 22 W for 250 ms.
- The T1 primary link is an open solder jumper.

### Task 12: `trips_input` and `link` sheets

Circuit: sections 4.2 and 4.4 of the design, input-side rows. The RUN latch is a D flip-flop with a clear input: `RUN_SET` drives its clock, so a controller stuck high cannot override the button. Clear comes from `BUTTON_N`, `RUN_OFF` and a supervisor on `3V3P`. The 90 mV and the timers use a REF3425 on this side.

**Tests on the netlist**
- ISO7762F: each signal of section 4.2's table on a channel of the right direction. Both supplies are decoupled, and each signal enters and leaves on the same channel. The barrier capacitor is drawn and DNP.
- `GATE_DRV` is low unless `RUN`, the gate signal, the 9 A latch and the timer all allow it.

**Tests in ngspice, on the drawn circuit**
- 9 A trip: 8.3–9.7 A at the worst case, and no sooner than 150 ns after the gate rises. On-time limit 4.3–4.9 µs. The firmware's longest pulse is 4.25 µs, so it never acts in normal use.
- With the test jumper: 13 A ± 8%, 10 µs ± 8%, `OUTPUT_ENABLE_P` low, and `TEST_PULSE` reaches `GATE_DRV`. Without it, `TEST_PULSE` does nothing.
- RUN latch: cleared after `3V3P` rises over 1 µs, 10 ms and 1 s, and after it sags to 2 V and returns. The button clears it with `RUN_SET` held high. Only a rising edge of `RUN_SET` sets it.
- With the isolated side unpowered, `GATE_P` is low. With the input side unpowered, `OUTPUT_ENABLE`, `TRIP_PWM` and `BOOT0` are low.

### Task 13: `trips_output` sheet

Circuit: section 4.4 of the design, isolated-side rows, matching `trips.inc`. `TRIP_PWM` switches between `COM` and the trip reference before its filter, because the isolator's own output level is not accurate enough. 100% is therefore 2.5 V, which is 35 V at the output. The comparator's offset is multiplied by 14, so it must be ≤ 5 mV over temperature: use the LM339A grade or similar if the plain LM339 exceeds that. `KILL` is made from `MID`, and has to be held off.

**Tests**
- **The drawn circuit passes `tests/test_trips.py`.** Give `trips()` a `circuit` fixture with two values, `model` and `drawn`. `drawn` wraps the subcircuits of this sheet and `trips_input` with the model's ports: scale 0/1 V to 3.3 V, and `ipri` to 10 mV/A; add 70 ns for the link. Where a test's limit cannot allow for the link delay, change only the timing inside that test and say why. The `drawn` case is marked `kicad`.
- Interlock: ≥ 100 ns between the gate at the primary MOSFET and `RECT_DRV`, both ways, with link delays of 40 and 90 ns.
- Worst-case levels: MID 34.5–35.5 V, OUT 32.7–33.3 V, adjustable trip ±(2% + 100 mV) from 1 to 33 V. Each acts within 5 µs.
- A reset held high, or a fault still present, cannot clear the latch. `OUTPUT_ENABLE` low sets it.
- `KILL` is high when `3V3`, `+5V` or both are missing and `MID` is 3–32 V.
- The trips use their own REF3425. No part of this sheet connects to `VREF`.
- The TLV3501's input stays within its supply ±0.3 V with `VSW` from −1 to 110 V.

### Task 14: `linear` sheet

Circuit: `linear.inc` and section 4.6 of the design, plus the fail-safe load of section 4.4. Sense takes `OUT_SENSE` after the ballast.

**Tests**
- **The drawn circuit passes the regulation, load-step, short-circuit, light-load and trip cases of `tests/test_linear.py`**, through the same `circuit` fixture, at the same limits.
- It passes Task 3's lost-rails test, with the BSP129 modelled at both ends of its threshold range.
- Every value in `linear.inc` appears between the same nodes.
- 22 µF polymer, 4.7 µF ceramic, both 50 V. 50 mΩ, 3 W ballast. BCP56 in SOT-223 for the sink.
- The current amplifier is drawn and DNP. The reverse diode across `OUT` is rated ≥ 1.5 A. A common-mode choke position is bypassed with 0 Ω links.
- Loop resistors and capacitors are 0603 or larger, and each has an empty pad pair beside it.
- `KILL` pulls SET down after the 1.5 kΩ.

### Task 15: `control`, `primary` and `bench` sheets

Circuit: sections 4.6 and 4.7 of the design, and `pins.csv`.

**Tests**
- Every net on the STM32 and the Nucleo equals `pins.csv`.
- Every signal whose `safe` is `low` or `high` has a resistor of ≤ 100 kΩ to that level, on the side that receives it.
- DAC80502: strapped to start at zero, external `VREF`, outputs on `DAC_V` and `DAC_I`.
- AD7124-4 measures OUT, IMON, `REG_TEMP` and board temperature, with inputs inside its limits at 33 V out and 2 A.
- `VREF` comes from the REF5025, which feeds both DAC and ADC.
- STM32: each supply pin has 100 nF, VDDA is filtered, NRST has 100 nF, and the debug header fits an ST-LINK. Its fast ADC inputs are clamped, and reach 80–95% of full scale at MID 35 V, OUT 33 V and VSW from 29.4 V in.
- The quiet ground joins `COM` at one net tie.
- Primary: button with debounce to `BUTTON_N`, three indicator colours, a fan switch with a diode that runs the fan if the Nucleo is missing, the test jumper and its warning light, and the INA226's I²C pull-ups to the Nucleo's 3.3 V.
- Bench: output sockets, with `OUT_SENSE` joined to `OUT` at the socket only; a coaxial output connector; the debug header; and a load-step MOSFET on `OUT` with terminals for an external resistor, off by default.
- The tests in section 7.1 of the design that need no firmware can be done with jumpers: each trip input, gate command and the RUN latch has a test point beside its supply.

### Task 16: Whole schematic, T1 footprint and fit check

**Files:**
- Create: `hardware/channel/board.kicad_sch`, `hardware/channel/channel.kicad_sch`, `hardware/channel/board.kicad_pro`, `hardware/channel/bom.csv`, `hardware/lib/upsu.pretty/T1_E32-6-20.kicad_mod`, `hardware/tools/{t1_footprint,fit}.py`
- Test: `tests/test_hw_board.py`, `tests/test_hw_t1.py`

**Interfaces:**
- Consumes: `planar.T1`, `planar.track(T1, winding)`, every sheet.
- Produces: `fit.report(nl) -> Fit(top_mm2, bottom_mm2, free_top_mm2, free_bottom_mm2, by_region)`.

- [ ] **Step 1: Write the failing tests for T1's footprint.** Track widths and spacing equal `planar.track` and `T1.space`. Copper is ≥ 0.5 mm (primary) and ≥ 1.0 mm (secondary) from the core's legs. Three slots take the legs with 0.2 mm clearance all round. No copper of one winding is within 1.5 mm of the other along any surface, including at vias. All turns go round the centre post in one direction, checked by adding up the signed angle of the track: 6 and 10 turns.
- [ ] **Step 2: Write the failing tests for the board.** ERC on `board.kicad_sch` gives no errors, and each warning left is listed in the test with its reason. Every net in the net table joins the sheets it names. No part except T1, T2, the isolator and the DNP barrier capacitor joins an input-side net to an isolated one. Every fitted part has an order code or is marked by hand, and none is loaded above 80% of its voltage rating or 60% of its power rating.
- [ ] **Step 3: Run both.** Expected: FAIL.
- [ ] **Step 4:** Draw the footprint and the two top sheets.
- [ ] **Step 5: Fit check.** Add up the footprints' courtyards in each region of the design's floor plan, with 40% extra for tracks and vias, and the test parts left out. Tall parts and those of the high-current loops go on top. Pass: each region ≤ 100% on each side. If a region fails, report which and by how much.
- [ ] **Step 6: Run** `make test-hardware`. Expected: PASS.
- [ ] **Step 7: Commit** `feat(hw): complete the channel board schematic`

### Task 17: Parts list, documents and hand-over

**Files:**
- Modify: `README.md`, `docs/superpowers/specs/2026-12-16-channel-board-design.md`, `docs/superpowers/specs/2026-12-15-upsu-design.md`
- Create: `docs/results/channel-board-schematic.pdf`
- Delete: `hardware/channel/draw/` (not done: Ruling BI keeps it, see the note at the top)

- [ ] **Step 1:** Check every order code's stock and price on JLCPCB. Update section 8 of the design with the real part count and cost. Name an alternative for any part with fewer than 50 in stock.
- [ ] **Step 2:** Export the schematic as a PDF. Update the design where the schematic settled something, and the README's status and folder table.
- [ ] **Step 3:** Delete the drawing scripts. From here the KiCad files are the source. (Not done in this plan: Ruling BI keeps the scripts until the owner's decisions are drawn.) Run `make test-hardware` and `make test-unit`. Expected: PASS.
- [ ] **Step 4: Commit** `docs: schematic, parts list and cost`
- [ ] **Step 5:** Give the owner the PDF, the cost, the fit result, and every place where the schematic differs from the design. The layout plan starts after they have looked at it.

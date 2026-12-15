# Stage 1 Simulation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove one complete 0–30 V, 1.5 A channel in simulation, running the real C control code, so the transformer and board can be designed from tested values.

**Architecture:** The control code is portable C in `firmware/ctrl/`. A small adapter (the "shim") loads it into ngspice through `d_cosim`, and models the PWM timer, ADC timing and DAC outputs. Netlists are built from subcircuits, and pytest runs every case and checks the results against the spec's limits.

**Tech Stack:** C11 (gcc), ngspice 45.2, Python 3 with numpy, pytest and pytest-xdist, LTspice (owner's machine, Tasks 5 and 6 only).

**Spec:** `docs/superpowers/specs/2026-12-15-micro-triple-bench-psu-design.md`

**What this plan covers:** step 1 of spec section 7. Steps 2 to 5 (transformer, board, bring-up, measurement) each get their own plan afterwards, because their values come from these results. The housekeeping supply is designed with the board; here its rails are ideal sources.

## Global Constraints

- The control core is plain portable C with no hardware access, no heap and no globals. Use `float`, and only `<math.h>`, `<stdint.h>` and `<stdbool.h>`.
- Input 4.5–29.4 V. MID 1.6–32.5 V. Headroom 2.0 V nominal. Switching frequency 200 kHz.
- T1: 0.6:1 primary to secondary, 20 µH primary, saturation at 10 A, leakage 2% (0.4 µH).
- Trips: primary current 9 A, MID 35 V, OUT 33 V, adjustable 1–33 V. Action within 5 µs.
- MOSFET ratings: primary 100 V, secondary 150 V. Simulated peaks must stay at or below 80% of these.
- Output capacitance ≤ 35 µF in total. Ballast 50 mΩ.
- Input source models must never absorb current. T1 must saturate in every model.
- MID is sensed before the ripple filter.
- `25Vout ADP1071-2 Based Rail.asc` is the owner's original. Never modify it.
- Helper functions named in tests (`fb_steady`, `channel_step`, `fault` and similar) are written in the same test file. The comment beside each test gives its conditions.
- ngspice exits with status 0 even when a run fails. Only `sim.run` may start it.
- Use the spec's names: MID, OUT, IMON, headroom, trip.

## Review Focus

1. A simulation aborts or a measurement fails, but the test passes anyway. Expected: the test errors. (Task 1)
2. A battery or charged capacitor is already connected when the output turns on. Expected: if it is below the set voltage, the channel starts normally and draws no more than the 8 mA sink from it. If it is above the trip threshold, the channel refuses to start and reports a fault. (Task 8)
3. The user changes the voltage again before the last change has finished. Expected: the output ends at the last setting, without overshoot. (Task 8)
4. The load has a large input capacitor. Expected: it charges at the current limit and reaches voltage, without a trip. (Task 8)
5. The power budget is too small even for minimum load, or an input is not a number. Expected: current limit of exactly 0 A, never negative. (Task 3)

## File Structure

| File | Responsibility |
|---|---|
| `firmware/ctrl/flyback.{h,c}` | MID regulator: one step per switching cycle |
| `firmware/ctrl/loopgain.{h,c}` | Injects a test signal and measures loop gain |
| `firmware/ctrl/budget.{h,c}` | Source power to allowed current |
| `firmware/ctrl/trip.{h,c}` | Adjustable trip threshold |
| `firmware/ctrl/channel.{h,c}` | Start-up, setpoint order, bleed, faults |
| `firmware/ctrl/share.{h,c}` | Current sharing trim for two channels |
| `simulation/cosim/shim.c` | `d_cosim` adapter: PWM timer, ADC strobe, DACs, scripted events, log |
| `simulation/models/*.inc` | `source`, `t1`, `power`, `adc`, `dac`, `lt3081`, `ltc2057`, `linear`, `trips`, `channel` |
| `simulation/circuits/*.cir` | Top-level test circuits with `@name@` placeholders |
| `simulation/sim.py` | Builds the shim, fills placeholders, runs ngspice, parses results |
| `simulation/ltspice/` | Reference circuit and its logs |
| `tests/` | Unit tests for C code (through `ctypes`) and simulation tests |
| `Makefile` | `make test-unit`, `make test-sim`, `make test` |

---

### Task 1: Simulation runner and converter proof

**Files:**
- Create: `Makefile`, `requirements.txt` (numpy, pytest, pytest-xdist), `.gitignore` (`.venv/`, `build/`, `__pycache__/`), `simulation/sim.py`, `simulation/cosim/buck_shim.c`, `simulation/models/adc.inc`, `simulation/circuits/buck.cir`
- Test: `tests/test_runner.py`, `tests/test_buck.py`

**Interfaces:**
- Produces:
  - `sim.run(circuit: str, shim: str, params: dict = {}, script: list[str] = [], timeout_s: int = 600) -> Result`
  - `Result.meas: dict[str, float]`; `Result.log: dict[str, np.ndarray]` (shim's CSV log by column); `Result.waves: dict[str, np.ndarray]` (from `wrdata`)
  - `sim.SimError(Exception)`
  - `adc.inc`: `.subckt adc12 in strobe ref=20 b0 … b11`; holds the input while `strobe` is low.

- [ ] **Step 1: Install tools.** Owner runs `sudo apt install ngspice`. Then `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. Check `ngspice --version` prints 45.2 or later, and `/usr/share/ngspice/scripts/src/ngspice/cosim.h` exists.

- [ ] **Step 2: Write the failing runner tests** in `tests/test_runner.py`

```python
def test_parallel_sources_raise():      # two unequal V sources in parallel
    with pytest.raises(sim.SimError): sim.run("bad_matrix", shim=None)
def test_failed_measurement_raises():   # .meas of a node that does not exist
    with pytest.raises(sim.SimError): sim.run("bad_meas", shim=None)
def test_unfilled_placeholder_raises():
    with pytest.raises(sim.SimError): sim.run("needs_param", shim=None)
def test_good_run_returns_measurement():
    assert sim.run("rc", shim=None).meas["vend"] == pytest.approx(1.0, rel=1e-3)
```

- [ ] **Step 3:** Run `.venv/bin/pytest tests/test_runner.py`. Expected: FAIL, no module `sim`.

- [ ] **Step 4: Implement `simulation/sim.py`** and the four small circuits. Each run uses its own temporary directory, so tests can run in parallel. Raise `SimError`, with the last 40 lines of output, on any of: `aborted`, `failed!`, `Timestep too small`, `singular matrix`, an unfilled `@name@`, a requested measurement that is missing or not finite, or a timeout. Build shims with `gcc -O2 -shared -fPIC -Wall -Werror -I/usr/share/ngspice/scripts/src`.

- [ ] **Step 5:** Run the runner tests. Expected: 4 passed.

- [ ] **Step 6: Write the failing converter test** in `tests/test_buck.py`. Circuit: 12 V in, 22 µH, 100 µF with 20 mΩ ESR, 200 kHz, 5 V out, 0.5 to 1.5 A step at 10 ms.

```python
def test_buck_regulates_and_matches_hand_calculation():
    r = sim.run("buck", shim="buck_shim")
    assert r.meas["vout_light"] == pytest.approx(5.0, abs=0.02)
    assert r.meas["vout_heavy"] == pytest.approx(5.0, abs=0.02)
    assert r.meas["duty"] == pytest.approx((5 + 0.5) / (12 + 0.5), abs=0.03)  # 0.5 V diode
    assert r.meas["period"] == pytest.approx(5e-6, abs=2e-9)
```

- [ ] **Step 7: Implement the shim and ADC.** These details came from a working trial:
  - Set `method = Normal`. In `step()`, process internal events up to `vtime`. When an event changes an output, set `vtime` to that event's time, call `out_fn`, and return.
  - Use `delay=1e-10` in the `d_cosim` model.
  - Keep all state in `info->handle`, never in globals, because two channels will load the same library.
  - ADC bit *k* is a B-source: `floor(v/lsb/2^k) - 2*floor(v/lsb/2^(k+1))`, then `adc_bridge`. Clamp the input with `min(max(...))`; ngspice's `limit()` does not behave as expected.
  - Messages saying "XSPICE time is behind vtime" by less than 10 ns are harmless.

- [ ] **Step 8:** Run `.venv/bin/pytest tests/test_buck.py`. Expected: PASS in under 30 s.

- [ ] **Step 9: Commit** `feat(sim): run C control code in ngspice`

---

### Task 2: Flyback power stage

**Files:**
- Create: `simulation/models/{source,t1,power}.inc`, `simulation/circuits/{t1_pulse,flyback_open}.cir`, `simulation/cosim/fixed_duty_shim.c`
- Test: `tests/test_power_stage.py`

**Interfaces:**
- Consumes: `sim.run`
- Produces:
  - `.subckt source out gnd v=20 ilim=3`: voltage falls steeply beyond `ilim`; a diode prevents it absorbing current.
  - `.subckt t1 p1 p2 s1 s2 Lm=20 Isat=10 Lsat=2 Llk=0.4u n=1.6667`
  - `.subckt power vin gndp mid com gate sr bleed ipri vsw`: `ipri` is 1 V/A; `vsw` is the secondary winding voltage, which equals 1.667 × VIN while the primary switch is on.

- [ ] **Step 1: Write the failing tests**

```python
def test_t1_current_and_saturation():   # 20 V pulse starting at 0
    m = sim.run("t1_pulse", shim=None).meas
    assert m["i_5us"] == pytest.approx(4.9, rel=0.03)
    assert m["i_10us"] == pytest.approx(9.8, rel=0.03)
    assert m["i_12us"] > 20             # saturated

@pytest.mark.parametrize("vin,duty,vmid,iload", [(20, .490, 32, 1.5), (4.5, .810, 32, .19), (29.4, .395, 32, 1.5)])
def test_open_loop_flyback(vin, duty, vmid, iload):
    m = sim.run("flyback_open", "fixed_duty_shim", dict(vin=vin, duty=duty, iload=iload)).meas
    assert m["vmid"] == pytest.approx(vmid, rel=0.08)
    assert m["vds_pri_pk"] <= 80
    assert m["vds_sec_pk"] <= 120
    assert m["iin_min"] >= -0.001

def test_full_load_ripple_and_efficiency():
    m = sim.run("flyback_open", "fixed_duty_shim", dict(vin=20, duty=.490, iload=1.5)).meas
    assert m["ripple_mid"] <= 0.050
    assert m["efficiency"] >= 0.90      # leaves 2% for core and drive loss, which are not modelled
```

- [ ] **Step 2:** Run them. Expected: FAIL, circuits missing.

- [ ] **Step 3: Implement the models.** Starting values:
  - **T1:** the flux integral is the voltage on a 1 µF capacitor, in V·µs. Magnetising current is `phi/Lm` below `Lm*Isat`, and rises through `Lsat` above it. The ideal transformer is an E source plus an F source with gain `-n`; the sign matters, because the wrong one makes the circuit run away. Add 100 pF across the primary and 10 mΩ in the secondary.
  - **Switches:** primary 10 mΩ with 300 pF; synchronous rectifier 10 mΩ with a body diode.
  - **MID:** 330 µF with 10 mΩ ESR, plus 12 µF ceramic. A 20 mΩ ESR alone would give about 80 mV of ripple.
  - **Primary clamp:** start at 70 V and adjust it to pass both the 80 V limit and the efficiency limit.

- [ ] **Step 4:** Run the tests. Expected: 5 passed. If the clamp cannot meet both limits at 2% leakage, stop and report the leakage that would pass, because that changes T1's specification.

- [ ] **Step 5: Commit** `feat(sim): add flyback power stage with saturating transformer`

---

### Task 3: Control core for MID and the power budget

**Files:**
- Create: `firmware/ctrl/{flyback,loopgain,budget}.{h,c}`, `tests/ctrl.py` (builds `build/libctrl.so`, declares `ctypes` signatures, and wraps `budget_current(source_w, housekeeping_w, efficiency, headroom_v, v_set, i_request)`)
- Test: `tests/test_flyback_ctrl.py`, `tests/test_loopgain.py`, `tests/test_budget.py`

**Interfaces (produces):**

```c
/* flyback.h */
typedef struct { float lp_h, n_sp, c_f, esr_ohm, t_s, duty_max, t_on_min_s; } fb_cfg_t;
typedef struct { float vin, vmid, iload; } fb_meas_t;
typedef struct { float duty_ctrl, duty, sr_on_s; } fb_out_t;  /* duty = 0 means skip this cycle */
void     fb_init(fb_t *fb, const fb_cfg_t *cfg);
void     fb_reset(fb_t *fb, float vmid);
fb_out_t fb_step(fb_t *fb, const fb_meas_t *m, float vmid_set, float inject);
/* loopgain.h */
typedef struct { float freq_hz, gain, phase_deg; } lg_point_t;   /* loop gain T = -duty_ctrl/duty */
void  lg_start(lg_t *lg, float freq_hz, float amplitude, uint32_t settle, uint32_t cycles, float t_s);
float lg_inject(lg_t *lg);                                       /* value to add to duty this cycle */
bool  lg_record(lg_t *lg, float duty_ctrl, float duty);          /* true when finished */
lg_point_t lg_result(const lg_t *lg);
/* budget.h */
typedef struct { float source_w, housekeeping_w, efficiency, headroom_v; } budget_t;
float budget_current(const budget_t *b, float v_set, float i_request);
```

- [ ] **Step 1: Write the failing budget tests**, using the spec 3.2 table

```python
@pytest.mark.parametrize("watts,eff,v,amps", [
    (7.5, .82, 30, .144), (15, .82, 30, .327), (27, .87, 30, .657), (45, .87, 30, 1.12), (60, .87, 30, 1.5),
    (7.5, .82, 24, .177), (15, .82, 24, .402), (27, .87, 24, .808), (45, .87, 24, 1.38)])
def test_budget_matches_spec_table(watts, eff, v, amps):
    assert budget_current(watts, 1.5, eff, 2.0, v, 1.5) == pytest.approx(amps, rel=.01)
def test_budget_never_negative():
    assert budget_current(1.0, 1.5, .82, 2.0, 30, 1.5) == 0.0
def test_budget_rejects_nan():
    assert budget_current(float("nan"), 1.5, .82, 2.0, 30, 1.5) == 0.0
```

The formula is `(source_w*0.95 - housekeeping_w) * efficiency / (v_set + headroom_v)`, limited to 0…`i_request`.

- [ ] **Step 2: Write the failing regulator tests**

```python
def test_steady_duty_ccm():        # vin 20, vmid 32 at setpoint, 1.5 A, after fb_reset
    assert fb_steady(vin=20, vmid=32, iload=1.5).duty == pytest.approx(.490, abs=.01)
def test_duty_never_exceeds_limit():
    assert fb_steady(vin=4.5, vmid=10, vmid_set=32, iload=1.5).duty <= .85
def test_no_windup():              # 1000 cycles saturated, then vmid above setpoint
    assert cycles_until_duty_falls() <= 3
def test_short_pulses_are_skipped():  # below t_on_min_s = 100 ns
    d = fb_steady(vin=28, vmid=2, iload=.008).duty; assert d == 0 or d * 5e-6 >= 100e-9
def test_rectifier_stops_before_current_reverses():
    o = fb_steady(vin=20, vmid=32, iload=.05)   # discontinuous
    assert o.sr_on_s <= o.duty * 5e-6 * 20 * 1.6667 / 32
```

- [ ] **Step 3: Write the failing loop-gain test.** Drive `lg_*` with a discrete integrator of known gain in Python. At 1, 2 and 4 kHz the result must match the exact value within 0.5 dB and 3°.

- [ ] **Step 4:** Run `make test-unit`. Expected: FAIL, `libctrl.so` missing.

- [ ] **Step 5: Implement.** Voltage-mode control with calculated gains:
  - Let `vs = vin*n_sp`, `D = vmid/(vmid+vs)`, `L2 = lp_h*n_sp²`, `R = vmid/iload`, with `iload` at least 8 mA. Conduction is continuous when `2*L2/(R*t_s) > (1-D)²`.
  - Feed-forward duty: `D` in continuous conduction, or `sqrt(2*L2/(R*t_s))*vmid/vs` in discontinuous.
  - Continuous: integrator, a complex zero pair at `w0 = (1-D)/sqrt(L2*c_f)` with damping term `s/(1.4*w0)`, and two poles at 40 kHz. Discontinuous: integrator, one zero at `2/(R*c_f)`, and one pole at 40 kHz.
  - Crossover is the lower of 2 kHz and one fifth of the right-half-plane zero `(1-D)²*R/(D*L2)`.
  - Recalculate gains every 20 cycles. Do not let the duty jump when the conduction mode changes.
  - A paper check of this method gave at least 57° at every corner with `lp_h` ±10% and `c_f` −30/+20%. It treated the load as a resistor. The LT3081 draws constant current, which damps less, so Task 4 is the real test.

- [ ] **Step 6:** Run `make test-unit`. Expected: all pass.

- [ ] **Step 7: Commit** `feat(ctrl): add MID regulator, loop-gain measurement and power budget`

---

### Task 4: Closed-loop MID at every corner

**Files:**
- Create: `simulation/cosim/shim.c`, `simulation/models/dac.inc`, `simulation/circuits/flyback_closed.cir`
- Test: `tests/test_mid_loop.py`

**Interfaces:**
- Consumes: Task 2 subcircuits; `fb_*`, `lg_*`
- Produces: `shim.c`, the adapter for all later tasks.
  - Inputs: `vsw[12] vmid[12] vout[12] imon[12] trip` (49). Full scales: 60 V, 40 V, 40 V, 0.5 V.
  - Outputs: `gate sr strobe bleed sense_sel enable trip_reset dac_v[16] dac_i[16] thr[12]` (51). Full scales: 33 V, 2.0 A, 34 V.
  - Edges are rounded to 184 ps. The ADC strobe is 250 ns before the end of the on-time. `vin` comes from `vsw` when the on-time is at least 350 ns; otherwise the last value is held.
  - Script commands, each `"<time>:<command>"`: `set=V,I`, `on`, `off`, `clear`, `source_w=W`, `mid=V`, `loopgain=FREQ`, `share=1`, and the faults `freeze` (code stops, timer keeps its last duty), `gate_high`, `sr_high`, `force=V` (DAC and MID forced, trip threshold unchanged), `thr_stop` (threshold signal stops).
  - Log columns: `t, vin, vmid, vout, iout, duty, duty_ctrl, state, lg_freq, lg_gain, lg_phase`.

- [ ] **Step 1: Write the failing tests.** The load is a constant-current sink.

```python
CORNERS = [(vin, vout, load) for vin in (4.5, 9, 20, 28) for vout in (0, 5, 12, 24, 30) for load in ("min", "max")]

@pytest.mark.parametrize("vin,vout,load", CORNERS)
def test_phase_margin(vin, vout, load):     # MID = vout + 2; min = 8 mA; max = budget_current() for that input
    assert phase_margin(vin, vout, load) >= 45

@pytest.mark.parametrize("c_scale", [.7, 1.2])
def test_phase_margin_with_capacitor_tolerance(c_scale):   # 28 V in, 5 V out, full load: the lowest paper result
    assert phase_margin(28, 5, "max", c_scale) >= 45

def test_mid_droop():                       # 20 V in, MID 32 V, 0.75 to 1.5 A
    assert run_mid_step().meas["droop"] <= 0.25
def test_soft_start():                      # 0 to 32 V, 20 V in
    m = run_mid_start().meas
    assert m["overshoot"] <= 0.5 and m["ipri_pk"] <= 9.0
def test_downward_step_does_not_lift_input():   # MID 32 to 2.5 V, 8 mA load
    assert run_mid_down().meas["vin_rise"] <= 0.5
```

`phase_margin()` measures loop gain at 0.5, 1, 1.5, 2, 3 and 5 kHz, then interpolates the phase at unity gain. Input power for "max" is 7.5, 27, 60 and 140 W at 4.5, 9, 20 and 28 V.

- [ ] **Step 2:** Run `.venv/bin/pytest -n auto tests/test_mid_loop.py`. Expected: FAIL, shim missing.
- [ ] **Step 3: Implement the shim and circuit.**
- [ ] **Step 4: Run and tune.** Expected: 45 passed. Only crossover, zero damping, the pole frequency and the gain-update rate may be tuned. If any corner still fails, stop and report. The spec's alternative is valley current control, and choosing it is the owner's decision because it adds a secondary shunt.
- [ ] **Step 5: Commit** `feat(sim): close the MID loop at every corner`

---

### Task 5: LTspice reference for the linear stage

**Files:**
- Create: `simulation/ltspice/linear_ref.cir`, `simulation/ltspice/README.md`
- Create (owner): `simulation/ltspice/original.net`, `simulation/ltspice/linear_ref.log`

**Interfaces:**
- Produces: `linear_ref.log` with `.meas` results `ls_dev`, `ls_settle`, `dropout`, `isc`, `cc_overshoot`, `noise_rms`.

Tasks 6 and 7 can start without the log. Task 11 cannot finish without it.

- [ ] **Step 1 (owner):** Open the original `.asc` in LTspice, choose View → SPICE Netlist, and save it as `simulation/ltspice/original.net`. This gives the exact pin order of the LT3081 and LTC2057HV models.
- [ ] **Step 2:** Write `linear_ref.cir` from that netlist, keeping only U2 (the LT3081), its loop amplifiers (U3, U4 and U8, all LTC2057HV) and the parts around them, with the spec 5.5 changes: no tracking circuit, 50 mΩ ballast, 10 µF before it and 20 µF after it, and a 1 kΩ IMON load. MID is an ideal source at OUT setting + 2 V. Use `.step` to cover:

| Case | Measures |
|---|---|
| 30 V, 0.75 to 1.5 A in 1 µs | `ls_dev`, `ls_settle` (to 15 mV) |
| 5 V, 1.5 A, MID ramped down | `dropout` at 2% fall |
| 30 V, then 10 mΩ short, MID held at 32 V | `isc` after 1 ms |
| 12 V, 1 A limit, load stepped to 6 Ω | `cc_overshoot` |
| 5 V, 1.5 A, 10 Hz–100 kHz | `noise_rms` |

- [ ] **Step 3:** Write `README.md`: how to run the file in LTspice, and where to save the log.
- [ ] **Step 4 (owner):** Run it and save `linear_ref.log`. Expected: six finite results, `ls_dev` ≤ 100 mV, `ls_settle` ≤ 100 µs. If the loop rings or misses a limit, adjust the compensation parts in `linear_ref.cir` before continuing.
- [ ] **Step 5: Commit** `feat(sim): add LTspice reference for the linear stage`

---

### Task 6: Linear stage in ngspice

**Files:**
- Create: `simulation/models/{lt3081,ltc2057,linear}.inc`, `simulation/circuits/{lt3081_check,linear_check}.cir`
- Test: `tests/test_linear.py`

**Interfaces:**
- Consumes: `simulation/ltspice/linear_ref.log`
- Produces:
  - `.subckt lt3081 in out set ilim imon`
  - `.subckt ltc2057hv inp inn vp vn out`: 1.5 MHz gain-bandwidth, 0.45 V/µs, output limited to the rails.
  - `.subckt linear mid out com dac_v dac_i sense_sel kill imon`: includes the 1 µH and 22 µF damped filter, both loops, ballast, output capacitors, 8 mA sink and reverse diode. `kill` pulls SET to `com`.

- [ ] **Step 1: Write the failing tests**

```python
def test_lt3081_matches_datasheet():
    m = sim.run("lt3081_check", None).meas
    assert m["dropout_1a5"] == pytest.approx(1.23, abs=.05)
    assert m["ilim_2v"] == pytest.approx(1.86, rel=.05)      # DD-Pak curve
    assert m["ilim_18v"] == pytest.approx(1.28, rel=.10)
    assert m["ilim_30v"] == pytest.approx(.42, rel=.15)
    assert m["imon_1a5"] == pytest.approx(300e-6, rel=.01)
    assert m["reject_10k_db"] == pytest.approx(55, abs=5)    # 1.5 A curve, 2.2 uF
    assert m["reject_200k_db"] == pytest.approx(18, abs=4)
def test_output_ripple():        # 50 mV p-p, 200 kHz triangle on MID, 1.5 A
    m = sim.run("linear_check", None, dict(case="ripple")).meas
    assert m["filter_out_pp"] <= 5e-3 and m["vout_pp"] <= 1e-3
def test_zero_output():          # no load
    assert abs(sim.run("linear_check", None, dict(case="zero")).meas["vout"]) <= 5e-3
@pytest.mark.parametrize("name", ["ls_dev", "dropout", "isc"])
def test_matches_ltspice(name):  # skipped with a clear message if the log is missing
    assert ours(name) == pytest.approx(reference(name), rel=.10)
```

- [ ] **Step 2:** Run. Expected: FAIL, models missing.
- [ ] **Step 3: Implement the models.** Current limit against voltage drop is a table: 0–4 V 1.86 A, 6 V 1.83, 12 V 1.68, 18 V 1.28, 22 V 1.0, 24 V 0.72, 28 V 0.41, 36 V 0.44. The SET pin sources 50 µA. IMON is valid only up to OUT + 0.4 V.
- [ ] **Step 4:** Run. Expected: all pass, or the LTspice cases skipped only if the owner has not run Task 5.
- [ ] **Step 5: Commit** `feat(sim): add linear stage matched to datasheet and LTspice`

---

### Task 7: Hardware trips and threshold

**Files:**
- Create: `simulation/models/trips.inc`, `firmware/ctrl/trip.{h,c}`, `simulation/circuits/trips_check.cir`
- Test: `tests/test_trip_ctrl.py`, `tests/test_trips.py`

**Interfaces:**
- Produces:

```c
typedef struct { bool fixed; float v_fixed; float v_now; } trip_t;
float trip_target(const trip_t *t, float v_set);              /* 1.1*v_set + 0.5, limited to 1…33 */
bool  trip_allows(const trip_t *t, float v_set);              /* false if fixed and v_set > v_fixed */
float trip_update(trip_t *t, float v_set, float v_out);       /* rises at once; falls only after v_out < new target - 0.3 */
```

  - `.subckt trips mid out com ipri thr gate_in sr_in reset gate_out sr_out kill tripped`

- [ ] **Step 1: Write the failing tests**

```python
def test_trip_target():
    assert target(3.3) == pytest.approx(4.13); assert target(0) == 1.0; assert target(30) == 33.0
def test_fixed_trip_refuses_higher_setting():
    assert not allows(fixed=5.5, v_set=12)
def test_threshold_falls_only_after_output():
    t = new(); update(t, 30, 30); assert update(t, 5, 30) == 33.0; assert update(t, 5, 5.0) == pytest.approx(6.0)

@pytest.mark.parametrize("case", ["mid_35", "out_33", "out_thr", "thr_lost"])
def test_trip_latches_in_time(case):
    m = sim.run("trips_check", None, dict(case=case)).meas
    assert m["t_gate_off"] <= 5e-6 and m["t_kill"] <= 5e-6 and m["still_tripped"] == 1
def test_peak_current_limit():     # each cycle, not latched
    assert 8.5 <= ipri_peak() <= 9.5
def test_stuck_gate_gives_one_short_pulse():
    assert longest_gate_pulse(gate="high") <= 4.7e-6
def test_gate_and_rectifier_never_overlap():
    assert overlap(gate="high", sr="high") == 0
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** The latching trips (MID 35 V, OUT 33 V, OUT above threshold) set `kill` and block both gates until `reset`. Model 1 µs of comparator and latch delay. The threshold passes through a 1 ms filter, so it decays if its signal stops. The gate passes through a one-shot: at most 4.6 µs, restarted only by a new rising edge. The rectifier is blocked while the gate is high, is limited to 4.9 µs, and stops when its current reaches zero.
- [ ] **Step 4:** Run. Expected: all pass.
- [ ] **Step 5: Commit** `feat: add hardware trips and adjustable threshold`

---

### Task 8: Whole channel, normal operation

**Files:**
- Create: `firmware/ctrl/channel.{h,c}`, `simulation/models/channel.inc`, `simulation/circuits/channel.cir`
- Modify: `simulation/cosim/shim.c` (run `ch_step` every 10 cycles)
- Test: `tests/test_channel_ctrl.py`, `tests/test_channel.py`

**Interfaces:**
- Consumes: everything above
- Produces:

```c
typedef enum { CH_OFF, CH_STARTING, CH_ON, CH_FAULT } ch_state_t;
typedef struct { float vin, vmid, vout, iout; bool tripped; } ch_meas_t;   /* iout already has the 8 mA sink removed */
typedef struct { float vmid_set, dac_v, dac_i; bool gate_enable, bleed; ch_state_t state; } ch_out_t;
void     ch_init(ch_t *ch, float headroom_v, float t_s);
void     ch_set(ch_t *ch, float v_set, float i_limit);
void     ch_enable(ch_t *ch, bool on);
void     ch_clear_fault(ch_t *ch);
ch_out_t ch_step(ch_t *ch, const ch_meas_t *m);
```

  - `.subckt channel vin gndp out com` with `name` and `script` parameters.

- [ ] **Step 1: Write the failing unit tests** for the order of events

```python
def test_rising_step_moves_mid_first():    # 5 to 30 V
    assert first_change("vmid_set") < first_change("dac_v")
def test_dac_never_above_mid_minus_dropout():
    assert all(o.dac_v <= vmid - 1.7 for o, vmid in trace(5, 30))
def test_falling_step_moves_dac_first():   # 30 to 5 V
    assert first_change("dac_v") < first_change("vmid_set")
def test_low_input_stops_gate():
    assert not step(vin=4.4).gate_enable
def test_fault_latches_until_cleared():
    assert state_after(trip_then_enable) == CH_FAULT and state_after(trip_clear_enable) == CH_STARTING
```

- [ ] **Step 2: Write the failing simulation tests**

```python
@pytest.mark.parametrize("v,i,amps", [(5, 1.5, .144), (5, 3, .327), (9, 3, .657), (15, 3, 1.12), (20, 3, 1.5)])
def test_full_voltage_from_every_source(v, i, amps):       # load draws 90% of amps
    m = channel(source=(v, i), set=(30, 1.5), load_a=.9 * amps).meas
    assert m["vout"] == pytest.approx(30, abs=.05) and m["vin_min"] >= 4.5 * v / 5
def test_load_step():                  # 30 V, 0.75 to 1.5 A, 20 V in
    m = channel_step().meas; assert m["dev"] <= .100 and m["t_15mv"] <= 100e-6
def test_fall_time():                  # 30 to 0.5 V, no load
    m = channel_fall().meas; assert m["t_fall"] <= .150 and m["vin_rise"] <= .5
def test_short_circuit():              # 10 mOhm at 30 V for 20 ms, then removed; limit 1.0 A
    m = channel_short().meas
    assert m["i_settled"] == pytest.approx(1.0, rel=.05) and m["vout_after"] == pytest.approx(30, abs=.05)
    assert m["tripped"] == 0 and m["vmid_pk"] < 35
def test_source_overload():            # 5 V 1.5 A source, 20 ohm load, 30 V 1.5 A requested
    m = channel_overload().meas; assert m["vin_min"] >= 4.5 and m["iin_avg"] <= 1.5
def test_low_input_shutdown():         # VIN ramps 5 to 4 V at full available load
    assert channel_vin_ramp().meas["gate_after_4v4"] == 0
def test_prebiased_output():           # 12 V behind 10 ohm already connected, set 15 V, turn on
    m = channel_prebias(set_v=15).meas
    assert m["i_into_out_max"] <= .012 and m["tripped"] == 0 and m["vout"] == pytest.approx(15, abs=.05)
def test_prebias_above_threshold_refuses_start():   # same battery, set 5 V
    assert channel_prebias(set_v=5).meas["gate_pulses"] == 0
def test_setting_changed_mid_ramp():   # 5 to 30 V, then 12 V after 1 ms
    m = channel_rechange().meas; assert m["vout"] == pytest.approx(12, abs=.05) and m["tripped"] == 0
def test_large_load_capacitor():       # 1000 uF, 24 V, 1 A limit
    m = channel_bigcap().meas
    assert m["i_charge"] == pytest.approx(1.0, rel=.05) and m["overshoot"] <= .25 and m["tripped"] == 0
```

- [ ] **Step 3:** Run both. Expected: FAIL.
- [ ] **Step 4: Implement the supervisor.** Rules:
  - MID target is `v_set + headroom` in constant voltage, and `v_out + headroom` in constant current, never above 32.5 V.
  - Rising: raise the trip threshold, wait 5 ms for its filter, raise MID, then move the DAC up, never above `vmid - 1.7`. Falling: DAC first, then MID, with the bleed on while MID is more than 0.5 V above its target.
  - Start-up brings MID to headroom, then ramps OUT at 5 V/ms.
  - Apply `budget_current()` before setting `dac_i`, and add 8 mA for the sink.
  - Stop the gate when `vin < 4.5`.
  - The threshold signal follows the set voltage whether the output is on or off. While off, a trip is ignored. Turning on resets the latch, then starts only if OUT is below the threshold; otherwise the state is `CH_FAULT`.
- [ ] **Step 5:** Run `make test`. Expected: all pass.
- [ ] **Step 6: Commit** `feat: simulate a complete channel`

---

### Task 9: Fault cases

**Files:**
- Test: `tests/test_faults.py`
- Modify: whichever model or control file a failing case shows to be wrong

**Interfaces:** Consumes the Task 4 fault commands and the Task 8 channel.

- [ ] **Step 1: Write the tests**

```python
def test_firmware_forces_wrong_voltage():   # 3.3 V set, then force=30; threshold 4.13 V
    m = fault("force=30", set=(3.3, 1.5)).meas
    assert m["vout_pk"] <= 4.63 and m["vout_end"] < .5 and m["tripped"] == 1
def test_firmware_freezes_then_load_removed():   # 30 V, 1.5 A, duty stays fixed
    m = fault("freeze", load_removed=True).meas
    assert m["vmid_pk"] <= 36 and m["vout_pk"] <= 33.5
@pytest.mark.parametrize("cmd", ["gate_high", "sr_high"])
def test_stuck_drive(cmd):                  # 30 V, 1.5 A
    m = fault(cmd).meas
    assert m["ipri_pk"] <= 10 and m["isec_rev_pk"] <= 1 and m["vds_pri_pk"] <= 80
def test_threshold_signal_lost():
    m = fault("thr_stop").meas; assert m["vout_end"] < .5 and m["tripped"] == 1
def test_trip_clears_and_restarts():
    assert fault("force=30", then=["clear", "set=3.3,1.5", "on"]).meas["vout_end"] == pytest.approx(3.3, abs=.05)
```

- [ ] **Step 2:** Run. Fix the design for any failure; do not relax a limit that comes from the spec.
- [ ] **Step 3:** Run `make test`. Expected: all pass.
- [ ] **Step 4: Commit** `test(sim): prove hardware trips against firmware faults`

---

### Task 10: Two channels in parallel

**Files:**
- Create: `firmware/ctrl/share.{h,c}`, `simulation/circuits/parallel.cir`
- Modify: `simulation/cosim/shim.c` (the two instances exchange readings through a table indexed by channel name)
- Test: `tests/test_share_ctrl.py`, `tests/test_parallel.py`

**Interfaces:**
- Produces:

```c
void share_init(share_t *s);
/* call every 10 ms; a PC script can match this on the prototype */
void share_step(share_t *s, float i1, float i2, float v_set, float v_terminal, float *v1_set, float *v2_set);
```

- [ ] **Step 1: Write the failing tests.** Channel 2 has a +20 mV offset, and 50 mΩ of lead resistance.

```python
def test_share_settles():             # two ideal sources, 50 and 100 mOhm, 20 mV offset, 3 A load
    h = share_history(steps=10)
    assert abs(h[-1].i1 - h[-1].i2) <= .200 and h[-1].v_terminal == pytest.approx(12, abs=.030)
    assert max(x.i2 for x in h) <= 1.6     # does not overshoot past an equal share
def test_parallel_load_step():        # 12 V, 1.5 to 3 A total
    m = parallel().meas
    assert m["dev"] <= .200 and m["t_30mv"] <= .100 and abs(m["i1"] - m["i2"]) <= .200   # each within 100 mA of equal
def test_parallel_one_channel_trips():
    assert parallel(trip="ch2").meas["vout_end"] < .5   # both turn off
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** Correct the average of both settings to remove droop, and move channel 2 alone to balance the currents. Limit each step to 5 mV and the total trim to ±200 mV.
- [ ] **Step 4:** Run. Expected: all pass.
- [ ] **Step 5: Commit** `feat: share current between two parallel channels`

---

### Task 11: Results and decision to build

**Files:**
- Create: `simulation/report.py`, `docs/results/stage1-simulation.md`
- Modify: the spec, wherever simulation changed a value; `README.md` (what the project is, how to run the tests)

- [ ] **Step 1:** Write `report.py`. It runs `make test` and writes a table with one row for every spec section 8 case marked S: limit, result, margin.
- [ ] **Step 2:** Run it. Expected: every row passes and no test is skipped, including the LTspice comparison.
- [ ] **Step 3:** Add a "Values for the hardware" section to the results: T1 inductance, saturation, peak and RMS currents in each winding, and leakage limit; MID capacitance, ESR and ripple current; clamp voltage and loss; MOSFET peak voltages; filter and linear-stage part values; trip delays.
- [ ] **Step 4:** Correct any spec value that changed, and list the changes in the results.
- [ ] **Step 5: Commit** `docs: record stage 1 simulation results`
- [ ] **Step 6:** Ask the owner to approve moving on. The next two plans are the T1 transformer board and the channel board.

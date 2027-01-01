# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs all the tests and writes the table in docs/results/stage1-simulation.md.

    .venv/bin/python simulation/report.py              run everything, about two hours
    .venv/bin/python simulation/report.py FILE.xml...  use earlier runs (pytest --junitxml); a later file replaces the test files it contains
"""
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results" / "stage1-simulation.md"
JUNIT = ROOT / "build" / "results.xml"
SELECT = "not kicad"    # the schematic's tests are run by make test-hardware
BEGIN, END = "<!-- table begins -->", "<!-- table ends -->"
# Known open, by name only: a case its test marks xfail(strict=True). Its row shows the value measured and reads Open.
# Any other expected failure counts as a failure.
OPEN = {"test_channel.test_full_voltage_from_every_source[5-3-0.319-60]":
        "with R102 in the model, the firmware's input hold acts on the load step's 7.4% fall of VIN and MID sags to 31.5 V, "
        "so the output setting, kept 1.7 V below MID, falls with it for about 20 ms (the 7.4%, 31.5 V and 20 ms are read "
        "from runs; no test holds them); handed to the firmware plan",
        "test_channel.test_full_voltage_through_a_long_cable":
        "at 0.43 µH, the highest leakage modelled for T1, the firmware's low-input shutdown at 4.3 V acts as the load arrives: it "
        "reads the input from T1's winding, about 0.2 V low, while the input itself stays above 4.47 V (both read from a run; "
        "the test holds only 4.3 V for the input); marginal: in trial runs that no test holds, it passed with one of three "
        "ADC noise seeds; handed to the firmware plan",
        **{f"test_power_stage.test_efficiency_meets_the_design_limits[{v}]":
           "the interlock on the channel board makes the dead times, 267 ns after the gate and 226 ns before it at "
           "nominal (454 and 328 ns at worst), and Q402's body diode carries for them; at the worst pair the stage "
           f"reads {worst}; no timer can reach the limit, so the choice is the owner's (Ruling AS)"
           for v, worst in ((20, "89.13%"), (28, "90.86%"))},
        "test_power_stage.test_at_200_khz_the_primary_stays_inside_the_trip_window[0.325-317n]":
        "at 0.325 µH, the modelled floor of T1's leakage (ideal turns at the least board tolerance), a 200 kHz gate "
        "train into an empty MID rings the primary's current to 10.62 A, over the 9 A trip's 10.3 A window",
        **{f"test_power_stage.test_the_primarys_peak_in_a_burst_at_the_least_period[{case}]":
           f"gate pulses at the least period into an empty MID ring the primary's current to {amps} A{at}, over the 9 A "
           "trip's 10.3 A window. T1's point is 11.4 A: the worst is 13.07 A at 0.325 µH of leakage and 11.89 A at "
           "0.43 µH, both over it. The model's blanking is 62 ns long"
           for at, cases in ((" with nominal parts (1 nH in R401)",
                              {"0.325-158n-nominal-0.0A-long": "10.36", "0.325-158n-nominal-2.2A-long": "10.37",
                               "0.325-317n-nominal-0.0A-long": "11.27", "0.325-317n-nominal-2.2A-long": "12.49",
                               "0.43-317n-nominal-0.0A-long": "10.71", "0.43-317n-nominal-2.2A-long": "10.95",
                               "0.325-317n-nominal-2.2A-short": "11.48"}),
                             (" with T1 at 18.3 µH, the trip at its highest and no inductance in R401",
                              {"0.325-158n-high-0nH-0.0A-long": "10.94", "0.325-158n-high-0nH-2.2A-long": "10.95",
                               "0.325-317n-high-0nH-0.0A-long": "12.59", "0.325-317n-high-0nH-2.2A-long": "13.07",
                               "0.43-158n-high-0nH-0.0A-long": "10.79", "0.43-158n-high-0nH-2.2A-long": "10.80",
                               "0.43-317n-high-0nH-0.0A-long": "11.04", "0.43-317n-high-0nH-2.2A-long": "11.25",
                               "0.325-317n-high-0nH-2.2A-short": "12.15"}),
                             (" with T1 at 18.3 µH, the trip at its highest and 1 nH in R401",
                              {"0.325-158n-high-1nH-0.0A-long": "10.79", "0.325-158n-high-1nH-2.2A-long": "10.79",
                               "0.325-317n-high-1nH-0.0A-long": "12.30", "0.325-317n-high-1nH-2.2A-long": "12.84",
                               "0.43-158n-high-1nH-0.0A-long": "10.63", "0.43-158n-high-1nH-2.2A-long": "10.63",
                               "0.43-317n-high-1nH-0.0A-long": "11.89", "0.43-317n-high-1nH-2.2A-long": "11.88",
                               "0.325-158n-high-1nH-0.0A-short": "10.86", "0.325-158n-high-1nH-2.2A-short": "10.90",
                               "0.325-317n-high-1nH-0.0A-short": "10.90", "0.325-317n-high-1nH-2.2A-short": "12.02",
                               "0.43-317n-high-1nH-0.0A-short": "10.85", "0.43-317n-high-1nH-2.2A-short": "11.88"}))
           for case, amps in cases.items()},
        **{f"test_power_stage.test_repeated_bursts_keep_the_clamp_inside_its_continuous_rating[long-{amps}]":
           f"the longest pulses at the least gate period into a MID loaded by {amps} A and the bleed, which holds it "
           f"under the MID watcher's level, take one clamp part to {watts} W without end, over its 1.5 W"
           for amps, watts in ((1.8, 2.63), (2.2, 2.39))},
        "test_power_stage.test_bursts_restarted_at_once_keep_the_clamp_inside_its_continuous_rating[long-1.0]":
        "with MID loaded by 1.0 A and the bleed, the train started again each time the MID watcher lets go takes one clamp "
        "part to 1.88 W on average, over its 1.5 W",
        "test_power_stage.test_bursts_restarted_at_once_keep_the_clamp_inside_its_continuous_rating[long-1.8]":
        "with MID at 35.7 V and loaded by 1.8 A and the bleed, the train never reaches the MID watcher's level and takes "
        "one clamp part to 2.64 W without end, over its 1.5 W",
        **{f"test_power_stage.test_mid_driven_up_stays_under_40_v[no_jumper-{leakage}-high-0nH-22uH]":
           f"with the MID trip failed and the parts at the corner that charges MID fastest, MID reaches {volts} V before the "
           "MID watcher stops the gate, over its 40 V; most of the watcher's delay is an estimate from a typical plot"
           for leakage, volts in ((0.325, "40.02"), (0.43, "40.01"))},
        **{f"test_power_stage.test_the_primarys_drain_in_a_burst_at_the_least_period[{case}]":
           f"gate pulses at the least period take the primary MOSFET's drain to {volts} V, over the 80 V the "
           "tests hold it to; the MOSFET is a 100 V part"
           for case, volts in (("0.325-317n-no_jumper-0.0A-long", "80.07"), ("0.325-317n-no_jumper-2.2A-long", "80.39"),
                               ("0.325-317n-no_jumper-2.2A-short", "80.12"),
                               ("0.325-158n-jumper-0.0A-long", "80.63"), ("0.325-158n-jumper-2.2A-long", "80.63"),
                               ("0.325-317n-jumper-0.0A-long", "80.83"), ("0.325-317n-jumper-2.2A-long", "80.83"),
                               ("0.43-158n-jumper-0.0A-long", "80.54"), ("0.43-158n-jumper-2.2A-long", "80.54"),
                               ("0.43-317n-jumper-0.0A-long", "80.74"), ("0.43-317n-jumper-2.2A-long", "80.74"))}}


class Row(NamedTuple):
    case: str
    what: str
    test: str           # file.test; every parameter counts, unless one is named in [brackets]
    key: str
    op: str             # "<=", ">=" or "in"
    limit: float | tuple
    unit: str
    scale: float = 1    # from the measured unit to the one shown
    cases: int = 1      # parameters that must have run


class Outcome(NamedTuple):
    passed: bool
    result: str
    limit: str
    margin: str
    open: bool = False


SOURCES = [("5-1.5-0.136-125", "5 V, 1.5 A", .136), ("5-3-0.319-60", "5 V, 3 A", .319), ("9-3-0.649-36", "9 V, 3 A", .649),
           ("15-3-1.11-24", "15 V, 3 A", 1.11), ("20-3-1.5-24", "20 V, 3 A", 1.5)]
ROWS = [
    *(Row("Full voltage", f"{name} source: output at {.9 * amps:.2f} A", f"test_channel.test_full_voltage_from_every_source[{p}]", "vout", "in", (29.95, 30.05), "V")
      for p, name, amps in SOURCES),
    Row("Full voltage", "Lowest input, from 5 V, 1.5 A", "test_channel.test_full_voltage_from_every_source[5-1.5-0.136-125]", "vin_min", ">=", 4.5, "V"),
    Row("Full voltage", "From 5 V, 1.5 A through 0.25 Ω of cable: output at 0.12 A", "test_channel.test_full_voltage_through_a_long_cable", "vout", "in", (29.95, 30.05), "V"),
    Row("Full voltage", "Time to reach 30 V, from 5 V, 1.5 A", "test_channel.test_full_voltage_from_every_source[5-1.5-0.136-125]", "t_on", "<=", .125, "ms", 1e3),
    Row("Full voltage", "Time to reach 30 V, from 20 V, 3 A", "test_channel.test_full_voltage_from_every_source[20-3-1.5-24]", "t_on", "<=", .024, "ms", 1e3),
    Row("Corner stability", "Phase margin, worst of all corners", "test_mid_loop.test_phase_margin", "phase_margin", ">=", 45, "°", cases=38),
    Row("Corner stability", "Phase margin, MID capacitance −23% to +32%", "test_mid_loop.test_phase_margin_with_capacitor_tolerance", "phase_margin", ">=", 45, "°", cases=2),
    Row("Corner stability", "MID ripple where pulses are skipped", "test_mid_loop.test_pulse_skipping_regulates", "ripple", "<=", .050, "mV", 1e3, 2),
    Row("Load step", "Deviation, 0.75 to 1.5 A", "test_channel.test_load_step", "dev", "<=", .100, "mV", 1e3),
    Row("Load step", "Time to within 15 mV", "test_channel.test_load_step", "t_15mv", "<=", 100e-6, "µs", 1e6),
    Row("Load step", "Overshoot, 1.5 to 0.75 A", "test_channel.test_load_step", "dev_release", "<=", .100, "mV", 1e3),
    Row("Output shorted at 30 V", "Settled current, 1.0 A limit", "test_channel.test_short_circuit[1.0]", "i_settled", "in", (.95, 1.05), "A"),
    Row("Output shorted at 30 V", "Settled current, 1.5 A limit", "test_channel.test_short_circuit[1.5]", "i_settled", "in", (1.425, 1.575), "A"),
    Row("Output shorted at 30 V", "Output after the short is removed", "test_channel.test_short_circuit", "vout_after", "in", (29.95, 30.05), "V", cases=2),
    Row("Output shorted at 30 V", "Highest MID", "test_channel.test_short_circuit", "vmid_pk", "<=", 35, "V", cases=2),
    Row("30 V to 0.5 V, no load", "Fall time", "test_channel.test_fall_time", "t_fall", "<=", .150, "ms", 1e3),
    Row("30 V to 0.5 V, no load", "Highest input, from 20 V", "test_channel.test_fall_time", "vin_pk", "<=", 20.5, "V"),
    Row("Source overload at 5 V", "Lowest input", "test_channel.test_source_overload", "vin_min", ">=", 4.5, "V"),
    Row("Source overload at 5 V", "Input current", "test_channel.test_source_overload", "iin_avg", "<=", 1.5, "A"),
    Row("Efficiency, 30 V at 1.5 A", "From 20 V, flyback VIN to MID", "test_power_stage.test_efficiency_meets_the_design_limits[20]", "efficiency", ">=", .90, "%", 100),
    Row("Efficiency, 30 V at 1.5 A", "From 28 V, flyback VIN to MID", "test_power_stage.test_efficiency_meets_the_design_limits[28]", "efficiency", ">=", .915, "%", 100),
    Row("Input sheet loss, 30 V at 1.5 A", "From 20 V: L101, R102, fuse and reverse protection", "test_power_stage.test_full_load_ripple_and_efficiency[20-nominal]", "input_sheet_w", "<=", .35, "W"),
    Row("Input sheet loss, 30 V at 1.5 A", "From 28 V: L101, R102, fuse and reverse protection", "test_power_stage.test_full_load_ripple_and_efficiency[28-nominal]", "input_sheet_w", "<=", .35, "W"),
    Row("Primary clamp", "Heat at full power, worst of 9 V, 20 V and 29.4 V in", "test_power_stage.test_stress_on_parts", "p_clamp", "<=", 1.8, "W", cases=3),
    Row("Isolated rails lost", "Highest output, MID at 32 V, nothing connected and KILL up", "test_linear.test_output_stays_off_when_the_isolated_rails_are_lost[model-1-True]", "vout_pk", "<=", 1, "V"),
    Row("Wrong voltage", "Highest output, 3.3 V set and 4.13 V trip", "test_faults.test_firmware_forces_wrong_voltage", "vout_pk", "<=", 4.63, "V"),
    Row("Wrong voltage", "Output afterwards", "test_faults.test_firmware_forces_wrong_voltage", "vout_end", "<=", .5, "V"),
    Row("Wrong voltage", "Highest output, with the trip reset also held", "test_faults.test_wrong_voltage_with_the_trip_reset_held", "vout_pk", "<=", 4.63, "V"),
    Row("Firmware halted", "Highest MID when the load is removed", "test_faults.test_firmware_freezes_then_load_removed", "vmid_pk", "<=", 36, "V"),
    Row("Firmware halted", "Highest output when the load is removed", "test_faults.test_firmware_freezes_then_load_removed", "vout_pk", "<=", 33.5, "V"),
    Row("Firmware halted", "Primary current, gate or rectifier stuck on", "test_faults.test_stuck_drive", "ipri_pk", "<=", 10, "A", cases=2),
    Row("Firmware halted", "Primary MOSFET voltage, same", "test_faults.test_stuck_drive", "vds_pk", "<=", 80, "V", cases=2),
    Row("Firmware halted", "Reverse rectifier current, same", "test_faults.test_stuck_drive", "isr_rev", "<=", 1, "A", cases=2),
    Row("Two in parallel", "Deviation, 1.5 to 3 A", "test_parallel.test_parallel_load_step", "deviation", "<=", .200, "mV", 1e3),
    Row("Two in parallel", "Output 100 ms later", "test_parallel.test_parallel_load_step", "after", "in", (11.97, 12.03), "V"),
    Row("Two in parallel", "Difference between the currents, 100 ms later", "test_parallel.test_parallel_load_step", "imbalance", "<=", .200, "mA", 1e3),
    Row("Two in parallel", "Output after one channel trips", "test_parallel.test_parallel_one_channel_trips", "vout_end", "<=", .5, "V"),
    Row("LT3081 model", "Load-step dip of the part alone, ratio to the datasheet", "test_linear.test_matches_reference[model-step]", "ratio", "in", (.9, 1.1), ""),
    Row("LT3081 model", "Dropout, ratio to the datasheet", "test_linear.test_matches_reference[model-dropout]", "ratio", "in", (.9, 1.1), ""),
    Row("LT3081 model", "Short-circuit current at 30 V, ratio to the datasheet", "test_linear.test_matches_reference[model-isc]", "ratio", "in", (.9, 1.1), ""),
]


def read(path: pathlib.Path) -> dict[str, tuple[str, dict[str, float]]]:
    """file.test name to (passed, failed, skipped or open; measured values)."""
    results = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        name = case.get("classname").split(".")[-1] + "." + case.get("name")
        bad = case.find("failure") is not None or case.find("error") is not None
        skipped = case.find("skipped")
        if skipped is not None and skipped.get("type") == "pytest.xfail":
            status = "open" if name in OPEN else "failed"
        else:
            status = "failed" if bad else "skipped" if skipped is not None else "passed"
        values = {p.get("name"): float(p.get("value")) for p in case.iter("property")}
        results[name] = (status, values)
    return results


def merge(runs: list[dict]) -> dict:
    """A later run replaces everything from the test files that it contains."""
    results = {}
    for run in runs:
        files = {name.split(".")[0] for name in run}
        results = {name: r for name, r in results.items() if name.split(".")[0] not in files} | run
    return results


def _number(x: float) -> str:
    return f"{x:.3g}" if abs(x) < 10 else f"{x:.4g}" if abs(x) < 100 else f"{x:.0f}"


def matches(row: Row, name: str) -> bool:
    return name == row.test or name.split("[")[0] == row.test


def evaluate(row: Row, results: dict) -> Outcome:
    low, high = {"<=": (None, row.limit), ">=": (row.limit, None), "in": row.limit}[row.op]
    show = lambda x: _number(x * row.scale)
    limit = f"{show(low)} to {show(high)}" if row.op == "in" else f"≤ {show(high)}" if low is None else f"≥ {show(low)}"
    chosen = [r for name, r in results.items() if matches(row, name)]
    values = [v[row.key] for status, v in chosen if row.key in v]
    if not values or len(chosen) != row.cases or any(status == "skipped" for status, _ in chosen):
        return Outcome(False, "not run", limit, "")
    margins = [min(v - low if low is not None else float("inf"), high - v if high is not None else float("inf")) for v in values]
    margin, value = min(zip(margins, values))
    passed = margin >= 0 and len(values) == row.cases and all(status == "passed" for status, _ in chosen)
    known = not passed and any(status == "open" for status, _ in chosen) and all(status in ("passed", "open") for status, _ in chosen)
    return Outcome(passed, show(value), limit, show(margin), known)


def table(results: dict) -> tuple[str, bool]:
    lines, everything = ["| Test | Measured | Limit | Result | Margin | |", "|---|---|---|---|---|---|"], True
    notes = []
    for row in ROWS:
        r = evaluate(row, results)
        unit = row.unit if row.unit == "°" else f" {row.unit}" if row.unit else ""
        result = r.result if r.result == "not run" else r.result + unit
        lines.append(f"| {row.case} | {row.what} | {r.limit}{unit} | {result} | {r.margin + unit if r.margin else ''} | "
                     f"{'Pass' if r.passed else '**Open**' if r.open else '**Not run**' if r.result == 'not run' else '**FAIL**'} |")
        notes += [f"**Open**, {row.case}, {row.what}: {OPEN[name]}." for name in OPEN if r.open and matches(row, name)]
        everything &= r.passed or r.open
    return "\n".join(lines + [f"\n{note}" for note in notes]), everything


def run_tests() -> pathlib.Path:
    JUNIT.unlink(missing_ok=True)  # so that a crashed run cannot publish an older one
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-n", "4", "--dist", "worksteal", "--junitxml", str(JUNIT), "-m", SELECT, "tests"], cwd=ROOT)
    if done.returncode > 1:  # 1 means that some tests failed, which the table shows
        sys.exit("The test run did not finish. The results page is unchanged.")
    return JUNIT


def main() -> int:
    results = merge([read(pathlib.Path(path)) for path in sys.argv[1:] or [run_tests()]])
    count = {s: sum(status == s for status, _ in results.values()) for s in ("passed", "failed", "skipped", "open")}
    text, everything = table(results)
    summary = f"{count['passed']} tests passed, {count['failed']} failed, {count['skipped']} skipped, {count['open']} known open."
    page = RESULTS.read_text()
    before, rest = page.split(BEGIN)
    RESULTS.write_text(f"{before}{BEGIN}\n\n{summary}\n\n{text}\n\n{END}{rest.split(END)[1]}")
    print(summary)
    return 0 if everything and not count["failed"] and not count["skipped"] else 1


if __name__ == "__main__":
    sys.exit(main())

# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
import sys

import pytest

import report

JUNIT = """<testsuites><testsuite>
<testcase classname="tests.test_channel" name="test_load_step">
 <properties><property name="dev" value="0.088"/><property name="t_15mv" value="2e-05"/></properties></testcase>
<testcase classname="tests.test_linear" name="test_load_step"><failure message="x">x</failure></testcase>
<testcase classname="tests.test_mid_loop" name="test_phase_margin[20-5-max]">
 <properties><property name="phase_margin" value="61.5"/></properties></testcase>
<testcase classname="tests.test_mid_loop" name="test_phase_margin[28-5-max]">
 <properties><property name="phase_margin" value="52.0"/></properties></testcase>
<testcase classname="tests.test_faults" name="test_stuck_drive[gate_high]">
 <properties><property name="ipri_pk" value="8.4"/></properties><failure message="x">x</failure></testcase>
<testcase classname="tests.test_linear" name="test_matches_reference[isc]"><skipped message="no log"/></testcase>
<testcase classname="tests.test_channel" name="test_full_voltage_from_every_source[5-3-0.319-60]">
 <properties><property name="vout" value="29.891"/></properties><skipped type="pytest.xfail" message="input hold"/></testcase>
<testcase classname="tests.test_channel" name="test_full_voltage_from_every_source[9-3-0.649-36]">
 <properties><property name="vout" value="29.99"/></properties><skipped type="pytest.xfail" message="not listed"/></testcase>
</testsuite></testsuites>"""


@pytest.fixture
def results(tmp_path):
    (tmp_path / "j.xml").write_text(JUNIT)
    return report.read(tmp_path / "j.xml")


def row(results, test, key, *limit, scale=1, cases=1):
    return report.evaluate(report.Row("Case", "what", test, key, *limit, "mV", scale, cases), results)


def test_margin_below_an_upper_limit(results):
    r = row(results, "test_channel.test_load_step", "dev", "<=", .1, scale=1e3)
    assert r.passed and r.result == "88" and r.limit == "≤ 100" and r.margin == "12"


def test_worst_parameter_is_reported(results):
    r = row(results, "test_mid_loop.test_phase_margin", "phase_margin", ">=", 45, cases=2)
    assert r.passed and r.result == "52" and r.margin == "7"


def test_range_limit(results):
    assert row(results, "test_channel.test_load_step", "dev", "in", (.08, .12)).passed
    assert not row(results, "test_channel.test_load_step", "dev", "in", (.09, .12)).passed


def test_result_outside_the_limit_fails(results):
    assert not row(results, "test_channel.test_load_step", "dev", "<=", .08).passed


def test_failed_test_fails_whatever_the_value(results):
    assert not row(results, "test_faults.test_stuck_drive", "ipri_pk", "<=", 10).passed


def test_skipped_or_missing_test_is_not_a_pass(results):
    for test in ("test_linear.test_matches_reference", "test_linear.test_that_does_not_exist"):
        r = row(results, test, "isc", "<=", 10)
        assert not r.passed and r.result == "not run"


def test_same_name_in_two_files_is_kept_apart(results):
    assert row(results, "test_channel.test_load_step", "dev", "<=", .1).passed
    assert not row(results, "test_linear.test_load_step", "dev", "<=", .1).passed


def test_incomplete_run_is_not_a_pass(results):
    r = row(results, "test_mid_loop.test_phase_margin", "phase_margin", ">=", 45, cases=38)
    assert not r.passed and r.result == "not run"


def test_parameter_chosen_by_brackets_ignores_the_others(results):
    assert row(results, "test_mid_loop.test_phase_margin[28-5-max]", "phase_margin", ">=", 50).result == "52"
    assert row(results, "test_mid_loop.test_phase_margin[20-5-max]", "phase_margin", ">=", 50).result == "61.5"


def test_fraction_shown_as_percent(results):
    r = row(results, "test_channel.test_load_step", "dev", "<=", .1, scale=100)
    assert r.result == "8.8" and r.limit == "≤ 10"


def test_every_row_matches_real_tests():
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", report.SELECT, "tests"], cwd=report.ROOT,
                         capture_output=True, text=True).stdout
    names = [line.replace(".py::", ".").removeprefix("tests/") for line in out.splitlines() if "::" in line]
    for r in report.ROWS:
        assert sum(report.matches(r, n) for n in names) == r.cases, r.test


def test_crashed_run_does_not_publish_an_older_one(tmp_path, monkeypatch):
    old = tmp_path / "results.xml"
    old.write_text(JUNIT)
    monkeypatch.setattr(report, "JUNIT", old)
    monkeypatch.setattr(report.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 2))
    with pytest.raises(SystemExit):
        report.run_tests()
    assert not old.exists()


KNOWN = "test_channel.test_full_voltage_from_every_source[5-3-0.319-60]"


def test_known_open_case_shows_its_value_and_reads_open(results):
    assert KNOWN in report.OPEN
    r = row(results, KNOWN, "vout", "in", (29.95, 30.05))
    assert not r.passed and r.open and r.result == "29.89"


def test_expected_failure_not_listed_by_name_is_a_failure(results):
    assert results["test_channel.test_full_voltage_from_every_source[9-3-0.649-36]"][0] == "failed"
    r = row(results, "test_channel.test_full_voltage_from_every_source[9-3-0.649-36]", "vout", "in", (29.95, 30.05))
    assert not r.passed and not r.open


def test_page_marks_the_known_case_open_with_its_note(results):
    text, everything = report.table(results)
    line = next(x for x in text.splitlines() if "5 V, 3 A source" in x)
    assert "29.89 V" in line and line.endswith("| **Open** |")
    assert report.OPEN[KNOWN] in text


def test_each_open_note_is_its_own_paragraph(results):
    second = "test_power_stage.test_efficiency_meets_the_design_limits[20]"
    results[second] = (results[KNOWN][0], {"efficiency": 0.897})
    text, _ = report.table(results)
    notes = [x for x in text.split("\n\n") if x.startswith("**Open**")]
    assert len(notes) == 2 and all("\n" not in x for x in notes)


def test_later_run_replaces_whole_test_files():
    old = {"test_a.x": ("failed", {}), "test_a.renamed": ("failed", {}), "test_b.y": ("passed", {})}
    assert report.merge([old, {"test_a.x": ("passed", {})}]) == {"test_a.x": ("passed", {}), "test_b.y": ("passed", {})}

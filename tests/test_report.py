import pytest

import report

JUNIT = """<testsuites><testsuite>
<testcase classname="tests.test_channel" name="test_load_step">
 <properties><property name="dev" value="0.088"/><property name="t_15mv" value="2e-05"/></properties></testcase>
<testcase classname="tests.test_mid_loop" name="test_phase_margin[20-5-max]">
 <properties><property name="phase_margin" value="61.5"/></properties></testcase>
<testcase classname="tests.test_mid_loop" name="test_phase_margin[28-5-max]">
 <properties><property name="phase_margin" value="52.0"/></properties></testcase>
<testcase classname="tests.test_faults" name="test_stuck_drive[gate_high]">
 <properties><property name="ipri_pk" value="8.4"/></properties><failure message="x">x</failure></testcase>
<testcase classname="tests.test_linear" name="test_matches_ltspice[isc]"><skipped message="no log"/></testcase>
</testsuite></testsuites>"""


@pytest.fixture
def results(tmp_path):
    (tmp_path / "j.xml").write_text(JUNIT)
    return report.read(tmp_path / "j.xml")


def row(results, test, key, *limit, scale=1):
    return report.evaluate(report.Row("Case", "what", test, key, *limit, "mV", scale), results)


def test_margin_below_an_upper_limit(results):
    r = row(results, "test_load_step", "dev", "<=", .1, scale=1e3)
    assert r.passed and r.result == "88" and r.limit == "≤ 100" and r.margin == "12"


def test_worst_parameter_is_reported(results):
    r = row(results, "test_phase_margin", "phase_margin", ">=", 45)
    assert r.passed and r.result == "52" and r.margin == "7"


def test_range_limit(results):
    assert row(results, "test_load_step", "dev", "in", (.08, .12)).passed
    assert not row(results, "test_load_step", "dev", "in", (.09, .12)).passed


def test_result_outside_the_limit_fails(results):
    assert not row(results, "test_load_step", "dev", "<=", .08).passed


def test_failed_test_fails_whatever_the_value(results):
    assert not row(results, "test_stuck_drive", "ipri_pk", "<=", 10).passed


def test_skipped_or_missing_test_is_not_a_pass(results):
    for test in ("test_matches_ltspice", "test_that_does_not_exist"):
        r = row(results, test, "isc", "<=", 10)
        assert not r.passed and r.result == "not run"


def test_every_row_names_a_real_test():
    text = "".join(p.read_text() for p in (report.ROOT / "tests").glob("test_*.py"))
    for r in report.ROWS:
        assert f"def {r.test.split('[')[0]}(" in text, r.test

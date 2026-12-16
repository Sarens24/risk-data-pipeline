"""The orchestrator's failure path, holiday handling, and the report headline rules."""
from datetime import date

import run_pipeline
from src.report import daily_report
from src.report.daily_report import decide_headline
from tests.helpers import AS_OF, scalar


def test_failed_step_gives_failed_run_red_report_and_exit_1(engine, monkeypatch, tmp_path):
    def broken_load(*args):
        raise RuntimeError("vendor timeout")

    monkeypatch.setattr(run_pipeline, "get_engine", lambda: engine)   # use the test database
    monkeypatch.setattr(run_pipeline, "load_prices", broken_load)     # make step 1 fail
    monkeypatch.setattr(daily_report, "REPORT_DIR", tmp_path)         # keep reports out of the project

    assert run_pipeline.run_pipeline(AS_OF) == 1
    assert scalar(engine, "SELECT status FROM dq_runs") == "failed"
    assert scalar(engine, "SELECT failed_step FROM dq_runs") == "load prices"

    html = (tmp_path / f"dq_report_{AS_OF}.html").read_text()
    assert 'class="status red"' in html
    assert "load prices failed" in html


def test_holiday_does_nothing(engine, monkeypatch):
    monkeypatch.setattr(run_pipeline, "get_engine", lambda: engine)
    assert run_pipeline.run_pipeline(date(2026, 11, 26)) == 0       # Thanksgiving
    assert scalar(engine, "SELECT COUNT(*) FROM dq_runs") == 0


def test_headline_is_red_when_no_run():
    status, _ = decide_headline(AS_OF, None, [], [])
    assert status == "red"


def test_headline_is_amber_for_warnings_only():
    run = {"status": "success"}
    active = [{"severity": "warning", "check_name": "stale_price", "entity_key": "GLD"}]
    status, headline = decide_headline(AS_OF, run, active, [])
    assert status == "amber" and "stale price in GLD" in headline


def test_headline_is_green_when_nothing_active():
    status, _ = decide_headline(AS_OF, {"status": "success"}, [], [])
    assert status == "green"
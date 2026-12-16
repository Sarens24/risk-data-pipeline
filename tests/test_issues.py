"""Issue lifecycle: one active issue per problem, and enforced status changes."""
from datetime import date

import pytest

from src.checks.run_checks import run_all_checks
from src.report.resolve import change_status
from src.report.sync_issues import sync_issues
from tests.helpers import AS_OF, new_run, scalar, stage_position

NEXT_DAY = date(2026, 12, 7)


def run_day(engine, as_of):
    stage_position(engine, "OMS", "GROWTH", "APPL", 100, as_of)   # unmapped every day
    run_id = new_run(engine, as_of)
    run_all_checks(engine, as_of, run_id)
    return sync_issues(engine, run_id)


def test_repeated_exception_updates_one_issue(engine):
    run_day(engine, AS_OF)
    run_day(engine, NEXT_DAY)
    issue = "unmapped_identifier|GROWTH|APPL"
    assert scalar(engine, "SELECT COUNT(*) FROM dq_issues WHERE issue_key = :k", k=issue) == 1
    assert scalar(engine, "SELECT times_seen FROM dq_issues WHERE issue_key = :k", k=issue) == 2
    assert scalar(engine, "SELECT COUNT(*) FROM dq_issue_history") == \
        scalar(engine, "SELECT COUNT(*) FROM dq_issues")          # one 'open' row per issue


def test_resolve_requires_a_note(engine):
    run_day(engine, AS_OF)
    with pytest.raises(ValueError, match="requires --note"):
        change_status(engine, 1, "accepted", "seth", None)


def test_closed_issue_cannot_change_and_history_is_written(engine):
    run_day(engine, AS_OF)
    assert change_status(engine, 1, "accepted", "seth", "known issue") == "open"
    with pytest.raises(ValueError, match="closed"):
        change_status(engine, 1, "resolved", "seth", "x")
    assert scalar(engine, "SELECT status FROM dq_issues WHERE issue_id = 1") == "accepted"
    assert scalar(engine, "SELECT COUNT(*) FROM dq_issue_history WHERE issue_id = 1") == 2
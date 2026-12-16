"""Promotion moves only trusted rows into the clean tables, and is safe to repeat."""
from src.checks.promote import promote
from src.checks.run_checks import run_all_checks
from src.report.sync_issues import sync_issues
from tests.helpers import (AS_OF, add_fx, add_history, new_run, scalar, stage_position,
                           stage_position_both, stage_price)
from tests.test_checks import NORMAL_HISTORY


def setup_day(engine):
    """AAPL has a reconciliation error; MSFT has only a large-move warning."""
    add_fx(engine, "USD", 1.0)
    add_history(engine, "MSFT", NORMAL_HISTORY)
    stage_price(engine, "AAPL", 190)
    stage_price(engine, "MSFT", 1000)                          # warning: large move
    stage_position(engine, "OMS", "GROWTH", "AAPL", 100)
    stage_position(engine, "CUSTODIAN", "GROWTH", "AAPL", 90)  # error: mismatch
    stage_position_both(engine, "GROWTH", "MSFT", 40)


def check_and_promote(engine):
    run_id = new_run(engine)
    run_all_checks(engine, AS_OF, run_id)
    sync_issues(engine, run_id)
    return promote(engine, AS_OF, run_id)


def test_error_blocks_position_but_warning_does_not(engine):
    setup_day(engine)
    check_and_promote(engine)

    promoted = scalar(engine, "SELECT string_agg(s.ticker, ',' ORDER BY s.ticker) "
                              "FROM positions p JOIN security_master s USING (security_id)")
    assert promoted == "MSFT"
    # The AAPL position error does not block AAPL's price, which has no error of its own
    assert scalar(engine, "SELECT COUNT(*) FROM market_prices WHERE price_date = :d", d=AS_OF) == 2


def test_running_twice_gives_identical_results(engine):
    setup_day(engine)
    first = check_and_promote(engine)
    issues_first = scalar(engine, "SELECT SUM(times_seen) FROM dq_issues")

    second = check_and_promote(engine)        # a second run for the same date
    issues_second = scalar(engine, "SELECT SUM(times_seen) FROM dq_issues")

    assert first == second == (2, 1)
    assert issues_first == issues_second       # same-date re-run does not count twice
    assert scalar(engine, "SELECT COUNT(*) FROM positions") == 1
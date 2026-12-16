"""Run the full risk data pipeline for one business date.

Usage (from the project root):
    python run_pipeline.py                    # previous NYSE trading day (for the 7 a.m. schedule)
    python run_pipeline.py --date 2026-12-11  # a specific business date
    python run_pipeline.py --simulate-positions   # also create that day's position files first

--simulate-positions stands in for the OMS and custodian delivering their files.
A real pipeline would never generate its own input; this project has to.

Steps, in order: load prices, load FX, load positions, run checks, sync issues,
promote. The run is recorded in dq_runs before anything loads, and a report is
ALWAYS built at the end, even after a failure, so a bad morning never looks
like a quiet success.

Exit codes: 0 = success or not a trading day; 1 = the pipeline failed.
"""
import argparse
import logging
import time
from datetime import date

from src.checks.promote import promote
from src.checks.run_checks import run_all_checks
from src.db import get_engine
from src.ingest.fx import load_fx
from src.ingest.generate_positions import generate_position_files
from src.ingest.positions import load_positions
from src.ingest.prices import load_prices
from src.logging_setup import setup_logging
from src.report.daily_report import build_report
from src.report.sync_issues import sync_issues
from src.runs import finish_run, start_run
from src.trading_calendar import is_trading_day, previous_trading_day

log = logging.getLogger("pipeline")


def run_step(name: str, func, *args):
    """Run one step, logging its start, result and duration. Exceptions propagate."""
    log.info("START  %s", name)
    started = time.perf_counter()
    result = func(*args)
    log.info("DONE   %s in %.1fs -> %s", name, time.perf_counter() - started, result)
    return result


def run_pipeline(as_of: date, simulate_positions: bool = False) -> int:
    """Run every step for one business date. Return the process exit code."""
    if not is_trading_day(as_of):
        log.info("%s is not an NYSE trading day; nothing to do", as_of)
        return 0

    try:
        engine = get_engine()
        run_id = start_run(engine, as_of)
    except Exception:
        # The database is unreachable, so there is no run to record and no report
        # to build. Monitoring must notice that no report appeared (see Step 9).
        log.exception("Could not start a run for %s: is the database up?", as_of)
        return 1

    log.info("Run %d started for %s", run_id, as_of)
    steps = []
    if simulate_positions:
        steps.append(("generate position files", generate_position_files, as_of))
    steps += [
        ("load prices", load_prices, engine, as_of, as_of),
        ("load FX", load_fx, engine, as_of, as_of),
        ("load positions", load_positions, engine, as_of),
        ("run checks", run_all_checks, engine, as_of, run_id),
        ("sync issues", sync_issues, engine, run_id),
        ("promote", promote, engine, as_of, run_id),
    ]

    status, failed_step, error_message = "failed", None, None
    current = None
    try:
        for name, func, *args in steps:
            current = name
            run_step(name, func, *args)
        status = "success"
    except Exception as exc:
        failed_step = current
        error_message = f"{type(exc).__name__}: {exc}"[:500]
        log.exception("Step '%s' failed for %s", current, as_of)
    finally:
        # Always close the run and always build a report, whatever happened above.
        try:
            finish_run(engine, run_id, status, failed_step, error_message)
            log.info("Run %d finished: %s", run_id, status.upper())
        except Exception:
            log.exception("Could not record the end of run %d", run_id)
        try:
            build_report(engine, as_of)
        except Exception:
            log.exception("Could not build the report for %s", as_of)
            status = "failed"

    return 0 if status == "success" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the risk data pipeline for one date.")
    parser.add_argument("--date", type=date.fromisoformat,
                        help="business date (default: previous NYSE trading day)")
    parser.add_argument("--simulate-positions", action="store_true",
                        help="generate clean OMS and custodian files for the date first")
    args = parser.parse_args()

    as_of = args.date or previous_trading_day(date.today())
    setup_logging(as_of)
    log.info("Pipeline starting for business date %s", as_of)
    return run_pipeline(as_of, simulate_positions=args.simulate_positions)


if __name__ == "__main__":
    raise SystemExit(main())
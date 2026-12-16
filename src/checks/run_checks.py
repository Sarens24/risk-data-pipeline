"""Run every registered check for one business date and log results to dq_exceptions.

Library use (from the orchestrator or tests):
    run_all_checks(engine, as_of, run_id) -> {check_name: exceptions found}

Command line (creates its own run, for running checks on their own):
    python -m src.checks.run_checks --date 2026-12-07
"""
import argparse
import logging
from datetime import date

from sqlalchemy import text

# Importing these modules runs their register(...) calls
import src.checks.accuracy  # noqa: F401
import src.checks.completeness  # noqa: F401
import src.checks.consistency  # noqa: F401
import src.checks.timeliness  # noqa: F401
import src.checks.uniqueness  # noqa: F401
import src.checks.validity  # noqa: F401
from src.checks.base import REGISTRY
from src.config import load_settings
from src.db import get_engine
from src.logging_setup import setup_logging
from src.report.sync_issues import sync_issues
from src.runs import finish_run, start_run

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

WRAPPER = """
    INSERT INTO dq_exceptions
        (run_id, as_of_date, check_name, dimension, severity, entity_key, detail)
    SELECT :run_id, :as_of_date, :check_name, :dimension, :severity, q.entity_key, q.detail
    FROM ( {check_sql} ) AS q
"""


def run_all_checks(engine, as_of: date, run_id: int) -> dict[str, int]:
    """Run every registered check for an existing run. Return {check_name: exceptions found}."""
    thresholds = load_settings()["thresholds"]
    results = {}
    with engine.begin() as conn:
        for check in REGISTRY:
            sql = WRAPPER.format(check_sql=check.sql)
            params = {
                "run_id": run_id,
                "as_of_date": as_of,
                "check_name": check.name,
                "dimension": check.dimension,
                "severity": check.severity,
                **thresholds,
            }
            params = {k: v for k, v in params.items() if f":{k}" in sql}
            results[check.name] = conn.execute(text(sql), params).rowcount
            log.info("Check %-22s %s/%s: %d exception(s)",
                     check.name, check.dimension, check.severity, results[check.name])
    log.info("Run %d: %d checks, %d exceptions in total",
             run_id, len(results), sum(results.values()))
    return results


def main() -> None:
    """Thin wrapper: create a run, check, sync issues, close the run, print a summary."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    setup_logging(args.date)
    engine = get_engine()
    run_id = start_run(engine, args.date)
    results = run_all_checks(engine, args.date, run_id)
    touched, new = sync_issues(engine, run_id)
    finish_run(engine, run_id, "success")

    print(f"Run {run_id} for {args.date}")
    for name, n in results.items():
        print(f"  {name:<24} {n}")
    print(f"  {'TOTAL':<24} {sum(results.values())}")
    print(f"Issues: {new} new, {touched - new} updated")


if __name__ == "__main__":
    main()
"""Create and close pipeline runs in dq_runs.

The orchestrator (run_pipeline.py) owns the run: it calls start_run before
loading anything, so a run is recorded even if a load fails.
"""
from datetime import date

from sqlalchemy import text


def start_run(engine, as_of: date) -> int:
    """Insert a dq_runs row (status 'running') and return its run_id."""
    with engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO dq_runs (as_of_date) VALUES (:d) RETURNING run_id"),
            {"d": as_of},
        ).scalar_one()


def finish_run(engine, run_id: int, status: str,
               failed_step: str | None = None, error_message: str | None = None) -> None:
    """Record the finish time and final status; for a failure, which step and why."""
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE dq_runs SET finished_at = now(), status = :s, "
                 "failed_step = :step, error_message = :err WHERE run_id = :r"),
            {"s": status, "step": failed_step, "err": error_message, "r": run_id},
        )
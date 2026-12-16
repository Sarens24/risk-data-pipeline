"""Turn a run's exceptions into tracked issues (one active issue per problem)."""
import logging

from sqlalchemy import text

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

SYNC_SQL = """
    INSERT INTO dq_issues (issue_key, check_name, dimension, severity, entity_key,
                           first_seen, last_seen)
    SELECT DISTINCT check_name || '|' || entity_key, check_name, dimension, severity,
           entity_key, as_of_date, as_of_date
    FROM dq_exceptions
    WHERE run_id = :run_id
    ON CONFLICT (issue_key) WHERE status IN ('open', 'investigating')
    DO UPDATE SET last_seen  = EXCLUDED.last_seen,
                  times_seen = dq_issues.times_seen + 1,
                  updated_at = now()
    WHERE dq_issues.last_seen < EXCLUDED.last_seen   -- re-running a date doesn't count twice
"""

# Every issue gets an 'open' history row the first time it appears
HISTORY_SQL = """
    INSERT INTO dq_issue_history (issue_id, old_status, new_status, changed_by)
    SELECT i.issue_id, NULL, 'open', 'pipeline'
    FROM dq_issues i
    WHERE NOT EXISTS (SELECT 1 FROM dq_issue_history h WHERE h.issue_id = i.issue_id)
"""


def sync_issues(engine, run_id: int) -> tuple[int, int]:
    """Create or update issues from one run. Return (issues touched, new issues)."""
    with engine.begin() as conn:
        touched = conn.execute(text(SYNC_SQL), {"run_id": run_id}).rowcount
        new = conn.execute(text(HISTORY_SQL)).rowcount
    log.info("Run %d: issues synced, %d new and %d updated", run_id, new, touched - new)
    return touched, new
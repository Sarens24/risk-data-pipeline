"""Change an issue's status and record the change in dq_issue_history.

Usage (from the project root):
    python -m src.report.resolve 42 --status investigating --by seth
    python -m src.report.resolve 42 --status accepted --by seth --note "Market holiday"
"""
import argparse
import logging
from datetime import date

from sqlalchemy import text

from src.db import get_engine
from src.logging_setup import setup_logging

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

ALLOWED = {
    "open": {"investigating", "resolved", "accepted"},
    "investigating": {"resolved", "accepted"},
    "resolved": set(),
    "accepted": set(),
}
NEEDS_NOTE = {"resolved", "accepted"}


def change_status(engine, issue_id: int, new_status: str, by: str, note: str | None) -> str:
    """Apply one status change. Return the old status. Raise ValueError if not allowed."""
    if new_status in NEEDS_NOTE and not note:
        raise ValueError(f"'{new_status}' requires --note explaining why")
    with engine.begin() as conn:   # update and history row succeed or fail together
        row = conn.execute(
            text("SELECT status FROM dq_issues WHERE issue_id = :i FOR UPDATE"),
            {"i": issue_id},
        ).one_or_none()
        if row is None:
            raise ValueError(f"Issue {issue_id} does not exist")
        old = row.status
        if new_status not in ALLOWED[old]:
            allowed = ", ".join(sorted(ALLOWED[old])) or "nothing (it is closed)"
            raise ValueError(f"Issue {issue_id} is '{old}'; it can change to: {allowed}")
        conn.execute(
            text("UPDATE dq_issues SET status = :s, owner = :by, "
                 "resolution_note = COALESCE(:note, resolution_note), updated_at = now() "
                 "WHERE issue_id = :i"),
            {"s": new_status, "by": by, "note": note, "i": issue_id},
        )
        conn.execute(
            text("INSERT INTO dq_issue_history (issue_id, old_status, new_status, changed_by, note) "
                 "VALUES (:i, :old, :new, :by, :note)"),
            {"i": issue_id, "old": old, "new": new_status, "by": by, "note": note},
        )
    log.info("Issue %d: %s -> %s by %s%s", issue_id, old, new_status, by,
             f" ({note})" if note else "")
    return old


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("issue_id", type=int)
    parser.add_argument("--status", required=True,
                        choices=["investigating", "resolved", "accepted"])
    parser.add_argument("--by", required=True, help="who is making the change")
    parser.add_argument("--note", help="required for resolved and accepted")
    args = parser.parse_args()
    setup_logging(date.today())
    try:
        change_status(get_engine(), args.issue_id, args.status, args.by, args.note)
    except ValueError as e:
        log.warning("Issue %d not changed: %s", args.issue_id, e)
        raise SystemExit(f"Not changed: {e}")


if __name__ == "__main__":
    main()
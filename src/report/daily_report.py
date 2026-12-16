"""Build the daily data-quality report for one business date.

Usage (from the project root):
    python -m src.report.daily_report --date 2026-12-07

Runs the queries in sql/report/, decides a red / amber / green headline,
renders templates/daily_report.html and saves reports/dq_report_<date>.html.
"""
import argparse
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import text

from src.config import ROOT
from src.db import get_engine
from src.logging_setup import setup_logging

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

QUERY_DIR = ROOT / "sql" / "report"
TEMPLATE_DIR = ROOT / "templates"
REPORT_DIR = ROOT / "reports"


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def run_query(conn, filename: str, as_of: date) -> list[dict]:
    """Run one file from sql/report/ and return its rows as dictionaries."""
    sql = (QUERY_DIR / filename).read_text()
    result = conn.execute(text(sql), {"as_of_date": as_of})
    return [dict(row._mapping) for row in result]


def load_report_data(engine, as_of: date) -> dict:
    """Run all eight report queries in one connection."""
    with engine.connect() as conn:
        run_rows = run_query(conn, "run_status.sql", as_of)
        coverage_rows = run_query(conn, "coverage.sql", as_of)
        return {
            "run": run_rows[0] if run_rows else None,
            "active": run_query(conn, "active_issues_today.sql", as_of),
            "portfolios": run_query(conn, "affected_portfolios.sql", as_of),
            "counts": run_query(conn, "counts_vs_prior_day.sql", as_of),
            "new_issues": run_query(conn, "new_today.sql", as_of),
            "aging": run_query(conn, "aging.sql", as_of),
            "cleared": run_query(conn, "cleared_awaiting_confirmation.sql", as_of),
            "coverage": coverage_rows[0] if coverage_rows else None,
        }


# ---------------------------------------------------------------------------
# Headline
# ---------------------------------------------------------------------------

def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def decide_headline(as_of: date, run: dict | None, active: list[dict],
                    portfolios: list[dict]) -> tuple[str, str]:
    """Return (status, headline) where status is 'red', 'amber' or 'green'."""
    # A missing or unfinished run is always red: we can't vouch for anything.
    if run is None:
        return "red", (f"Red: no pipeline run found for {as_of}. "
                       f"Do not use risk numbers for this date.")
    if run["status"] != "success":
        if run.get("failed_step"):
            at = run["finished_at"].strftime("%H:%M") if run.get("finished_at") else "?"
            why = f" ({run['error_message']})" if run.get("error_message") else ""
            return "red", (f"Red: {run['failed_step']} failed at {at}{why}. "
                           f"No checks ran or the run is incomplete; do not use risk numbers for {as_of}.")
        return "red", (f"Red: the pipeline run for {as_of} is '{run['status']}'. "
                       f"Do not use risk numbers for this date.")

    errors = [i for i in active if i["severity"] == "error"]
    warnings = [i for i in active if i["severity"] == "warning"]

    if errors:
        affected = [p["portfolio"] for p in portfolios if p["errors"] > 0]
        names = ", ".join(affected) if affected else "unknown portfolios"
        verb = "affects" if len(errors) == 1 else "affect"
        return "red", (f"Red: {plural(len(errors), 'open error')} {verb} {names}. "
                       f"Do not use risk numbers for {names} until resolved.")

    if warnings:
        examples = ", ".join(
            f"{w['check_name'].replace('_', ' ')} in {w['entity_key']}" for w in warnings[:3]
        )
        more = f" and {len(warnings) - 3} more" if len(warnings) > 3 else ""
        return "amber", (f"Amber: {plural(len(warnings), 'warning')} ({examples}{more}). "
                         f"Numbers usable; review the warnings below.")

    return "green", f"Green: all checks passed for {as_of}."


# ---------------------------------------------------------------------------
# Formatting helpers used by the template
# ---------------------------------------------------------------------------

def fmt_number(value) -> str:
    """1979.000000 -> '1,979'; 0.018600 -> '0.0186'; None -> '—'."""
    if value is None:
        return "—"
    if isinstance(value, (Decimal, float)):
        d = Decimal(str(value)).normalize()
        if d == d.to_integral_value():
            return f"{int(d):,}"
        return f"{d:,f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def fmt_time(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else "—"


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build_report(engine, as_of: date) -> Path:
    """Build the report for one date and return the path of the saved HTML file."""
    data = load_report_data(engine, as_of)
    status, headline = decide_headline(as_of, data["run"], data["active"], data["portfolios"])

    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html"]),   # escapes <, > and & in data
    )
    env.filters["num"] = fmt_number
    env.filters["time"] = fmt_time
    template = env.get_template("daily_report.html")

    html = template.render(as_of_date=as_of, status=status, headline=headline, **data)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"dq_report_{as_of}.html"
    path.write_text(html, encoding="utf-8")
    log.info("Report for %s is %s: %s", as_of, status.upper(), headline)
    log.info("Report written to %s", path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    setup_logging(args.date)
    build_report(get_engine(), args.date)


if __name__ == "__main__":
    main()
"""Copy rows with no error exceptions from staging into the clean tables.

Library use:   promote(engine, as_of, run_id) -> (prices, positions)
Command line:  python -m src.checks.promote --date 2026-12-07   (uses the latest run)
"""
import argparse
import logging
from datetime import date

from sqlalchemy import text

from src.db import get_engine
from src.logging_setup import setup_logging

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

PROMOTE_PRICES = """
    INSERT INTO market_prices (security_id, price_date, close_price, source)
    SELECT s.security_id, ps.price_date, ps.close_price, ps.source
    FROM prices_staging ps
    JOIN security_master s ON s.ticker = ps.ticker
    WHERE ps.price_date = :as_of_date
      AND NOT EXISTS (
          SELECT 1 FROM dq_exceptions e
          WHERE e.run_id = :run_id
            AND e.severity = 'error'
            AND e.entity_key = ps.ticker)
"""

PROMOTE_POSITIONS = """
    INSERT INTO positions (as_of_date, portfolio, security_id, quantity, run_id)
    SELECT p.as_of_date, p.portfolio, s.security_id, p.quantity, :run_id
    FROM positions_staging p
    JOIN security_master s ON s.ticker = p.identifier
    WHERE p.as_of_date = :as_of_date
      AND p.source_system = 'OMS'
      AND NOT EXISTS (
          SELECT 1 FROM dq_exceptions e
          WHERE e.run_id = :run_id
            AND e.severity = 'error'
            AND e.entity_key IN (p.portfolio || '|' || p.identifier,   -- the position itself
                                 p.identifier,                          -- its price
                                 'FX|' || s.currency))                  -- its FX rate
"""


def promote(engine, as_of: date, run_id: int) -> tuple[int, int]:
    """Replace the date's clean rows with the error-free staged rows. Return (prices, positions)."""
    params = {"as_of_date": as_of, "run_id": run_id}
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM market_prices WHERE price_date = :as_of_date"), params)
        conn.execute(text("DELETE FROM positions WHERE as_of_date = :as_of_date"), params)
        n_prices = conn.execute(text(PROMOTE_PRICES), params).rowcount
        n_positions = conn.execute(text(PROMOTE_POSITIONS), params).rowcount
    log.info("Run %d: promoted %d prices and %d positions for %s",
             run_id, n_prices, n_positions, as_of)
    return n_prices, n_positions


def latest_run_id(engine, as_of: date) -> int:
    with engine.connect() as conn:
        run_id = conn.execute(
            text("SELECT MAX(run_id) FROM dq_runs WHERE as_of_date = :d"), {"d": as_of}
        ).scalar_one()
    if run_id is None:
        log.error("Refusing to promote %s: no checks have run for that date", as_of)
        raise RuntimeError(f"No checks have run for {as_of}. Run run_checks first.")
    return run_id


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    setup_logging(args.date)
    engine = get_engine()
    run_id = latest_run_id(engine, args.date)
    promote(engine, args.date, run_id)


if __name__ == "__main__":
    main()
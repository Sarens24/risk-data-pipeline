"""Completeness checks: is anything missing?"""
from src.checks.base import Check, register

register(Check(
    name="missing_price",
    dimension="completeness",
    severity="error",
    sql="""
        WITH held AS (
            SELECT DISTINCT s.ticker
            FROM positions_staging p
            JOIN security_master s ON s.ticker = p.identifier
            WHERE p.as_of_date = :as_of_date
              AND p.source_system = 'OMS'
        )
        SELECT h.ticker                                           AS entity_key,
               jsonb_build_object('reason', 'no staged price')    AS detail
        FROM held h
        LEFT JOIN prices_staging ps
               ON ps.ticker = h.ticker
              AND ps.price_date = :as_of_date
        WHERE ps.ticker IS NULL
    """,
))

register(Check(
    name="missing_fx_rate",
    dimension="completeness",
    severity="error",
    sql="""
        WITH held AS (
            SELECT s.currency, COUNT(*) AS positions
            FROM positions_staging p
            JOIN security_master s ON s.ticker = p.identifier
            WHERE p.as_of_date = :as_of_date
              AND p.source_system = 'OMS'
            GROUP BY s.currency
        )
        SELECT 'FX|' || h.currency                                AS entity_key,
               jsonb_build_object('currency', h.currency,
                                  'positions_affected', h.positions) AS detail
        FROM held h
        LEFT JOIN fx_rates f
               ON f.currency = h.currency
              AND f.rate_date = :as_of_date
        WHERE f.currency IS NULL
    """,
))
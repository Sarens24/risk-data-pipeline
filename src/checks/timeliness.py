"""Timeliness checks: is the data current?"""
from src.checks.base import Check, register

register(Check(
    name="stale_price",
    dimension="timeliness",
    severity="warning",
    sql="""
        WITH today AS (
            SELECT s.security_id, s.ticker, ps.close_price
            FROM prices_staging ps
            JOIN security_master s ON s.ticker = ps.ticker
            WHERE ps.price_date = :as_of_date
              AND ps.close_price > 0
        ),
        recent AS (
            SELECT security_id, close_price,
                   ROW_NUMBER() OVER (PARTITION BY security_id
                                      ORDER BY price_date DESC) AS rn
            FROM market_prices
            WHERE price_date < :as_of_date
        )
        SELECT t.ticker                                           AS entity_key,
               jsonb_build_object('price', t.close_price,
                                  'unchanged_days', :stale_days)  AS detail
        FROM today t
        JOIN recent r
          ON r.security_id = t.security_id
         AND r.rn < :stale_days
        GROUP BY t.ticker, t.close_price
        HAVING COUNT(*) FILTER (WHERE r.close_price = t.close_price) = :stale_days - 1
    """,
))
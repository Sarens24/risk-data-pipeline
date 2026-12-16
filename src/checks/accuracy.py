"""Accuracy checks: does the data look true?"""
from src.checks.base import Check, register

register(Check(
    name="large_price_move",
    dimension="accuracy",
    severity="warning",
    sql="""
        WITH returns AS (
            SELECT security_id, price_date,
                   close_price / LAG(close_price) OVER (PARTITION BY security_id
                                                        ORDER BY price_date) - 1 AS ret
            FROM market_prices
            WHERE price_date < :as_of_date
        ),
        recent AS (
            SELECT security_id, ret,
                   ROW_NUMBER() OVER (PARTITION BY security_id
                                      ORDER BY price_date DESC) AS rn
            FROM returns
            WHERE ret IS NOT NULL
        ),
        vol AS (
            SELECT security_id, STDDEV_SAMP(ret) AS sigma
            FROM recent
            WHERE rn <= :history_days
            GROUP BY security_id
        ),
        prev AS (
            SELECT DISTINCT ON (security_id) security_id, close_price AS prev_close
            FROM market_prices
            WHERE price_date < :as_of_date
            ORDER BY security_id, price_date DESC
        ),
        today AS (
            SELECT s.security_id, s.ticker,
                   ps.close_price / p.prev_close - 1 AS ret
            FROM prices_staging ps
            JOIN security_master s ON s.ticker = ps.ticker
            JOIN prev p ON p.security_id = s.security_id
            WHERE ps.price_date = :as_of_date
              AND ps.close_price > 0
        )
        SELECT t.ticker                                           AS entity_key,
               jsonb_build_object('return', ROUND(t.ret, 4),
                                  'sigma', ROUND(v.sigma, 4),
                                  'multiple', ROUND(ABS(t.ret) / v.sigma, 1)) AS detail
        FROM today t
        JOIN vol v ON v.security_id = t.security_id
        WHERE v.sigma > 0
          AND ABS(t.ret) > :large_move_sigma * v.sigma
    """,
))
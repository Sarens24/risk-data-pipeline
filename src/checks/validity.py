"""Validity checks: does the data follow the rules?"""
from src.checks.base import Check, register

register(Check(
    name="unmapped_identifier",
    dimension="validity",
    severity="error",
    sql="""
        SELECT DISTINCT
               p.portfolio || '|' || p.identifier                 AS entity_key,
               jsonb_build_object('source', p.source_system,
                                  'identifier', p.identifier)     AS detail
        FROM positions_staging p
        LEFT JOIN security_master s ON s.ticker = p.identifier
        WHERE p.as_of_date = :as_of_date
          AND s.security_id IS NULL
    """,
))

register(Check(
    name="invalid_values",
    dimension="validity",
    severity="error",
    sql="""
        SELECT ticker                                             AS entity_key,
               jsonb_build_object('field', 'close_price',
                                  'value', close_price)           AS detail
        FROM prices_staging
        WHERE price_date = :as_of_date
          AND (close_price IS NULL OR close_price <= 0)

        UNION ALL

        SELECT portfolio || '|' || identifier,
               jsonb_build_object('field', 'quantity',
                                  'value', quantity,
                                  'source', source_system)
        FROM positions_staging
        WHERE as_of_date = :as_of_date
          AND (quantity IS NULL OR quantity <= 0)
    """,
))
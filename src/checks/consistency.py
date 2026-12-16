"""Consistency checks: do the two sources agree?"""
from src.checks.base import Check, register

register(Check(
    name="source_reconciliation",
    dimension="consistency",
    severity="error",
    sql="""
        WITH oms AS (
            SELECT portfolio, identifier, SUM(quantity) AS qty
            FROM positions_staging
            WHERE as_of_date = :as_of_date AND source_system = 'OMS'
            GROUP BY portfolio, identifier
        ),
        cust AS (
            SELECT portfolio, identifier, SUM(quantity) AS qty
            FROM positions_staging
            WHERE as_of_date = :as_of_date AND source_system = 'CUSTODIAN'
            GROUP BY portfolio, identifier
        )
        SELECT COALESCE(o.portfolio, c.portfolio) || '|' ||
               COALESCE(o.identifier, c.identifier)               AS entity_key,
               jsonb_build_object(
                   'break_type', CASE
                                   WHEN c.identifier IS NULL THEN 'only_in_oms'
                                   WHEN o.identifier IS NULL THEN 'only_at_custodian'
                                   ELSE 'quantity_mismatch'
                                 END,
                   'oms_qty', o.qty,
                   'custodian_qty', c.qty,
                   'difference', o.qty - c.qty)                   AS detail
        FROM oms o
        FULL OUTER JOIN cust c
               ON o.portfolio = c.portfolio
              AND o.identifier = c.identifier
        WHERE o.identifier IS NULL
           OR c.identifier IS NULL
           OR ABS(o.qty - c.qty) > :recon_tolerance_shares
    """,
))
"""Uniqueness checks: is anything duplicated?"""
from src.checks.base import Check, register

register(Check(
    name="duplicate_position",
    dimension="uniqueness",
    severity="error",
    sql="""
        SELECT portfolio || '|' || identifier            AS entity_key,
               jsonb_build_object('source', source_system,
                                  'copies', COUNT(*))     AS detail
        FROM positions_staging
        WHERE as_of_date = :as_of_date
        GROUP BY source_system, portfolio, identifier
        HAVING COUNT(*) > 1
    """,
))
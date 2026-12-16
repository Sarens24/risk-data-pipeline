-- 8. Coverage for the business date, as counts and percentages.
--   promoted:   clean positions / distinct OMS positions staged
--   priced:     held securities with a clean price / held securities
--   reconciled: OMS positions with no reconciliation exception / OMS positions
WITH latest_run AS (
    SELECT MAX(run_id) AS run_id FROM dq_runs WHERE as_of_date = :as_of_date
),
oms AS (
    SELECT DISTINCT portfolio, identifier
    FROM positions_staging
    WHERE as_of_date = :as_of_date
      AND source_system = 'OMS'
),
held AS (
    SELECT DISTINCT s.security_id
    FROM oms o
    JOIN security_master s ON s.ticker = o.identifier
),
counts AS (
    SELECT
        (SELECT COUNT(*) FROM oms)                                        AS oms_positions,
        (SELECT COUNT(*) FROM positions WHERE as_of_date = :as_of_date)   AS promoted,
        (SELECT COUNT(*) FROM held)                                       AS held_securities,
        (SELECT COUNT(*) FROM held h
           JOIN market_prices m
             ON m.security_id = h.security_id
            AND m.price_date = :as_of_date)                               AS priced,
        (SELECT COUNT(*) FROM oms o
          WHERE NOT EXISTS (
              SELECT 1 FROM dq_exceptions e
              WHERE e.run_id = (SELECT run_id FROM latest_run)
                AND e.check_name = 'source_reconciliation'
                AND e.entity_key = o.portfolio || '|' || o.identifier))   AS reconciled
)
SELECT oms_positions,
       promoted,
       ROUND(100.0 * promoted   / NULLIF(oms_positions, 0), 1)   AS promoted_pct,
       held_securities,
       priced,
       ROUND(100.0 * priced     / NULLIF(held_securities, 0), 1) AS priced_pct,
       reconciled,
       ROUND(100.0 * reconciled / NULLIF(oms_positions, 0), 1)   AS reconciled_pct
FROM counts;

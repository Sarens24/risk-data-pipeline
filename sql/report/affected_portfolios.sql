-- 3. Affected portfolios: turn each active issue's entity_key into the
-- portfolio(s) it affects, then count errors and warnings per portfolio.
--   Position keys  'GROWTH|NVDA' -> the part before the '|'
--   Ticker keys    'JPM'         -> every portfolio holding that ticker (OMS)
--   FX keys        'FX|GBP'      -> every portfolio holding a GBP security
WITH active AS (
    SELECT issue_id, severity, entity_key
    FROM dq_issues
    WHERE status IN ('open', 'investigating')
      AND last_seen = :as_of_date
),
held AS (
    SELECT DISTINCT p.portfolio, p.identifier, s.currency
    FROM positions_staging p
    LEFT JOIN security_master s ON s.ticker = p.identifier
    WHERE p.as_of_date = :as_of_date
      AND p.source_system = 'OMS'
),
issue_portfolios AS (
    -- position keys
    SELECT a.issue_id, a.severity, split_part(a.entity_key, '|', 1) AS portfolio
    FROM active a
    WHERE a.entity_key NOT LIKE 'FX|%'
      AND position('|' IN a.entity_key) > 0

    UNION

    -- ticker keys
    SELECT a.issue_id, a.severity, h.portfolio
    FROM active a
    JOIN held h ON h.identifier = a.entity_key
    WHERE position('|' IN a.entity_key) = 0

    UNION

    -- FX keys
    SELECT a.issue_id, a.severity, h.portfolio
    FROM active a
    JOIN held h ON 'FX|' || h.currency = a.entity_key
)
SELECT portfolio,
       COUNT(*) FILTER (WHERE severity = 'error')   AS errors,
       COUNT(*) FILTER (WHERE severity = 'warning') AS warnings,
       array_agg(issue_id ORDER BY issue_id)        AS issue_ids
FROM issue_portfolios
GROUP BY portfolio
ORDER BY errors DESC, warnings DESC, portfolio;

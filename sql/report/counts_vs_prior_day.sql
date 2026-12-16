-- 4. Exception counts by dimension and severity: today's latest run vs.
-- the latest run of the previous business date that has a run.
-- All six dimensions are listed, so a dimension with no problems shows zeros.
WITH today_run AS (
    SELECT MAX(run_id) AS run_id
    FROM dq_runs
    WHERE as_of_date = :as_of_date
),
prior_run AS (
    SELECT MAX(run_id) AS run_id
    FROM dq_runs
    WHERE as_of_date = (SELECT MAX(as_of_date) FROM dq_runs WHERE as_of_date < :as_of_date)
),
dimensions AS (
    SELECT unnest(ARRAY['completeness', 'timeliness', 'uniqueness',
                        'validity', 'consistency', 'accuracy']) AS dimension
)
SELECT d.dimension,
       COUNT(*) FILTER (WHERE e.run_id = (SELECT run_id FROM today_run) AND e.severity = 'error')   AS errors_today,
       COUNT(*) FILTER (WHERE e.run_id = (SELECT run_id FROM today_run) AND e.severity = 'warning') AS warnings_today,
       COUNT(*) FILTER (WHERE e.run_id = (SELECT run_id FROM prior_run) AND e.severity = 'error')   AS errors_prior,
       COUNT(*) FILTER (WHERE e.run_id = (SELECT run_id FROM prior_run) AND e.severity = 'warning') AS warnings_prior
FROM dimensions d
LEFT JOIN dq_exceptions e
       ON e.dimension = d.dimension
      AND e.run_id IN (SELECT run_id FROM today_run UNION ALL SELECT run_id FROM prior_run)
GROUP BY d.dimension
ORDER BY d.dimension;

-- 5. New today: active issues first seen on the business date, with the
-- evidence (detail) from today's latest run.
SELECT i.issue_id,
       i.check_name,
       i.severity,
       i.entity_key,
       e.detail
FROM dq_issues i
JOIN dq_exceptions e
  ON e.check_name = i.check_name
 AND e.entity_key = i.entity_key
 AND e.run_id = (SELECT MAX(run_id) FROM dq_runs WHERE as_of_date = :as_of_date)
WHERE i.first_seen = :as_of_date
  AND i.status IN ('open', 'investigating')
ORDER BY CASE i.severity WHEN 'error' THEN 0 ELSE 1 END,
         i.check_name,
         i.entity_key;

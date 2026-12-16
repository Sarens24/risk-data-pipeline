-- 2. Active issues seen today: open or investigating, flagged in today's run.
-- Errors first, then warnings. These decide the headline colour.
SELECT issue_id,
       check_name,
       dimension,
       severity,
       entity_key,
       status,
       first_seen,
       times_seen,
       owner
FROM dq_issues
WHERE status IN ('open', 'investigating')
  AND last_seen = :as_of_date
ORDER BY CASE severity WHEN 'error' THEN 0 ELSE 1 END,
         check_name,
         entity_key;

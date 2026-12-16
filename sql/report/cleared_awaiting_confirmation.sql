-- 7. Cleared today, awaiting confirmation: still open or investigating,
-- but NOT flagged in today's run. Probably fixed; a human should confirm
-- and mark it resolved or accepted.
SELECT issue_id,
       check_name,
       severity,
       entity_key,
       first_seen,
       last_seen,
       COALESCE(owner, '(unassigned)') AS owner
FROM dq_issues
WHERE status IN ('open', 'investigating')
  AND last_seen < :as_of_date
ORDER BY last_seen, issue_id;

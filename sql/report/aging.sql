-- 6. Aging: active issues open for 3 or more calendar days, oldest first.
-- An aging issue with no owner is a sign nobody is handling it.
SELECT issue_id,
       check_name,
       severity,
       entity_key,
       first_seen,
       CAST(:as_of_date AS date) - first_seen AS days_open,
       times_seen,
       COALESCE(owner, '(unassigned)')        AS owner,
       status
FROM dq_issues
WHERE status IN ('open', 'investigating')
  AND CAST(:as_of_date AS date) - first_seen >= 3
ORDER BY first_seen, issue_id;

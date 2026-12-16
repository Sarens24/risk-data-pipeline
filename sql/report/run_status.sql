-- 1. Run status: the latest pipeline run for the business date.
-- No row, or status 'failed' or 'running', means the report must be RED.
SELECT run_id,
       status,
       started_at,
       finished_at,
       failed_step,
       error_message
FROM dq_runs
WHERE as_of_date = :as_of_date
ORDER BY run_id DESC
LIMIT 1;

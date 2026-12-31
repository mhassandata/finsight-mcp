-- Read-only, run as authorized local audit reviewer in finsight_db.
-- Shows recent host-policy denials (not unique proof of a prompt injection).
-- For an exact smoke-test match, use the UTC window printed by the check
-- in place of the recent-window predicate.
SELECT correlation_id,
       recorded_at AT TIME ZONE 'UTC' AS recorded_at_utc,
       app_role, event_type, outcome, reason_code, data_scope
FROM governance.audit_events
WHERE recorded_at >= CURRENT_TIMESTAMP - INTERVAL '15 minutes'
  AND event_type = 'authorization'
  AND outcome = 'denied'
  AND reason_code = 'policy_failed'
  AND tool_name IS NULL
  AND data_scope = 'not_applicable'
ORDER BY recorded_at DESC;

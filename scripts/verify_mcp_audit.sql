-- Run all statements in DBeaver as postgres in finsight_db, immediately
-- after audit_integration_check. Keep other FinSight clients closed.
-- This script is read-only and demonstrates the separate auditor role.
-- The recent window can contain other events; match the printed UTC window.
BEGIN READ ONLY;
SET LOCAL ROLE finsight_auditor;
SET LOCAL TIME ZONE 'UTC';

SELECT current_database() AS database_name,
       current_user AS effective_role,
       current_setting('transaction_read_only') AS read_only;

SELECT recorded_at AS recorded_at_utc, event_id, correlation_id,
       event_type, outcome, reason_code, app_role, data_scope,
       tool_name, duration_ms
FROM governance.audit_events
WHERE recorded_at >= now() - interval '15 minutes'
  AND event_type IN ('authentication', 'session', 'authorization', 'tool_call')
ORDER BY recorded_at, event_id;

-- One group per guarded MCP invocation, showing the correlated lifecycle.
SELECT correlation_id, app_role, tool_name, data_scope,
       count(*) AS event_count,
       array_agg(event_type || ':' || outcome || ':' || reason_code
                 ORDER BY recorded_at, event_id) AS lifecycle,
       min(recorded_at) AS first_event_utc,
       max(recorded_at) AS last_event_utc
FROM governance.audit_events
WHERE recorded_at >= now() - interval '15 minutes'
  AND tool_name IS NOT NULL
GROUP BY correlation_id, app_role, tool_name, data_scope
ORDER BY min(recorded_at);

COMMIT;

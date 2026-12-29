-- Run as postgres in finsight_db. No mutation, no password, no secrets.
-- To exactly compare historical output, use the two UTC endpoints from the
-- Python report in the WHERE predicates below instead of transaction_timestamp().
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';

SELECT r.rolname,t.ledger,
       has_schema_privilege(r.rolname,'governance','USAGE') AS governance_usage,
       has_any_column_privilege(r.rolname,t.ledger,'SELECT') AS can_read,
       has_any_column_privilege(r.rolname,t.ledger,'INSERT') AS can_insert,
       has_table_privilege(r.rolname,t.ledger,'UPDATE,DELETE,TRUNCATE')
         OR has_any_column_privilege(r.rolname,t.ledger,'UPDATE') AS can_modify,
       has_schema_privilege(r.rolname,'lending','USAGE') AS lending_usage
FROM pg_roles r
CROSS JOIN (VALUES ('governance.audit_events'),('governance.admin_audit_events')) t(ledger)
WHERE r.rolname IN ('finsight_audit_reporter','finsight_audit_writer','finsight_auditor','finsight_reader','finsight_nano_reader')
ORDER BY r.rolname,t.ledger;

-- Auditor-role simulation is independent readback, not a direct login test.
SET LOCAL ROLE finsight_audit_reporter;
SELECT current_user AS effective_role, current_setting('transaction_read_only') AS read_only,
       transaction_timestamp()-interval '24 hours' AS window_start_utc,
       transaction_timestamp() AS window_end_utc;

SELECT 'mcp' AS ledger,count(*) AS events
FROM governance.audit_events
WHERE recorded_at >= transaction_timestamp()-interval '24 hours'
  AND recorded_at <= transaction_timestamp()
UNION ALL
SELECT 'administrative',count(*)
FROM governance.admin_audit_events
WHERE recorded_at >= transaction_timestamp()-interval '24 hours'
  AND recorded_at <= transaction_timestamp();

SELECT outcome, count(*) AS authentication_session_events
FROM governance.audit_events
WHERE recorded_at >= transaction_timestamp()-interval '24 hours'
  AND recorded_at <= transaction_timestamp()
  AND event_type IN ('authentication','session')
GROUP BY outcome ORDER BY outcome;

SELECT coalesce(app_role,'unresolved') AS app_role, tool_name, reason_code,
       count(*) AS denial_events,count(DISTINCT correlation_id) AS correlations
FROM governance.audit_events
WHERE recorded_at >= transaction_timestamp()-interval '24 hours'
  AND recorded_at <= transaction_timestamp()
  AND tool_name IS NOT NULL AND outcome='denied' AND event_type IN ('authorization','tool_call')
GROUP BY app_role,tool_name,reason_code ORDER BY denial_events DESC,app_role,tool_name,reason_code;

-- All-age stale candidates, using the default 120-second grace. A candidate
-- with malformed ordering or inconsistent metadata is REVIEW in Python.
SELECT 'mcp' AS ledger,count(*) AS stale_candidates
FROM (
    SELECT correlation_id FROM governance.audit_events
    WHERE recorded_at <= transaction_timestamp() AND tool_name IS NOT NULL
    GROUP BY correlation_id
    HAVING max(recorded_at)<=transaction_timestamp()-interval '120 seconds'
       AND count(*) FILTER (WHERE (event_type='tool_call' AND outcome IN ('success','denied','error'))
                         OR (event_type='authorization' AND outcome IN ('denied','error')))=0
) q
UNION ALL
SELECT 'administrative',count(*)
FROM (
    SELECT correlation_id FROM governance.admin_audit_events WHERE recorded_at <= transaction_timestamp()
    GROUP BY correlation_id
    HAVING max(recorded_at)<=transaction_timestamp()-interval '120 seconds'
       AND count(*) FILTER (WHERE outcome IN ('success','denied','error'))=0
) q;
COMMIT;

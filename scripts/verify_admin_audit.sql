-- Read-only catalog checks and independent ledger readback.
-- Run in finsight_db as the local postgres administrator after the smoke test.
-- Match the UTC time window printed in its console, not older attempts.
BEGIN READ ONLY;
SET LOCAL TIME ZONE 'UTC';

SELECT r.rolname,
       has_schema_privilege(r.rolname,'governance','USAGE') AS schema_usage,
       has_any_column_privilege(r.rolname,'governance.admin_audit_events','SELECT') AS can_read,
       has_any_column_privilege(r.rolname,'governance.admin_audit_events','INSERT') AS can_append,
       has_any_column_privilege(r.rolname,'governance.admin_audit_events','UPDATE')
         OR has_table_privilege(r.rolname,'governance.admin_audit_events','DELETE,TRUNCATE') AS can_change,
       has_column_privilege(r.rolname,'governance.admin_audit_events','recorded_at','INSERT') AS can_override_timestamp
FROM pg_roles r
WHERE r.rolname IN ('finsight_audit_writer','finsight_auditor','finsight_reader','finsight_nano_reader')
ORDER BY r.rolname;

SET LOCAL ROLE finsight_auditor;
SELECT current_user AS effective_role, current_setting('transaction_read_only') AS read_only;

SELECT correlation_id, action, operator_type,
       max(target_subject_id) AS target_subject_id,
       max(target_credential_id) AS target_credential_id,
       max(previous_role) AS previous_role, max(new_role) AS new_role,
       max(previous_assignment_id) AS previous_assignment_id,
       max(new_assignment_id) AS new_assignment_id,
       count(*) AS event_count,
       array_agg(outcome || ':' || reason_code ORDER BY recorded_at, event_id) AS lifecycle,
       CASE WHEN count(*) FILTER (WHERE outcome IN ('success','denied','error')) = 0
            THEN 'INCOMPLETE'
            WHEN count(*) FILTER (WHERE outcome='success')=1
                 AND count(*) FILTER (WHERE outcome='started')=1
                 AND count(*) FILTER (WHERE outcome='prepared')=1 THEN 'COMPLETED'
            WHEN count(*) FILTER (WHERE outcome IN ('denied','error'))=1 THEN 'REJECTED_OR_FAILED'
            ELSE 'REVIEW' END AS lifecycle_status,
       min(recorded_at) AS first_event_utc, max(recorded_at) AS last_event_utc
FROM governance.admin_audit_events
WHERE recorded_at >= now() - interval '15 minutes'
GROUP BY correlation_id, action, operator_type
ORDER BY min(recorded_at);

-- All unfinished attempts, including ones outside the 15-minute test window.
SELECT correlation_id, action, min(recorded_at) AS first_event_utc,
       array_agg(outcome ORDER BY recorded_at,event_id) AS states
FROM governance.admin_audit_events
GROUP BY correlation_id, action
HAVING count(*) FILTER (WHERE outcome IN ('success','denied','error'))=0
ORDER BY min(recorded_at);
COMMIT;

-- DBeaver, local finsight_db as postgres, after audit_check succeeds.
-- Read-only verification. NOLOGIN auditor is simulated via SET LOCAL ROLE.
BEGIN READ ONLY;
DO $$
BEGIN
    IF current_database() <> 'finsight_db' OR current_user <> 'postgres'
       OR session_user <> 'postgres' THEN RAISE EXCEPTION 'Wrong admin connection.'; END IF;
    IF (SELECT count(*) FROM pg_roles r WHERE r.rolname IN
        ('finsight_audit_writer','finsight_auditor')
        AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication OR rolinherit)
        AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid)
        AND rolcanlogin=(rolname='finsight_audit_writer')) <> 2
    THEN RAISE EXCEPTION 'Audit role attributes changed.'; END IF;
    IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
         WHERE n.nspname='lending' AND c.relkind='r' AND c.relrowsecurity
         AND c.relforcerowsecurity AND c.relname IN
         ('dim_customer','dim_product','fact_loans','fact_repayments','fact_loan_snapshot')) <> 5
    THEN RAISE EXCEPTION 'Lending RLS regression.'; END IF;
END $$;

SELECT rolname,
    has_schema_privilege(rolname,'governance','USAGE') AS audit_schema_usage,
    has_table_privilege(rolname,'governance.audit_events','SELECT') AS audit_read,
    has_any_column_privilege(rolname,'governance.audit_events','INSERT') AS audit_append,
    (has_any_column_privilege(rolname,'governance.audit_events','UPDATE')
      OR has_table_privilege(rolname,'governance.audit_events','DELETE,TRUNCATE')) AS audit_modify,
    has_column_privilege(rolname,'governance.audit_events','recorded_at','INSERT') AS timestamp_override,
    has_schema_privilege(rolname,'lending','USAGE') AS lending_schema_usage
FROM pg_roles WHERE rolname IN ('finsight_audit_writer','finsight_auditor',
                                'finsight_reader','finsight_nano_reader')
ORDER BY rolname;

SET LOCAL ROLE finsight_auditor;
SELECT event_id, correlation_id, recorded_at AT TIME ZONE 'UTC' AS recorded_at_utc,
       event_type, outcome, data_scope
FROM governance.audit_events WHERE event_type='foundation_check'
ORDER BY recorded_at DESC LIMIT 5;
ROLLBACK;

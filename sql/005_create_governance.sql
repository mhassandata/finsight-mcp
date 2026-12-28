-- Phase 10.4.1: local synthetic FinSight only. Run once as postgres.
-- No lending data or existing role/policy changes.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
DO $$
BEGIN
    IF current_database() <> 'finsight_db'
       OR current_user <> 'postgres' OR session_user <> 'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)
       OR (SELECT count(*) FROM pg_roles WHERE rolname IN
           ('finsight_reader','finsight_nano_reader') AND rolcanlogin
           AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)) <> 2
       OR (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='lending' AND c.relkind='r' AND c.relrowsecurity
                 AND c.relforcerowsecurity AND c.relname IN
                 ('dim_customer','dim_product','fact_loans','fact_repayments','fact_loan_snapshot')) <> 5
    THEN RAISE EXCEPTION 'Expected local Phase 10.3 database is not ready.'; END IF;
    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='governance')
       OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN
                 ('finsight_audit_writer','finsight_auditor'))
    THEN RAISE EXCEPTION 'Governance objects already exist; do not rerun or overwrite.'; END IF;
END $$;

CREATE ROLE finsight_audit_writer
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE finsight_auditor
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
ALTER ROLE finsight_audit_writer IN DATABASE finsight_db SET default_transaction_read_only = off;
ALTER ROLE finsight_auditor IN DATABASE finsight_db SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE finsight_db TO finsight_audit_writer;
CREATE SCHEMA governance AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA governance FROM PUBLIC;

CREATE TABLE governance.audit_events (
    event_id uuid PRIMARY KEY,
    correlation_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    event_type text NOT NULL CHECK (event_type IN
        ('foundation_check','authentication','authorization','tool_call','session','policy_change')),
    outcome text NOT NULL CHECK (outcome IN ('started','success','denied','error')),
    reason_code text NOT NULL CHECK (reason_code IN
        ('none','auth_failed','rbac_denied','scope_denied','session_invalid',
         'tool_failed','configuration_error','policy_failed')),
    subject_id text CHECK (subject_id ~ '^[0-9a-f]{32}$' AND length(subject_id)=32),
    app_role text CHECK (app_role IN
        ('financial_analyst','lending_analyst','portfolio_analyst','risk_analyst','auditor')),
    data_scope text NOT NULL CHECK (data_scope IN
        ('unresolved','not_applicable','all_products','nano_loan')),
    tool_name text CHECK (tool_name IN
        ('get_server_status','get_lending_summary','get_portfolio_summary','get_risk_summary',
         'list_business_metrics','get_metric_definition','resolve_business_term',
         'get_data_coverage','resolve_reporting_period','get_period_financial_summary',
         'get_historical_portfolio','get_monthly_trends','unknown_tool')),
    duration_ms integer CHECK (duration_ms BETWEEN 0 AND 86400000),
    CHECK ((outcome IN ('started','success') AND reason_code='none')
        OR (outcome IN ('denied','error') AND reason_code<>'none')),
    CHECK (app_role IS NULL OR subject_id IS NOT NULL),
    CHECK (data_scope NOT IN ('all_products','nano_loan') OR app_role IS NOT NULL),
    CHECK (event_type <> 'tool_call' OR tool_name IS NOT NULL),
    CHECK (event_type <> 'foundation_check' OR
          (outcome='success' AND subject_id IS NULL AND app_role IS NULL
           AND data_scope='not_applicable' AND tool_name IS NULL))
);

CREATE INDEX audit_events_time_idx ON governance.audit_events (recorded_at);
CREATE INDEX audit_events_correlation_idx ON governance.audit_events (correlation_id);
CREATE INDEX audit_events_subject_time_idx ON governance.audit_events (subject_id, recorded_at);
REVOKE ALL ON TABLE governance.audit_events FROM PUBLIC;
REVOKE ALL ON SCHEMA governance FROM finsight_reader, finsight_nano_reader;
REVOKE ALL ON TABLE governance.audit_events FROM finsight_reader, finsight_nano_reader;

GRANT USAGE ON SCHEMA governance TO finsight_audit_writer, finsight_auditor;
-- No table-level INSERT grant: writer may not supply the server timestamp.
GRANT INSERT (event_id,correlation_id,event_type,outcome,reason_code,
              subject_id,app_role,data_scope,tool_name,duration_ms)
ON governance.audit_events TO finsight_audit_writer;
GRANT SELECT ON governance.audit_events TO finsight_auditor;

DO $$
DECLARE
    role_name text;
BEGIN
    -- Reject unexpected default ACL grantees on the new objects.
    IF EXISTS (
        SELECT 1 FROM pg_namespace n
        CROSS JOIN LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n',n.nspowner))) a
        WHERE n.nspname='governance'
          AND a.grantee NOT IN (n.nspowner, 'finsight_audit_writer'::regrole::oid,
                                'finsight_auditor'::regrole::oid)
    ) OR EXISTS (
        SELECT 1 FROM pg_class c
        CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
        WHERE c.oid='governance.audit_events'::regclass
          AND a.grantee NOT IN (c.relowner,'finsight_auditor'::regrole::oid)
    ) OR EXISTS (
        SELECT 1 FROM pg_attribute t CROSS JOIN LATERAL aclexplode(t.attacl) a
        WHERE t.attrelid='governance.audit_events'::regclass AND t.attnum>0
          AND (a.grantee <> 'finsight_audit_writer'::regrole::oid
               OR a.privilege_type <> 'INSERT' OR a.is_grantable
               OR t.attname='recorded_at')
    ) THEN RAISE EXCEPTION 'Unexpected default audit ACLs.'; END IF;

    -- Verify effective privileges, including privilege paths through PUBLIC.
    FOREACH role_name IN ARRAY ARRAY['finsight_audit_writer','finsight_auditor'] LOOP
        IF has_schema_privilege(role_name,'lending','USAGE,CREATE')
           OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='lending' AND c.relkind IN ('r','p','v','m','f')
                 AND (has_table_privilege(role_name,c.oid,
                          'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                      OR has_any_column_privilege(role_name,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
           OR has_schema_privilege(role_name,'governance','CREATE')
           OR has_table_privilege(role_name,'governance.audit_events',
                                     'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
           OR has_any_column_privilege(role_name,'governance.audit_events','UPDATE,REFERENCES')
        THEN RAISE EXCEPTION 'Unexpected governance role privileges.'; END IF;
    END LOOP;
    IF has_any_column_privilege('finsight_audit_writer','governance.audit_events','SELECT')
       OR has_column_privilege('finsight_audit_writer','governance.audit_events','recorded_at','INSERT')
       OR NOT has_table_privilege('finsight_auditor','governance.audit_events','SELECT')
       OR has_any_column_privilege('finsight_auditor','governance.audit_events','INSERT')
    THEN RAISE EXCEPTION 'Unexpected audit table grants.'; END IF;
    FOREACH role_name IN ARRAY ARRAY['finsight_reader','finsight_nano_reader'] LOOP
        IF has_schema_privilege(role_name,'governance','USAGE,CREATE')
           OR has_table_privilege(role_name,'governance.audit_events',
                                'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
           OR has_any_column_privilege(role_name,'governance.audit_events','SELECT,INSERT,UPDATE,REFERENCES')
        THEN RAISE EXCEPTION 'Analytics role has access to governance.'; END IF;
    END LOOP;
END $$;
COMMIT;

SELECT rolname, rolcanlogin, rolsuper, rolbypassrls
FROM pg_roles WHERE rolname IN ('finsight_audit_writer','finsight_auditor')
ORDER BY rolname;

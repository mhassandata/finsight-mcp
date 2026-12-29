-- Phase 10.4.3: additive, one-time migration in local synthetic finsight_db.
-- Execute the entire file as postgres. No identity/RBAC store or prior ledger
-- changes. Existing dedicated writer password stays unchanged.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
DO $$
BEGIN
    IF current_database() <> 'finsight_db'
       OR current_user <> 'postgres' OR session_user <> 'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)
       OR NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='governance'
                      AND pg_get_userbyid(nspowner)='postgres')
       OR to_regclass('governance.audit_events') IS NULL
       OR NOT EXISTS (SELECT 1 FROM pg_roles r WHERE rolname='finsight_audit_writer'
             AND rolcanlogin AND NOT (rolinherit OR rolsuper OR rolbypassrls OR rolcreaterole
                                    OR rolcreatedb OR rolreplication)
             AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid))
       OR NOT EXISTS (SELECT 1 FROM pg_roles r WHERE rolname='finsight_auditor'
             AND NOT (rolcanlogin OR rolinherit OR rolsuper OR rolbypassrls OR rolcreaterole
                      OR rolcreatedb OR rolreplication)
             AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid))
    THEN RAISE EXCEPTION 'Phase 10.4.1 audit foundation invalid or missing.'; END IF;
    IF to_regclass('governance.admin_audit_events') IS NOT NULL
    THEN RAISE EXCEPTION 'Administrative audit table already exists; do not rerun.'; END IF;
END $$;

CREATE TABLE governance.admin_audit_events (
    event_id uuid PRIMARY KEY,
    correlation_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    operator_type text NOT NULL CHECK (operator_type='local_os_operator'),
    action text NOT NULL CHECK (action IN
        ('identity_init','policy_init','create_subject','issue_credential',
         'revoke_credential','disable_subject','assign_role','remove_role')),
    outcome text NOT NULL CHECK (outcome IN ('started','prepared','success','denied','error')),
    reason_code text NOT NULL CHECK (reason_code IN ('none','operation_rejected','local_change_failed')),
    target_subject_id text CHECK (target_subject_id ~ '^[0-9a-f]{32}$' AND length(target_subject_id)=32),
    target_credential_id text CHECK (target_credential_id ~ '^[0-9a-f]{32}$' AND length(target_credential_id)=32),
    previous_role text CHECK (previous_role IN
        ('financial_analyst','lending_analyst','portfolio_analyst','risk_analyst','auditor')),
    new_role text CHECK (new_role IN
        ('financial_analyst','lending_analyst','portfolio_analyst','risk_analyst','auditor')),
    previous_assignment_id text CHECK (previous_assignment_id ~ '^[0-9a-f]{32}$' AND length(previous_assignment_id)=32),
    new_assignment_id text CHECK (new_assignment_id ~ '^[0-9a-f]{32}$' AND length(new_assignment_id)=32),
    duration_ms integer CHECK (duration_ms BETWEEN 0 AND 86400000),
    UNIQUE (correlation_id, outcome),
    CHECK ((outcome IN ('started','prepared','success') AND reason_code='none')
        OR (outcome='denied' AND reason_code='operation_rejected')
        OR (outcome='error' AND reason_code='local_change_failed')),
    CHECK ((previous_role IS NULL) = (previous_assignment_id IS NULL)),
    CHECK ((new_role IS NULL) = (new_assignment_id IS NULL)),
    CHECK (target_subject_id IS NOT NULL OR
        (target_credential_id IS NULL AND previous_role IS NULL AND new_role IS NULL)),
    CHECK (action IN ('issue_credential','revoke_credential') OR target_credential_id IS NULL),
    CHECK (action IN ('assign_role','remove_role') OR (previous_role IS NULL AND new_role IS NULL)),
    CHECK (action='assign_role' OR new_role IS NULL),
    CHECK ((outcome NOT IN ('started','denied') AND action NOT IN ('identity_init','policy_init'))
        OR (target_subject_id IS NULL AND target_credential_id IS NULL AND previous_role IS NULL AND new_role IS NULL)),
    CHECK (outcome NOT IN ('prepared','success') OR action IN ('identity_init','policy_init') OR target_subject_id IS NOT NULL),
    CHECK (outcome NOT IN ('prepared','success') OR action NOT IN ('issue_credential','revoke_credential') OR target_credential_id IS NOT NULL),
    CHECK (outcome NOT IN ('prepared','success') OR action <> 'assign_role' OR new_role IS NOT NULL),
    CHECK (outcome NOT IN ('prepared','success') OR action <> 'remove_role' OR previous_role IS NOT NULL)
);
-- At most one terminal event per attempt. Incomplete attempts remain visible.
CREATE UNIQUE INDEX admin_audit_terminal_idx ON governance.admin_audit_events(correlation_id)
    WHERE outcome IN ('success','denied','error');
CREATE INDEX admin_audit_time_idx ON governance.admin_audit_events(recorded_at);
CREATE INDEX admin_audit_target_idx ON governance.admin_audit_events(target_subject_id,recorded_at);

REVOKE ALL ON governance.admin_audit_events FROM PUBLIC, finsight_reader, finsight_nano_reader;
GRANT INSERT (event_id, correlation_id, operator_type, action, outcome,
              reason_code, target_subject_id, target_credential_id, previous_role,
              new_role, previous_assignment_id, new_assignment_id, duration_ms)
ON governance.admin_audit_events TO finsight_audit_writer;
GRANT SELECT ON governance.admin_audit_events TO finsight_auditor;

DO $$
DECLARE role_name text;
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c
        CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
        WHERE c.oid='governance.admin_audit_events'::regclass
          AND (a.grantee NOT IN (c.relowner,'finsight_auditor'::regrole::oid)
               OR (a.grantee='finsight_auditor'::regrole::oid AND
                   (a.privilege_type <> 'SELECT' OR a.is_grantable)))
    ) OR EXISTS (
        SELECT 1 FROM pg_attribute t CROSS JOIN LATERAL aclexplode(t.attacl) a
        WHERE t.attrelid='governance.admin_audit_events'::regclass AND t.attnum>0
          AND (a.grantee <> 'finsight_audit_writer'::regrole::oid
               OR a.privilege_type <> 'INSERT' OR a.is_grantable OR t.attname='recorded_at')
    ) THEN RAISE EXCEPTION 'Unexpected administrative audit ACLs.'; END IF;

    FOREACH role_name IN ARRAY ARRAY['finsight_audit_writer','finsight_auditor'] LOOP
        IF NOT has_schema_privilege(role_name,'governance','USAGE')
           OR has_schema_privilege(role_name,'governance','CREATE')
           OR has_schema_privilege(role_name,'lending','USAGE,CREATE')
           OR has_table_privilege(role_name,'governance.admin_audit_events',
                                  'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
           OR has_any_column_privilege(role_name,'governance.admin_audit_events','UPDATE,REFERENCES')
           OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='lending' AND c.relkind IN ('r','p','v','m','f')
                 AND (has_table_privilege(role_name,c.oid,
                        'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                      OR has_any_column_privilege(role_name,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
        THEN RAISE EXCEPTION 'Administrative audit privileges invalid.'; END IF;
    END LOOP;
    IF has_any_column_privilege('finsight_audit_writer','governance.admin_audit_events','SELECT')
       OR has_column_privilege('finsight_audit_writer','governance.admin_audit_events','recorded_at','INSERT')
       OR EXISTS (
           SELECT 1 FROM pg_attribute a
           WHERE a.attrelid='governance.admin_audit_events'::regclass AND a.attnum>0
             AND NOT a.attisdropped AND a.attname<>'recorded_at'
             AND NOT has_column_privilege('finsight_audit_writer',a.attrelid,a.attnum,'INSERT'))
       OR NOT has_table_privilege('finsight_auditor','governance.admin_audit_events','SELECT')
       OR has_any_column_privilege('finsight_auditor','governance.admin_audit_events','INSERT')
    THEN RAISE EXCEPTION 'Administrative audit writer/auditor isolation invalid.'; END IF;

    FOREACH role_name IN ARRAY ARRAY['finsight_reader','finsight_nano_reader'] LOOP
        IF has_schema_privilege(role_name,'governance','USAGE,CREATE')
           OR has_table_privilege(role_name,'governance.admin_audit_events',
                                  'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
           OR has_any_column_privilege(role_name,'governance.admin_audit_events','SELECT,INSERT,UPDATE,REFERENCES')
        THEN RAISE EXCEPTION 'Analytics role can access administrative audit.'; END IF;
    END LOOP;
END $$;
COMMIT;

SELECT to_regclass('governance.admin_audit_events') AS administrative_audit_table;

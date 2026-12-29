-- Additive role only. Existing writer, NOLOGIN auditor and both ledgers remain unchanged.
-- Run whole file as postgres in finsight_db.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
DO $$
BEGIN
    IF current_database()<>'finsight_db' OR current_user<>'postgres' OR session_user<>'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)
       OR (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events')
             AND c.relkind='r' AND pg_get_userbyid(c.relowner)='postgres'
             AND pg_get_userbyid(n.nspowner)='postgres')<>2
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='finsight_audit_writer' AND rolcanlogin)
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='finsight_auditor' AND NOT rolcanlogin)
    THEN RAISE EXCEPTION 'Expected audit foundation and administrative ledger not ready.'; END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='finsight_audit_reporter')
    THEN RAISE EXCEPTION 'Audit reporter role already exists; do not recreate.'; END IF;
END $$;

CREATE ROLE finsight_audit_reporter NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS;
ALTER ROLE finsight_audit_reporter IN DATABASE finsight_db SET default_transaction_read_only=on;
GRANT CONNECT ON DATABASE finsight_db TO finsight_audit_reporter;
GRANT USAGE ON SCHEMA governance TO finsight_audit_reporter;
GRANT SELECT ON governance.audit_events,governance.admin_audit_events TO finsight_audit_reporter;

DO $$
DECLARE r text := 'finsight_audit_reporter';
BEGIN
    IF has_database_privilege(r,current_database(),'CREATE')
       OR has_schema_privilege(r,'governance','CREATE')
       OR NOT has_schema_privilege(r,'governance','USAGE')
       OR has_schema_privilege(r,'lending','USAGE,CREATE')
       OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events')
           AND (NOT has_table_privilege(r,c.oid,'SELECT')
                OR has_table_privilege(r,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                OR has_any_column_privilege(r,c.oid,'INSERT,UPDATE,REFERENCES')))
       OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname !~ '^pg_' AND n.nspname<>'information_schema'
             AND c.relkind IN ('r','p','v','m','f')
             AND NOT (n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events'))
             AND (has_table_privilege(r,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                  OR has_any_column_privilege(r,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
    THEN RAISE EXCEPTION 'Reporter privileges not isolated; no role was committed.'; END IF;
END $$;
COMMIT;

SELECT rolname,rolcanlogin,rolsuper,rolbypassrls,rolinherit
FROM pg_roles WHERE rolname='finsight_audit_reporter';

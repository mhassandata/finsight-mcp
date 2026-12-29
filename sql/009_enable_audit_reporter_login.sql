-- Run AFTER setting a unique SCRAM password with local psql \password.
-- Run entire file as postgres in finsight_db. Never paste password here.
BEGIN;
DO $$
DECLARE r text := 'finsight_audit_reporter';
BEGIN
    IF current_database()<>'finsight_db' OR current_user<>'postgres' OR session_user<>'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_authid p WHERE p.rolname=r
          AND NOT (p.rolcanlogin OR p.rolsuper OR p.rolbypassrls OR p.rolcreaterole
                   OR p.rolcreatedb OR p.rolreplication OR p.rolinherit)
          AND p.rolpassword LIKE 'SCRAM-SHA-256$%'
          AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=p.oid OR m.roleid=p.oid))
       OR (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='governance' AND c.relkind='r'
           AND c.relname IN ('audit_events','admin_audit_events')
           AND pg_get_userbyid(c.relowner)='postgres' AND pg_get_userbyid(n.nspowner)='postgres'
           AND has_table_privilege(r,c.oid,'SELECT')
           AND NOT has_table_privilege(r,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
           AND NOT has_any_column_privilege(r,c.oid,'INSERT,UPDATE,REFERENCES'))<>2
       OR has_database_privilege(r,current_database(),'CREATE')
       OR NOT has_schema_privilege(r,'governance','USAGE')
       OR has_schema_privilege(r,'governance','CREATE')
       OR has_schema_privilege(r,'lending','USAGE,CREATE')
       OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname !~ '^pg_' AND n.nspname<>'information_schema'
             AND c.relkind IN ('r','p','v','m','f')
             AND NOT (n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events'))
             AND (has_table_privilege(r,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                  OR has_any_column_privilege(r,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
    THEN RAISE EXCEPTION 'Reporter login prerequisite failed; check role, SCRAM password and grants.'; END IF;
END $$;
ALTER ROLE finsight_audit_reporter LOGIN;
COMMIT;

SELECT rolname,rolcanlogin,rolsuper,rolbypassrls,rolinherit
FROM pg_roles WHERE rolname='finsight_audit_reporter';

-- Run only after setting the pilot role's password privately via psql \password.
-- Local synthetic demo, postgres admin, no data edits or privilege grants.
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'finsight_db' OR current_user <> 'postgres'
       OR session_user <> 'postgres'
       OR NOT EXISTS (
          SELECT 1 FROM pg_authid r
          WHERE r.rolname='finsight_nano_reader' AND NOT r.rolcanlogin
            AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
                     OR r.rolcreatedb OR r.rolreplication)
            AND r.rolpassword LIKE 'SCRAM-SHA-256$%'
            AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)
       )
       OR (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='lending' AND c.relkind='r'
             AND c.relrowsecurity AND c.relforcerowsecurity) <> 5
       OR (SELECT count(*) FROM pg_policies WHERE schemaname='lending'
           AND policyname IN ('finsight_full_select','finsight_nano_select')) <> 10
    THEN
        RAISE EXCEPTION 'Login prerequisite failed: verify RLS, role attributes and private SCRAM password.';
    END IF;
END
$$;
ALTER ROLE finsight_nano_reader LOGIN;
COMMIT;
SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, rolcreaterole
FROM pg_roles WHERE rolname='finsight_nano_reader';

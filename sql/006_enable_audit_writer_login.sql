-- Phase 10.4.1
-- Secure audit writer login with explicit prerequisite diagnostics.

BEGIN;

DO $$
DECLARE
    writer_record RECORD;
BEGIN

    -- 1. Verify database
    IF current_database() <> 'finsight_db' THEN
        RAISE EXCEPTION 'Incorrect database: %', current_database();
    END IF;

    -- 2. Verify administrative identity
    IF current_user <> 'postgres'
       OR session_user <> 'postgres' THEN
        RAISE EXCEPTION 'Execution requires postgres administrator.';
    END IF;

    -- 3. Verify audit table
    IF to_regclass('governance.audit_events') IS NULL THEN
        RAISE EXCEPTION 'Table governance.audit_events does not exist.';
    END IF;

    -- 4. Verify audit writer role
    SELECT *
    INTO writer_record
    FROM pg_authid
    WHERE rolname = 'finsight_audit_writer';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Audit writer role does not exist.';
    END IF;

    -- 5. Verify current login status
    IF writer_record.rolcanlogin THEN
        RAISE EXCEPTION 'Audit writer login is already enabled.';
    END IF;

    -- 6. Verify inheritance
    IF writer_record.rolinherit THEN
        RAISE EXCEPTION 'Audit writer must have NOINHERIT.';
    END IF;

    -- 7. Verify elevated privileges
    IF writer_record.rolsuper
       OR writer_record.rolbypassrls
       OR writer_record.rolcreaterole
       OR writer_record.rolcreatedb
       OR writer_record.rolreplication THEN

        RAISE EXCEPTION 'Audit writer has prohibited elevated privileges.';

    END IF;

    -- 8. Verify SCRAM password
    IF NOT COALESCE(
        writer_record.rolpassword LIKE 'SCRAM-SHA-256$%',
        false
    ) THEN
        RAISE EXCEPTION 'Valid SCRAM password is not configured.';
    END IF;

    -- 9. Verify role isolation
    IF EXISTS (
        SELECT 1
        FROM pg_auth_members m
        WHERE m.member = writer_record.oid
           OR m.roleid = writer_record.oid
    ) THEN
        RAISE EXCEPTION 'Audit writer has unexpected role memberships.';
    END IF;

    -- 10. Verify auditor role
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'finsight_auditor'
          AND NOT rolcanlogin
    ) THEN
        RAISE EXCEPTION 'Auditor role is missing or has LOGIN enabled.';
    END IF;

    RAISE NOTICE 'All audit writer security prerequisites passed.';

END $$;

-- Enable login only after all security checks pass
ALTER ROLE finsight_audit_writer LOGIN;

COMMIT;

-- Verify final role configuration
SELECT
    rolname,
    rolcanlogin,
    rolsuper,
    rolbypassrls,
    rolcreaterole,
    rolinherit
FROM pg_roles
WHERE rolname IN (
    'finsight_audit_writer',
    'finsight_auditor'
)
ORDER BY rolname;
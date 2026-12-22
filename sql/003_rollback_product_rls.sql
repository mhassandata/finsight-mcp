-- Optional rollback ONLY for Phase 10.3.1 before enabling login or app binding.
-- Do not run as part of normal installation. Runs atomically.
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
    IF current_database() <> 'finsight_db' OR current_user <> 'postgres'
       OR session_user <> 'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='postgres' AND rolsuper)
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='finsight_nano_reader' AND NOT rolcanlogin)
       OR (SELECT count(*) FROM pg_policies WHERE schemaname='lending') <> 10
       OR EXISTS (
            SELECT 1 FROM pg_policies WHERE schemaname='lending'
            AND (tablename NOT IN ('dim_customer','dim_product','fact_loans',
                                    'fact_repayments','fact_loan_snapshot')
                 OR cmd<>'SELECT'
                 OR NOT ((policyname='finsight_full_select' AND roles::text='{finsight_reader}')
                      OR (policyname='finsight_nano_select' AND roles::text='{finsight_nano_reader}')))
       )
    THEN
        RAISE EXCEPTION 'Rollback preconditions failed. Review the database first.';
    END IF;
END
$$;

-- Only remove the pilot's own policies, restoring the original five tables.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['dim_customer','dim_product','fact_loans',
                             'fact_repayments','fact_loan_snapshot']
    LOOP
        EXECUTE format('DROP POLICY finsight_nano_select ON lending.%I', t);
        EXECUTE format('DROP POLICY finsight_full_select ON lending.%I', t);
        EXECUTE format('ALTER TABLE lending.%I NO FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE lending.%I DISABLE ROW LEVEL SECURITY', t);
        EXECUTE format('REVOKE SELECT ON lending.%I FROM finsight_nano_reader', t);
    END LOOP;
END
$$;
REVOKE USAGE ON SCHEMA lending FROM finsight_nano_reader;
REVOKE CONNECT ON DATABASE finsight_db FROM finsight_nano_reader;
DROP ROLE finsight_nano_reader;
COMMIT;

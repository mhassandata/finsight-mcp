-- FinSight Phase 10.3.1: isolated product-scope pilot (synthetic data only).
-- Run the entire script as postgres in finsight_db. Close demo clients first.
-- This deliberately refuses changed schemas, existing policies or role names.
BEGIN;
SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '120s';

DO $$
DECLARE
    app_role record;
BEGIN
    IF current_database() <> 'finsight_db'
       OR current_user <> 'postgres'
       OR session_user <> 'postgres'
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_user AND rolsuper)
    THEN
        RAISE EXCEPTION 'Use the local synthetic finsight_db as postgres.';
    END IF;

    IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='lending' AND c.relkind IN ('r','p')) <> 5 THEN
        RAISE EXCEPTION 'Unexpected lending table inventory; migration stopped.';
    END IF;
    -- A view or foreign table could create a separate data exposure path.
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='lending' AND c.relkind IN ('v','m','f')
    ) THEN
        RAISE EXCEPTION 'Unexpected views or foreign tables; review separately.';
    END IF;

    IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='lending' AND c.relkind='r'
          AND c.relname IN ('dim_customer','dim_product','fact_loans',
                           'fact_repayments','fact_loan_snapshot')
          AND pg_get_userbyid(c.relowner)='postgres'
          AND NOT c.relrowsecurity AND NOT c.relforcerowsecurity) <> 5
       OR EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='lending')
    THEN
        RAISE EXCEPTION 'Unexpected table owner, table type or pre-existing RLS; migration stopped.';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='finsight_nano_reader') THEN
        RAISE EXCEPTION 'Pilot role already exists; do not overwrite or rerun.';
    END IF;

    SELECT * INTO app_role FROM pg_roles WHERE rolname='finsight_reader';
    IF NOT FOUND THEN RAISE EXCEPTION 'Existing finsight_reader not found.'; END IF;
    IF app_role.rolsuper OR app_role.rolbypassrls OR app_role.rolcreaterole
       OR app_role.rolcreatedb OR app_role.rolreplication OR NOT app_role.rolcanlogin
       OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member=app_role.oid)
    THEN
        RAISE EXCEPTION 'Existing reader has unsafe or unexpected role attributes.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='lending' AND c.relkind='r'
          AND (NOT has_table_privilege('finsight_reader',c.oid,'SELECT')
               OR has_table_privilege('finsight_reader',c.oid,
                   'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))
    ) OR has_schema_privilege('finsight_reader','lending','CREATE')
    THEN
        RAISE EXCEPTION 'Existing reader is not a SELECT-only lending role.';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r',c.relowner))) a
        WHERE n.nspname='lending' AND c.relkind='r'
          AND a.grantee NOT IN (c.relowner, app_role.oid)
    ) THEN
        RAISE EXCEPTION 'Additional table grantees detected; review before RLS migration.';
    END IF;
END
$$;

LOCK TABLE lending.dim_customer, lending.dim_product, lending.fact_loans,
           lending.fact_repayments, lending.fact_loan_snapshot
    IN SHARE ROW EXCLUSIVE MODE;

-- These are the exact reference dataset sizes reported by the user.
-- A refreshed dataset must be separately reviewed; never infer synthetic
-- provenance from a database name or row counts alone.
DO $$
BEGIN
    IF (SELECT count(*) FROM lending.dim_customer) <> 1000
       OR (SELECT count(*) FROM lending.dim_product) <> 3
       OR (SELECT count(*) FROM lending.fact_loans) <> 5000
       OR (SELECT count(*) FROM lending.fact_repayments) <> 9015
       OR (SELECT count(*) FROM lending.fact_loan_snapshot) <> 284077
       OR NOT EXISTS (SELECT 1 FROM lending.dim_product
                       WHERE product_id=1 AND product_name='Nano Loan')
       OR EXISTS (SELECT 1 FROM lending.fact_loans
                  WHERE product_id IS NULL OR product_id NOT IN (1,2,3))
       OR EXISTS (SELECT 1 FROM lending.fact_loans l
                   WHERE NOT EXISTS (
                      SELECT 1 FROM lending.dim_customer c WHERE c.customer_id=l.customer_id))
       OR EXISTS (SELECT 1 FROM lending.fact_repayments r
                   WHERE NOT EXISTS (
                      SELECT 1 FROM lending.fact_loans l WHERE l.loan_id=r.loan_id))
       OR EXISTS (SELECT 1 FROM lending.fact_loan_snapshot s
                   WHERE NOT EXISTS (
                      SELECT 1 FROM lending.fact_loans l WHERE l.loan_id=s.loan_id))
    THEN
        RAISE EXCEPTION 'Reference dataset or key integrity mismatch; migration stopped.';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM lending.fact_loans WHERE product_id=1)
       OR NOT EXISTS (SELECT 1 FROM lending.fact_loans WHERE product_id<>1)
    THEN
        RAISE EXCEPTION 'Both permitted and excluded products must contain loans.';
    END IF;
END
$$;

-- Do not create a password or enable login in this migration.
-- Stage 10.3.2 will provision a separate credential, never membership in
-- the full reader role. This is a product entitlement, not a business RBAC role.
CREATE ROLE finsight_nano_reader
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE finsight_nano_reader SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE finsight_db TO finsight_nano_reader;
GRANT USAGE ON SCHEMA lending TO finsight_nano_reader;
GRANT SELECT ON lending.dim_customer, lending.dim_product, lending.fact_loans,
                lending.fact_repayments, lending.fact_loan_snapshot
    TO finsight_nano_reader;

DO $$
BEGIN
    IF has_schema_privilege('finsight_nano_reader','lending','CREATE')
       OR EXISTS (
          SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
          WHERE n.nspname='lending' AND c.relkind='r'
            AND has_table_privilege('finsight_nano_reader',c.oid,
                'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
       )
    THEN RAISE EXCEPTION 'Unexpected inherited PUBLIC write privileges.'; END IF;
END
$$;

-- Keep the existing reference reader working with complete data.
-- No policy is given to PUBLIC or to other identities.
CREATE POLICY finsight_full_select ON lending.dim_customer
    FOR SELECT TO finsight_reader USING (true);
CREATE POLICY finsight_full_select ON lending.dim_product
    FOR SELECT TO finsight_reader USING (true);
CREATE POLICY finsight_full_select ON lending.fact_loans
    FOR SELECT TO finsight_reader USING (true);
CREATE POLICY finsight_full_select ON lending.fact_repayments
    FOR SELECT TO finsight_reader USING (true);
CREATE POLICY finsight_full_select ON lending.fact_loan_snapshot
    FOR SELECT TO finsight_reader USING (true);

-- Product 1: Nano Loan. All child facts inherit loan-level visibility.
-- Policies evaluate against PostgreSQL roles, not a client-controlled GUC.
CREATE POLICY finsight_nano_select ON lending.dim_product
    FOR SELECT TO finsight_nano_reader USING (product_id = 1);
CREATE POLICY finsight_nano_select ON lending.fact_loans
    FOR SELECT TO finsight_nano_reader USING (product_id = 1);
CREATE POLICY finsight_nano_select ON lending.fact_repayments
    FOR SELECT TO finsight_nano_reader USING (
        EXISTS (SELECT 1 FROM lending.fact_loans l
                 WHERE l.loan_id = fact_repayments.loan_id AND l.product_id=1)
    );
CREATE POLICY finsight_nano_select ON lending.fact_loan_snapshot
    FOR SELECT TO finsight_nano_reader USING (
        EXISTS (SELECT 1 FROM lending.fact_loans l
                 WHERE l.loan_id = fact_loan_snapshot.loan_id AND l.product_id=1)
    );
-- Only borrowers of an authorized loan are visible. This is row filtering,
-- not column masking, and not a grant for real customer PII.
CREATE POLICY finsight_nano_select ON lending.dim_customer
    FOR SELECT TO finsight_nano_reader USING (
        EXISTS (SELECT 1 FROM lending.fact_loans l
                 WHERE l.customer_id = dim_customer.customer_id AND l.product_id=1)
    );

ALTER TABLE lending.dim_customer ENABLE ROW LEVEL SECURITY;
ALTER TABLE lending.dim_product ENABLE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_loans ENABLE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_repayments ENABLE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_loan_snapshot ENABLE ROW LEVEL SECURITY;

ALTER TABLE lending.dim_customer FORCE ROW LEVEL SECURITY;
ALTER TABLE lending.dim_product FORCE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_loans FORCE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_repayments FORCE ROW LEVEL SECURITY;
ALTER TABLE lending.fact_loan_snapshot FORCE ROW LEVEL SECURITY;

-- Smoke assertions inside the same transaction: abort before commit if
-- the existing full reader cannot see the expected synthetic portfolio.
SET LOCAL ROLE finsight_reader;
DO $$
BEGIN
    IF NOT row_security_active('lending.fact_loans'::regclass)
       OR (SELECT count(*) FROM lending.dim_customer) <> 1000
       OR (SELECT count(*) FROM lending.dim_product) <> 3
       OR (SELECT count(*) FROM lending.fact_loans) <> 5000
       OR (SELECT count(*) FROM lending.fact_repayments) <> 9015
       OR (SELECT count(*) FROM lending.fact_loan_snapshot) <> 284077
    THEN RAISE EXCEPTION 'Full reader regression; transaction cancelled.'; END IF;
END
$$;
RESET ROLE;

SET LOCAL ROLE finsight_nano_reader;
DO $$
BEGIN
    IF NOT row_security_active('lending.fact_loans'::regclass)
       OR (SELECT count(*) FROM lending.dim_product) <> 1
       OR NOT EXISTS (SELECT 1 FROM lending.fact_loans)
       OR (SELECT count(*) FROM lending.fact_loans) >= 5000
       OR EXISTS (SELECT 1 FROM lending.fact_loans WHERE product_id <> 1)
       OR EXISTS (SELECT 1 FROM lending.fact_repayments r
                  WHERE NOT EXISTS (SELECT 1 FROM lending.fact_loans l WHERE l.loan_id=r.loan_id))
       OR EXISTS (SELECT 1 FROM lending.fact_loan_snapshot s
                  WHERE NOT EXISTS (SELECT 1 FROM lending.fact_loans l WHERE l.loan_id=s.loan_id))
    THEN RAISE EXCEPTION 'Scoped reader smoke test failed; transaction cancelled.'; END IF;
END
$$;
RESET ROLE;

COMMIT;

-- Report only catalog metadata, not customer records.
SELECT schemaname, tablename, policyname, roles, cmd
FROM pg_policies WHERE schemaname='lending'
ORDER BY tablename, policyname;

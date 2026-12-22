# Phase 10.3.1 — PostgreSQL Row-Level Security Foundation

## Scope and architecture

The Phase 10.2 local results were 514 passed, 1 skipped, 211 subtests, with a live authenticated risk-tool allow/lending-tool denial. Phase 10.3 adds an independent database data-entitlement boundary:

```text
Application identity -> application RBAC (which tool?)
                              |
                     [Phase 10.3.2 binding]
                              |
                  PostgreSQL login (which rows?)
                              |
                     PostgreSQL RLS policies
                              |
             lending dimensions and facts (synthetic)
```

This package implements **the database foundation**, not the identity-to-database binding. Existing MCP sessions still connect using the full `finsight_reader` login. Therefore do not claim a restricted MCP caller has product-restricted data until Phase 10.3.2 passes. Keep using synthetic data only. No model API calls, no new runtime dependencies, no modifications to the MCP tool contracts, no changes to `.env` or existing data rows.

### Proposed demo entitlement (not a business-role definition)

| PostgreSQL role | Login status | Row scope |
|---|---|---|
| finsight_reader | Existing login preserved | All products / complete current reference dataset |
| finsight_nano_reader | NOLOGIN until next milestone | Product 1 (Nano Loan) only |
| postgres | Existing trusted administrative login | Administrative/superuser access; not an application identity |

The three known synthetic products are Nano Loan (1), Consumer Loan (2), Micro Loan (3), from the project's generator. Nano Loan is a deliberately chosen pilot. The limited role has SELECT on five lending tables only as far as the migration's grants are concerned. It has no membership in the full reader and no elevated role capabilities. Do not grant SET ROLE privileges to application users. Do not use a client-modifiable session variable as an entitlement. The same OS account and admin credentials remain trusted. Other PostgreSQL databases and schemas are outside this pilot.

| Table | Scope rule |
|---|---|
| dim_product | Product ID 1 |
| fact_loans | Product ID 1 |
| fact_repayments | Associated loan is Product 1 |
| fact_loan_snapshot | Associated loan is Product 1 |
| dim_customer | Customer has at least one Product 1 loan |

The customer policy is row-level, not PII/column masking; it exposes the entire synthetic customer row for a customer with an authorized loan. A real-data design requires separate column-level/privacy checks, privilege review of other schemas, row-level aggregation/disclosure policies and a stronger identity/credential boundary. No production certification.

Both ENABLE and FORCE RLS are applied. The superuser still bypasses RLS, intentionally for administration; never use postgres to serve MCP requests. The script refuses existing RLS, extra table grantees, different table owners, ambiguous tables, unsafe reader privileges, a pre-existing pilot role or changed reference counts. This conservative preflight protects this specific local reference dataset. Row counts do not prove synthetic provenance; the operator must independently confirm the database is the synthetic project DB.

## Install and run

1. Stop running FinSight clients. Make a local database backup, if one is not already available. Confirm this is the project synthetic `finsight_db`, not employer data.
2. Extract the package, copy the four directories to your repo root. All files are additions.
3. In DBeaver connect to local `finsight_db` as `postgres` (not finsight_reader) in a fresh SQL editor with no pending transaction. Check:

   ```sql
   SELECT current_database(), current_user, version();
   ```

4. Open `sql/003_enable_product_rls.sql` and execute the **entire script** as an SQL script (not a single statement). It starts with BEGIN, runs preflight and checks both roles before COMMIT. If any statement errors, stop, run ROLLBACK in that session if needed, and report the error. Do not run fragments or skip preflight. The last query lists ten policies. Do not run the optional rollback file during normal install.
5. From repo root, active Python venv:

   ```powershell
   python -m pytest tests/test_rls_verifier.py -v
   python .\\scripts\\verify_rls.py
   ```

   The verifier uses the local project's DB_HOST, DB_PORT and DB_NAME configuration, never the saved reader password. Enter the postgres password at the hidden prompt yourself. It refuses non-local/non-demo configuration. Do not paste the password into chat, scripts or command lines. The verifier uses a read-only, repeatable-read transaction and admin SET LOCAL ROLE simulation. It checks all ten policy catalog entries, safe role attributes, five exact row-key sets per role (ordered key digests plus counts), effective SELECT-only permissions, excluded products, and a negative row_security=off test. Digests and row values are not printed. Expected full counts: 1,000 customers, 3 products, 5,000 loans, 9,015 repayments, 284,077 snapshots. Scoped counts are determined from actual data rather than guessed. On success print PHASE 10.3.1 DATABASE RLS VALIDATION: PASS.
6. Run existing full regression suite:

   ```powershell
   python -m pytest -q
   ```

   Expected: 524 passed, 1 skipped (10 new offline tests plus the prior 514), with actual subtest count. This confirms full-reader analytics still match existing baselines; it does not test restricted MCP access. RLS can change SQL planning; remeasure latency after app binding.

If the migration is committed and you decide to undo this pilot **before login provisioning/app binding**, there is a separate guarded `sql/003_rollback_product_rls.sql`. Do not run it after Stage 10.3.2 or after other policy changes. It removes only the pilot role, policies and grants. It restores the original unrestricted-by-RLS behavior for the existing reader; it is not a normal install step.

## Next: Phase 10.3.2

Bind the authenticated demo subject to an isolated PostgreSQL login with an explicit approved scope; never accept scope or identity from tool arguments. Provision the restricted credential privately, test using a direct restricted login (no postgres session or SET ROLE), fail closed on absent/mismatched assignments, and make results disclose their scope. Rerun authenticated full and restricted tests and golden evaluation. Only then call Phase 10.3 complete.

## References

- PostgreSQL 14 Row Security Policies: https://www.postgresql.org/docs/14/ddl-rowsecurity.html
- Role Attributes: https://www.postgresql.org/docs/14/role-attributes.html
- Role Membership: https://www.postgresql.org/docs/14/role-membership.html

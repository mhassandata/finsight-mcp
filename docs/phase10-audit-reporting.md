# Phase 10.4.4 — Audit Reporting & Security Monitoring

## Scope and prerequisites

The local FinSight MCP Phase 10.4.1–10.4.3 ledgers must be installed and
validated. The prior reported regression baseline is 639 passed, 1 skipped,
286 subtests passed. This is an additive implementation: no existing source
files, audit ledger schemas, lending privileges, identity stores, MCP tools,
or OpenAI integration are changed.

The existing finsight_auditor is NOLOGIN and must remain so. Instead of
granting it membership or using the postgres/admin/writer credential for
reporting, this milestone uses a separate **finsight_audit_reporter** direct
login with SELECT granted directly on the two ledgers. Writer and auditor
role memberships remain unchanged. Its default transaction is read-only,
and the report explicitly requests REPEATABLE READ READ ONLY. Catalog
checks verify the exact fixed database, direct login and effective role,
restricted attributes, no role memberships, both ledger SELECT permissions,
no table/column DML, and no privileges on other non-system ordinary relation
objects (including lending). PostgreSQL system catalogs are not isolated.
This is not a general-purpose database sandbox.

## Install and provision (local PostgreSQL 18 on port 5433)

1. Extract the ZIP outside the repo. Run the included verify_sources.py
   from the repo root by its extracted path. Stop on a mismatch.
2. Copy the new files in src/finsight, tests, sql, scripts, docs to the same
   paths in the repo. Do not copy the verifier itself.
3. In DBeaver, using the existing local postgres administrator connection
   to finsight_db, run the ENTIRE sql/008_create_audit_reporter.sql. Expected
   finsight_audit_reporter: rolcanlogin=false, rolsuper=false,
   rolbypassrls=false, rolinherit=false. It must not create any new data table.
4. In PowerShell open local psql:

   ```powershell
   & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p 5433 -U postgres -d finsight_db -W
   ```

   At the psql prompt:

   ```text
   SET password_encryption = 'scram-sha-256';
   \password finsight_audit_reporter
   \q
   ```

   Enter a new unique password twice at the hidden prompts. Use a secure
   credential manager. Do not reuse DB_AUDIT_PASSWORD, an analytics password
   or the postgres password. Do not share, paste into SQL, or commit the secret.
   The role is still NOLOGIN at this point.
5. In DBeaver run the ENTIRE sql/009_enable_audit_reporter_login.sql.
   Expected rolcanlogin=true and rolsuper/rolbypassrls/rolinherit=false.
   If any migration fails, roll back the failed transaction and resolve the
   reported prerequisite; do not overwrite or re-create an existing role.
6. Add **DB_AUDIT_REPORT_PASSWORD** to your private local .env, using the
   unique password you just set. Keep DB_HOST, DB_PORT, DB_NAME, all prior
   reader and writer credentials unchanged. .env remains ignored by Git.
   Do not put the password in .env.example. (An empty environment value
   deliberately blocks the login.)

## Validate

```powershell
python -m pytest tests/test_audit_report.py -v
python -m pytest -q
python -m finsight.audit_report_check
python -m finsight.audit_report --hours 24
```

38 new tests (677 expected full passing tests if the 639 prior baseline
is unchanged). The live check connects as the real reporter, validates the
read-only repeatable-read snapshot and privileges, proves lending access and
SET ROLE to writer/postgres are rejected, and reconciles both event totals
against independent SQL counts inside the same snapshot. It changes no
ledger, credentials, subjects, policies or business data and makes zero
LLM API calls.

Then run scripts/verify_audit_reporting.sql as the local admin in DBeaver.
The script reports the permissions matrix, uses SET LOCAL ROLE reporter in
a read-only transaction to independently count both ledgers, and shows auth
and tool denials and all-age stale candidates. A role simulation is not a
replacement for the direct login check. If comparing exact counts from a
previous Python report, use its printed UTC endpoints in the SQL predicates
and avoid concurrent audit activity while validating. Recent expected
counts depend on the time of the report, not hardcoded smoke-test totals.
Stale SQL candidates with unexpected event order/metadata are REVIEW
rather than STALE in Python.

## Usage and information protection

```powershell
python -m finsight.audit_report --hours 24
python -m finsight.audit_report --hours 168 --grace-seconds 180
python -m finsight.audit_report --hours 24 --details
python -m finsight.audit_report --hours 24 --fail-on-alerts
```

- Reporting hours: 1–168; default 24. Snapshot time is PostgreSQL server time,
  rendered UTC.
- Grace: 30–3600 seconds; default 120. It is measured from the last
  persisted event, not elapsed request execution.
- Default output is JSON aggregates only, without correlation, subject,
  credential or assignment IDs. Opt-in --details includes up to 20 recent
  and 20 unresolved correlations per ledger with opaque identifiers and
  for admin changes, previous/new roles and revision IDs. These are still
  sensitive operational metadata; keep private, do not post to GitHub.
- --fail-on-alerts exits 2 if any monitoring rule triggers, otherwise 0;
  connection/privilege/query/report failures exit 1 and emit no successful
  report. No rows or no rules triggered is not a claim of security.
- No SQL from the caller, free-form prompts, passwords, financial data,
  audit mutations, OpenAI calls, network alert delivery, or scheduler.
  Run the CLI on demand or integrate with an authorized scheduler later.

## Lifecycle and alert rules

Counts distinguish individual persisted events from correlations.
Event summaries use the report's time window. Whole correlations are built
using their history up to the snapshot boundary before filtering for
activity within the window. Older correlations with no terminal evidence
are included (all ages). Older malformed correlations with terminal evidence
are not reviewed outside the report window. MCP lifecycle summaries concern
tool calls; authentication/session events are reported separately.

Valid three-stage MCP calls (authorization success, tool start, tool
success) are completed; a denial/error after a completed handler is a
distinct release_denied/release_error, not a completed result. Admin
started/prepared/success is completed. Expected preflight denials and
terminal failures are distinct; unexpected sequences or inconsistent
metadata are review. An in-progress correlation becomes stale when its last
event reaches the grace threshold. Missing terminal evidence does not prove
failure or an attack. Success means persisted evidence of completion; not
proof the client actually received data or of transactional atomicity across
SQLite and PostgreSQL.

| Rule | Threshold | Scope |
|---|---:|---|
| AUTH_DENIAL_BURST | 5 distinct denied authentication/session correlations with auth_failed | last 15 min |
| ACCESS_DENIAL_BURST | 3 distinct denied tool correlations with rbac_denied/scope_denied/session_invalid | last 15 min |
| STALE_MCP_LIFECYCLE | 1 stale incomplete tool correlation | all ages |
| STALE_ADMIN_LIFECYCLE | 1 stale incomplete admin correlation | all ages |
| UNEXPECTED_LIFECYCLE | 1 reviewed correlation | report scope |
| AUDIT_RECORDED_ERRORS | 1 recorded error event | report window |

Thresholds are initial pilot decisions, not industry guarantees. Events
from validation smoke tests can trigger them (expected). Do not treat a
rule trigger as confirmed compromise. Denied/rejected counts are visible
even below thresholds. This report sees only persisted events; a writer
outage with no ledger evidence, missing logs and administrator tampering
cannot be independently detected. Reporter accesses are not themselves
added to the audited ledgers in this milestone. Alert rules are evaluated
on demand; no actual sending, retention, tamper-evident export or
continuous monitoring is implemented.

Current lifecycle queries scan/aggregate historical correlation records.
A 15-second statement timeout, bounded report window and 20,000 returned
correlations per ledger protect the local prototype; overflow aborts rather
than silently truncating summaries. The limit is not a bound on all database
work. Index/rollup/retention architecture for a high-volume deployment is
a future improvement. User-selected detailed lists are explicitly bounded.

Reference: PostgreSQL 18 SET TRANSACTION and OWASP Logging Cheat Sheet:
https://www.postgresql.org/docs/18/sql-set-transaction.html
https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html

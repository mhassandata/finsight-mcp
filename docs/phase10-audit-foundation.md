# Phase 10.4.1 — Audit storage and event contract

Starting point: Phase 10.3 passed local scoped login, tool denial and six
interactive security scenarios. Last reported regression was 547 passed,
1 skipped, 228 subtests. This package only adds files; it does not replace the
analytics, authentication, RBAC, RLS, agent or environment configuration.

## Scope and security design

- PostgreSQL schema `governance`, table `audit_events`, owned by trusted postgres.
- `finsight_audit_writer`: separate login, no role memberships; INSERT only on
  the ten defined event columns, not SELECT, UPDATE, DELETE, TRUNCATE, or
  recorded_at override. No lending schema usage or data privileges.
- `finsight_auditor`: separate NOLOGIN role for SELECT-only audit verification
  with trusted postgres SET LOCAL ROLE. Not an application user or MCP tool.
- Existing `finsight_reader` and `finsight_nano_reader` keep current lending
  permissions and cannot access the governance schema or audit table.
- Parameterized inserts, validated fixed vocabulary, database-generated
  timestamptz and UUID event/correlation IDs. No ad hoc JSON, raw prompts,
  SQL text, credentials, usernames, account/customer rows, or exception details.
- Subject ID is a pseudonymous application identifier, not anonymous data:
  restrict access and define retention before using real data.
- AuditError is uniform and the writer reports success only after commit.
  No analytics DB fallback or automatic retry. If the commit connection drops,
  persistence can be uncertain; reconcile by event ID, never assume rollback.

This is append-only **for the defined unprivileged roles**, not immutable
storage, cryptographic integrity or proof of truthful event origin. A trusted
database owner/admin or OS operator can still modify data. A stolen writer
password can insert fabricated schema-valid events; it cannot directly
update/delete via the granted privileges. The shared local host remains trusted.
Phase 10.4.1 adds a writer and foundation smoke test only; existing MCP calls
do not yet create audit events. Later 10.4.2 adds authenticated lifecycle/tool
hooks with fail-closed audit enforcement, including intent before execution
and outcome before release. Later 10.4.3 adds verification, operational
governance, retention planning, and integrity/availability design. No production
certification or legal compliance is claimed.

## 1. Install new files

Extract the archive to a separate directory. Copy the new files from its
src, sql, tests, scripts, docs directories into the corresponding project
directories. Do not overwrite any existing files; stop if there is a name
collision. No new dependencies beyond existing psycopg and python-dotenv.

## 2. Initialize audit storage

Close active FinSight clients. In DBeaver, confirm the connection is local
synthetic finsight_db as postgres:

```sql
SELECT current_database(), current_user, session_user, inet_server_port();
```

Execute the **entire** sql/005_create_governance.sql as a script
(Alt+X in DBeaver's usual default keymap). It is transactional, refuses existing
governance objects/role names and verifies the previous RLS prerequisites.
Expected: both new roles have rolcanlogin=false, rolsuper=false,
rolbypassrls=false. On any error, ROLLBACK and share only sanitized error
information; do not weaken a permission or remove a pre-existing object.

## 3. Provision only the audit writer login

In PowerShell from the repository root with .venv active:

```powershell
$pgPort = python -c "from dotenv import dotenv_values; print(dotenv_values('.env')['DB_PORT'])"
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p $pgPort -U postgres -d finsight_db -W
```

At the postgres psql prompt:

```text
SET password_encryption = 'scram-sha-256';
\password finsight_audit_writer
\q
```

Use a new, unique private random password (e.g. 32-byte hex from your
password manager). Do not reuse any existing password or FinSight bearer.
Do not send passwords in SQL text, chat or screenshots.

Back in DBeaver as postgres, execute the full
sql/006_enable_audit_writer_login.sql. It enables login only if the role
has a SCRAM verifier and the expected safe role attributes. This is a
one-time migration. Auditor remains NOLOGIN.

Privately append one new setting to the existing .env:

```dotenv
DB_AUDIT_PASSWORD=YOUR_NEW_PRIVATE_AUDIT_WRITER_PASSWORD
```

Replace the placeholder with the writer DB password. Keep all previous
configuration and .env ignored by Git. The writer chooses its own fixed
username, never DB_USER. Do not paste .env in chat.

## 4. Validate

```powershell
python -m pytest tests/test_audit.py -v
python -m finsight.audit_check
python -m pytest -q
```

Expected: 23 foundation tests (570 total passing if the previous 547 are
unchanged, plus existing skip/subtests). The live check uses the actual
writer login and proves explicit SQLSTATE 42501 privilege denials, not
generic exceptions. It rolls back every forbidden operation even if
incorrectly permitted. It appends a single foundation_check success event,
prints its event/correlation UUIDs after commit, and makes zero OpenAI requests.

In DBeaver execute scripts/verify_audit_foundation.sql as postgres.
This read-only verification shows the effective access matrix and the last
five foundation events through simulated NOLOGIN auditor. Match the exact
event ID and correlation ID shown in Python. The auditor is NOT a direct
login; only the writer is tested through real login.

Expected matrix:

| Role | Audit usage | Audit read | Audit append | Audit modify | Timestamp override | Lending usage |
|---|---|---|---|---|---|---|
| finsight_audit_writer | true | false | true | false | false | false |
| finsight_auditor | true | true | false | false | false | false |
| finsight_reader | false | false | false | false | false | true |
| finsight_nano_reader | false | false | false | false | false | true |

Then optionally rerun the existing scoped regression
`python -m finsight.rls_check` with your valid demo_risk application bearer
(not the writer password). Do not share either secret.

Do not commit yet if any validation fails. New writer does not record live
MCP security events until the next integration milestone.

## References

- PostgreSQL 18 GRANT: https://www.postgresql.org/docs/18/sql-grant.html
- PostgreSQL 18 CREATE ROLE: https://www.postgresql.org/docs/18/sql-createrole.html
- PostgreSQL 18 psql: https://www.postgresql.org/docs/18/app-psql.html
- OWASP Logging Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet

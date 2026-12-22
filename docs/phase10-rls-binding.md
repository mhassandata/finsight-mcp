# Phase 10.3.2 — PostgreSQL login and authenticated MCP binding

## Validated starting point

Phase 10.3.1 passed the user's actual PostgreSQL 18.3 RLS validation: all five tables, ten policies, full reader row sets, Nano reader row sets, negative RLS bypass test, 524 regression tests passed / 1 skipped / 211 subtests. Scoped counts are 792 customers, 1 product, 1,666 loans, 3,464 repayments, and 95,094 snapshots.

## Architecture and security boundaries

- Keep the existing full reader only for financial_analyst sessions and trusted standalone local operator/tests. An initialized MCP server with no authenticated tool context is denied; it cannot use the standalone reader fallback.
- The existing `demo_risk` principal must have role `risk_analyst` and match the explicit immutable subject ID in local configuration. Only that pilot subject uses `finsight_nano_reader`. Other restricted roles/subjects have no database entitlement yet and fail closed for DB access; local metadata-only tools remain available according to RBAC. No tool arguments or prompts can select a database identity.
- The scoped reader receives its own password, no full-reader membership and no privileged role capabilities. RLS remains enforced by PostgreSQL under its actual login identity.
- Every connection verifies actual session_user/current_user, read-only defaults, role safety, five protected tables, and effective SELECT-only table access. Scoped connections additionally reject outside-product rows in dimensions and child facts. No fallback to the full reader. No elevated credential is used in an analytics connection.
- Risk and scoped health responses include a fixed `data_scope` field. Scoped CLI checks that marker and prints a host-authored Nano Loan label on every financial response. The scoped pilot intentionally accepts only documented current-risk questions and does not use LLM fallback or conversational memory, even with --mode llm-only. Other scope/historical requests are refused. The full financial analyst retains the original hybrid assistant.
- The local OS account, local .env, code, PostgreSQL admin and existing connection configuration are trusted. The two passwords in a local .env are accessible to that OS account. This is not hostile-process isolation, real-data privacy, multi-tenancy certification, or production auth. Only use the synthetic database. Connection checks add work; remeasure performance later.

## Install

Extract the ZIP separately. From project root with active venv:

```powershell
$patch = "$HOME\Downloads\FinSight_Phase10_3_2_Binding"
python "$patch\verify_sources.py"
```

Adjust path if needed. Stop on MISMATCH; don't overwrite local changes.

Add `src/finsight/data_entitlement.py`, `src/finsight/scoped_agent.py`, `src/finsight/rls_check.py`, `sql/004_enable_nano_login.sql`, `tests/test_data_entitlement.py`, `tests/test_database_scope.py`, `docs/phase10-rls-binding.md`.
Replace `src/finsight/database.py`, `src/finsight/security_session.py`, `src/finsight/server.py`, `src/finsight/status.py`, `src/finsight/agent.py`, `scripts/verify_rls.py`. The last now takes an explicit --nano-login-enabled option for later catalog verification; the old default remains unchanged. Keep `verify_sources.py` outside the repo (temporary installer check). Do not commit .env or credentials. No new dependencies.

## Provision the actual restricted database login

1. Close active clients. Read the actual port from the repo .env without displaying other configuration. Use a secure credential manager to generate a unique random (e.g. 32-byte hex) database password. Do not reuse the application bearer, postgres password, or full-reader password. Never paste secrets into chat.

```powershell
$pgPort = python -c "from dotenv import dotenv_values; print(dotenv_values('.env')['DB_PORT'])"
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p $pgPort -U postgres -d finsight_db -W
```

Inside psql, confirm the database and admin identity, set SCRAM password encryption, then use the hidden-password command. The pilot is still NOLOGIN at this point.

```
SELECT current_database(), current_user, inet_server_port();
SET password_encryption = 'scram-sha-256';
\password finsight_nano_reader
\q
```

Enter the **new Nano reader database password** twice when psql prompts. PostgreSQL's psql password command avoids putting plaintext credentials into the SQL command history. The next migration checks for a SCRAM verifier before enabling login.

2. DBeaver: connect to local synthetic finsight_db as postgres. Execute the full `004_enable_nano_login.sql` script. Expect rolcanlogin true, rolsuper false, rolbypassrls false, rolcreaterole false. Stop on errors. Do NOT enable BYPASSRLS or grant membership in finsight_reader.

3. Edit the existing project's private .env; keep all existing DB_* full-reader values. Add these two entries once:

```dotenv
FINSIGHT_NANO_SUBJECT_ID=e5d81c9d93524b4197dcb888f911cbe7
DB_NANO_PASSWORD=YOUR_NEW_PRIVATE_NANO_DATABASE_PASSWORD
```

The subject ID above is the already-verified demo_risk subject from the user's output. If it changed, verify local identity and RBAC assignment before using the correct subject ID. Replace the password placeholder privately with the password entered in psql. A hex password avoids dotenv quoting ambiguities. Do not commit these values, show .env output, or send the password. The application bearer used later is a separate credential.

## Validate

```powershell
python -m pytest tests/test_data_entitlement.py tests/test_database_scope.py -v
python -m finsight.rls_check
```

Enter the existing valid demo_risk app bearer at the hidden prompt. Direct-login verification checks exact previously measured counts, inability to SET ROLE to the full reader, inability to disable RLS, and matching scoped database/MCP risk payloads. It also verifies explicit RBAC denial of get_lending_summary. It prints scope and only synthetic aggregate values. Expected: PHASE 10.3.2 DIRECT LOGIN / MCP BINDING: PASS, OpenAI requests 0. Do not treat generic failures as denial proof.

Then run the full existing tests:
```powershell
python -m pytest -q
```
Expected 547 passed, 1 skipped, actual subtests, if the 23 new tests are added to the 524 baseline.

Optional admin re-verification after login:
```powershell
python .\scripts\verify_rls.py --nano-login-enabled
```

Try the scoped assistant:
```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

Authenticate with the demo_risk bearer. Ask:
```text
What is our PAR30?
GLP
What is our PAR30 for Consumer Loan?
/exit
```
The first two should be scope-labeled values, the third must refuse (no substitution). Actual numbers are established by the live verifier, not guessed. Full financial analyst continues in original hybrid mode using demo_analyst bearer.

## What remains

Phase 10.3.3: run full live golden evaluation under the financial analyst, additional scope and revocation regression checks, capture latency, confirm documentation. This patch was tested with offline unit tests and existing RBAC/session tests; the available development sandbox lacks the actual MCP v2 SDK and PostgreSQL/psycopg. Windows direct login and SQL migration require the local verification above.

References:
- PostgreSQL 18 psql password command: https://www.postgresql.org/docs/18/app-psql.html
- PostgreSQL 18 row security: https://www.postgresql.org/docs/18/ddl-rowsecurity.html
- PostgreSQL 18 SET ROLE: https://www.postgresql.org/docs/18/sql-set-role.html

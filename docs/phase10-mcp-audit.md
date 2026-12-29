# Phase 10.4.2 — Live MCP Audit Integration

## Prerequisites

Phase 10.3.2 and 10.4.1 must already be working: the Nano Loan binding,
dedicated direct PostgreSQL logins, the insert-column-only audit writer, and
`governance.audit_events`. No new SQL migration, new dependency, or change to
the 12 MCP tool contracts is needed. Keep your existing private `.env`,
including `DB_AUDIT_PASSWORD`, and the existing security stores. Never upload
credentials, private stores, real customer data or raw private logs.

## Install

Extract the ZIP outside the repository. From the repository root, run the
included `verify_sources.py` by its extracted path. It reads the prior source
files without editing them. Stop on a mismatch, then reconcile local changes
before copying. Copy the archive's `src/finsight`, `tests`, `scripts` and
`docs` files into the corresponding repo directories. The source verifier
itself is an installation utility; do not copy it into the repository.

## Test

```powershell
python -m pytest tests/test_audit_integration.py tests/test_security_session.py tests/test_rbac.py -v
python -m pytest -q
python -m finsight.audit_check
python -m finsight.audit_integration_check
```

The last command uses a fresh credential for the existing `demo_risk`
subject assigned `risk_analyst`, which must be bound to Nano Loan product 1.
Enter the credential in the hidden prompt, never on the command line or in
chat. The check expects the previously validated synthetic November 30, 2026
GLP and PAR30. Close other FinSight clients during this check. It makes
zero OpenAI requests.

After a successful check, open `scripts/verify_mcp_audit.sql` in DBeaver
using your local administrator connection to `finsight_db` and execute the
whole script. If the session is in an aborted transaction, roll it back
first. It reads the previous 15 minutes under the separate
`finsight_auditor` role in a read-only transaction. Check the exact UTC
test window printed in the console; older unrelated events are not evidence
of this run.

Expected within the window:

| Event | Outcome | Scope | Reason |
|---|---|---|---|
| authentication | success | not_applicable | none |
| session | success | not_applicable | none |
| authorization (get_risk_summary) | success | nano_loan | none |
| tool_call (get_risk_summary) | started | nano_loan | none |
| tool_call (get_risk_summary) | success | nano_loan | none |
| authorization (get_lending_summary) | denied | unresolved | rbac_denied |
| session (no credential) | denied | not_applicable | auth_failed |

The three risk tool events share one correlation UUID. The denied lending
tool must have its own UUID and no tool-start or tool-success event. The
missing-credential probe must be denied even with a working audit writer.
The last probe uses a valid credential and a deliberately empty audit
writer configuration only in a child process. It must fail before starting
MCP, produce the fixed audit-unavailable diagnostic on stderr and emit no
protocol output. It cannot persist an audit event while its writer is
unavailable; it leaves the actual .env and database configuration untouched.
This is a configuration-outage simulation, not a real DB shutdown.

## Audit boundary

* The host's interactive authentication and MCP process session binding
  commit audit evidence before returning a usable session.
* The server guards every registered tool. The correlation ID is generated
  internally per attempt; no identity or audit fields come from the caller.
* On permitted invocation, the guard checks the authenticated subject, RBAC
  and data entitlement. It commits authorization and invocation-start
  evidence before running the body; revalidates after audit I/O and after
  execution; then commits the terminal event before returning a result.
  Existing scoped PostgreSQL connections and RLS continue to enforce the
  actual row access.
* A role denial or initial data-scope denial does not run the body.
  An expired/revoked session or rejected scope during execution suppresses the
  result. Ordinary body failures use a fixed reason code and sanitized MCP
  errors. If revalidation fails after the success commit, an additional
  authorization denial indicates that the completed result was suppressed.
* Audit writer failure denies execution or result release, depending on which
  stage failed. No analytics-reader fallback, raw exception output, or silent
  retry. A crash or ambiguous commit may leave a start event without terminal
  evidence; this is detectable, not an exactly-once guarantee.
* A tool success event means the handler completed, not that a business
  metric was available, nor proof the client received the response. Scope
  describes the approved entitlement, not proof of rows returned.
* Logs have only fixed event/reason codes, server timestamps, identifiers,
  roles, permitted scope, known tool names and elapsed timing. No raw prompt,
  raw arguments/results, SQL, password, token, username or customer IDs.

## Remaining governance work

This is the local trusted-host pilot. It is not a tamper-proof external audit
system. The writer cannot read or modify the ledger using its granted
privileges, but trusted database administrators retain administrative powers.
Administrative identity/policy changes, session close, SDK-level malformed or
unknown requests rejected before the decorator, client-local rejection,
alerting, retention, immutable external export and remote identity/network
security are separate work. Fail-closed auditing adds database connections
and commit latency; benchmark after the live validation. Record the new
regression count and actual audit readback before declaring the phase passed.

Reference: [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).

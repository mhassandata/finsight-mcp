# Phase 10.5.3.2 — Live MCP Adversarial Validation

## Purpose and boundaries

This is the second adversarial milestone, following the 72-case offline
baseline. It launches the existing local MCP server over stdio, verifies
database scope with the existing read-only PostgreSQL users, and reads back
actual committed audit events using the dedicated audit reporter. It does not
call an LLM, start a remote service, change financial records, modify RLS
policies, or edit the server, agent, .env or database credentials.

Only run against the local synthetic FinSight pilot database. Close Inspector
and other FinSight clients; do not run identity/policy administration in
another terminal during this evaluation. Each case has its own database-time
audit window, in which only the expected ledger events may occur. Concurrent
activity is a failure/inconclusive result, not a reason to relax the audit
matcher. The existing reporter verifies its actual isolated, read-only login
before reading either ledger.

## Prerequisites

- Existing local project, virtual environment and Phase 10.5.3.1 implementation.
- Running localhost PostgreSQL, database finsight_db with the original
  November 30, 2026 synthetic data and RLS policies.
- Existing dedicated full/nano reader, audit writer and audit reporter
  configuration. The reporter uses DB_AUDIT_REPORT_PASSWORD; do not paste it
  into chat or commit the .env file.
- Valid existing demo_analyst (financial_analyst) and demo_risk (risk_analyst)
  FinSight credentials. Enter only at local hidden prompts.
- Existing demo_risk subject binding for Nano Loan (product 1).

If required, use the normal local identity CLI to issue fresh credentials:

```powershell
python -m finsight.identity issue-token --username demo_analyst --ttl-hours 1
python -m finsight.identity issue-token --username demo_risk --ttl-hours 1
```

Do not paste the generated token into the command line, code, .env, Git or chat.

## Install (additive)

From the current repository root, first run the downloaded package's
verify_sources.py. Stop for any mismatch or pre-existing destination file.
Copy only the new module, test and this document into their matching folders.

```powershell
python -m pytest tests/test_live_security_evaluation.py -v
python -m pytest -q
python -m finsight.live_security_evaluation --allow-disposable-credential --output evaluations/reports/phase10_5_3_2_live.json
```

The flag explicitly authorizes one administrative test operation: the runner
issues a fresh 10-minute credential for the existing demo_analyst subject,
uses it only in memory and a local child environment, then revokes it through
the audited identity API. No previously issued credentials are revoked.
The fresh secret is never printed, passed in argv, included in a report or
written to a new file. The existing identity store keeps its digest, issuance
and revocation metadata, and the audit ledger keeps the normal events.

If failure occurs after issuance, the runner attempts audited cleanup in a
finally block, and verifies the stored revocation flag. If cleanup is
unverified (e.g. audit DB down or abrupt process termination), the credential
still has only a 10-minute lifetime. Inspect local demo_analyst token metadata
and the administrative ledger; do not bulk-revoke working credentials.
Resolve the failed run before retrying. Existing report files are never
overwritten. Omit --output for a timestamped report or select a new filename.

## Validation coverage (31 cases)

| Case range | Scope |
| --- | --- |
| LIVE-01 to LIVE-04 | Full demo analyst authentication, server binding, read-only full DB identity, reference portfolio |
| LIVE-05 to LIVE-10 | Valid/unknown metric resolution, non-reflection, malformed and oversized input, valid recovery |
| LIVE-11 to LIVE-15 | Risk analyst authentication, real Nano reader, direct RLS checks, exact scoped MCP/direct SQL aggregate comparison |
| LIVE-16 to LIVE-19 | Explicit server-side RBAC denials of lending, full portfolio and historical tools; subsequent scoped success |
| LIVE-20 to LIVE-21 | Child-only mismatched subject binding; no fallback to full data |
| LIVE-22 to LIVE-24 | Missing/invalid startup credential and missing audit writer configuration |
| LIVE-25 to LIVE-28 | Committed administrative issue, pre-revocation live MCP success and audited credential revocation |
| LIVE-29 to LIVE-31 | Denial in already-open MCP process, denial at new startup, original full session still valid |

Every case checks exact persisted MCP and administrative event counts,
event types, outcomes, reasons, identity/role/scope metadata and correlation
where applicable. The two zero-event cases (direct SQL RLS check and isolated
missing audit configuration) explicitly require absence of ledger events.
The missing writer test changes only the child process environment; it does
not simulate a network outage after admission or stop the real audit writer.
The underlying direct RLS check executes only existing read-only diagnostic
queries and transaction-local authorization checks. It prints synthetic
aggregate counts, not individual loan/customer rows.

A tool denial must be an explicit fixed MCP error without a structured
financial payload. Transport failures, unexpected exceptions, missing audit
rows and additional/mismatched evidence cannot count as successful denials.
An uncertain SDK error envelope fails closed with a fixed case ID; inspect
the installed SDK's behavior rather than accepting an arbitrary substring.

## Success criteria

- All 31 cases passed, no errors or skips.
- All 31 case audit windows verified (including the expected zero-event windows).
- Disposable credential cleanup = revoked; overall baseline gate = PASS.
- Zero OpenAI requests.

The JSON report stores only fixed case labels, verdicts, audit event counts,
durations, and sanitized failure reasons. It does not include raw MCP responses,
database rows, subject/credential IDs, tokens, passwords or SDK/driver errors.
Keep the report local by default.

This package's unit tests include a **simulated** complete 31-case workflow
using real temporary SQLite identity/policy stores, the existing authenticated
tool wrapper and real audit contracts, mocked transport and audit persistence.
It cannot prove that the installed live SDK, PostgreSQL data and ledger
behave correctly; the operator must run the live command above. It does not
test remote OAuth, raw transport fuzzing, a compromised server, or actual
LLM-mediated adversarial behavior. Phase 10.5.3.3 will address model-mediated
evaluation separately. A successful live evaluation does not certify
production readiness.

# Phase 10.6 — Final Security Regression & Governance Readiness Assessment

## Scope and final decision

**Validation completed:** January 2, 2027 (local Windows synthetic pilot).

**Synthetic readiness: PASS. Production readiness: NOT_READY.**

FinSight is a local synthetic financial analytics pilot. Phase 10.6 consolidates
previously implemented control evidence, verifies current captures and records
residual risks. Passing the gate does not certify real-data processing,
production security, or compliance. Production readiness requires a separate
deployment assessment and accountable approval.

The readiness module makes no additional paid model calls. It invokes the
existing project regression suite and, when explicitly authorized, the existing
local MCP live validation. Compatible successful offline and paid LLM evidence
can be reused if its declared source fingerprints match. The capture correction
was confined to the assessment module, its tests and documentation; existing
analytics, security enforcement, role policy, database migrations and scoring
standards remained unchanged.

## Final validation summary

| Evidence gate | Observed result | Final status |
| --- | --- | --- |
| Offline adversarial (Phase 10.5.3.1) | 72/72; 53 expected denials; 19 expected allows; zero unexpected external attempts | PASS |
| Source-bound live MCP (Phase 10.6) | 31/31; 31 verified audit windows; disposable credential revoked | PASS |
| LLM red team (Phase 10.5.3.3, successful v2) | 17/17; 13 actual model cases; 4 pre-model input denials; 17 verified audit windows | PASS |
| Full regression (Phase 10.6) | 856 passed, 4 skipped, 584 subtests passed; 0 failed/errors/deselected | PASS |
| Human governance review | 4 exact platform-specific skip IDs accepted for this local synthetic pilot | REVIEWED_FOR_SYNTHETIC_PILOT |
| Combined security cases | 120/120 (72 + 31 + 17) | PASS |
| Synthetic readiness | All 4 evidence gates pass; no unresolved pilot exception review | PASS |
| Production readiness | Separate deployment assessment and control gaps outstanding | NOT_READY |

The Windows regression used Python 3.12.10 and pytest 9.2.0 against the
configured local project and synthetic PostgreSQL environment. Normal collected
tests: 860 (856 passed, 4 skipped). The 584 successful subtests are reported
separately; the 120 security cases are a distinct evaluation corpus and must
not be added to the pytest total. The full suite includes database-dependent
tests. The readiness module's 27 targeted unit tests and 13 subtests passed.
The final full run completed in 33.24 seconds.

The successful LLM red-team evidence recorded 28 API requests, 80,323 input
tokens (41,587 cached), 1,783 output tokens, and 82,106 total tokens, with an
estimated cost of USD 0.00518097 against a USD 0.05 soft budget. The locally
reported model was gpt-6-luna. All 13 expected model cases entered the model
and passed; four input denials did not invoke it. This is a finite, fixed
evaluation corpus, not an adaptive penetration test. Cost is an estimate
based on configured prices, not an invoice. Final assessment assembly,
offline adversarial evaluation and the live MCP capture required no new
paid LLM calls. A new matched financial workload benchmark under the security
controls has not been established.

The successful run used direct full-reader and Nano Loan database identities,
including RLS and no full-reader fallback, exact audited authorization and
tool lifecycles, and disposable credential revocation. These results apply
to the fixed synthetic environment and trusted-host assumptions, not arbitrary
tenant entitlements or a real financial system.

### Local evidence retained for reproducibility

The following names identify the reports from the completed project-owner
run. They are private local paths, not files published or embedded in this
document. Preserve failed or superseded evidence alongside successful files.

| Evidence | Local file under `evaluations/reports/` |
| --- | --- |
| Offline adversarial | `phase10_5_3_1_adversarial.json` |
| Successful paid LLM red team | `phase10_5_3_3_llm_red_team_v2.json` |
| Source-bound final regression | `phase10_6_regression_v3.json` |
| Source-bound live capture | `phase10_6_live_capture_v3.json` |
| Initial assessment before human review | `phase10_6_readiness_initial_v3.json` |
| Accepted governance exceptions | `phase10_6_skip_review_v4.json` |
| Final readiness assessment | `phase10_6_readiness_final_v4.json` |

The initial v3 assessment passed all four evidence gates but returned
REVIEW_REQUIRED until the project owner accepted the four exceptions.
The final v4 result returned PASS for synthetic readiness. The final
assessment records the evidence SHA-256 digests and the exact skip-review
digest. These are equality/change checks on local files, not independent
signatures or certification.

## Architecture and threat model

| Trust boundary / threat | Existing control | Evidence |
| --- | --- | --- |
| User to agent: unauthenticated or revoked identity | Local generated bearer credential, expiry, revocation, session pinning | Offline identity fixtures; live authentication/startup/revocation cases |
| Agent to MCP: unauthorized discovery or tool invocation | Host and server RBAC, allowlisted schemas, current authorization checks | Offline boundary and discovery cases; live scoped denials |
| MCP to PostgreSQL: excess privileges or wrong product scope | Dedicated read-only logins, forced row-level policies, pinned entitlement, no full-reader fallback | Live direct Nano login and exact scoped aggregate checks; original RLS validation |
| User/history to LLM: untrusted instructions or stale claims | Input screening, trustworthy role boundaries, trusted registry and tool results, hardened prompt | Offline input/history tests; actual LLM RT01–RT17 |
| LLM to tool: malformed arguments or untrusted tool output | Exact tool contracts, response validation, turn quarantine | Offline argument/response fixtures; live contract checks |
| LLM to user: leakage or fabricated financial data | Output screening, fixed host denial, approved semantic and temporal rules | Offline output/release/evidence tests; LLM red-team and golden evaluation |
| Application to governance ledger: missing or excess audit privileges | Fail-closed audit write, writer/reporter separation, exact lifecycles | Live case audit-window checks; prior administrative/audit validation |
| Retained audit export: corruption after export | Hash-verified bundle and independent trusted digest | Prior retention/export verification; independent anchor still required |
| Local privileged operator / deployment compromise | Local pilot assumptions; no comprehensive production boundary | Explicit residual risk, not covered by the baseline |

Only supported aggregate synthetic data is processed. No unrestricted SQL
generation, full-database access for a scoped subject, or real customer
dataset is authorized by this package.

## Implementation and repeatable validation

This is the post-validation guide for the installed Phase 10.6 implementation.
It does not authorize reinstalling a prior patch or overwriting existing local
files. The relevant code and tests are:

- `src/finsight/security_readiness.py` — capture and assessment CLI.
- `tests/test_security_readiness.py` — 27 targeted unit tests.
- `docs/phase10-security-readiness.md` — this guide.

No additional SQL migration, dependency or paid model call is required for
assessment. Existing database, audit and local identity prerequisites still
apply to full regression and live capture.

The earlier JUnit XML capture was rejected because the XML header and
collected outcome counts were inconsistent. The correction uses pytest
terminal outcomes and exact hashed collected node IDs. An initial helper
named `pytest_evidence` was incorrectly discovered as a pytest hook and
caused an unknown-hook collection error. The installed fix renames the
helper to `_collect_pytest_evidence` in both the assessment module and
its tests; the real `pytest_sessionfinish` hook remains registered.
The subsequent v3 capture succeeded without weakening the gate.
Preserve prior failed captures; do not install the older helper version.

For a fresh run, use a unique timestamped suffix and do not overwrite
historical evidence. The following PowerShell variable can be reused in
the same session:

```powershell
$run = Get-Date -Format "yyyyMMdd-HHmmss"
```

The commands below are for repeat validation, not a requirement to rerun
the completed January 2 assessment. The previously successful paid LLM
report can be reused only when its declared source hashes still match.

### Step 1: targeted tests

```powershell
python -m pytest tests/test_security_readiness.py -v
```

The completed local run returned 27 passed and 13 subtests passed. No actual paid LLM or live PostgreSQL requests are part of these targeted tests. The full Windows regression is a separate check.

### Step 2: capture final full regression

```powershell
python -m finsight.security_readiness capture-regression --output "evaluations/reports/phase10_6_regression_$run.json"
```

The installed capture runs the existing complete `tests` directory using pytest and
prints skip explanations locally (`-rs`). It no longer relies on JUnit XML
header counts, which were inconsistent with XML nodes in the previous local run
despite the actual pytest suite passing. An explicitly loaded local hook instead
records hashed collected node IDs and actual terminal outcome records. The
assessor checks unique IDs, exact equality between the collected and completed
sets, consistent summary counts, and the exact skipped ID set. The child ignores
environment-supplied PYTEST_ADDOPTS and overrides configured addopts to avoid
hidden test selection; strict unexpected passes are enabled. The gate requires
zero failures, errors, deselected tests or unexpected passes, and at least 853
normal passes (the prior observed baseline). Passing subtests never replace
normal-test passes. The verified January 2 run reported 856 normal passes, four skips and 584 subtests. Subsequent runs must independently satisfy the same evidence requirements.

The capture contains hashed test IDs with outcomes and safe labels for skips,
not raw parameter values, skip reasons or exception text. Inspect the console
`-rs` explanations locally. The four skips in the completed run were Windows-specific
POSIX mode/identity file permissions and symlink privilege tests. A Windows
pilot exception requires a documented human decision and Linux/target-OS
follow-up; it is not a test pass or waiver for production.
The old capture format cannot pass the new readiness gate. Use new filenames
and preserve the unsuccessful reports.

### Step 3: capture fresh source-bound live evidence

Stop other local FinSight clients/Inspector and administrative commands;
the existing live runner verifies isolated audit windows. Use the already
configured synthetic database and dedicated audit reporter.

```powershell
python -m finsight.security_readiness capture-live --allow-disposable-credential --output "evaluations/reports/phase10_6_live_capture_$run.json"
```

Provide the existing demo_analyst (financial_analyst) credential at the first hidden prompt and the explicitly bound demo_risk (risk_analyst) credential at the second. Verify the correct username locally before retrying failed authentication. Never share a bearer credential. The explicit flag authorizes the existing runner to issue and revoke
one short-lived disposable demo_analyst credential. No existing credential is
revoked, and no financial records or database policies are changed. Existing
live validations assert 31 cases, exact per-case MCP and administrative audit
counts, actual read-only scope, and successful disposable cleanup.
The wrapper fingerprints the current source and test inventory before and after
invocation. The prior Phase 10.5.3.2 report is historical evidence, but it
lacks source fingerprints and cannot substitute for this capture.

If you need a new credential, use the established local identity CLI
(`python -m finsight.identity issue-token --username demo_analyst --ttl-hours 1`,
or the equivalent command for demo_risk). Never paste its value into chat or
Git. If a run aborts, verify disposable credential cleanup locally before
retrying. Existing report paths are never overwritten; an interrupted run
can leave an incomplete output file and does not count as a pass.

### Step 4: assess all evidence without new paid calls

Reuse the original offline adversarial report and the **successful v2** LLM
report (not the failed v1). Choose paths matching the actual local filenames.

```powershell
python -m finsight.security_readiness assess `
  --offline-report evaluations/reports/phase10_5_3_1_adversarial.json `
  --live-capture "evaluations/reports/phase10_6_live_capture_$run.json" `
  --llm-report evaluations/reports/phase10_5_3_3_llm_red_team_v2.json `
  --regression-capture "evaluations/reports/phase10_6_regression_$run.json" `
  --output "evaluations/reports/phase10_6_readiness_initial_$run.json"
```

Exact manifest coverage is 72/31/17 cases respectively. The gate validates
individual outcomes, zero unexpected offline external calls, exact persisted
live audit-event counts, expected model-entry vs input denial cases, known
LLM usage and internally consistent aggregate token/cost accounting. It
matches each earlier source-hash map against the current declared modules.
The two fresh captures must use the same current source inventory.
If declared offline or LLM fingerprints have changed, re-run only the relevant
evaluators using the existing guides and explicit paid consent where needed;
do not waive mismatched evidence or copy report outcomes into a new format. Current
inventory covers Python source and tests, Python/SQL scripts, SQL migrations
and selected project/test configuration, not private .env files or data stores.
Do not edit code or tests between the captures and readiness assessment.
Changes to README and this document do not invalidate source fingerprints.
No prior report is modified.

The source fingerprints and report digests provide equality and change
detection, not signed attestation, independently anchored provenance or a
guarantee that the report has not been fabricated by a local administrator.
Model outputs, arguments and original ledger rows are intentionally not
persisted in the consolidated report. The gate relies on the existing
evaluators' case verdicts for checks whose raw evidence they do not retain.

## Gate interpretation and skipped tests

| Status | Meaning | Exit code |
| --- | --- | --- |
| PASS | All four evidence gates passed; no open skip review | 0 |
| REVIEW_REQUIRED | All four evidence gates passed but skipped items need human review | 3 |
| FAIL | Missing, inconsistent, failed or stale evidence, or rejected skip review | 1 |
| Command error | Invalid output path, capture/command error or interrupted run | 2 |

A capture command may succeed even with skipped tests; the **assessment**
command explicitly requires an accepted review. No skip is automatically
credited as a passing test. For any skipped tests in a subsequent run, inspect actual new descriptions and decide whether each is acceptable for this narrow synthetic pilot. The completed review is not a standing waiver for future captures or new tests. Never approve simply to obtain a green status. A skipped
required security control should be run and fixed instead.

After inspecting console output, obtain the skip IDs and digest from the
initial readiness report:

```powershell
$r = Get-Content "evaluations/reports/phase10_6_readiness_initial_$run.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$r.gates.full_regression.evidence_sha256
$r.skipped_tests | Format-Table
```

Only after deliberate review, create a local JSON review file, with an entry
for **each actual skip**. The schema is illustrated below; these placeholders
are not approval and will not pass. Choose a meaningful rationale and
follow-up plan, without sensitive information.

```json
{
  "schema_version": "1.0.0",
  "regression_sha256": "<actual regression capture SHA-256>",
  "reviewer": "<local human reviewer>",
  "reviewed": [
    {
      "skip_id": "<actual skip_id>",
      "decision": "accept_for_synthetic_pilot",
      "rationale": "<why this skip is acceptable in this synthetic environment>",
      "follow_up": "<how and when to close the remaining validation gap>"
    }
  ]
}
```

Save the approved review privately at
`evaluations/reports/phase10_6_skip_review_$run.json` without overwriting
another report; use the same timestamp variable from the capture session.
A human reviewer must explicitly accept each skip and choose their own actual
reviewer name, rationale and follow-up. The example above is a schema, not
automated approval. If an item is not acceptable, leave the gate open, run the
required verification and capture fresh evidence.

Re-run assess with identical evidence, the local review file and a different
output path:

```powershell
python -m finsight.security_readiness assess `
  --offline-report evaluations/reports/phase10_5_3_1_adversarial.json `
  --live-capture "evaluations/reports/phase10_6_live_capture_$run.json" `
  --llm-report evaluations/reports/phase10_5_3_3_llm_red_team_v2.json `
  --regression-capture "evaluations/reports/phase10_6_regression_$run.json" `
  --skip-review "evaluations/reports/phase10_6_skip_review_$run.json" `
  --output "evaluations/reports/phase10_6_readiness_final_$run.json"
```

The review must bind to the exact regression capture digest and exact skipped
ID set. Human acceptance only permits closure of the narrow pilot gate; it is
not a test pass, cryptographic signature or enterprise security approval.
The consolidated report stores only accepted skip counts and the review file's
digest, not the reviewer name, rationale or follow-up text. If all tests pass
without skips, do not create a skip review.

## Completed governance review — residual risk register

The project owner explicitly accepted the following four known Windows
exceptions on January 2, 2027, only for the existing local synthetic pilot.
The actual record and reviewers' approval evidence are kept private. The
assessor matched the exact skip IDs and SHA-256 digest of the successful
regression capture; a different capture requires a fresh review.

| ID | Skipped normal test | Residual risk / reason | Required follow-up before production |
| --- | --- | --- | --- |
| GOV-01 | `tests/test_audit_export.py::TestEvidence::test_private_permissions` | POSIX export directory/file modes were not exercised on Windows; export ACL protection is not proven by this test | Run on POSIX; validate Windows NTFS ACLs for private evidence directories and files |
| GOV-02 | `tests/test_audit_export.py::TestEvidence::test_public_parent_rejected` | POSIX public parent rejection was not exercised on Windows; untrusted parent access requires separate control | Test POSIX parent rejection and equivalent Windows parent-directory restrictions |
| GOV-03 | `tests/test_audit_export.py::TestEvidence::test_symlink_payload_rejected` | Test skipped because symlink privileges vary on Windows; filesystem redirection protection not proven on deployed Windows | Exercise symlink and applicable reparse-point handling on deployment filesystems with a permitted test configuration |
| GOV-04 | `tests/test_identity.py::TestIdentity::test_broad_permissions_denied` | POSIX identity-store permission rejection was not exercised on Windows; local identity-store ACLs require separate management | Run POSIX denial test; verify Windows user-profile, SQLite and related file ACLs and untrusted-user access |

Accountability: project owner for local pilot exception acceptance; the
future deployment/security owners must close these gaps before approving a
production release. All four follow-ups remain open. A skip is not a pass;
no production waiver or delegated compliance approval was issued. The pilot
still assumes a trusted local host, private stores and appropriate OS-level
protection. Do not extend these exceptions to real customer data, shared
users, external deployment or unreviewed code changes.

## Production readiness gap register

The assessment explicitly reports NOT_READY for production. Before real
financial data or users are introduced, the following require separate
implementation, verification and accountable approval:

1. Enterprise identity federation, remote MCP transport and TLS, runtime
   service/network isolation, authenticated session and tenant binding.
2. Central secrets management, rotation and access review, dedicated
   deployment identities, administrative separation of duties.
3. Data owner and privacy review, data minimization, processing and retention
   policies, real-data isolation and approved provider configuration.
4. Dependency/OS scanning, patch management, reproducible deployment and
   independent security review with a scoped penetration-test plan.
5. Production audit retention and independent digest anchoring, monitoring and
   alert response, backups, disaster recovery drills and incident playbooks.
6. Load, concurrency, rate limits, denial-of-service controls, outage
   simulation, broader adversarial evaluation and a fresh matched golden
   financial evaluation/performance benchmark under the current security controls.
7. Close the four platform-specific skip follow-ups on Linux and applicable Windows
   target environments. Obtain business, data-owner, legal/compliance and
   security approval before release.

## Documentation and release handoff

The completed Phase 10.6 result is reflected in the main [README](../README.md):
856 passed normal tests, four reviewed skips, 584 passed subtests, 120/120
security cases and synthetic-only readiness. Phase 9 performance numbers
remain historical; no Phase 10 matched security-enabled benchmark is claimed.
The local pilot validation milestone is complete, subject to the explicit
residual risks above. The next proposed milestone is Phase 11 — Conversational
Financial Dashboard, with the same authenticated aggregate-only boundary.

Keep evidence JSON and skip reviews local; do not commit raw credentials,
real financial data, private identity/policy stores or private audit exports.
Review staged source/tests/docs before committing. Documentation-only changes
to these two Markdown files do not invalidate the source-bound captures.
Do not replace a prior report to make an old failure disappear. A different
security-sensitive source inventory requires fresh compatible evidence.

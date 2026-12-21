# Phase 10.2 — Role-Based Access Control

## Prerequisite and scope

Phase 10.1.2 passed 490 tests, 1 expected POSIX-specific skip and 206 subtests in the Windows environment. Missing-credential startup was denied, authenticated MCP discovery and health passed, and two historical financial questions (GLP and PAR30) returned the correct October 2026 values with zero OpenAI requests. The full authenticated live golden-dataset benchmark was not supplied.

This patch adds mandatory **tool-level authorization** to the local authenticated STDIO implementation. Authentication alone no longer grants access. It does not implement data row-level security (RLS), metric-level filtering, centralized SSO, multi-tenant isolation or remote security. Continue using synthetic data only.

## Role and permission matrix

| Role | Common tools (5) | Lending summary + period flow | Portfolio summary | Risk summary | Historical portfolio, monthly trends, data coverage |
|---|---|---|---|---|---|
| financial_analyst | Allow | Allow | Allow | Allow | Allow |
| lending_analyst | Allow | Allow | Deny | Deny | Deny |
| portfolio_analyst | Allow | Deny | Allow | Deny | Deny |
| risk_analyst | Allow | Deny | Deny | Allow | Deny |
| auditor | Allow | Deny | Deny | Deny | Deny |

Common tools: server health, list metrics, metric definition, resolve business term, resolve reporting period. These expose metadata, schema definitions and health, but not analytics result payloads. Server health includes technical metadata and snapshot dates; the auditor role is a trusted local technical reviewer, not a general public user.

The full financial analyst can use all 12 existing tools, including the mixed-category historical/trend payloads. Those bundled tools and data coverage (record counts) are deliberately denied to restricted roles until capability-level/metric-level controls are implemented. This protects the full result contract rather than returning partially filtered, potentially misleading data. Each allowed summary exposes its entire existing bundle (e.g., risk summary includes GLP); this is **tool-level**, not per-field or per-customer authorization.

## Enforcement design

- One explicit role assignment per immutable identity subject ID. No automatic assignment, no wildcard privileges and no admin role inside MCP.
- The policy store is a new private SQLite file under the current user's home directory, separate from both the existing identity DB and financial PostgreSQL. Missing, malformed, unsupported or unavailable policy store and missing assignments deny access. Do not commit either SQLite database.
- Enrollment and role administration are offline local OS-operator commands. The auth layer validates the bearer token and independently loads a role assignment from trusted storage. No user prompt or model/tool argument can select a role.
- Client and server pin the assignment ID and role. Reassigning even the same role generates a new revision. Revocation/removal, expiration, policy changes or a store outage terminate the session. Existing conversation memory cannot be used in a renewed identity/role session. Policy is checked at every authorization decision, before execution and before result release.
- The client/LLM tool list is filtered to the role's allowlist. Raw MCP protocol tool discovery can still expose all 12 schema names and descriptions; the server wrapper independently denies calls to unauthorized tools before financial work. Client filtering is not the security boundary.
- All original server tool names, financial code, tool arguments and golden questions remain unchanged. The shared authentication wrapper now enforces RBAC; server.py requires no change.
- No role or credential is sent in the model messages. /whoami displays sanitized role, subject and allowed tool names locally. A role with a missing/restricted tool can receive an explicit denial or a failed analytical request; prompt-generated text is not a separate authorization boundary.
- Only financial_analyst can start the existing full golden live evaluation because it covers all financial categories. It still uses the soft evaluation budget and may incur LLM charges.
- The local OS account must be trusted. POSIX owner-only filesystem checks are included; Windows user-profile ACLs must be managed externally. A same-account operator with access to code, PostgreSQL credentials or stored reports can bypass the prototype. An already running query cannot be interrupted by permission changes but its tool result is rechecked before release. This is not yet production certification.

## Install

Extract the ZIP separately. From your repo root and active venv, preflight before replacing:

```powershell
$patch = "$HOME\Downloads\FinSight_Phase10_2_RBAC"
python "$patch\verify_sources.py"
```

Adjust the path to the actual extraction folder. If MISMATCH, do not overwrite local changes. The script validates the previous identity module, security module, server, clients, and previous security test source; no patch is applied automatically.

Add: src/finsight/rbac.py, src/finsight/rbac_check.py, tests/test_rbac.py, docs/phase10-rbac.md.
Replace: src/finsight/security_session.py, src/finsight/agent.py, src/finsight/evaluation_runner.py, tests/test_security_session.py. The latter now explicitly provisions a temporary full-access role for each previous auth test and uses registered tool names; all 23 previous tests remain.

No additional dependencies or PostgreSQL schema changes.

## Initialize and test

1. From the repo root with existing venv:

```powershell
python -m finsight.rbac init
python -m finsight.rbac assign --username demo_analyst --role financial_analyst
python -m finsight.rbac roles
python -m finsight.rbac list
```

Initialize once; it will not overwrite an existing store. This explicit grant is for the existing local synthetic-data demo subject, not a real employee. Before assigning a role, that subject cannot start an analytics session. Do not change real-user entitlements without approval.

2. Automated tests (no DB/LLM calls in the new tests):

```powershell
python -m pytest tests/test_rbac.py tests/test_security_session.py -v
python -m pytest -q
```

Expected local Windows total: 514 passed, 1 skipped, plus actual subtests (24 new RBAC tests; 23 updated pre-existing security tests). Development workspace verified all 47 targeted tests; actual Windows SDK and DB integration must be verified locally.

3. Full role smoke (no OpenAI model calls):

```powershell
python -m finsight.security_check
```

Use the existing valid demo_analyst credential privately. Expected healthy authenticated MCP, 12 discovered tools, zero API requests. The interactive CLI with this same credential should print Authorized role: financial_analyst and Authorized tools: 12. /whoami should show the local role.

4. Restricted role smoke. Enroll a separate synthetic risk subject so the full analyst assignment is preserved:

```powershell
python -m finsight.identity create-user --username demo_risk
python -m finsight.rbac assign --username demo_risk --role risk_analyst
python -m finsight.identity issue-token --username demo_risk --ttl-hours 8
python -m finsight.rbac_check
```

Paste the new risk credential at the hidden prompt (never share issuance output). Expected:

```text
Authentication successful.
Authorized role: risk_analyst
Authorized tools: 6
ALLOW: get_risk_summary
DENY: get_lending_summary
RBAC smoke test: PASS
OpenAI requests: 0
```

The check deliberately attempts the unauthorized lending tool directly at the server boundary, not merely through filtered UI discovery. An unrelated database/transport error is not accepted as authorization denial. If the installed SDK transforms exceptions into an opaque error, report the sanitized smoke output and investigate; do not treat it as passed.

5. Optional full live benchmark, after local checks pass. Use the financial_analyst credential:

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase10_2_hybrid.json
```

Use a new path if it exists. This may incur API charges. Expected 15/15 golden cases with 14 deterministic and one LLM fallback; confirm actual result. Security checks add work; do not claim Phase 9 latency without measurements. Existing Phase 9 reports remain immutable.

A trusted operator can remove a role with `python -m finsight.rbac unassign --username demo_risk`; current sessions must fail upon the next verification. To restore testing, assign the intended role and start a new client session. Do not send credentials or identity DB files.

## Next milestone

Phase 10.3 — PostgreSQL row-level security and data entitlements. Verify least-privilege database roles, session/transaction scoped identity, explicit data scopes and leakage regression tests. Continue treating full analytics tools as synthetic-data-only until that security work is complete.

Reference: https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

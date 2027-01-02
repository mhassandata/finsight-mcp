# Phase 11.3 — Authentication & Role-Based Dashboard

Status: implementation and offline validation complete; local live acceptance pending.
Scope: loopback-only, read-only synthetic pilot. Production readiness remains NOT_READY.

## Authentication boundary

The dashboard authenticates an existing FinSight credential via `application_service.login(..., allow_paid=False)`. A successful login requires a valid role/scope pair and a healthy authenticated MCP connection. The browser cannot assign an identity, role, entitlement, database login, or model budget. The existing application service, MCP guards, RBAC, PostgreSQL RLS and required audit integration remain authoritative; the dashboard presentation policy only narrows permissible UI actions.

A controller belongs to one Streamlit session; do not place it in a global cache, resource cache, shared service singleton or serializable persistence layer. Only validated answers and minimal presentation metadata are retained in dashboard history (at most 12 displayed answers). Raw prompts are not displayed in the transcript. Credential input is a masked field cleared on submit; no raw credential is recorded in dashboard display state or logs. The existing trusted application session necessarily retains the credential in memory for validation and MCP communication until close. Do not share credentials, environment files, or audit ledgers.

## Role policy

| Role | Scope | Conversation workspace | Examples |
| --- | --- | --- | --- |
| financial_analyst | all_products | Portfolio conversation | Latest and historical GLP, verified-context PAR30 follow-up, monthly fee collection, risk comparison |
| risk_analyst | nano_loan | Nano risk conversation | Current GLP, PAR30, delinquency, active loans |
| Other roles, unknown or inconsistent scope | none | Not allowed | None |

Both supported roles can view their own Session overview, verify MCP health, reset their conversation, and sign out. The host resolves fixed example IDs using the authenticated role and scope; a stale, unknown or cross-role example cannot dispatch a query. The PAR30 follow-up requires verified conversation context; later routing and period validation remain the application service's responsibility. No caller-supplied role or SQL is accepted. A Nano analyst cannot use the dashboard to query all products or unrestricted historical portfolio results.

## Session lifetime and failed sign-in handling

- Idle deadline: 15 minutes since the last explicit authenticated action. Accepted navigation, submitting a question, clearing conversation or refreshing health counts as activity. Rendering and the heartbeat do not extend the idle deadline.
- Absolute deadline: 8 hours from the initial validated identity. Activity cannot extend it. A bearer that expires earlier, a revoked or disabled identity, or changed pinned role assignment invalidates the session independently.
- The monotonic host clock drives both dashboard deadlines. Identity expiry uses the existing credential store clock. Checks occur before and after service operations and before rendering. Expiry/revocation during an in-flight call discards its result when checked.
- A Streamlit fragment checks local session validity every 15 seconds in an active session. It does not run a database health query or call OpenAI. On detection, the UI reruns and hides prior results. Browser suspension, disconnects, and operations already in flight can delay timer delivery; this is not an exact real-time revocation guarantee. A previously displayed value cannot be recalled from a user's screen, copy or screenshot. The next action is revalidated before new results are released.
- On sign-out, expiry or verification failure the controller clears displayed results, role metadata and local application state, and closes its application session. Signing out is not credential revocation; a still-valid credential can be used to sign in again.
- Five unsuccessful sign-ins within 60 seconds impose a 60-second local cooldown. Authentication/configuration/health failures use fixed messages. A blocked attempt does not call login or refresh the cooldown. A successful login clears the counter. This is per-controller friction, not a shared account lockout or internet-facing brute-force defense. Reload/reconnect/new session or process restart can reset it. It does not create a new centralized authentication-attempt audit stream.

## Deployment and exclusions

Continue using the approved repository `.streamlit/config.toml` and the already installed `requirements-dashboard.txt`. Run from the repository root:

    python -m streamlit run dashboard.py --server.address 127.0.0.1

No new packages, schema changes, environment secrets or database privileges are needed. The dashboard remains deterministic-only, even for full analysts. Supported questions must use zero model requests, tokens and estimated API cost. SQL/MCP infrastructure can still have operating cost. Do not expose this server on a LAN or the internet. This phase does not add production SSO, TLS, a centralized distributed rate limiter, remote session management, or Windows/Linux production deployment certification. Previous Phase 10 readiness results remain historical evidence, not new production certification.

## Installation

Stop the running Streamlit process. Extract the ZIP to a new folder outside the repository. From the repository root run its `verify_sources.py`. Stop if any mismatch or collision is reported; do not blindly overwrite customized files. The verifier reads normalized text hashes (BOM and terminal newlines normalized) and checks new destinations. It does not modify the project.

Replace only `dashboard.py` and `src/finsight/dashboard_state.py`. Add `src/finsight/dashboard_policy.py`, `tests/test_dashboard_authentication.py`, `tests/test_dashboard_role_ui.py`, and this document. The verifier is an installation helper; it does not need to be committed.

## Validation

Run in the existing activated local virtual environment:

    python -m pytest tests/test_dashboard_authentication.py tests/test_dashboard_role_ui.py -v
    python -m pytest -q

Expected new tests: 33 pass, no dashboard tests skipped when Streamlit is installed. The implementation was checked against the Phase 11.2 source: 27 new policy/lifecycle/actual temporary SQLite identity tests, 6 new real Streamlit AppTest checks, and 324 selected existing tests (357 total). Database/MCP/model operations in the new automated tests use controlled doubles; no live PostgreSQL or paid API is needed. The selected offline suite is not a substitute for the full local regression and live smoke tests. AppTest verifies rerun behavior, not a real browser's scheduled timer delivery.

### Local live acceptance checklist

1. Sign in using an existing `demo_analyst` (financial_analyst) credential. Verify that the all-product Portfolio conversation and Session overview are shown, with zero OpenAI requests.
2. Select Historical portfolio, then PAR30 follow-up. Expect PKR 8,300,321.74 and 7.97% respectively, both as of 2026-10-31. Follow-up is disabled until a verified context exists and disabled again after clearing conversation.
3. In a separate private browser window, authenticate as `demo_risk` with its own valid credential. Expect Nano risk conversation, no full-portfolio/historical shortcuts, latest GLP PKR 2,022,554.32 and PAR30 37.07% (2026-11-30); all-product and disbursement requests return no financial result. Compare the two separate browser transcripts.
4. Confirm clearing conversation preserves session usage. Sign out in one window; the other is unaffected. Verify that previous answers and protected navigation disappear.
5. For revocation, issue a new disposable analyst credential with `python -m finsight.identity issue-token --username demo_analyst --ttl-hours 1`. Keep the token private and record its credential ID separately. Sign in to the full-analyst window with this disposable token and show a permitted result. From another PowerShell window, revoke only that new disposable credential using `python -m finsight.identity revoke-token --credential-id <disposable-credential-id>`. In the active dashboard wait for the next heartbeat or interact with the UI; the old display must disappear and sign-in with that token must fail. The separate risk session must still work. Never revoke the routine credential in this test.
6. Optional live idle test: leave a signed-in active browser untouched for at least 15 minutes plus the next heartbeat; sign-in should be required and old results hidden. Automated tests cover the deadline, absolute cap and expiry during operations without waiting eight hours.
7. Verify full regression output and document any skipped tests. No paid model requests should occur. Share only sanitized results/screenshots, never tokens or private config.

On success, commit the six added/replaced project files. Keep synthetic-only readiness; reassess production governance before external deployment.

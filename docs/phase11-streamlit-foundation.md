# Phase 11.2 — Streamlit Dashboard Foundation

## Purpose and scope

The first local dashboard for the FinSight synthetic pilot uses the verified
Phase 11.1 application service. This phase supplies a functional sign-in screen,
sidebar, a conversational financial workspace, and a session overview. It does
not add financial calculations, a REST API, database views, KPI charts or
historical visualization widgets. Those will be separate milestones.

The dashboard uses the existing FinSight bearer credentials (not the OpenAI
API key). The displayed role and scope are obtained from the verified service,
not from a user-selected role. Financial analysts may use existing supported
deterministic all-product routes; risk analysts are restricted to current Nano
Loan (product 1) risk metrics. Paid execution is explicitly disabled for both
roles. The app does not connect to PostgreSQL directly or call an OpenAI model.

## Files

- `dashboard.py` — Streamlit entrypoint; native widgets and plain-text results.
- `src/finsight/dashboard_state.py` — private per-browser presentation
  controller, validated response display, reset/logout, and zero-paid contract.
- `.streamlit/config.toml` — loopback-only local launch settings and visual theme.
- `requirements-dashboard.txt` — Streamlit version tested for this phase.
- `tests/test_dashboard_state.py` — controller tests with controlled sessions.
- `tests/test_dashboard_ui.py` — actual Streamlit AppTest with a controlled
  application-service double.
- This document.

No existing core Python, SQL, identity or audit file is replaced.

## Install and launch

Work from the existing FinSight repository root in the activated Python 3.12
virtual environment. First verify the Phase 11.1 installation with the
read-only `verify_sources.py` provided in the delivery ZIP. Run that script
from the repository root (not from the extracted package). It verifies the
normalized source hashes of the baseline files and rejects collisions with
the seven new destinations. If it fails, stop and inspect the source mismatch;
do not force an overwrite.

Copy the seven listed project files into their corresponding directories.
The temporary verifier is not part of the project. Install the dashboard
extra in the existing environment:

```powershell
python -m pip install -r requirements-dashboard.txt
python -m pip check
python -m pytest tests/test_dashboard_state.py tests/test_dashboard_ui.py -v
python -m pytest -q
```

The package pins Streamlit to 1.69.0, tested with Python 3.12. Do not proceed if
pip reports incompatible versions. The existing FinSight MCP and OpenAI
Agents SDK dependencies must remain installed, even though paid execution is
disabled. The UI tests skip when Streamlit is missing, but skipped UI tests
are not sufficient for this milestone.

Start the local app, from the project root:

```powershell
python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501 in your local browser. Stop with Ctrl+C in the
terminal. Do not use a LAN/public bind address, public tunnel or Cloud
deployment. Do not disable CORS, XSRF protection or the other required config
settings. If another app uses 8501, a different local port may be used with
`--server.port 8502`; keep the loopback binding.

## Live manual acceptance

1. Open the app while PostgreSQL and the required Phase 10 configuration are
   available. Confirm the login page contains no financial data before login.
2. Sign in with the current `demo_analyst` FinSight credential. Its actual role
   must be financial_analyst. Confirm All products and Synthetic data are
   displayed, latest verified snapshot 2026-11-30, and zero OpenAI requests.
3. Click **Historical portfolio**, or ask
   `What was our GLP in October 2026?`. Expected PKR 8,300,321.74 as of
   2026-10-31. Then click **PAR30 follow-up**, or ask
   `And what about PAR30?`. Expected 7.97% as of 2026-10-31.
4. Open Session overview; check memory/usage, navigate back without issuing a
   new financial request, then Clear conversation. Prior displayed responses
   and context disappear, while processed request usage is retained. Sign out.
5. Sign in with the current `demo_risk` credential. Verify Risk Analyst, Nano
   Loan only (product 1), no historical examples, and zero OpenAI requests.
   Ask `What is our GLP?` (PKR 2,022,554.32) and `What is our PAR30?` (37.07%)
   for the 2026-11-30 scoped snapshot. Ask
   `Show me the GLP for all Products?` — expect a fixed unsupported/denial
   notice with no substitute value.
6. Sign out. Verify no earlier role, snapshot, response or usage card appears.
   If testing a second browser session, use an incognito window or separate
   browser profile. Each must use its own credential. Do not share tokens.
7. Optional local expiry check: issue a short-lived disposable FinSight
   credential using the existing audited identity CLI, sign in, and after
   expiry confirm the session returns to login on revalidation. Alternatively,
   explicitly revoke only a disposable credential using the existing audited
   CLI; never revoke the primary credential for this check.

Use current credentials only, and do not paste any credential or .env value
into GitHub, the chat transcript, an issue or shared screenshot.

## UI security and lifecycle

- The controller is created separately in each Streamlit server-side Session
  State. There is no `st.cache_data`, `st.cache_resource`, global session registry,
  persistent session store, or serialized authentication state.
- Login takes only a credential. The password widget is cleared in its form
  callback; completed credential widget state is removed on authenticated
  render. The service retains its private authenticated session as designed.
  Neither the controller nor the UI creates a separate credential store.
- Every full render and a 15-second active-session heartbeat call
  `ApplicationSession.view()` to revalidate identity/entitlement. The
  heartbeat does not use MCP or OpenAI. A lost/revoked/changed session fails
  closed and forces a return to login. This is periodic checking, not an
  instantaneous revocation guarantee while a browser is disconnected or
  the script is busy. Data already delivered to the browser cannot be recalled.
- Only explicit health refresh and login call `ApplicationSession.health()`.
  Each financial question calls `ApplicationSession.submit()` once, and its
  existing MCP health, authorization, RLS and governance controls remain in
  force. Snapshot date in the header is the last explicit health-check
  snapshot; the answer's own report date is authoritative for that answer.
- The dashboard transcript stores at most 12 validated responses and safe
  metrics only. Raw submitted questions are not stored in its response list
  or displayed back to the user. The application service retains its existing
  bounded, screened conversation memory for financial analysts only. Raw
  blocked results, technical errors and traces are not shown.
- Plain-text answer rendering avoids HTML/Markdown activation and external
  links. The UI does not extract numbers from natural-language answers to
  invent KPI cards, confidence scores or graphs.
- The controller checks actual per-turn/session API usage and execution path.
  An unexpected paid operation, role change, or bad service view fails closed.
  Zero model tokens does not make PostgreSQL/hosting free.
- Reset clears both display and service conversation context without resetting
  usage. Logout closes the application session and clears UI state; it does
  not revoke the original credential. Browser and Python memory are not
  guaranteed to be securely erased, and browser refresh/disconnect is not a
  substitute for deliberate logout.
- Configuration requires loopback binding, CORS and XSRF protection, disabled
  usage telemetry, no fast reruns/serialization, and browser-generic error
  messages. The Python host and local OS operator remain trusted. No claims
  are made about TLS, multi-tenant remote hosting, identity federation,
  production monitoring, OS ACL equivalence or complete browser activity
  auditing. Application/MCP audit behavior remains the existing Phase 10
  boundary. Production readiness stays NOT_READY.

## Validation evidence

27 controller tests and 10 actual Streamlit AppTest UI tests were executed
with controlled services in the preparation environment; no live PostgreSQL,
credential store or OpenAI calls were made by the new tests. AppTest verifies
real Streamlit widget/callback/rerun behavior, not visual pixel layout or the
Windows browser network stack. The local Chromium binary was unavailable for
pixel-level preview, so the user must verify the browser presentation and
perform the live manual checks above.

The earlier Phase 10.6 readiness capture is source-bound to the earlier
revision. New dashboard source/tests extend the source inventory. Preserve
the historical evidence; repeat current regression and dashboard security
validation before completing Phase 11. The four reviewed Windows exceptions
apply only to the local synthetic pilot.

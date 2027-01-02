# Phase 11.1 — Secure conversational application service

## Scope

Phase 11 starts the local synthetic Conversational Financial Dashboard.
This milestone introduces the application boundary only; the UI is a later
milestone. The existing FinSight agent, MCP server, financial metric registry,
database roles, and governance policy remain unchanged. No new SQL migration,
database credentials, external service, or package dependency is introduced.
Use the existing working Python virtual environment and Phase 10 setup.

```text
Trusted local dashboard host (future)
  -> one ApplicationSession per authenticated login
     -> input screening and session/entitlement verification
     -> hybrid deterministic route (optional paid fallback for full analyst)
     -> authorized MCP client / existing guard and audit integration
     -> existing PostgreSQL read-only role and RLS
     -> output screening and sanitized application view
```

## Public interface

All methods are for trusted local Python code. They are not an HTTP API or
an in-process sandbox. Do not pass mutable application session objects to
untrusted code, cache them globally, or serialize them to clients.

- `login(credential, allow_paid=False)`: audited local credential verification;
  resolves current entitlement. It does not establish database health until
  `health()` or a tool-backed request.
- `login_interactive(allow_paid=False)`: equivalent hidden terminal prompt.
- `await session.health()`: authenticated MCP health check with exact expected
  database identity, scope and synthetic data source. Returns a HealthView
  containing the latest available snapshot date, not a promise of calendar-day
  availability. No database connection is constructed by the service itself.
- `await session.submit(question)`: screens the original input and routes it
  through the existing engine; returns an immutable TurnView. Questions cannot
  supply a role, tool arguments, history or database scope. TurnView.to_dict()
  returns only copies of public fields.
- `session.view()`: sanitized role, scope, synthetic data-source marker,
  paid-mode flag, context state, memory count and session usage.
- `session.reset()`: clears conversation history and structured context without
  resetting the estimated cost or token counters.
- `session.close()`: terminal local logout; drops the service's reference to
  authenticated state, does not revoke the underlying credential, and does not
  guarantee Python string memory zeroization. Revocation remains an identity
  administration operation.
- `ApplicationBusy`: an operation is already running in the session.
  Do not issue concurrent requests against the same instance.
- `ApplicationClosed` / `ApplicationError`: fixed safe host errors. On invalid
  identity or entitlement, transport/guard exceptions escaping the shared turn
  engine, or uncertain paid execution, the adapter clears the session instead
  of returning a financial answer. A deterministic route returning an explicit
  error clears context without substituting a model answer. The trusted host
  must not display exception traces or retry a failed paid request automatically.

TurnView exposes status (answered, unavailable, clarification, unsupported,
input_blocked, output_blocked, paid_disabled, budget_reached, or error),
answer, execution_path, mcp_attempts, per-turn API requests, total tokens,
estimated USD cost, elapsed time, and SessionView. The answer is the permitted
financial/business response or a fixed host message. No raw tool response,
credentials, private instructions, tool arguments, or internal conversation
evidence is exported.

## Security and cost behavior

The financial_analyst role retains all-products analytics through the existing
hybrid router and MCP authorization. The risk_analyst role is Nano Loan
(product 1) only, with the existing scoped risk output contract and
deterministic current metrics. It cannot use a model or inherit an all-product
context, even when the trusted host sets allow_paid=True.
Other roles are not supported by this service.

The default `allow_paid=False` prevents SDK model execution; questions
requiring LLM fallback get a fixed limitation message, not invented data.
A trusted local operator may enable paid fallback for the financial_analyst
only. It uses the existing OpenAI model, explicit local rate configuration,
compact payloads, bounded history, model turn/output limits, disabled tracing,
and the existing per-session estimated soft budget. No price defaults are
guessed for paid mode; existing price environment variables must be configured.
The soft budget does not cap a single in-flight call, survive new logins,
or replace provider billing limits. Usage on an interrupted/failed paid call
may be unknown. Do not switch on paid mode for a dashboard by default.

Each database-backed request creates and closes a fresh authenticated STDIO
MCP connection and checks health/DB scope. This trades extra startup and health
calls for clear ownership across future UI reruns. `mcp_attempts` counts
transport call attempts, including health, not token usage or necessarily
successful tools. Do not compare these counts directly with older agent traces.
The session rechecks credential and entitlement before release, including
after connection cleanup. Existing MCP and guard events are audited by the
existing governance boundary; this is not comprehensive UI activity auditing.

Before adding a UI: keep one private session object per local user, clear
credential widgets after login, never log/retain raw rejected input, clear
displayed history at reset/logout/revalidation failure, and retain no
dashboard-wide cached answers or credentials. Enforce scopes server-side;
a dashboard switch or disabled button is not an authorization control.

## Install and validate on Windows

Start in the existing repository with the active virtual environment.
Extract the ZIP to a fresh temporary directory outside the repository. Run
its `verify_sources.py` from the repository root before copying the four new
files. The verifier compares normalized source hashes of relevant existing
modules against the inspected Phase 10 source revision and rejects existing
destination files. It does not change anything and does not attest to the
database, OS permissions, or deployment security. If it fails, stop rather
than overriding files; request a compatibility check for the changed sources.

No credentials are included. Do not put credentials, .env, or local identity
stores in Git. Use the existing Phase 10 configured audit writer, PostgreSQL
reader roles and valid FinSight credentials.

```powershell
python -m pytest tests/test_application_service.py -v
python -m pytest -q
python -m finsight.application_check --role financial_analyst
python -m finsight.application_check --role risk_analyst
```

At the first live check, enter the existing demo_analyst credential at
the hidden prompt. At the second, enter the demo_risk credential. Do not
interchange these. If expired or forgotten, use the existing audited
identity administration CLI to issue a new credential and keep it private.

Expected first check: October GLP PKR 8,300,321.74; PAR30 7.97%
for October 31 inherited in the follow-up; reset clears context and preserves
usage. Expected second check: Nano GLP PKR 2,022,554.32, PAR30 37.07% at
November 30, and full-product request rejected. Both checks end with
PHASE 11.1 LOCAL APPLICATION SERVICE: PASS and OpenAI requests: 0.

The 28 added offline unit tests passed in the preparation environment against
the inspected source dependencies with controlled transports and SDK doubles.
The actual PostgreSQL, credential store, MCP subprocess and installed OpenAI
Agents SDK are not live-tested there; the above checks and full local
regression are required before milestone acceptance. A change in the source
inventory also means prior Phase 10 source-bound capture evidence refers to
the earlier revision, not this expanded application. Keep those reports as
historical evidence and make new captures/gates for the final dashboard
release. The four Windows governance exceptions remain limited to the
synthetic pilot. Production readiness remains NOT_READY.

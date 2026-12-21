# Phase 10.1.2 — Authentication enforcement and identity propagation

## Prerequisite

Phase 10.1.1 was validated in the user's Windows environment: valid credential accepted, invalid credential denied, 467 passed / 1 skipped / 206 subtests passed. The one skip is the POSIX-specific file permission test.

This patch makes authentication mandatory on the **local STDIO MCP entry point** and every one of the existing 12 MCP tools. It does not expose HTTP, change SQL, implement RBAC/RLS or claim production security. The OS account, its identity store, and application code must be trusted. A local user who can edit the source, read the environment/memory, modify the database, or directly connect to PostgreSQL can bypass this local boundary. Do not connect this MVP to employer or real customer data.

## Flow

1. The agent, evaluation runner or security smoke client prompts locally for the generated bearer credential using hidden input. It verifies against the Phase 10.1.1 identity store.
2. The client pins the verified subject ID, canonical username, credential ID and expiry. It passes the bearer only to the local MCP subprocess environment through the SDK's STDIO params, not to command-line arguments, chat history, tool parameters, report metadata, or model instructions.
3. The server consumes that environment variable before importing MCP, PostgreSQL or dotenv and independently authenticates. Missing or invalid credentials stop the process with exit status 1 and a generic stderr message. No unauthenticated STDIO development bypass is provided.
4. Each of the 12 registered tools has an authentication decorator preserving the original tool signature and description. It verifies the credential, creates an invocation-local ContextVar containing the verified principal, then calls the existing implementation. Reverify before returning; discard results when verification fails. Always clear context on success or exception.
5. Both deterministic and LLM execution routes use the same protected server. The client also checks the credential before user commands, API calls and releasing answers. On invalidated identity, the interactive session closes and clears in-memory conversation context. Evaluation aborts on errors, preserving its existing error/skip behavior.
6. The `/whoami` command displays only local sanitized principal metadata; the LLM never receives it automatically. The evaluation report adds only the non-identifying authentication mode label.

An authenticated server process runs for one subject and credential. Renewing, switching or revoking a credential requires a new session. Verification prevents new protected calls and rechecks completed calls, but cannot interrupt an already-running read-only SQL query or an API request already sent; those costs may still be incurred. All authenticated users still have access to the same 12 tools and same synthetic data until later authorization milestones.

## Installation

Extract the ZIP to a separate folder. **Before** replacing anything, from your repository root run the extracted `verify_sources.py` with its full local path, for example:

```powershell
$patch = "$HOME\Downloads\FinSight_Phase10_1_2_Authentication"
python "$patch\verify_sources.py"
```

Adjust the folder name to your actual extraction directory. The verifier compares normalized source hashes for agent.py, server.py, evaluation_runner.py and identity.py to the expected Phase 9/10.1.1 versions and checks that new files do not already exist. If a mismatch occurs, stop and share the filename, not credentials. Do not overwrite unrecognized local edits. Back up or commit existing work first.

Add:

- src/finsight/security_session.py
- src/finsight/security_check.py
- tests/test_security_session.py
- docs/phase10-authentication.md

Replace after source verification:

- src/finsight/server.py
- src/finsight/agent.py
- src/finsight/evaluation_runner.py

No new Python dependencies, database migrations, registry/financial changes or golden-case changes. Do not copy the preflight script into the application.

## Validation

### 1. Offline regression

```powershell
python -m pytest tests/test_security_session.py -v
python -m pytest -q
```

23 new offline tests pass in the development workspace, including actual unauthenticated subprocess launch denial without loading the SDK. Expected Windows result if the 467 passed / 1 skipped prior suite is unchanged: 490 passed / 1 skipped, plus subtests. The development workspace does not contain the user's installed MCP SDK or PostgreSQL environment; local live checks remain required.

### 2. Unauthenticated server denial

From a clean PowerShell session with the venv active, ensure no legacy credential environment variable is set:

```powershell
Remove-Item Env:FINSIGHT_MCP_CREDENTIAL -ErrorAction SilentlyContinue
python -m finsight.server
$LASTEXITCODE
```

Expected: Authentication failed. Exit code 1. No STDIO server starts. Do not store a credential in .env or send it through ordinary command-line arguments.

### 3. Authenticated MCP smoke test — no OpenAI API calls

```powershell
python -m finsight.security_check
```

Paste the previously generated unexpired credential into the hidden prompt. If expired or revoked, use the Phase 10.1.1 issue-token command to obtain a new, privately stored credential. Expected:

```text
Authentication successful.
Authenticated user: demo_analyst
Authenticated MCP connection successful.
Discovered tools: 12
Database health: healthy, read-only, synthetic
OpenAI requests: 0
```

Retry the smoke test with an intentionally invalid credential. Expect denial before any server connection. Do not share the secret. The previous unauthenticated Inspector command will now fail by design. Use this authenticated client for validation; do not paste credentials into Inspector's configuration/UI or logs.

### 4. Authenticated hybrid CLI

```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

At the hidden credential prompt authenticate privately. In the application enter:

```text
/whoami
What was our GLP in October 2026?
And what about PAR30?
/exit
```

Expect a sanitized identity display and the existing synthetic answers (PKR 8,300,321.74; 7.97% as of October 31). Both should use the deterministic route with zero API calls. No credential or identity should appear in tool arguments.

### 5. Live authenticated benchmark

After the smoke test and offline regression succeed, optionally run the complete existing suite with the new authenticated client. One LLM fallback is expected in hybrid mode, so this incurs API cost within the configured soft evaluation budget, which is not a hard cap.

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase10_1_2_hybrid.json
```

Use a new output filename if it exists. Enter credential privately. Expect 15/15 golden cases, 14 deterministic cases, one LLM fallback, and all answer/tool/argument checks unchanged. Do not modify the Phase 9 baseline. Security revalidation adds work and changes performance; do not claim unchanged latency until measured. Do not compare authenticated and unauthenticated runs as a matched control.

## Limitations and next phase

Local subprocess environment handoff follows MCP's STDIO credential approach. Bearer credentials are in process memory/child configuration; do not enable debug transport logging or inspect/redump subprocess parameters. No production-grade OIDC/OAuth, Windows ACL audit, permission groups, direct DB authorization, centralized throttling or remote transport protection yet. The application is a local synthetic-data prototype. The next phase adds RBAC with fail-closed tool authorization and tests for denied calls; later PostgreSQL RLS will enforce data entitlements.

References:
- https://modelcontextprotocol.io/specification/2025-03-26/basic/authorization
- https://openai.github.io/openai-agents-python/ref/mcp/server/

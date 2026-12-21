# Phase 10.1.1 — Local identity and credential foundation

## Scope and threat model

FinSight MCP currently uses local STDIO and synthetic financial data. Phase 9 was accepted after 443 tests, 185 subtests and a matched 15-case benchmark. Phase 10.1.1 adds an independent, testable identity verifier without changing any of the existing MCP tools, financial queries, agent or evaluation runner.

This is **not yet a protected MCP server**. Existing entry points still work as before for the synthetic-data development environment. Do not connect this prototype to employer data, expose the STDIO process over a network, or treat this module as a production authentication system.

### Roadmap

| Step | Scope |
|---|---|
| 10.1.1 | Local user identities, credential creation, verification, expiration and revocation |
| 10.1.2 | Enforce identity at the MCP server boundary, propagate trusted identity through both execution paths, migrate regression and Inspector workflows |
| 10.2 | Role-based access and deny-by-default tool authorization |
| 10.3 | Data entitlements, PostgreSQL row-level security and transaction-scoped identity |
| 10.4 | Structured audit events, request IDs, redacted logs |
| 10.5 | Security negative tests, prompt injection defenses, audit and release gates |

For future remote HTTP deployment, use an established identity provider and MCP-compatible OAuth authorization, not this local bearer enrollment scheme.

## Implementation

- Immutable principal: stable generated subject ID, canonical username, credential ID and verification/expiry timestamps.
- Administrator-generated credentials with 256 bits of random secret entropy, distinct IDs, and a maximum seven-day lifetime.
- Persist only the SHA-256 digest of each complete randomly generated token; use timing-resistant digest comparison. This is appropriate only for these high-entropy random credentials, not human-chosen passwords. Passwords are not supported.
- Verify the token's identity binding, issue time, expiry, revocation and subject status against the store on every call to the verifier. A principal snapshot is not itself a bearer credential or future proof of authorization.
- Uniform authentication failure for unknown, modified, expired, revoked or disabled credentials and missing/corrupted stores.
- Explicit initialization without overwriting existing identities. Credential administration is restricted operationally to the OS account that controls the local store, not a FinSight admin role.
- SQLite identity database stored outside the Git repository, by default at `~/.finsight-mcp/identity.sqlite3` (on Windows, under the user's home directory). SQLite is used only for local identity metadata; financial analytics remain on PostgreSQL.
- Owner-only file and directory permissions checked on POSIX. On Windows, the current user's home-directory ACL and OS protections must secure this database; the module does not independently verify Windows ACLs.
- No enrollment through the LLM, no credential fields in MCP tool schemas, no new dependencies and no OpenAI API calls.

Keep the token in a secure password manager or equivalent secret store, never a source file, .env, command-line argument, screenshot, GitHub issue, chat or pasted console transcript. Anyone holding a valid token can authenticate as its associated principal. An operator can revoke a credential or disable a subject. Use short lifetimes. This implementation is not MFA, SSO, an identity provider, a distributed session service, rate-limiting service or RBAC. The process and store rely on a trusted local OS account; a person with OS access to edit them can bypass the prototype.

## Install

Copy only these three files into the existing repo, preserving directory names:

- src/finsight/identity.py
- tests/test_identity.py
- docs/phase10-identity.md

No existing files need replacement. No SQL migrations or new packages are required.

From the activated Windows virtual environment:

```powershell
python -m pytest tests/test_identity.py -v
python -m pytest -q
```

25 new tests pass on the development POSIX workspace. One test checks POSIX permissions and is intentionally skipped on Windows. If the original 443-test suite is unchanged, the expected Windows total is 467 passed and 1 skipped test, plus subtests. Use the actual local output as evidence.

## Local authentication smoke test

1. Initialize the per-user store once:

```powershell
python -m finsight.identity init
```

If initialization reports the store already exists, do not delete it just to repeat the demo.

2. Create a demo subject (not an actual employer identity):

```powershell
python -m finsight.identity create-user --username demo_analyst
```

3. Issue an 8-hour credential in a local interactive terminal:

```powershell
python -m finsight.identity issue-token --username demo_analyst --ttl-hours 8
```

The command displays the credential ID, expiry and the **secret bearer credential once**. Copy the secret privately into a secure credential manager. Do not send the issuance output.

4. Verify via the hidden prompt:

```powershell
python -m finsight.identity verify
```

Paste the generated secret locally and press Enter. Expected: Authentication successful, followed by sanitized principal metadata without the secret. A token not produced by the trusted store must be denied.

5. Run verify again with an invented incorrect token; expected: Authentication failed and nonzero exit code. This is a local test only.

6. Optional revocation check:

```powershell
python -m finsight.identity list-tokens --username demo_analyst
```

Use the displayed non-secret credential ID in the following command, replacing the placeholder:

```powershell
python -m finsight.identity revoke-token --credential-id YOUR_CREDENTIAL_ID
python -m finsight.identity verify
```

Paste the revoked token locally; expected: Authentication failed. Issue a new token if you need one for later integration testing. To disable the entire local subject:

```powershell
python -m finsight.identity disable-user --username demo_analyst
```

Do not disable a subject you want to retain for the next smoke test; disable is intentionally not reversible in this module.

## Acceptance and handoff

- New identity tests pass (POSIX-specific test intentionally skipped on Windows).
- Existing 443-test regression suite unchanged and passing.
- Local valid credential resolves the expected subject.
- Invalid or revoked credential produces a generic denial.
- No secret or identity database is included in Git.

Share only test summaries and sanitized verification metadata. Do not paste issuance output or credentials. The next step is MCP-boundary enforcement and trusted session propagation; no security claim should be made for the existing unsecured analytics entry points until that integration is complete.

## References

- MCP transport authorization: https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization
- OWASP authentication guidance: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html
- OWASP password storage guidance (applies to human-chosen passwords, not the generated 256-bit bearer token store here): https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html

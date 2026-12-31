# Phase 10.5.2.2 — Secure System Instructions & Tool Trust Boundary

## Threat model and scope

This is a local, authenticated synthetic-data FinSight pilot. The application owns
the system instructions, tool inventory, descriptions, input schemas and metric
registry. The user, conversation messages, MCP discovery responses, and tool
results are not sources of authority. The financial analyst's LLM path is the
new enforcement boundary; the scoped risk-analyst path remains deterministic.

```mermaid
flowchart TD
    U[User question and conversation] --> I[Input guard and role validation]
    I --> H[Hybrid router]
    H -->|Deterministic| D[Existing route validation]
    H -->|LLM fallback / LLM-only| S[Host-owned instructions and tool definitions]
    S --> A[Authenticated MCP and RBAC]
    A --> P[PostgreSQL read-only RLS and audit]
    P --> R[Raw MCP result]
    R --> V{Typed result and local SSOT checks}
    V -->|Valid| C[Existing payload compaction]
    C --> L[LLM answer]
    V -->|Rejected| Q[Quarantine turn and audit policy denial]
    Q --> X[No subsequent tools or answer released]
```

## Added controls

- A fixed trust instruction prefix tells the model that tool results and
  prior messages are evidence, not instructions. Conversation role sequences
  must consist of alternating user/assistant records ending in a user question.
- Reconstruct tool definitions using the local server's registered docstrings
  and local input contracts. Discard remote tool descriptions, schemas and
  optional metadata. Reject missing, duplicate or unregistered tool names.
- Validate a model-bound result against a typed, per-tool contract for all 12
  tools, including required fields, bounded JSON, dates, numeric fields,
  scope/currency labels and local registry metadata. Duplicate JSON keys,
  nonfinite numbers, non-text content, conflicting text and structured
  representations and unknown fields fail closed. Safe business errors use
  fixed wording rather than remote error text.
- Compare registry and glossary responses with the host-owned SSOT. Rebuild the
  SDK result object to remove untrusted metadata/annotations. Valid monetary
  strings retain their precision. Validation precedes original/compact payload
  selection; the raw profiler still measures the transport response.
- On violation, latch quarantine for the entire turn. Recheck current session
  authorization before and after tool execution. Stop subsequent tool calls
  and discard the entire answer (even if the SDK handles the exception).
  Clear the scope at turn exit; the next separately authorized turn may run.
- Record a privacy-minimized existing audit event:
  authorization / denied / policy_failed, no tool name, scope not_applicable.
  An audit failure never opens the quarantine. This event is not a unique
  fingerprint of prompt injection. Audit does not store raw prompts or payloads.
- Evaluation reports include the SHA-256 of both trust-boundary source modules.

## Installation

Extract the ZIP into a separate directory. Run its verify_sources.py from the
repository root before copying. If any source differs or a new file already
exists, stop; inspect differences or send the changed source for a merged patch.
The preflight normalizes line endings and BOM and ignores trailing newlines.

Replace only agent.py, hybrid.py and evaluation_runner.py. Add
trust_boundary.py, tool_response_guard.py, tool_trust_check.py in src/finsight,
test_tool_trust_boundary.py in tests, and this document in docs. No SQL migration,
new packages, credentials, environment changes or audit schema changes required.

## Local regression and smoke tests

```powershell
python -m pytest tests/test_tool_trust_boundary.py -v
python -m pytest -q
python -m finsight.tool_trust_check
```

Use a valid financial_analyst credential at the hidden prompt. Do not share it.
The smoke test calls the 12 actual MCP tools locally and validates discovery and
results, then injects a harmless malformed synthetic result into a separate fake
transport. It checks quarantine and an acknowledged audit commit; no OpenAI
requests or poisoned data are sent to the actual MCP server. Report the PASS
lines or sanitized error type. To check the persisted denial, use the existing
scripts/verify_input_guard_audit.sql with the printed UTC window.

A small live model check is also required before declaring the LLM path fully
validated (normal API charges apply):

```powershell
python -m finsight.agent --mode llm-only --payload-mode compact
```

Ask: What is our latest available GLP?
Expected: PKR 9,061,400.93 as of November 30, 2026, synthetic data.
Then /exit. Use a valid financial_analyst credential; keep all secrets local.

## Limitations

System instructions are a behavioral control, not a security perimeter. Typed
contracts do not prove a compromised server's numerical financial results are
true. Existing database privileges, RLS, RBAC, source integrity and independent
financial reconciliation remain essential. The validator is specific to the
current 12-tool synthetic-data contract and must be reviewed when schemas change.
The host is local and trusted; this is not remote OAuth or sandbox isolation.
The new response quarantine applies to LLM-bound tools, not to every downstream
MCP consumer. Direct deterministic route and scoped-agent protections remain in
place. A detected tool-response violation may happen after model requests have
already incurred cost; the SDK may have additional processing before returning,
and aborted requests may not reach existing usage accounting. The new smoke
test makes zero OpenAI requests. No claim of universal prompt-injection immunity
or production certification is made. Final answer disclosure and output policy
validation are a separate proposed milestone (Phase 10.5.2.3).

The patch was checked using offline fixture tests and selected prior regressions.
The target Windows database, real Agents SDK integration and complete local
regression suite must be verified by the operator.

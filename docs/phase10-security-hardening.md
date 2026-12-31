# Phase 10.5.1 — Strict MCP Tool Input Contracts

## Objective

Validate application-level MCP arguments before the body can run, after
existing authentication, authorization and audit-start enforcement. Preserve
the business registry, PostgreSQL RLS, dedicated database roles, audit ledgers,
and deterministic/LLM routing. No migration or new dependency.

## Controls

- Immutable contract for every one of the 12 registered tools; unknown tool
  definitions and signature drift prevent startup.
- Explicit required and optional fields, strict Python argument binding,
  type validation, bounded identifiers, English business-term grammar
  (128 ASCII characters), valid ISO dates/months, and at most 32 canonical
  scalar-metric identifiers in a trend request.
- Unknown well-formed business terms remain a normal `not_found` result.
  Invalid argument shapes receive the fixed `Invalid tool arguments.` error.
- Strip caller-controlled semantic echo fields, unknown metric identifiers,
  unsupported-metric lists and raw invalid-period exception messages at the
  MCP boundary. Direct Python analytics APIs and authorized financial values
  are otherwise unchanged.
- No caller-controlled role, subject, SQL, connection or data scope
  parameter is part of any contract.
- Existing audited authorization takes precedence. If invalid input reaches
  the Python guard for an authorized tool, the ledger records authorization
  success, tool start and tool error (`tool_failed`). It does not store raw
  argument values. Authorization denial still precedes argument validation.

## Installation (PowerShell from repository root)

Extract the archive outside the repository. Run its `verify_sources.py`
from your repository root before copying files. Stop if it reports mismatch
or an existing new target. Replace only `src/finsight/server.py`; add the
other files in their archive paths. The verification helper is not required
runtime source and should stay outside the repo.

Run:

```powershell
python -m pytest tests/test_tool_contracts.py -v
python -m pytest -q
python -m finsight.security_contract_check
```

The live check requires a valid **financial_analyst** credential (e.g.
demo_analyst) and the configured local audit writer. Enter the credential
only at the hidden prompt. It intentionally sends benign malformed argument
values to the authenticated local server and checks for a fixed denial, then
checks that a valid tool invocation still succeeds. No LLM/API requests.
Never share the credential or .env contents.

## Limitations and compatibility

This is defense in depth, not complete prompt-injection resistance.
Validation runs on arguments delivered by the installed MCP SDK; transport
parsing may coerce, reject, or drop unknown inputs before the Python wrapper.
SDK-rejected calls may not enter application audit lifecycle. Raw-wire schema
behavior requires separate live testing. The lexical limits apply to extracted
English business terms, not to user chat questions. A well-formed instruction-
like phrase can pass lexical checks and return not_found. General user-prompt
and model-output protections are not implemented by this layer.

MCP clients must no longer depend on reflection fields such as
input_term/normalized_term or raw error details. Invalid dates, oversized
strings/lists and empty metric lists are now tool errors, not business-status
responses. Valid requests and unavailable valid dates retain their business
semantics. Existing historical coverage checks continue to bound SQL work.

Do not claim production security or full Phase 10.5 completion from these
checks. Run the full local regression, live smoke test and later authenticated
golden evaluation before release.

## Proposed subsequent milestones

- 10.5.2 — LLM trust-boundary hardening: untrusted prompts, tool output,
  credential and metadata leakage, safe fallback behavior.
- 10.5.3 — Metric-level authorization and data-scope adversarial tests.
- 10.5.4 — Automated adversarial golden dataset, authenticated evaluation,
  measurable security release gates and final regression.

Design reference: OWASP Input Validation Cheat Sheet
(https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html).

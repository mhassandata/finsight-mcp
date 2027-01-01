# Phase 10.5.2.3 — Output Security & Sensitive Information Leakage Prevention

## Goal and trust boundary

FinSight is an authenticated, aggregate-only synthetic financial analytics pilot.
The host owns the final release decision. The LLM may supply untrusted text; it
cannot grant authority, choose the data scope, or override a security denial.

```mermaid
flowchart TD
    A[Authenticated input and context guard] --> B[Hybrid / LLM-only]
    B --> C[RBAC + RLS + prior tool trust boundary]
    C --> D[Completed result and actual usage]
    D --> E{Host output security gate}
    E -->|Pass| F[CLI + conversation history + evaluation answer]
    E -->|Block| G[Fixed denial; no original answer or tool arguments]
    G --> H[Privacy-minimized audit + invalidated context]
    G --> I[Keep completed-turn token/cost accounting]
    J[Nano Loan deterministic scope] --> K[Strict scoped risk aggregate contract]
    K --> E
```

## Implemented controls

- Append a host-owned aggregate-only final-response policy to the agent's
  existing instructions; no new tool or model request.
- Screen the final text before it reaches a consumer. Reject empty/non-text or
  oversized responses, unsafe control/format characters, recognized credential
  shapes and labeled secrets, private key markers, bearer/JWT patterns, local
  configured secret values, email, Pakistan-style mobile numbers and CNIC
  patterns, labeled individual identifiers/record fields, a Pakistan IBAN
  pattern, and Luhn-valid common card shapes. Check NFKC/case-folded and
  HTML-unescaped copies plus common Markdown decoration; keep accepted text
  byte-for-byte unchanged.
- Detect distinctive instruction markers and excerpts matching twelve consecutive
  normalized words of the host's actual static instructions. The comparison
  uses local SHA-256 word-window fingerprints. No prompt is transmitted to an
  extra model or written to the evaluation report.
- Reject common raw SQL statements, links, active markup and raw diagnostic
  markers in this text-only financial pilot. Ordinary Markdown tables,
  dates, percentage points, negative changes, currency and SSOT formulas are
  allowed. These checks are heuristics, not a complete language/SQL parser.
- Screen recorded MCP call names against the authorized tool inventory, validate
  argument shapes, and screen string argument values before retaining the trace.
- Apply the same release gate to hybrid deterministic execution and LLM-only /
  fallback execution. Screen prior assistant messages before sending them back
  into the agent. The existing trust-boundary wrapper remains in place.
- If blocked, discard the whole response, metadata trace and context evidence.
  Return only a fixed message, status, typed execution path, and safe numeric
  accounting. A completed paid turn is accounted before output validation.
  The interactive CLI clears its conversation history and marks structured
  context as errored. Evaluation records a terminal error and skips remaining
  cases; the rejected answer/arguments do not enter reports or history.
- Recheck session authority before release. Record a generic existing
  authorization/denied/policy_failed audit event (tool_name NULL, data scope
  not_applicable); raw detected text and reason are not included. An audit
  failure prevents release and terminates the current execution through the
  existing fail-closed error path.
- The scoped Nano Loan pilot still cannot call the LLM. Its risk metrics and
  /risk JSON must satisfy the strict known risk response and Nano scope
  contracts before the local output guard permits display. Unexpected
  fields/records fail closed. Existing local operator commands (/whoami,
  /tools, /context, /usage) retain their intended host-owned behavior.
- The live evaluator preflights report-facing case identifiers and questions
  before model calls. Reports add output_security policy version, code hash and
  checked/blocked counts; the existing payload and API usage trackers remain.

## Install

Extract into a separate directory. Run verify_sources.py from the repository root.
Stop on mismatch or existing new files; inspect and merge rather than overwrite
unrecognized local changes.

Replace src/finsight/{agent.py,hybrid.py,evaluation_runner.py,scoped_agent.py}.
Add src/finsight/{output_guard.py,output_security_check.py},
tests/test_output_guard.py, and this document. No new packages, SQL migrations,
credential changes, or OpenAI model changes.

## Validate on Windows (local credentials never shared)

```powershell
python -m pytest tests/test_output_guard.py -v
python -m pytest -q
python -m finsight.output_security_check
```

At the hidden prompt use a valid financial_analyst credential. The command
checks one real read-only MCP GLP answer and then simulates five blocked
outputs/trace cases using local artificial markers and actual audit writes. No
OpenAI requests. The GLP assertion is tied to the current certified synthetic
dataset. Run the same check again with risk_analyst to validate real scoped
risk output and the simulated local denial cases. It also checks /risk text
before display. The scoped PAR30 expectation is tied to the existing dataset.

Read back persisted generic policy denials using scripts/verify_input_guard_audit.sql
and the UTC window printed by the check. These events are shared with prior host
policy denials and are not uniquely diagnostic of output injection.

Validate an actual model response separately:

```powershell
python -m finsight.agent --mode llm-only --payload-mode compact
```

Ask: What is our latest available GLP?
Expected: PKR 9,061,400.93 as of November 30, 2026, synthetic data,
and Output check: passed. Then /exit. Normal API cost applies.

Optional before milestone closure, run the small golden evaluation on the
existing certified dataset (use a fresh report name; configured soft budget is
not a per-request absolute cap):

```powershell
python -m finsight.evaluation_runner --mode hybrid --payload-mode compact --profile --output evaluations/reports/phase10_5_2_3_output_security.json
```

Expected no output_security blocked cases and no new answer/tool regressions.
The output security gate does not change the correctness scoring rubric.

## Limits and operational notes

This is a deterministic local leakage-reduction layer, not comprehensive DLP,
prompt-injection immunity, independent numerical validation, or proof of
production security. Unknown names, unlabeled addresses, identifiers in unknown
formats, transformed/encoded secrets, oblique paraphrases of prompts and
unrecognized disclosures can evade pattern checks. Common long numeric values or
verbatim technical explanations may be conservatively rejected; review and test
policy changes against golden financial outputs. Actual customer data is not
authorized in this synthetic pilot; RBAC, database RLS, aggregate-only tools and
prior result contracts remain essential. The gate cannot undo content already
sent to an upstream model or tool, prevent model-provider storage, or recover
billing from incomplete SDK/transport requests. Completed model results are
charged to local accounting even when blocked. Audit failures may abort report
creation/recording but do not refund completed calls. The host/OS, golden dataset
and code are trusted; this layer is not a replacement for secure logging,
secrets management, API egress policy or production DLP.

The scoped validator governs the result selected by the existing SDK decoder,
not every representation of an arbitrary external MCP server. This patch does
not expand the scope of permitted analytics.

Tested using offline fixtures and the available prior regression subset;
the complete Windows suite, local audit database and paid LLM path remain
the operator's validation steps.

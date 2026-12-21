# FinSight MCP — Phase 9.5.3: Context-Aware Ambiguity Resolution

## Prerequisite

The user-reported Phase 9.5.2 test suite passed 406 tests and 143 subtests.
The GLP -> PAR30 interactive follow-up was deterministic (0 API requests).
The Phase 9.5.2 full live benchmark was not shared in the conversation. If it
has not been captured, run it on your committed 9.5.2 code before installing
this patch, preserving its report for comparison.

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_5_2_context_routing.json
```

Use a new report path if the file already exists. Live LLM fallback incurs API
charges. The project uses a soft $0.05 evaluation budget by default.

## Objective

Resolve a follow-up from an immediate, validated pending clarification without
LLM calls or arbitrary metric guesses. E12 ("Principal, please.") should now
execute directly after E11's ambiguity question. A new explicit ambiguity can
also be opened after a verified/unavailable turn if every candidate supports the
explicit requested temporal scope.

## Scope and safeguards

- The initial ambiguity executes the existing live resolve_business_term tool.
  No analytics tool or financial amount is returned before choosing a metric.
- Only session-owned pending state with validated provenance, the current
  registry version, and at least two candidates is accepted.
- Exact canonical IDs and globally unique registry aliases may select a
  candidate, provided it is in that pending candidate set.
- Short labels principal, fee and fees are deliberately scoped to the exact
  principal/fee recovery-rate pair (also shared by collection rate).
- Only a small allowlist of polite wrappers is stripped; no fuzzy matching,
  ordinal selection, negation, multi-metric request, arbitrary date override,
  or user-provided context dictionary is accepted.
- Preserve the original requested latest, explicit as-of, calendar-month,
  monthly-comparison or explicitly anchored relative intent. A range is only
  accepted if the selected metric supports it. An unanchored relative request
  remains on the existing fallback path because the clarification did not
  establish a clock anchor.
- Re-resolve the selected canonical metric through live MCP, then use the
  unchanged analytics executor. There is no reuse of prior financial values.
- Invalid choice retains the existing LLM fallback; it cannot run a
  deterministic analytics query and the prior pending state becomes unverified
  after that fallback. A deterministic execution error is terminal.
- Session reset, cross-session access, LLM-only mode, stale registry, corrupted
  provenance and an intervening unverified turn cannot reuse pending state.

Context schema remains 1.0.0; the new routing kinds use existing observability
fields context_route and context_parent_turn. The report now hashes the new
ambiguity resolver. No changes to SQL, database schema, MCP tools, registry,
SDK instructions, golden cases or financial answer checks.

## Files

Add:
- src/finsight/ambiguity_resolution.py
- tests/test_ambiguity_resolution.py

Replace:
- src/finsight/conversation_context.py
- src/finsight/context_router.py
- src/finsight/evaluation_runner.py
- tests/test_context_router.py

The previous context-routing test file is intentionally updated: the two
expectations that treated E12 and an explicit principal selection as LLM-only
fallback are now obsolete. The updated 20-test suite retains the remaining
regressions, checks an invalid selection still falls back, and uses separate
fixture recovery-rate values for October. The golden dataset itself is unchanged.

## Install safely (PowerShell)

Extract this ZIP into a separate directory and adjust the path below.
Verify that 9.5.2 has been committed and no unexpected files are staged.

```powershell
$patch = "$HOME\Downloads\FinSight_Phase9_5_3_Ambiguity_Resolution"
python "$patch\verify_sources.py"
```

Continue only if all seven checks MATCH and verification succeeds. Mismatch
means stop and inspect the indicated local files; do not overwrite edits.

```powershell
Copy-Item "$patch\src\finsight\*.py" .\src\finsight\
Copy-Item "$patch\tests\*.py" .\tests\
python -m pytest tests/test_ambiguity_resolution.py tests/test_context_router.py -v
python -m pytest -q
```

Target 42 targeted tests (22 new + 20 updated regression tests) and 428 total
tests assuming the local suite was unchanged since 406 tests.

## Interactive verification

```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

Enter one line at a time, without list numbers:

```text
What is our recovery rate as of November 30, 2026?
/context
Principal, please.
/context
/reset
What was our recovery rate in October 2026?
Fee, please.
/context
/exit
```

Expect the first question to ask which recovery rate without a numeric answer;
context is clarification_pending. The choice should resolve the canonical
principal_recovery_rate, call get_historical_portfolio with 2026-11-30, answer
65.21% with cumulative scope, and set context state verified. The fee selection
in October should indicate 57.47% at 2026-10-31. For both selections expect
context_route clarification_selection, deterministic execution and zero API
requests. These are expected live results based on the synthetic data already
reported, not a live run performed in the patch workspace.

## Live evaluation and acceptance targets

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_5_3_ambiguity_resolution.json
```

Target:
- All 15 golden cases pass and each original dimension check passes.
- 14 deterministic, 1 LLM fallback (E10: unsupported accounting revenue).
- Context state distribution: 11 verified, 2 unavailable, 1 clarification_pending,
  1 unverified.
- Five context routes (E03, E05, E08, E09, E12), including one clarification_selection.
- Zero API requests for all deterministic cases; the remaining one may incur API
  calls. Compare actual performance and estimated cost after running live.

## Offline verification in patch workspace

42 targeted tests passed (22 new + 20 updated). The 19 previous context tests,
74 routing/runner tests and 16 payload tests also passed. Combined 151 offline
tests. All 14 deterministic golden cases passed their unchanged evaluator using
fixture MCP responses; E10 was intentionally mocked as a fallback, so its live
answer quality is not measured. No live database or OpenAI API was used.

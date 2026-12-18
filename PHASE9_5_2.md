# FinSight MCP — Phase 9.5.2: Context-Aware Follow-up Routing

## Validated Phase 9.5.1 baseline (user's live output)

- 386 tests and 122 subtests passed.
- 15/15 live golden cases passed (75 answer, 66 tool selection, 12 tool argument checks).
- 9 deterministic, 6 LLM fallback cases.
- 19 API requests; 52,476 tokens; estimated cost $0.00272197.
- Mean case latency 2.255 seconds (deterministic 0.132114 s, fallback 5.438704 s).
- Context: 7 verified, 2 distinct non-answer cases (1 unavailable, 1 clarification pending),
  6 unverified.
- MCP text payload reduction 31.86%, not a token-percentage measurement.

## Scope

Activate the validated immediate conversation state produced by Phase 9.5.1.
Keep the existing SQL, registry, standalone router, semantic layer, MCP contracts,
SDK prompt, evaluation dataset and financial answer checks unchanged.

Supported new paths:
1. Inherit the verified reporting date or interval when switching to an exact
   registered metric with a compatible stock/flow policy. A previously verified
   latest stock date becomes an explicit historical date rather than a fresh latest.
2. Compare the verified full calendar month against its preceding calendar month.
   Reject partial periods, ambiguous metrics, and guessing an endpoint.
3. Recognize a fully explicit supported follow-up after a verified/unavailable
   turn. Explicit reference dates override the earlier request; implicit relative
   expressions do not silently re-anchor to today's date.
4. Explicit latest alternative for the same metric after an unavailable result.

Every accepted plan performs fresh MCP calls and uses existing validations.
The implementation never substitutes stale amounts, trusts the LLM's text,
uses unverified context, or resolves pending ambiguity. Missing or incompatible
context retains the old LLM fallback. A deterministic tool error is terminal.

Golden cases expected to move to deterministic: E03, E05, E08, E09.
E10 (unsupported metric) and E12 (clarification follow-up) remain LLM fallback.
These are routing targets, not claimed live performance measurements.

## Files

Add:
- src/finsight/context_router.py
- tests/test_context_router.py

Replace:
- src/finsight/conversation_context.py
- src/finsight/route_executor.py
- src/finsight/hybrid.py
- src/finsight/agent.py
- src/finsight/evaluation_runner.py

Unchanged router.py is checked by source verifier as a dependency.
No SQL/dependency changes.

## Install from Windows (PowerShell)

Commit the Phase 9.5.1 checkpoint before installing, after reviewing git status,
avoiding secrets and local raw reports. Then extract the ZIP and set the exact
extracted directory:

```powershell
$patch = "$HOME\Downloads\FinSight_Phase9_5_2_Context_Routing"
python "$patch\verify_sources.py"
```

Proceed only if all six checks say MATCH and the script reports success.
Stop on mismatch or an existing new file to protect edits.

```powershell
Copy-Item "$patch\src\finsight\*.py" .\src\finsight\
Copy-Item "$patch\tests\test_context_router.py" .\tests\
python -m pytest tests/test_context_router.py -v
python -m pytest -q
```

Target 20 new tests and 406 total if the pre-patch suite is unchanged. The
existing Phase 9.5.1 tests remain valid: callers that do not supply a
session-owned context continue to receive the original conservative behavior.

## Interactive test

```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

Enter individually:
1. What was our GLP in October 2026?
2. And what about PAR30?
3. /context
4. /reset
5. Using December 12, 2026 as the reference date, what was our fee collection last month?
6. Compare it with the previous month.
7. /context
8. /exit

Expect zero API requests for these four financial questions, provided data and
MCP contracts match the baseline. For question 2 expect 7.97% as of October 31,
2026, verified state and inherited_reporting_period route. For question 6
expect both October and November values and the +3.08% relative growth.
Do not assume latency until measured.

## Live regression evaluation

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_5_2_context_routing.json
```

Acceptance targets:
- 15/15 golden cases, 13 deterministic, 2 LLM fallback.
- All original answer, tool selection, and arguments checks pass.
- Four context routes: previous_month_comparison, inherited_reporting_period,
  explicit_followup, explicit_latest_after_unavailable (one each).
- 10 verified, 2 unavailable, 1 clarification_pending, 2 unverified.
- 0 API requests for all direct cases.
- Compare real total API requests, tokens, estimated costs, and latency to the
  Phase 9.5.1 baseline. LLM variability and network conditions affect results.
- Same $0.05 soft budget; residual LLM fallback costs money.

Observability: per-case context_route and context_parent_turn identify plans that
used the prior validated turn. The summary includes context_routes and the
context_aware mode. This replaces the previous shadow-only label for hybrid live
runs. No changes to financial answers or the stored context schema version.

## Patch workspace verification

20 new offline tests passed, including all 13 now-deterministic golden cases
against fixture MCP responses and the unchanged golden evaluator. The other
two cases intentionally use a dummy fallback in the offline test; live answer
quality is not measured there. 109 prior routing, payload and context tests
passed (129 combined). No live database or OpenAI credentials were used.
The full Windows suite and live 15-case test remain to be run by the user.

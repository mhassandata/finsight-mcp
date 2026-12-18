# FinSight MCP — Phase 9.5.1: Structured Conversation Context

## Objective

Capture canonical, validated conversation state while preserving existing
deterministic routing, LLM fallback, financial results, tool contracts,
profiler, token accounting and compact MCP payloads. This is a **shadow-only**
observability milestone. Phase 9.5.2 can use it for safe follow-up routing.

### Files

Add:
- src/finsight/conversation_context.py
- tests/test_conversation_context.py

Replace (only after source verification):
- src/finsight/router.py
- src/finsight/route_executor.py
- src/finsight/hybrid.py
- src/finsight/agent.py
- src/finsight/evaluation_runner.py

No database changes, new MCP tools, dependencies, golden dataset changes, or
additional OpenAI calls. The registry, SQL, prompt and payload module are unchanged.

### State contract

The in-memory state includes schema and registry versions, turn number, source,
state, registered metric ID or ambiguity candidates, requested and resolved
temporal scope, reference date when available, validated tool names and availability.
The state does not store raw prompts, financial answers, amounts, unrestricted tool
payloads, database rows or secrets. Existing chat history and evaluation reports
keep their pre-existing answer and question fields; they are not a redaction system.

States:
- empty: new or reset session.
- verified: a direct MCP execution passed existing semantic and analytics validation.
- unavailable: exact requested scope was confirmed unavailable; no stale replacement.
- clarification_pending: validated ambiguity with canonical candidate IDs; no guessed metric.
- unverified: a fallback/LLM-only answer or missing/invalid structured evidence.
- error: execution failed; prior trusted state invalidated.

Each attempted turn replaces prior state. CLI sessions and evaluation conversation
IDs are independent. /reset clears both CLI histories without resetting session
usage. LLM answers are not trusted state, even if the live evaluation passes.
No context state is used to change routing in this phase.

## Safe installation (Windows PowerShell)

From the project root with .venv active, set $patch to the extracted directory:

```powershell
$patch = "C:\Users\YOUR_USERNAME\Downloads\FinSight_Phase9_5_1_Structured_Context"
python "$patch\verify_sources.py"
```

Proceed only if the verification exits successfully and Git has no unexpected
changes. A mismatch means stop and inspect/share the mismatched files rather than
overwriting them. Then:

```powershell
Copy-Item "$patch\src\finsight\*.py" .\src\finsight\
Copy-Item "$patch\tests\test_conversation_context.py" .\tests\
python -m pytest tests/test_conversation_context.py -v
python -m pytest -q
```

The new tests use in-memory fake MCP responses and do not call OpenAI or a database.
The existing local integration suite still needs its normal database credentials
and environment.

## Interactive validation

```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

Enter these commands/questions individually:

1. /context — state empty, turn 0.
2. What was our GLP in October 2026? — unchanged answer, direct execution.
3. /context — verified, metric gross_loan_portfolio, requested month 2026-10,
   resolved report_date 2026-10-31.
4. And what about PAR30? — existing LLM fallback (paid); context becomes unverified.
5. /context — evidence null, deliberately not guessing context from the LLM answer.
6. /reset
7. /context — empty, turn 0.
8. /exit

## Optional live regression benchmark

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_5_1_context.json
```

Same 15 golden cases, soft budget $0.05 by default. Live LLM fallback incurs API
charges and nondeterminism. Inspect the report's summary.conversation_context
and each case's conversation_context. Target: 15/15, unchanged hybrid routing,
7 verified, 1 unavailable, 1 clarification_pending, 6 unverified. Verify rather
than assume these results. Compare with the prior Phase 9.4.4 compact benchmark.
The shadow state itself makes no API or DB calls.

## Verification in the patch workspace

19 new context tests, 74 existing local routing/hybrid/evaluation runner tests,
and 16 compact payload tests passed with mocked inputs (109 total).
The full Windows database suite and live OpenAI evaluation must be run by the
repository owner; they were not run in this patch workspace.

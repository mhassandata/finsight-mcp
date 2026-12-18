# FinSight MCP — Phase 9.4.4: LLM-bound MCP Payload Optimization

## Design

Only the LLM-visible MCP text response inside `Runner.run` is compacted.
The MCP server, Inspector, structuredContent, semantic registry, SQL, tool
arguments, deterministic route and raw MCP profiling remain unchanged.

- Known JSON results: remove insignificant whitespace, preserving exact number
  spellings, string content, dates, statuses, units, nulls, fields and nested values.
- Registry discovery: encode repeated column names once, with
  `metric_columns`, `metric_rows` and a self-describing format. This is lossless
  and reversible. New/unrecognized discovery row schemas retain all fields.
- Error/missing/degraded responses and unsupported or mixed content pass through.
- A task-local scope isolates paid LLM work from deterministic calls. The raw
  profiler remains inside the adapter, so it measures unmodified transport payloads.
- If a future SDK selects structured content over text, the adapter does not
  transform or claim savings on that result.
- `--payload-mode original` enables the control; `compact` enables the optimization.
  Both expose text-size telemetry even without `--profile`. No additional API calls
  are introduced by the adapter itself. The model may still choose different calls.
- The existing AGENT_INSTRUCTIONS is byte-for-byte unchanged as a string.
- Text-byte counts are not tokens, network bytes, or billed cost.

## Install on Windows

From the project root, with the virtual environment activated:

```powershell
$patchDir = Join-Path $env:TEMP "FinSight_Phase9_4_4"
Expand-Archive -Path "$HOME\Downloads\FinSight_Phase9_4_4_Payload_Optimization.zip" -DestinationPath $patchDir -Force
python "$patchDir\verify_sources.py"
```

Only continue if both files MATCH and source verification succeeds. The agent
replacement was based on the uploaded current agent. The evaluator replacement
was based on the Phase 9.3 integrated evaluator previously provided; the check
protects any later local changes. Back up unrelated edits before copying.

```powershell
Copy-Item "$patchDir\src\finsight\payload.py" .\src\finsight\
Copy-Item "$patchDir\src\finsight\agent.py" .\src\finsight\
Copy-Item "$patchDir\src\finsight\evaluation_runner.py" .\src\finsight\
Copy-Item "$patchDir\tests\test_payload.py" .\tests\
python -m pytest tests/test_payload.py -v
python -m pytest -q
python -m finsight.payload
```

Expected: 16 new tests; 367 tests in total if the previous suite is unchanged.
The offline demo is generated from the local registry and does not query the
database or OpenAI. It uses pretty-printed representative JSON, not live tokens.

## Live comparison

Both runs use identical dataset, prompt, model, memory, routing and budgets.
They make live paid calls and may vary in route choices, token counts and latency.
The stated budget is a soft stop, not a hard spending cap.

```powershell
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode original --output evaluations/reports/phase9_4_4_original.json
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_4_4_compact.json
```

Use new report paths if those names already exist. The evaluator continues to
record all 15 golden cases, answer/tool checks, actual token usage, and
configured estimated costs. The summary includes `llm_payload` and each evaluated
case contains `llm_payload_profile`; deterministic cases have an empty payload
profile. A full 15/15 pass is required before accepting the optimization.
If no text was compacted, investigate the actual SDK content selection instead
of reporting savings. Do not change the evaluator's correctness criteria.

Optional interactive usage:
```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
python -m finsight.agent --mode hybrid --payload-mode original
```

## Verification

16 offline tests passed with MCP CallToolResult and TextContent models available
in the build environment. Actual OpenAI Agents SDK and local PostgreSQL were
not available here; live execution, full local regression suite and final token
savings must be validated by the user.

SDK reference: https://openai.github.io/openai-agents-python/mcp/

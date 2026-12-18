# FinSight MCP — Phase 9.4.3: Monthly Trends Optimization

## Changes

- `src/finsight/historical.py`: extract cursor-aware internal readers, retaining public signatures, validation, SQL formulas, response fields and historical DPD distribution.
- `src/finsight/trends.py`: use a single read-only, repeatable-read transaction and cursor across all months. Retain the existing transaction coverage policy, exact month-end snapshot requirement (even for flow-only requests), registered metric filtering and month-over-month calculation semantics. Skip DPD distribution only for scalar trend requests.
- `tests/test_monthly_trends_optimization.py`: ten offline regression tests.
- `scripts/benchmark_monthly_trends.py`: repeatable read-only benchmark with exact response SHA-256 comparison.

`database.py`, MCP tool definitions, metric registry, agent, SQL schema, security role and environment configuration remain unchanged.

For three months: 6 connections → 1, 9 analytics statements → 6. These are code-path counts, not an observed latency guarantee.

## Installation (Windows PowerShell)

From `D:\WorkFlow\finsight-mcp`, with the virtual environment activated:

1. Check `git status`. Commit or back up any unrelated local edits before replacing source files.
2. Extract the ZIP to a temporary directory **outside** the project.
3. Before copying either replacement source file, run the benchmark script directly from that temporary directory.

```powershell
$patchDir = Join-Path $env:TEMP "FinSight_Phase9_4_3"
Expand-Archive -Path "$HOME\Downloads\FinSight_Phase9_4_3_Monthly_Trends.zip" -DestinationPath $patchDir -Force
python "$patchDir\scripts\benchmark_monthly_trends.py" --output evaluations/reports/monthly_trends_before.json
```

If the archive is in another folder, adjust the download path. Do not proceed if the baseline fails.

4. Copy the replacements and new test/benchmark files after the baseline succeeds.

```powershell
Copy-Item "$patchDir\src\finsight\historical.py" .\src\finsight\historical.py
Copy-Item "$patchDir\src\finsight\trends.py" .\src\finsight\trends.py
Copy-Item "$patchDir\tests\test_monthly_trends_optimization.py" .\tests\
New-Item -ItemType Directory -Path .\scripts -Force | Out-Null
Copy-Item "$patchDir\scripts\benchmark_monthly_trends.py" .\scripts\
```

5. Validate the changes and existing suite.

```powershell
python -m pytest tests/test_monthly_trends_optimization.py -v
python -m pytest tests/test_historical.py tests/test_trends.py -v
python -m pytest -q
```

Expected: 10 new tests and, assuming the previous suite is unchanged, 351 passing tests in total. Live database tests must be run locally.

6. Compare performance and exact response equality.

```powershell
python .\scripts\benchmark_monthly_trends.py --output evaluations/reports/monthly_trends_after.json --compare-to evaluations/reports/monthly_trends_before.json
```

The benchmark checks the local FinSight database identity and read-only session, warms up once, runs five measured repetitions, and reports the median tool execution time. It tests all registered scalar metrics across September–November 2026. It makes no OpenAI calls and performs no database writes. A different full response hash produces a failing comparison; stop and investigate before accepting the changes. It measures direct Python tool execution, not end-to-end LLM latency.

7. Share both test and benchmark outputs. Do not commit until the comparison and full suite are successful.

## Verification performed for the package

- All 10 new tests passed using mocked cursors and connections in an offline harness (dependency stubs where the runtime did not provide psycopg and risk.py).
- Original and optimized responses were equal in six mocked scenarios (all scalar, defaults, single-month, flow-only, unsupported distribution, unavailable coverage).
- Mocked benchmark comparison and mismatch detection verified.
- The actual local PostgreSQL database and the complete 341-test starting suite are not accessible from the package-generation environment. The user's local run is required.

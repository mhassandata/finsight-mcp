# Phase 9.5.4 — Final performance benchmark and regression validation

## Scope

Compare the current Phase 9.5.3+ implementation in LLM-only and hybrid execution modes, using the unchanged 15-case golden dataset and compact payloads in both modes. The comparison isolates hybrid routing and trusted context effects within the current build. It is not a second model comparison or an isolated measure of every earlier optimization.

The Phase 8 baseline remains immutable. Do not replace original scores with retrospective scores.

## 1. Install the validation additions

From the repository root, place the two new Python files at `src/finsight/phase9_benchmark.py` and `tests/test_phase9_benchmark.py`. Place this guide at `docs/phase9-validation.md`. Do not replace existing agent, routing, evaluation or SQL files. The separately named README draft is based on the public repository and must be merged with the current local README.

## 2. Run offline regression tests

```powershell
git status --short
python -m finsight.status
python -m pytest tests/test_phase9_benchmark.py -v
python -m pytest -q
```

Ensure the database is healthy and the read-only synthetic data is unchanged. The previous Phase 9.5.3 local regression reported 428 passed and 175 subtests passed. This addition contributes 15 new tests; the expected total with the same existing suite is 443 tests, subject to the actual local collection. Record the real output. No LLM API calls are needed for these tests.

## 3. Run the matched live benchmark

Use the virtual environment and the same model, prompt, dataset, price configuration, budget, memory limit and output-token limit for both runs. Do not modify the application, golden dataset, synthetic database or environment settings between runs. The commands below each use the configured model and default USD 0.05 soft budget (not a hard billing cap). Live runs incur API charges. Do not repeat successful runs merely to improve recorded numbers.

```powershell
python -m finsight.evaluation_runner --mode llm-only --profile --payload-mode compact --output evaluations/reports/phase9_5_4_llm_only.json
$LASTEXITCODE
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase9_5_4_hybrid.json
$LASTEXITCODE
```

If files already exist, retain them and use a new name for a newly requested run. Do not overwrite original reports. Preserve failures, including nondeterministic LLM-control failures. An incomplete run (error or skipped case) is not a valid matched benchmark.

## 4. Replay and validate both reports offline

```powershell
python -m finsight.phase9_benchmark --llm-only evaluations/reports/phase9_5_4_llm_only.json --hybrid evaluations/reports/phase9_5_4_hybrid.json --output evaluations/reports/phase9_5_4_summary.json --markdown docs/phase9-performance.md
$LASTEXITCODE
```

Use the actual input paths if they differ. Outputs must be new paths. The comparison module makes no database or API calls. It checks dataset and source hashes, matching configuration and case ordering, recorded and replayed evaluator results, usage accounting, mode-specific execution paths, context provenance and aggregate summaries. Source hashes compare exact file bytes: run and validate without changing the implementation, including line endings. The aggregate report contains no raw questions, answers or arguments.

Exit codes:

- 0: All configured gates passed.
- 1: Comparable complete reports, but at least one gate failed. Inspect the gate results; do not declare Phase 9 complete.
- 2: Invalid, incomplete or incomparable reports, or I/O failure. Resolve the reported mismatch before concluding anything.

## 5. Acceptance gates

| Gate | Requirement |
|---|---|
| Full automated regression | No failing tests in the local PostgreSQL-backed suite |
| Golden cases | Both modes: 15/15, no errors or skipped cases |
| Tool/argument checks | All existing golden checks retained and passed |
| Hybrid execution | Expected 14 deterministic cases and one LLM fallback (E10) on this fixed suite |
| Deterministic paid usage | Zero API requests, tokens and estimated API cost |
| Trusted context | Replay verified context, inherited reporting periods, missing-date handling and clarification selection |
| Mean hybrid latency | Below 4 seconds |
| Hybrid tokens per case | Below 7,000 |
| Hybrid API requests per case | Below 2.5 |
| Hybrid estimated cost per 1,000 comparable cases | Below USD 0.35 |

The previous 15-case run with shadow-only context passed all answer/tool checks, with 9 deterministic cases. The new 14/15 deterministic target is a routing expectation for this dataset, not a general accuracy or coverage claim.

## 6. Documentation and release

- Record full regression output, the two raw reports, and the aggregate summary.
- Merge the README draft with the actual local README only after inspecting its changes. Insert final figures from the aggregate summary and update the test count from the actual suite; mark Phase 9 complete only when all gates pass.
- Review `docs/phase9-performance.md` and the summary JSON. Report both mean and median latency and nearest-rank p95 (p95 is the maximum for 15 cases); report the control score and any failed checks.
- Compare the new measured hybrid metrics to the immutable Phase 8 baseline as historical context, not a controlled A/B comparison. Note any changed settings or scoring.
- Commit only reviewed code, tests and aggregate technical documentation. Do not add raw reports, secrets, `.env`, credentials or employer data. Keep raw reports locally and check ignore rules; avoid `git add .`.
- Model comparison across different model IDs and production certification remain out of scope.

Suggested commit after acceptance:

```
test: finalize phase 9 performance benchmark and regression validation
```

## Measurement caveats

This is one matched pair on synthetic data, with a fixed 15-case evaluation. It cannot establish production reliability or generalized accuracy. Cache warm-up, network and database timing, and model variability can affect latency and estimated costs. Keep configured token prices fixed manually; the current runner does not record those prices. Cost is an application estimate, not an invoice. Report replay is not independent validation of financial values; the database-backed tests are a separate requirement.

# FinSight MCP — Consolidated Performance Benchmark

**Phase 9.4.5 | Report date:** 19 December 2026  
**Repository:** [mhassandata/finsight-mcp](https://github.com/mhassandata/finsight-mcp)  
**Status:** Validated against five supplied benchmark reports; synthetic development data only.

## Executive summary

FinSight MCP preserves financial correctness while reducing the cost and latency of conversational lending analytics. The latest compact-text hybrid run passed **15/15 golden cases and 153/153 dimension checks**. All nine deterministic cases used zero API requests and their answer strings matched across the three supplied evaluation runs.

Compared with the Phase 9.3 hybrid baseline, the latest measured run used **15.50% fewer total tokens**, **14.48% less estimated API cost**, and **32.88% lower mean end-to-end latency**. Compared with the same-stage original-text control, it used **5.36% fewer total tokens** and **9.77% less estimated cost**.

Direct monthly-trend benchmarking separately confirmed a **14.94% median latency reduction** and an identical full response SHA-256 for all 26 scalar metrics. The compact run measured **2,445 bytes (16.41%)** of direct LLM-bound text savings across 13 observed LLM tool calls. These are observed single-run results, not production performance guarantees.

## 1. Evaluation methodology and configuration

| Setting | Verified value |
|---|---|
| Model | gpt-6-luna |
| Execution mode | Hybrid |
| Golden cases | 15; same case IDs, conversations, turns and question text |
| Deterministic / LLM fallback | 9 / 6 (60% / 40% of this workload) |
| Memory window | 6 turns |
| Maximum output tokens | 1,500 |
| Soft session budget | $0.05 |
| Dataset fingerprint | `82ea4762ba041945b657889f404ed3b8c3fe0832fc3a7947e5987a15e7e9edf2` |
| Instruction fingerprint | `ac62a79e5f6d8b068f18fc891e69650aac4d778cbcd8671a9b298cd3709690bd` |
| Router, route executor, hybrid code fingerprints | Identical across the three runs |
| Payload adapter fingerprint | Identical between original and compact A/B runs |

The December 17 report predates monthly-trends optimization. The December 18 original and compact reports provide a same-stage A/B comparison. No new API requests were made to construct this report. Summary totals, check counts, cost totals, latency percentiles, and text-byte totals were independently reconciled against the underlying case records.

## 2. Consolidated end-to-end evaluation

| Metric | 9.3 hybrid baseline | 9.4.4 original | 9.4.4 compact |
|---|---:|---:|---:|
| Golden cases passed | 15/15 | 15/15 | 15/15 |
| API requests | 21 | 19 | 19 |
| Input tokens | 60,984 | 54,452 | 51,458 |
| Output tokens | 1,331 | 1,184 | 1,197 |
| Total tokens | 62,315 | 55,636 | 52,655 |
| Cached input tokens | 39,649 | 33,429 | 33,463 |
| Cache hit rate | 65.02% | 61.39% | 65.03% |
| Estimated API cost | $0.00319549 | $0.00302859 | $0.00273263 |
| Estimated cost per 1,000 cases (same mix) | $0.213033 | $0.201906 | $0.182175 |
| Mean latency (seconds) | 3.560 | 2.821 | 2.390 |
| Median latency (seconds) | 0.199 | 0.102 | 0.101 |
| P95 latency (seconds, nearest rank) | 20.182 | 13.767 | 7.399 |
| Deterministic mean latency (seconds) | 0.169 | 0.084 | 0.091 |
| LLM fallback mean latency (seconds) | 8.648 | 6.927 | 5.837 |
| MCP calls (all execution paths) | 34 | 32 | 32 |

At a sample size of 15, the nearest-rank P95 equals the maximum case latency. The per-1,000-case estimate is a linear extrapolation of this specific synthetic question mix and configured prices, not a guaranteed future bill.

### Same-stage A/B improvement

Positive changes are reductions; negative changes denote increases. Calculations use unrounded per-case latency means and exact configured cost totals.

| Metric | Original | Compact | Observed reduction |
|---|---:|---:|---:|
| API requests | 19 | 19 | +0.00% |
| Input tokens | 54,452 | 51,458 | +5.50% |
| Output tokens | 1,184 | 1,197 | -1.10% |
| Total tokens | 55,636 | 52,655 | +5.36% |
| Estimated cost | $0.00302859 | $0.00273263 | +9.77% |
| Mean latency (s) | 2.821251 | 2.389697 | +15.30% |
| P95 latency (s) | 13.766933 | 7.398575 | +46.26% |
| LLM fallback mean (s) | 6.927339 | 5.837070 | +15.74% |

### Correctness checks

| Dimension | Baseline | Original | Compact |
|---|---:|---:|---:|
| Answer | 75/75 | 75/75 | 75/75 |
| Tool selection | 66/66 | 66/66 | 66/66 |
| Tool arguments | 12/12 | 12/12 | 12/12 |
| **Total** | **153/153** | **153/153** | **153/153** |

All individual checks—not only their totals—match across reports. The latest previously supplied local test-console output also recorded **367 passing tests and 118 passing subtests**; that suite was not rerun during this consolidation.

## 3. Phase 9.4.3 — Direct monthly-trend benchmark

**Workload:** September–November 2026, all 26 registered scalar financial metrics, read-only synthetic PostgreSQL database, one warm-up and five measured runs per variant.

| Metric | Before | After | Change |
|---|---:|---:|---:|
| Connections for three months (code-path count) | 6 | 1 | 83.33% fewer |
| Analytics statements (code-path count) | 9 | 6 | 33.33% fewer |
| Median direct Python tool time (ms) | 212.534 | 180.777 | 14.94% lower |
| Minimum time (ms) | 120.587 | 156.803 | — |
| Maximum time (ms) | 234.071 | 276.792 | — |
| Full response SHA-256 | Identical | Identical | Exact response match |

- Before: 212.534, 213.999, 120.587, 202.574, 234.071 ms.
- After: 180.777, 276.792, 158.058, 156.803, 186.756 ms.
- Exact full response fingerprint: `a2b5a673af33ce274a443c5899faafa9c94f42fc4ac283c761e0ee2903d00f3f`.
- Connection and statement counts describe the implementation verified in prior regression tests, not an observed timing counter in these two JSON files.

The optimized median is lower, but the run ranges overlap and the optimized maximum is higher; repeated testing is needed for a strong latency guarantee. Separately, profiled monthly-trend MCP mean latency changed from **499.8 ms** in the hybrid baseline to **97.4 ms** in the original-text control (two calls per run). That is an observed MCP-client timing comparison, not the same measurement as the direct 26-metric benchmark.

## 4. Phase 9.4.4 — LLM-bound payload optimization

| Direct text measure (compact run) | Result |
|---|---:|
| LLM-bound MCP calls observed / measured | 13 / 13 |
| Responses compacted | 11 |
| Responses passed through unchanged | 2 |
| Original single-text-block UTF-8 bytes | 14,895 |
| LLM-bound text bytes after compaction | 12,450 |
| **Bytes saved / reduction** | **2,445 / 16.41%** |

All 11 live transformations were lossless JSON whitespace minification. The two unchanged results were business-status responses, preserving missing-data and unsupported-metric behavior. No live compact-run call exercised the columnar registry-discovery transformation; its lossless behavior was established by earlier offline tests, not this live run.

**Why the across-run volume comparison is different:** original mode sent 21,608 measured text bytes, compact mode sent 12,450 (42.38% less across runs). The compact mode's uncompressed text volume was already smaller by 6,713 bytes because the tool mix differed. Specifically:
- E10: original called `list_business_metrics` (8,288 text bytes); compact omitted that optional discovery call.
- E12: compact called `get_metric_definition` (1,575 original text bytes); original did not.
- The net difference is 8,288 − 1,575 = 6,713 bytes before compaction.

Thus the **attributable same-response text compression is 16.41%**, not 42.38%. Actual API tokens and latency also depend on the model's call choices, prompt/history, response length, and caching. The original/compact tool arguments and ordered call sequences matched in 13 of 15 cases, and all 153 required checks passed in both.

### Text savings by tool (compact run)

| MCP tool | Calls | Original text bytes | LLM text bytes | Saved |
|---|---:|---:|---:|---:|
| `get_historical_portfolio` | 3 | 3,626 | 2,944 | 682 |
| `get_metric_definition` | 1 | 1,575 | 1,410 | 165 |
| `get_monthly_trends` | 1 | 1,222 | 918 | 304 |
| `get_portfolio_summary` | 1 | 408 | 355 | 53 |
| `resolve_business_term` | 6 | 7,841 | 6,633 | 1,208 |
| `resolve_reporting_period` | 1 | 223 | 190 | 33 |

## 5. Case-level analysis

All cases passed all required checks in all three runs. The table compares recorded wall times including applicable AI and tool execution. Deterministic answers were identical across all runs; LLM phrasing was not required to match verbatim.

| Case | Category | Execution path | 9.3 (s) | Original (s) | Compact (s) | Original tokens | Compact tokens |
|---|---|---|---:|---:|---:|---:|---:|
| E01 | latest_portfolio | Direct | 0.081 | 0.100 | 0.101 | 0 | 0 |
| E02 | monthly_flow | Direct | 0.074 | 0.080 | 0.086 | 0 | 0 |
| E03 | comparison_followup | LLM fallback | 20.182 | 13.767 | 7.399 | 8,669 | 8,364 |
| E04 | historical_stock | Direct | 0.197 | 0.102 | 0.086 | 0 | 0 |
| E05 | temporal_memory | LLM fallback | 5.547 | 5.068 | 4.843 | 8,720 | 8,301 |
| E06 | nonconsecutive_comparison | Direct | 0.679 | 0.110 | 0.093 | 0 | 0 |
| E07 | unavailable_today | Direct | 0.095 | 0.085 | 0.089 | 0 | 0 |
| E08 | unavailable_yesterday | LLM fallback | 7.347 | 6.658 | 6.133 | 11,265 | 10,803 |
| E09 | latest_after_missing | LLM fallback | 5.345 | 4.610 | 4.829 | 8,350 | 8,184 |
| E10 | unsupported_metric | LLM fallback | 7.250 | 6.453 | 4.901 | 9,727 | 5,058 |
| E11 | ambiguity | Direct | 0.005 | 0.003 | 0.004 | 0 | 0 |
| E12 | clarification_followup | LLM fallback | 6.216 | 5.008 | 6.918 | 8,905 | 11,945 |
| E13 | latest_lending | Direct | 0.199 | 0.080 | 0.194 | 0 | 0 |
| E14 | latest_risk | Direct | 0.100 | 0.097 | 0.094 | 0 | 0 |
| E15 | custom_period | Direct | 0.087 | 0.099 | 0.077 | 0 | 0 |

## 6. Remaining optimization opportunities — Phase 9.5

The latest run's nine deterministic cases completed in a mean of **0.091 seconds** with zero API requests. The six LLM fallback cases averaged **5.837 seconds**, and consumed all 52,655 API tokens. The raw MCP profiler's summed durations represented **3.57%** of total measured case wall time. The remaining wall time is a residual estimate, not isolated model latency; it includes API orchestration and other unmeasured work.

Prioritize:

1. **Context-aware deterministic routing:** represent confirmed metric, reporting date/range and comparison scope explicitly; use a conservative fallback on ambiguous or changed intent.
2. **Conversation context compaction:** retain material financial context and recent turns while eliminating redundant history; test follow-ups and conversation isolation.
3. **Safe caching:** consider version-keyed immutable metric definitions and glossary lookup first. Do not cache current financial data or reuse stale results without a defined freshness and invalidation policy. Never share private data across sessions.
4. **Regression gate:** preserve 15/15 golden cases, all 153 checks, zero paid usage on deterministic routes, and separate tracking of unavailable data and ambiguity.
5. **Repeatable performance testing:** run matched A/B tests multiple times with cache conditions and model settings recorded, focusing on E03 and E12 while preserving tool provenance.

## 7. Limitations and publication notes

- The five supplied source files cover Phase 9.3 through Phase 9.4.4. Earlier Phase 9.1/9.2 console results are not included in the verified comparison because their original JSON reports were not supplied.
- One live run per configuration and five database repetitions cannot establish statistical significance, production capacity, or guaranteed improvement. The original and compact runs were sequential; model choices, API latency and caching may vary.
- API costs are estimates using the application's configured prices and token cache accounting; they are not verified invoices.
- This report uses synthetic data and does not imply endorsement by, or use of data from, an employer.
- All calculation percentages use (before − after) / before × 100. Overall mean and percentile values are independently computed from the case records; displayed values are rounded.
- No source answers, database secrets or proprietary records are included in this consolidated report.

## 8. Source provenance

The following local reports were supplied by the project owner. Their SHA-256 values identify the exact input bytes for this consolidation.

| Source file | SHA-256 |
|---|---|
| `evaluation_20261217T190823_559543Z.json` | `6456f9f60ddf8d9106e2773bbcd3e43149dab8bcbfd06458ad58a471f6e91a48` |
| `phase9_4_4_original.json` | `0a4f9099e27b42a9c74483eba06a909c89188357a030d2a560d3b79f1616d23b` |
| `phase9_4_4_compact.json` | `5732a78fa34cf57a33c298aed6f0e5ea2c5ee3d0097986a1cb10a34883420a1a` |
| `monthly_trends_before.json` | `82ed699d14f695590baaa603597a0f138ceef3555899b38a6cfa7d4238b438e1` |
| `monthly_trends_after.json` | `98b2cbf56c726efc06bb5fe72eb4b59c7d0b82d4af0c9d25467c59cbce7c642a` |

## README-ready summary

> In a 15-case synthetic financial analytics evaluation, FinSight MCP's optimized hybrid configuration achieved 15/15 passed cases and 153/153 required answer/tool checks. Nine cases executed deterministically with zero LLM API requests. Compared with the Phase 9.3 hybrid baseline, the latest observed run reduced total tokens by 15.50%, estimated API cost by 14.48%, and mean latency by 32.88% (3.560s to 2.390s). A separate five-run monthly-trend benchmark retained identical financial responses across 26 scalar metrics while reducing median direct tool execution time by 14.94%. These are measured development-workload results, not production performance guarantees.

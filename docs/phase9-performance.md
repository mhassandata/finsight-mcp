# FinSight MCP — Phase 9.5.4 matched benchmark

Aggregate-only report; no prompts, answers, credentials or raw tool arguments.

**Gate status:** PASS

| Metric | LLM-only | Hybrid |
|---|---:|---:|
| Cases passed | 15/15 | 15/15 |
| Deterministic coverage (%) | 0.0 | 93.33 |
| API requests | 56 | 2 |
| Tokens | 157197 | 4982 |
| Estimated API cost (USD) | 0.00716070 | 0.00039467 |
| Mean latency (s) | 6.867898 | 0.477408 |
| Median latency (s) | 6.354226 | 0.112563 |
| Nearest-rank p95 (s) | 12.047198 | 5.568304 |
| Estimated cost per 1,000 similar cases (USD) | 0.477380 | 0.026311 |

## Acceptance checks

- [x] control_all_golden_cases_pass
- [x] hybrid_all_golden_cases_pass
- [x] control_routing_correct
- [x] hybrid_14_direct_1_fallback
- [x] context_states_correct
- [x] context_route_provenance_correct
- [x] hybrid_target_mean_latency_seconds
- [x] hybrid_target_tokens_per_case
- [x] hybrid_target_api_requests_per_case
- [x] hybrid_target_estimated_cost_per_1000_cases_usd

## Measurement limitations

- Single matched pair, 15 synthetic golden cases; not general model accuracy or production SLA.
- Both runs use compact payloads, so the comparison isolates mode changes within current code, not all historical optimizations.
- Cost is an application estimate; identical configured prices are the operator's responsibility and not recorded in raw reports.
- Network, model variability, caching and database warm state can change latency and costs; nearest-rank p95 equals max for 15 cases.
- The offline validator replays existing answer and tool-call checks, not independent financial-data validation. Full pytest with PostgreSQL is a separate gate.

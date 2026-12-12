# FinSight MCP — AI-Powered Financial Intelligence & Business Analytics

![Python](https://img.shields.io/badge/Python-3.12-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)
![MCP](https://img.shields.io/badge/Protocol-MCP-orange)
![OpenAI](https://img.shields.io/badge/LLM-OpenAI-black)
![Tests](https://img.shields.io/badge/Tests-245%20Passed-brightgreen)
![MCP Tools](https://img.shields.io/badge/MCP%20Tools-12-blue)
![Financial KPIs](https://img.shields.io/badge/Financial%20KPIs-27-purple)
![Evaluation](https://img.shields.io/badge/Evaluation-15%20Golden%20Cases-blue)
![Security](https://img.shields.io/badge/Database-Read%20Only-green)
![Status](https://img.shields.io/badge/Status-Phase%208%20Complete-blue)

## Overview

FinSight MCP is a modular, AI-powered financial intelligence and business analytics system built using the Model Context Protocol (MCP), PostgreSQL, and OpenAI.

It enables business users to interact with structured financial databases through natural-language conversations, using standardized financial metrics, historical reporting, portfolio analytics, risk intelligence, and comparative business insights.

Unlike conventional text-to-SQL approaches, FinSight MCP uses predefined analytical tools, a centralized Financial Business Metric Registry, semantic resolution, and temporal intelligence to support consistent and governed financial responses. An automated LLM evaluation framework measures answer correctness, tool selection, tool arguments, conversational context, and execution performance against a fixed reference dataset.

The current implementation focuses on digital lending and financial portfolio analytics using a fully synthetic financial dataset. It is a working research and portfolio MVP, not a production-certified financial system.

## Project Highlights

| Capability | Current Status |
|---|---|
| MCP Tools | 12 operational, discovered through the AI client |
| Financial Business KPIs | 27 registered metrics |
| Financial Metric Registry | SSOT v1.1.0 |
| Automated Tests | 245 passed (191 backend + 54 evaluation-related) |
| Golden Evaluation Dataset | 15 scenarios across 10 conversation groups |
| Automated Live LLM Evaluation | Implemented; 5 benchmark runs recorded |
| Latest Original Live Benchmark | 15/15 cases passed in Run 5 |
| Benchmark Baseline | v1.0.0 |
| Database Tables | 5 |
| Synthetic Database Records | 299,095 |
| Historical Snapshot Records | 284,077 |
| Historical Coverage | 91 days |
| AI Integration | OpenAI Agents SDK and MCP client |
| Conversational Memory | Configurable rolling context |
| Database Security | Dedicated read-only role |
| Semantic & Temporal Intelligence | Implemented |
| Comparative Analytics | Implemented |
| API Usage & Cost Monitoring | Implemented |
| Development Roadmap | 8 of 12 phases implemented |

## Project Objectives

- Enable natural-language financial and business analytics.
- Establish a Single Source of Truth (SSOT) for financial KPIs.
- Reduce inconsistent financial calculations and AI-generated inaccuracies.
- Enable historical financial reporting and comparative analytics.
- Maintain secure, controlled access to financial databases.
- Support context-aware financial conversations.
- Monitor token consumption, latency, and estimated API costs.
- Build repeatable AI regression benchmarks for model and prompt changes.
- Build a foundation for enterprise-grade financial intelligence.

## System Architecture

FinSight MCP separates conversational AI, semantic intelligence, temporal reasoning, financial calculations, MCP communication, database access, and offline/live evaluation.

![FinSight MCP End-to-End Technical Architecture](docs/images/finsight-architecture.png)

*The original architecture illustration is retained for the core financial analytics workflow. The diagrams below describe the current implementation, including evaluation.*

```text
Business User
      |
      v
FinSight AI — Conversational Interface
      +-- OpenAI LLM
      +-- Conversational Memory
      +-- Agent Instructions & Prompt Governance
      +-- Token, Latency & Cost Monitoring
      +-- Session Budget Management
      |
      v
MCP Client — STDIO Transport
      |
      v
FinSight MCP Server
      +-- System Health Monitoring
      +-- Semantic Intelligence Layer
      |     +-- Financial Metric Registry (SSOT)
      |     +-- Business Glossary
      |     +-- Metric Resolution & Ambiguity Detection
      +-- Financial Analytics Layer
      |     +-- Lending, Portfolio & Risk Analytics
      +-- Temporal Intelligence Layer
            +-- Reporting Period Resolution & Coverage
            +-- Period Financial Analytics
            +-- Historical Portfolio & Risk Analytics
            +-- Monthly Trends & Comparisons
      |
      v
Secure Database Connection Layer
      +-- Parameterized SQL
      +-- Dedicated Read-Only Role
      +-- Environment-Based Credentials
      |
      v
PostgreSQL Financial Database
      |
      v
Structured Financial Results -> MCP Client -> OpenAI LLM
      |
      v
AI-Generated Financial Insights
```

### Evaluation Architecture

```text
Golden Dataset (cases.json)
      |
      v
Evaluation Runner --> Existing FinSight AI Agent --> MCP --> PostgreSQL
      |
      +-- Generated Answers
      +-- Observed MCP Tool Names & Arguments
      +-- API Requests, Tokens, Cost & Latency
      |
      v
Deterministic Scoring Engine
      +-- Required / Forbidden Answer Patterns
      +-- Required / Forbidden Tool Calls
      +-- Expected Tool Arguments
      |
      v
Timestamped JSON Reports --> Regression Analysis --> Benchmark Baseline
```

### Architectural Principles

- Separation of financial calculations from language generation.
- Centralized financial definitions and calculation policies.
- Controlled tool-based execution instead of unrestricted SQL generation.
- Explicit reporting dates and temporal calculation scopes.
- Least-privilege database access.
- Modular and testable financial analytics.
- Transparent AI execution and estimated cost monitoring.
- Deterministic, reference-based evaluation without an additional LLM judge.

## Available MCP Tools

### System Health

| MCP Tool | Description |
|---|---|
| `get_server_status` | Live server health, database connectivity, read-only status, reporting date, and latency. |

### Financial Analytics

| MCP Tool | Description |
|---|---|
| `get_lending_summary` | Cumulative lending KPIs, disbursements, collections, fees, and outstanding balances. |
| `get_portfolio_summary` | Latest portfolio performance, GLP, recovery rates, and loan closure rates. |
| `get_risk_summary` | Latest delinquency, risk exposure, PAR metrics, and DPD distributions. |

### Semantic Intelligence

| MCP Tool | Description |
|---|---|
| `list_business_metrics` | Discover registered financial KPIs by business category. |
| `get_metric_definition` | Retrieve authoritative definitions, formulas, units, and calculation rules. |
| `resolve_business_term` | Resolve natural-language financial terminology and detect ambiguous metrics. |

### Temporal Intelligence

| MCP Tool | Description |
|---|---|
| `get_data_coverage` | Discover validated and observed historical data availability. |
| `resolve_reporting_period` | Convert relative business periods into exact calendar dates. |
| `get_period_financial_summary` | Calculate transaction-based KPIs for an inclusive date range. |
| `get_historical_portfolio` | Retrieve portfolio and risk positions for an exact reporting date. |
| `get_monthly_trends` | Calculate monthly financial trends, growth rates, and comparative performance. |

All 12 tools have been successfully discovered through the FinSight AI MCP client. Selected end-to-end workflows have also been exercised through automated live evaluation.

## Financial Business Metric Registry — Single Source of Truth

**Registry Version:** 1.1.0 · **Registered Metrics:** 27

The immutable registry maintains canonical identifiers, display names, categories, business definitions, formulas, units, synonyms, calculation rules, database source tables, MCP tool mappings, response fields, and temporal policies.

### Lending Analytics — 8 Metrics

| Metric | Business Definition |
|---|---|
| Total Loans | Number of loans issued. |
| Total Disbursement | Total principal disbursed to borrowers. |
| Total Applied Fee | Total fees applied to issued loans. |
| Principal Collection | Total loan principal recovered. |
| Fee Collection | Total loan fees recovered. |
| Outstanding Principal | Unpaid principal across snapshot loan statuses. |
| Outstanding Fee | Unpaid fees across snapshot loan statuses. |
| Total Outstanding | Combined outstanding principal and fees. |

### Portfolio Analytics — 10 Metrics

| Metric | Business Definition |
|---|---|
| Active Loans | Number of open loans. |
| Closed Loans | Number of loans classified as closed. |
| Portfolio Total Loans | Total loan records in the reporting snapshot. |
| Gross Loan Portfolio | Outstanding principal of open loans. |
| Portfolio Outstanding Fee | Outstanding fees of open loans. |
| Portfolio Total Outstanding | Combined outstanding principal and fees of open loans. |
| Average Outstanding Balance | Average outstanding principal and fees per open loan. |
| Principal Recovery Rate | Percentage of disbursed principal recovered. |
| Fee Recovery Rate | Percentage of applied fees recovered. |
| Loan Closure Rate | Percentage of snapshot loans classified as closed. |

### Risk Analytics — 9 Metrics

| Metric | Business Definition |
|---|---|
| Current Loans | Open loans with zero DPD. |
| Overdue Loans | Open loans with positive DPD. |
| Delinquency Rate | Percentage of open loans that are overdue. |
| Average DPD | Average days past due across open loans. |
| Risk Exposure | Outstanding principal of overdue open loans. |
| PAR30 | Outstanding principal of open loans with DPD > 30 divided by GLP, multiplied by 100. |
| PAR60 | Outstanding principal of open loans with DPD > 60 divided by GLP, multiplied by 100. |
| PAR90 | Outstanding principal of open loans with DPD > 90 divided by GLP, multiplied by 100. |
| DPD Distribution | Distribution of open loans and balances across delinquency buckets. |

These definitions reflect the project’s lending calculation policies. Institution-specific accounting or risk definitions may require additional configuration.

## Semantic Intelligence Layer

The semantic intelligence layer bridges natural-language terminology and standardized financial metrics.

- Business glossary, terminology normalization, and synonym recognition.
- Canonical metric identification and metric-to-tool mapping.
- Ambiguity detection and clarification.
- Unsupported metric handling and authoritative definitions.

Example:

```text
Business Term: GLP
Canonical Metric: gross_loan_portfolio
Financial Category: Portfolio
Unit: PKR
MCP Tool: get_portfolio_summary
```

When a user asks for a recovery rate without specifying the type, FinSight AI asks whether principal recovery or fee recovery is intended. Fee collections and applied fees are not automatically classified as accounting revenue.

## Temporal Intelligence Layer

The Temporal Intelligence Layer supports relative reporting periods, exact historical dates, custom date ranges, coverage validation, historical portfolio positions, monthly transaction analytics, and month-over-month or nonconsecutive month comparisons.

### Supported Reporting Periods

Today, yesterday, this month, last month, last 7 days, last 30 days, this quarter, last quarter, this year, last year, and custom periods.

Relative dates use the Pakistan calendar date by default. Resolving a date range does not establish that data is available for that period.

### Temporal Metric Classification

| Metric Type | Calculation Policy | Examples |
|---|---|---|
| Flow Metrics | Transactions within an inclusive date range | Disbursements, applied fees, collections |
| Stock Metrics | Exact reporting-date snapshot | GLP, active loans, outstanding balances |
| Risk Ratios | Reporting-date portfolio calculations | PAR30, PAR60, PAR90, delinquency |
| Recovery Ratios | Cumulative calculations through the reporting date | Principal and fee recovery rates |
| Average Metrics | Reporting-date averages | Average DPD, average outstanding balance |
| Distribution Metrics | Reporting-date bucket distribution | DPD distribution |

### Comparative Calculation Rules

- Monthly flows use monthly transaction totals; monthly stocks use exact month-end snapshots.
- Daily balances and snapshot loan counts must not be summed to create monthly positions.
- Recovery rates remain cumulative through the reporting date.
- Monetary and count metrics support absolute changes and percentage growth.
- Percentage-based KPIs use percentage-point comparisons.
- Zero-denominator growth returns null; missing data is not zero.
- Nonconsecutive month comparisons are not labeled month-over-month growth.
- The monthly comparison tool is preferred for supported consecutive and nonconsecutive month comparisons.
- Missing reporting dates must not be silently replaced by the latest snapshot.

Strict temporal and monthly comparison routing instructions guide the AI agent. These are prompt-based controls, not deterministic runtime enforcement.

## OpenAI & Conversational Intelligence

FinSight AI uses the OpenAI Agents SDK with a local MCP STDIO connection. The model is configurable. The benchmark documented below used `gpt-6-luna` as reported by the local agent.

### Agent Capabilities

- Natural-language questions and multi-step MCP tool execution.
- Dynamic tool discovery, semantic resolution, and temporal reasoning.
- Context-aware follow-up questions and bounded conversational memory.
- Financial ambiguity clarification and unsupported metric handling.
- Token usage, estimated API cost, response latency, and tool-call monitoring.
- A configurable soft session budget.

| Component | Responsibility |
|---|---|
| OpenAI LLM | Intent recognition, tool selection, conversation, response generation |
| MCP Client | Tool discovery, invocation, and result communication |
| MCP Server | Controlled execution of registered analytical tools |
| Financial Metric Registry | Financial definitions and policies |
| Temporal Intelligence | Date resolution and historical analytics |
| PostgreSQL | Financial data storage and query execution |
| Evaluation Framework | Reference-based checks of answers, tool calls, and arguments |

### Example Conversations

```text
User: What was our fee collection last month?
FinSight AI: November 1–30, 2026: PKR 576,822.06.

User: Compare it with the previous month.
FinSight AI: Up PKR 17,255.13 (3.08%) from PKR 559,566.93 in October.
```

```text
User: What was our GLP in October 2026?
FinSight AI: PKR 8,300,321.74 as of October 31, 2026.

User: And what about PAR30?
FinSight AI: PAR30 was 7.97% as of October 31, 2026.
```

```text
User: Compare PAR30 between September and November 2026.
FinSight AI: September: 1.93%. November: 18.26%.
The increase is 16.33 percentage points.
```

```text
User: What is our GLP today? (Reference date: December 12, 2026)
FinSight AI: Data unavailable. No snapshot exists for December 12, 2026.

User: What is our latest available GLP instead?
FinSight AI: PKR 9,061,400.93 as of November 30, 2026.
```

These are condensed examples from validated synthetic-data conversations, not live financial reports.

### Interactive Commands

| Command | Function |
|---|---|
| `/help` | Display available commands |
| `/tools` | Display discovered MCP tools |
| `/usage` | Display session token usage and estimated cost |
| `/reset` | Clear conversational memory without resetting usage |
| `/exit` | Exit FinSight AI |

## Database Architecture

**Database:** `finsight_db` · **Schema:** `lending` · **Currency:** PKR

| Table | Description | Records |
|---|---|---:|
| `dim_customer` | Synthetic customer information | 1,000 |
| `dim_product` | Lending product information | 3 |
| `fact_loans` | Loan issuance and disbursements | 5,000 |
| `fact_repayments` | Principal and fee repayment transactions | 9,015 |
| `fact_loan_snapshot` | Historical daily portfolio snapshots | 284,077 |
| **Total** | | **299,095** |

All records are synthetic. No real customer or proprietary financial data is used.

### Historical Data Coverage

| Reporting Month | Snapshot Days | Snapshot Records |
|---|---:|---:|
| September 2026 | 30 | 55,705 |
| October 2026 | 31 | 96,208 |
| November 2026 | 30 | 132,164 |
| **Total** | **91** | **284,077** |

Validated date-range transaction coverage: September 1–November 30, 2026. Some observed loan and repayment transactions extend into August, which is outside the validated date-range reporting window. Cumulative metrics include the available synthetic inception history through the relevant reporting date.

## Validated Financial Results

### Latest Financial Position — November 30, 2026

| Financial Metric | Value |
|---|---:|
| Total Loans | 5,000 |
| Total Disbursement | PKR 26,048,000.00 |
| Total Applied Fee | PKR 2,604,800.00 |
| Principal Collection | PKR 16,986,599.07 |
| Fee Collection | PKR 1,698,659.07 |
| Gross Loan Portfolio | PKR 9,061,400.93 |
| Outstanding Fees | PKR 906,140.93 |
| Total Outstanding | PKR 9,967,541.86 |
| Active Loans | 2,315 |
| Closed Loans | 2,685 |
| Current Loans | 1,487 |
| Overdue Loans | 828 |
| Average DPD | 13.25 |
| Average Outstanding Balance | PKR 4,305.63 |
| Risk Exposure | PKR 2,962,675.13 |
| Principal Recovery Rate | 65.21% |
| Fee Recovery Rate | 65.21% |
| Loan Closure Rate | 53.70% |
| Delinquency Rate | 35.77% |
| PAR30 | 18.26% |
| PAR60 | 7.31% |
| PAR90 | 1.54% |

Transaction totals and recovery ratios above are cumulative through the reporting date.

### DPD Distribution — November 30, 2026

| DPD Bucket | Open Loans | Outstanding Principal (PKR) |
|---|---:|---:|
| 0 DPD | 1,487 | 6,098,725.80 |
| 1–30 DPD | 399 | 1,308,075.13 |
| 31–60 DPD | 251 | 992,650.00 |
| 61–90 DPD | 139 | 522,100.00 |
| 91+ DPD | 39 | 139,850.00 |
| **Total** | **2,315** | **9,061,400.93** |

### Historical Monthly Financial Performance

| Financial KPI | September | October | November |
|---|---:|---:|---:|
| Disbursed Loans | 1,215 | 1,303 | 1,254 |
| Disbursement (PKR) | 6,375,300.00 | 6,880,700.00 | 6,529,300.00 |
| Principal Collection (PKR) | 4,218,082.92 | 5,595,670.68 | 5,768,220.81 |
| Fee Collection (PKR) | 421,807.92 | 559,566.93 | 576,822.06 |
| GLP (PKR) | 7,015,292.42 | 8,300,321.74 | 9,061,400.93 |
| Active Loans | 1,705 | 2,056 | 2,315 |
| Overdue Loans | 288 | 589 | 828 |
| PAR30 | 1.93% | 7.97% | 18.26% |

### November vs. October — Comparative Analytics

| Financial KPI | Absolute Change | Growth |
|---|---:|---:|
| Disbursement | PKR -351,400.00 | -5.11% |
| Fee Collection | PKR +17,255.13 | +3.08% |
| Gross Loan Portfolio | PKR +761,079.19 | +9.17% |
| Active Loans | +259 | +12.60% |
| PAR30 | +10.29 percentage points | N/A |

The synthetic dataset illustrates how portfolio growth can coincide with increasing portfolio risk.

## Automated LLM Evaluation Framework — Phase 8

FinSight includes a reusable golden dataset, deterministic evaluation engine, live evaluation runner, timestamped reports, and a preserved benchmark baseline. The framework is designed to detect regressions when the model, prompts, or tool implementations change.

### Evaluation Components

| Component | Purpose |
|---|---|
| `evaluations/cases.json` | Golden questions, reference checks, expected tool calls, and conversation groups |
| `src/finsight/evaluation.py` | Dataset validation and deterministic scoring |
| `src/finsight/evaluation_runner.py` | Executes the existing agent, captures observed tool calls and usage, and creates JSON reports |
| `tests/test_evaluation.py` | 48 offline tests for evaluator behavior |
| `tests/test_evaluation_runner.py` | 6 offline tests for runner behavior |
| `evaluations/baselines/baseline_v1.json` | Preserved Phase 8 benchmark baseline |
| `evaluations/reports/` | Timestamped raw evaluation reports generated locally |

### Golden Evaluation Dataset

15 cases across 10 isolated conversation groups. Relative-date scenarios explicitly use December 12, 2026 as their reference date so that expected answers remain reproducible.

| ID | Scenario | Expected Behavior |
|---|---|---|
| E01 | Latest portfolio | GLP: PKR 9,061,400.93 as of November 30 |
| E02 | Monthly flow | November fee collection: PKR 576,822.06 |
| E03 | Comparison follow-up | November vs. October fee collection: +3.08% |
| E04 | Historical stock | October GLP: PKR 8,300,321.74 |
| E05 | Temporal memory | October PAR30: 7.97% |
| E06 | Nonconsecutive comparison | September 1.93%, November 18.26%, +16.33 percentage points |
| E07 | Unavailable today | No snapshot for December 12 |
| E08 | Unavailable yesterday | No snapshot for December 11 |
| E09 | Latest after missing | Latest available GLP, explicitly dated November 30 |
| E10 | Unsupported metric | Accounting revenue not registered |
| E11 | Ambiguity | Clarify fee versus principal recovery rate |
| E12 | Clarification follow-up | Principal recovery: 65.21% as of November 30 |
| E13 | Latest lending | Cumulative fee collection: PKR 1,698,659.07 |
| E14 | Latest risk | PAR90: 1.54% |
| E15 | Custom period | October–November disbursed loans: 2,557 |

### Evaluation Methodology

- Deterministic answer checks cover expected numbers, currencies, units, reporting dates, required phrases, and prohibited outputs.
- Tool selection checks examine required and forbidden tool calls using actual SDK execution evidence, not tool names mentioned in the final answer.
- Tool argument checks validate configured dates, period parameters, and canonical metric IDs.
- Multi-turn scenarios use the actual previous answer within each isolated conversation group.
- Cases pass only when all configured checks pass. Errors and skipped cases are tracked separately and do not inflate the overall pass rate.
- A separate estimated soft budget is checked before each case. A running case can exceed this limit; failed API requests may incur untracked costs.
- Reports include model ID, dataset SHA256, instruction SHA256, settings, answers, observed tool calls and arguments, failed checks, usage, costs, and latency.
- No additional LLM judge is required. Regex and argument matching are deliberately limited to configured checks; they cannot establish general factual correctness or detect every hallucination.

### Live Benchmark History — December 12, 2026 (UTC)

Model: `gpt-6-luna` · Synthetic dataset · 15 cases per run

| Run | Passed | Original Live Pass Rate | API Requests | Tokens | Estimated Cost (USD) | Avg. Latency |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 15/15 | 100.00% | 53 | 183,093 | 0.00859690 | 5.970 s |
| 2 | 14/15 | 93.33% | 60 | 209,251 | 0.00892061 | 6.139 s |
| 3 | 14/15 | 93.33% | 58 | 204,928 | 0.00877894 | 6.050 s |
| 4 | 14/15 | 93.33% | 52 | 195,802 | 0.00904732 | 5.465 s |
| 5 | 15/15 | 100.00% | 54 | 205,797 | 0.00931617 | 5.899 s |

All five runs completed without execution errors or skipped cases. Runs 1–3 used the earlier routing prompt; Runs 4–5 used the refined monthly comparison routing instructions. These results represent a small benchmark, not universal model accuracy.

### Failure Analysis & Engineering Improvements

| Finding | Resolution | Evidence |
|---|---|---|
| E06: Correct PAR30 answer produced using two historical snapshots instead of the required monthly trends tool | Refined prompt to prefer `get_monthly_trends` for supported month-based comparisons | E06 passed in Runs 4 and 5; all configured tool and argument checks passed in both runs |
| E08: Correct missing-data answer using "no GLP snapshot available" failed a narrow regex | Expanded the missing-data pattern and added 10 positive/negative regression tests without removing date, stale-value, zero-value, or tool checks | 48/48 evaluator tests passed; saved Run 4 replay scored 15/15 |

The E08 correction is a retrospective re-evaluation of a previously captured answer. It did not generate a new LLM response or incur additional API cost. Original live reports and scores are preserved. Run 5 has not been reported as re-scored under the revised evaluator.

### Benchmark Baseline v1.0.0

The latest two live runs (4 and 5) establish the Phase 9 performance baseline. See [`evaluations/baselines/baseline_v1.json`](evaluations/baselines/baseline_v1.json).

| Baseline Metric | Observed Value |
|---|---:|
| Original live case pass rate | 29/30 (96.67%) |
| Answer checks | 149/150 (99.33%) |
| Tool selection checks | 132/132 (100%) |
| Tool argument checks | 24/24 (100%) |
| Latest original live run | 15/15 (100%) |
| Run 4 retrospective score | 15/15 (100%) |
| Total API requests | 106 |
| Total tokens | 401,599 |
| Total estimated API cost | $0.01836349 |
| Average response latency | 5.682 s |
| Average API requests per question | 3.53 |
| Average tokens per question | 13,386.63 |
| Estimated cost per 1,000 similar questions | $0.61212 |

Baseline source reports:

- `evaluation_20261212T194515_080197Z.json` (Run 4)
- `evaluation_20261212T194703_938714Z.json` (Run 5)

Raw reports are generated locally; review their content before committing or sharing. The baseline stores the original observed results separately from retrospective scoring. No new live benchmark under the revised evaluator has been reported yet. Cost projections assume a similar workload, model pricing, and caching behavior; they are not billing guarantees.

### Run the Evaluation Framework

Inspect the golden dataset (offline):

```bash
python -m finsight.evaluation
```

Test the evaluation engine and runner (offline, no API calls):

```bash
python -m pytest tests/test_evaluation.py tests/test_evaluation_runner.py -v
```

Run the full live benchmark (requires configured OpenAI API and PostgreSQL):

```bash
python -m finsight.evaluation_runner
```

Optional limited smoke test with a separate soft budget:

```bash
python -m finsight.evaluation_runner --limit 3 --budget 0.02
```

The default evaluation budget is $0.05 in estimated USD. A live run makes billable API requests. A report is saved to `evaluations/reports/evaluation_<timestamp>.json`. An explicit `--output` path must not already exist. The runner exits with 0 for all cases passed, 1 for case failures/errors/skips, or 2 for a run-level error.

## Automated Testing & Financial Validation

The latest local full regression suite passed all 245 tests:

| Test Category | Tests Passed |
|---|---:|
| Financial backend, database, semantic & temporal analytics | 191 |
| Deterministic evaluation engine | 48 |
| Evaluation runner orchestration | 6 |
| **Total** | **245** |

```text
245 passed in 7.30s
```

Validation includes database connectivity, read-only permissions, financial KPI accuracy, principal and fee reconciliation, portfolio/risk consistency, registry integrity, semantic ambiguity, reporting period resolution, historical coverage, monthly GLP reconciliation, MoM growth, percentage-point changes, invalid inputs, unsupported metrics, and zero-denominator handling.

The 54 evaluation-related tests additionally exercise expected answers, wrong amounts and dates, currency requirements, forbidden fallbacks, wrong tools and arguments, missing data wording, conversation isolation, soft budget behavior, and error/skipped-case handling.

These are automated backend and offline evaluation tests, separate from the live LLM benchmark. The fixed synthetic dataset is the financial reference baseline.

```bash
python -m pytest -q
```

## AI Observability & Cost Monitoring

The agent and evaluation runner record tool execution evidence, API requests, input/output tokens, total tokens, estimated costs, and execution latency. The interactive agent also shows rolling memory usage and cumulative session cost.

Example observed execution for a monthly fee collection comparison:

```text
MCP tool calls:
resolve_business_term -> resolve_reporting_period -> get_monthly_trends
API requests : 4
Input tokens : 12,905
Output tokens: 325
Total tokens : 13,230
Request cost : $0.000631
Response time: 14.89s
```

Token-based costs are application estimates using configured prices and reported token usage, not actual API invoices.

## Security by Design

- Dedicated `finsight_reader` PostgreSQL role with SELECT permissions on lending tables.
- Separate application and administrative database privileges.
- Default read-only application database transactions.
- Environment-based credentials and API keys; `.env` excluded from version control.
- Parameterized SQL and predefined analytical queries instead of unrestricted AI-generated SQL.
- Aggregated financial outputs and synthetic data only.
- Centralized financial definitions and explicit reporting policies.
- Evaluation checks for selected unauthorized metric requests, stale values, and fabricated missing-data values.

Enterprise authentication, identity propagation, row-level security, governed metric access, comprehensive audit logging, and stronger runtime guardrails remain planned enhancements. Prompt instructions and evaluation tests do not constitute a complete security boundary.

## Dynamic Server Health Check

```bash
python -m finsight.status
```

Example validated response (selected fields):

```json
{
    "server_name": "FinSight MCP",
    "status": "healthy",
    "stage": "temporal_intelligence",
    "database_connected": true,
    "database_name": "finsight_db",
    "database_user": "finsight_reader",
    "read_only": true,
    "health_check_latency_ms": 91.52,
    "latest_report_date": "2026-11-30",
    "data_source": "synthetic"
}
```

The health endpoint also returns the available tools. Its stage describes the server analytics layer; Phase 8 adds evaluation around that server. Latency varies by environment.

## Core Project Structure

```text
finsight-mcp/
├── docs/
│   └── images/
│       └── finsight-architecture.png
├── evaluations/
│   ├── cases.json
│   ├── baselines/
│   │   └── baseline_v1.json
│   └── reports/                    # Generated locally
├── scripts/
│   └── generate_synthetic_data.py
├── sql/
│   └── 002_backfill_historical_snapshots.sql
├── src/
│   └── finsight/
│       ├── __init__.py
│       ├── database.py
│       ├── lending.py
│       ├── portfolio.py
│       ├── risk.py
│       ├── metrics.py
│       ├── semantic.py
│       ├── temporal.py
│       ├── historical.py
│       ├── trends.py
│       ├── server.py
│       ├── status.py
│       ├── agent.py
│       ├── usage.py
│       ├── evaluation.py
│       └── evaluation_runner.py
├── tests/
│   ├── test_database.py
│   ├── test_lending.py
│   ├── test_portfolio.py
│   ├── test_risk.py
│   ├── test_reconciliation.py
│   ├── test_status.py
│   ├── test_metrics.py
│   ├── test_semantic.py
│   ├── test_semantic_contract.py
│   ├── test_temporal.py
│   ├── test_temporal_metrics.py
│   ├── test_historical.py
│   ├── test_trends.py
│   ├── test_evaluation.py
│   └── test_evaluation_runner.py
├── .gitignore
├── pyproject.toml
└── README.md
```

This tree highlights the core project components; additional SQL and supporting files may be present.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Core application development |
| Model Context Protocol SDK | Standardized AI-to-tool communication |
| OpenAI Agents SDK / OpenAI API | Language model and agent integration |
| PostgreSQL 18 | Financial data storage |
| Psycopg | PostgreSQL connectivity |
| Python-dotenv | Environment configuration |
| Pytest | Automated testing and regression validation |
| Python standard library (JSON, regex, Decimal, hashlib) | Deterministic evaluation and benchmark reporting |
| MCP Inspector | Protocol and tool testing |
| Git & GitHub | Source control and collaboration |

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/mhassandata/finsight-mcp.git
cd finsight-mcp
```

### 2. Create a Virtual Environment (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
python -m pip install -e .
python -m pip install openai-agents pytest
```

The project package declares MCP, Psycopg, and Python-dotenv dependencies. The separate installation includes the agent SDK and test runner.

### 4. Configure PostgreSQL

Create `finsight_db` and the `lending` schema using the project SQL scripts. Generate the synthetic dataset and apply the historical snapshot backfill with an authorized database account. Configure the dedicated read-only application role after provisioning. The regression tests expect the fixed synthetic dataset used in the project.

### 5. Configure Environment Variables

Create a local `.env` file. Example placeholders:

```dotenv
DB_HOST=localhost
DB_PORT=5433
DB_NAME=finsight_db
DB_USER=finsight_reader
DB_PASSWORD=your_local_password

OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=your_supported_model_id

FINSIGHT_MEMORY_TURNS=6
FINSIGHT_MAX_OUTPUT_TOKENS=1500
FINSIGHT_SESSION_BUDGET_USD=0.25

# Replace these illustrative values with the applicable USD prices per 1M tokens.
OPENAI_INPUT_PRICE=0.10
OPENAI_CACHED_INPUT_PRICE=0.01
OPENAI_OUTPUT_PRICE=0.50
```

The price entries are configuration examples, not verified current model prices. Set the model and rates to match your account and applicable pricing. Never commit actual credentials or API keys.

### 6. Validate Database & Analytics

```bash
python -m finsight.status
python -m finsight.lending
python -m finsight.portfolio
python -m finsight.risk
python -m finsight.historical
python -m finsight.trends
```

### 7. Run Offline Tests

```bash
python -m pytest -q
```

### 8. Run the MCP Server

```bash
python -m finsight.server
```

The server uses STDIO transport and is normally launched by an MCP client.

### 9. Test Through MCP Inspector

With Node.js/npm available:

```powershell
npx -y @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m finsight.server
```

### 10. Launch FinSight AI

```bash
python -m finsight.agent
```

Example startup:

```text
FINSIGHT AI - FINANCIAL INTELLIGENCE ASSISTANT
Memory turns   : 6
Session budget : $0.25
Data source    : Synthetic
MCP connection successful.
Discovered tools: 12
```

### 11. Run the LLM Benchmark

```bash
python -m finsight.evaluation
python -m finsight.evaluation_runner
```

The first command is offline; the second makes paid API requests and writes an evaluation report.

## Development Roadmap

### Phase 1 — Project Foundation

- [x] GitHub repository initialization
- [x] Python package structure
- [x] MCP server foundation

### Phase 2 — Database Engineering & Security

- [x] PostgreSQL relational architecture and synthetic dataset
- [x] Financial data reconciliation
- [x] Dedicated read-only role and database connectivity

### Phase 3 — Financial Analytics Engine

- [x] Lending, portfolio, and risk analytics
- [x] Financial regression testing
- [x] Dynamic server health monitoring

### Phase 4 — Financial Business Metric Registry

- [x] Centralized Single Source of Truth
- [x] 27 registered financial KPIs
- [x] Standardized definitions, formulas, and policies

### Phase 5 — Semantic Intelligence

- [x] Business glossary and natural-language metric resolution
- [x] Synonym recognition, ambiguity detection, and unsupported metric handling
- [x] Semantic MCP tools

### Phase 6 — OpenAI & Conversational Intelligence

- [x] OpenAI API integration and dynamic MCP discovery
- [x] Intelligent tool selection and conversational memory
- [x] Token, estimated cost, and session budget monitoring

### Phase 7 — Temporal Intelligence

- [x] Historical snapshot backfill and reporting period resolver
- [x] Temporal SSOT policies
- [x] Historical transaction, portfolio, and risk analytics
- [x] Monthly trends and comparative analytics
- [x] Strict temporal prompt governance
- [x] 191 passing backend tests and selected manual AI validation

### Phase 8 — Automated LLM Evaluation Framework

- [x] Golden dataset: 15 cases across 10 conversation groups
- [x] Deterministic financial answer and configured hallucination-pattern checks
- [x] MCP tool selection and argument validation
- [x] Temporal and multi-turn conversational evaluation
- [x] Ambiguity, unsupported metrics, and missing-data checks
- [x] Automated live runner and timestamped JSON reports
- [x] Repeatability runs and failure analysis
- [x] Monthly comparison routing refinement
- [x] Evaluator false-negative correction and retrospective replay
- [x] 245 passing automated tests
- [x] Benchmark baseline v1.0.0 preserved

### Phase 9 — Performance & Cost Optimization (Next)

- [ ] Prompt and token consumption optimization
- [ ] Tool execution and database query optimization
- [ ] Response latency improvements and caching evaluation
- [ ] Model performance comparison
- [ ] Deterministic financial and temporal policy enforcement
- [ ] Benchmark comparisons against baseline v1.0.0

### Phase 10 — Enterprise Security & Governance

- [ ] Authentication and authorization
- [ ] End-user identity propagation and row-level security
- [ ] Governed metric access and prompt injection defenses
- [ ] Comprehensive audit logging and enterprise monitoring

### Phase 11 — Conversational Financial Dashboard

- [ ] Streamlit interface and interactive conversations
- [ ] Dynamic KPI visualization and historical charts
- [ ] Comparative business dashboards and usage monitoring

### Phase 12 — Deployment & Product Demonstration

- [ ] Containerization and CI/CD
- [ ] Remote MCP deployment and deployment security
- [ ] Technical product demonstration and production readiness evaluation

## Phase 9 — Proposed Engineering Targets

| Metric | Phase 8 Baseline | Proposed Target |
|---|---:|---:|
| Average latency | 5.682 s | < 4 s |
| Average tokens per question | 13,387 | < 7,000 |
| Average API requests per question | 3.53 | < 2.5 |
| Estimated cost per 1,000 similar questions | $0.612 | < $0.35 |
| Original live benchmark case pass rate | 96.67% (29/30) | 100% on the defined benchmark |

Targets are aspirational, not achieved results or guaranteed performance. Future comparisons should use equivalent evaluation cases and report any scoring changes explicitly. Financial correctness and required governance checks take priority over speed and cost.

## Current Limitations

- Digital lending is the current financial domain; data is synthetic only.
- Validated historical transaction and snapshot reporting coverage is September–November 2026.
- The golden dataset has only 15 cases and uses a fixed financial reference dataset.
- Deterministic regex and tool-argument checks cannot detect all hallucinations, misleading wording, or untested errors.
- LLM tool selection and response generation are probabilistic; prompt governance is not deterministic enforcement.
- The corrected evaluator has been tested offline and through retrospective replay; a fresh live benchmark with that version has not been reported.
- API costs are estimates and may vary with pricing, cache behavior, and unsuccessful requests.
- Enterprise authentication, RLS, audit controls, dashboard, and production deployment remain planned.

## Current Project Status

**Conversational Financial Intelligence & Automated LLM Evaluation MVP**

8 of 12 development phases implemented, measured by phase count rather than engineering effort.

- 12 operational MCP tools and 27 standardized financial KPIs.
- 245 passing automated backend and offline evaluation tests.
- 299,095 synthetic database records and 91 days of historical snapshots.
- Secure read-only PostgreSQL integration, semantic and temporal intelligence, and OpenAI-powered conversational analytics.
- Automated golden-dataset evaluation with detailed execution evidence, failure analysis, and a versioned performance baseline.

**Next Milestone: Phase 9 — Performance & Cost Optimization.**

## Author

**Muhammad Hassan**

AI/ML Engineer | Financial Intelligence | Generative AI | Agentic AI | MCP Development

GitHub: [github.com/mhassandata](https://github.com/mhassandata)

---

FinSight MCP aims to bridge structured financial data and artificial intelligence through reliable, governed, secure, and business-aware analytics.

**Turning financial data into trusted intelligence.**

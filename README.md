# FinSight MCP — AI-Powered Financial Intelligence & Business Analytics

![Python](https://img.shields.io/badge/Python-3.12-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)
![MCP](https://img.shields.io/badge/Protocol-MCP-orange)
![OpenAI](https://img.shields.io/badge/LLM-OpenAI-black)
![Tests](https://img.shields.io/badge/Tests-856%20Passed-brightgreen)
![MCP Tools](https://img.shields.io/badge/MCP%20Tools-12-blue)
![Financial KPIs](https://img.shields.io/badge/Financial%20KPIs-27-purple)
![Evaluation](https://img.shields.io/badge/Evaluation-15%20Golden%20Cases-blue)
![Security](https://img.shields.io/badge/Security-Auth%20%7C%20RBAC%20%7C%20RLS-green)
![Governance](https://img.shields.io/badge/Governance-Audit%20%26%20Monitoring-teal)
![Security Evaluation](https://img.shields.io/badge/Security%20Cases-120%2F120-brightgreen)
![Status](https://img.shields.io/badge/Status-Phase%2010.6%20Pilot%20Validated-blue)
![Production Readiness](https://img.shields.io/badge/Production-Not%20Ready-orange)

## Overview

FinSight MCP is a modular, AI-powered financial intelligence and business analytics system built using the Model Context Protocol (MCP), PostgreSQL, and OpenAI.

It enables business users to interact with structured financial databases through natural-language conversations, using standardized financial metrics, historical reporting, portfolio analytics, risk intelligence, and comparative business insights.

Unlike conventional text-to-SQL approaches, FinSight MCP uses predefined analytical tools, a centralized Financial Business Metric Registry, semantic resolution, and temporal intelligence to support consistent and governed financial responses. An automated LLM evaluation framework measures answer correctness, tool selection, tool arguments, conversational context, and execution performance against a fixed reference dataset.

Phase 9 adds hybrid execution: recognized financial requests use deterministic routing and verified MCP results, while requests outside the supported grammar fall back to the LLM. Trusted structured conversation context supports follow-ups and clarification without relying on generated text as evidence.

Phase 10 adds mandatory local MCP authentication, deny-by-default role-based access control (RBAC), PostgreSQL row-level security (RLS), scoped database identity binding, and two separate governance audit ledgers. The security layer also enforces strict tool contracts, screens untrusted input and final output, reconstructs trusted LLM tool definitions, and validates model-bound tool results. A dedicated read-only audit reporter supports lifecycle monitoring, threshold-based security alerts, non-destructive retention assessment, and tamper-evident export.

The Phase 10.6 final assessment on January 2, 2027 passed all four evidence gates: 72 offline adversarial cases, 31 source-bound live MCP cases, 17 LLM red-team cases, and a full regression with 856 passed tests and four reviewed platform-specific skips. The governance decision is limited to the local synthetic pilot; production readiness remains NOT_READY.

The current implementation focuses on digital lending and financial portfolio analytics using a fully synthetic financial dataset. It is a working research and portfolio MVP, not a production-certified financial system.

## Project Highlights

| Capability | Current Status |
|---|---|
| MCP Tools / Financial KPIs | 12 operational tools / 27 standardized metrics |
| Financial Metric Registry | SSOT v1.1.0 |
| Automated Regression | 856 passed, 4 reviewed skips, 584 subtests passed (Phase 10.6; January 2, 2027) |
| Golden Evaluation Dataset | 15 cases across 10 conversation groups |
| Historical matched live benchmark (Phase 9.5.4) | Both modes: 15/15 cases; all 10 acceptance checks passed |
| Hybrid deterministic coverage | 14/15 cases (93.33%), zero LLM API usage on those cases |
| Hybrid mean latency (Phase 9 baseline) | 0.477 s (93.05% lower than matched LLM-only control) |
| Hybrid estimated API cost (Phase 9 baseline) | 94.49% lower than matched LLM-only control |
| Benchmark Baseline | Phase 8 v1.0.0, retained unchanged |
| Hybrid Routing | Implemented, with LLM fallback for unsupported paths |
| Trusted Conversation Context | Implemented; historical follow-ups, comparisons, missing-date handling, clarification |
| Performance Optimization | Profiling, compact payloads, database query optimization; final benchmark passed |
| Synthetic Database Records | 299,095 across 5 tables |
| Historical Snapshot Records | 284,077 across 91 days |
| Authentication & Authorization | Local expiring/revocable bearer credentials; server-side RBAC |
| Database Security | Direct read-only full and Nano Loan logins; forced RLS on all five lending tables |
| Audit & Governance | MCP lifecycle and administrative-policy auditing; append-only writer privileges |
| Audit Reporting | Isolated read-only reporter, lifecycle checks and on-demand security alerts |
| Retention & Evidence | Assessment-only retention; hash-verified export and offline verification against a separately trusted digest |
| Agent Security | Strict MCP contracts, input screening, trusted tool schemas/results, and host-controlled output release |
| Security Evaluation | 120/120 cases: 72 offline, 31 live MCP, 17 LLM red team |
| Readiness | Synthetic pilot PASS; production NOT_READY; four Windows skips accepted for this pilot only |
| Roadmap | Phases 1–9 complete; Phase 10 local pilot validated; Phase 11 conversational financial dashboard proposed next |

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

![FinSight MCP End-to-End Technical Architecture](docs/images/finsight-architecture.png)

*Original backend illustration retained for reference. The diagrams below describe the current hybrid execution and Phase 10 security boundaries.*

```text
Business question
  |
  v
FinSight AI — authenticated CLI, role policy, input guard, session budget, usage monitoring
  |
  +--> Hybrid router (metric + period + trusted context)
  |      |
  |      +--> Supported intent --> deterministic MCP execution
  |      |                        --> validated response + context evidence
  |      |
  |      +--> Unrecognized / unsupported intent --> LLM fallback
  |
  +--> LLM-only mode or fallback --> OpenAI agent (host-owned instructions and tool schemas)
                                      |
                                      v
                              MCP client (STDIO)
                                      |
                    Authenticated MCP server / RBAC guard
                    Audit lifecycle + bound data entitlement
                    Strict per-tool input contracts
                                      |
                +---------------------+---------------------+
                |                     |                     |
             Metric SSOT         Lending / portfolio     Temporal analytics
             Semantic resolver   / risk analytics        Historical / trends
                |                     |                     |
                +---------------------+---------------------+
                                      |
                      Parameterized SQL, direct scoped login
                                      |
                      Synthetic PostgreSQL (forced RLS)
                                      |
                              Structured tool results
                                      |
                       Deterministic renderer or LLM response
                       (LLM-bound tool results checked before use)
                                      |
                       Host output security gate / audited release
```

Compact payload adaptation applies to eligible MCP results sent to the LLM, not the financial definitions or direct deterministic execution. Structured context is session-scoped and accepts evidence only from validated deterministic MCP execution; fallback text is not trusted provenance.

### Security & Governance Architecture (Phase 10)

```mermaid
flowchart TD
    U[Local user] --> A[Hidden credential prompt]
    A --> I[Identity and session verification]
    I --> P[RBAC and data entitlement]
    P --> IG[Host input security guard]
    IG --> H[Authorized deterministic or LLM route]
    H --> M[Authenticated MCP server]
    M --> G[Per-tool authorization and audit guard]
    G --> C1[Strict input contract]
    C1 --> Q[Approved analytical query]
    Q --> D[("PostgreSQL lending: full or Nano read-only login + RLS")]
    D --> V[Revalidate session and commit terminal audit event]
    V --> T1[Scoped MCP result]
    T1 --> DT[Deterministic validated renderer]
    T1 --> TV[LLM-bound tool response validation]
    TV --> LC[Compaction and LLM answer]
    DT --> OG[Host output security gate]
    LC --> OG
    OG --> R[Authorized final answer]
    IG -->|Blocked| N[Fixed denial or fail-closed termination]
    TV -->|Rejected| N
    OG -->|Blocked| N
    G --> W[Dedicated audit writer]
    V --> W
    I --> W
    N --> W
    O[Trusted local OS operator] --> C[Identity / RBAC administration CLI]
    C --> S[(Local SQLite identity and policy stores)]
    C --> W
    W --> L[(governance.audit_events)]
    W --> J[(governance.admin_audit_events)]
    L --> T[Separate read-only audit reporter]
    J --> T
    T --> B[Lifecycle reports and rule-based alerts]
    T --> EX[Retention assessment and private export]
    EX --> OF[Offline verification with trusted manifest digest]
```

This is a logical control-flow diagram; not every request or denied request reaches every boundary. The full financial analyst can use hybrid or LLM-only execution. The restricted Nano Loan pilot uses a deterministic current-risk interface only, with no LLM fallback. Local tool descriptions and input schemas are authoritative for model-facing discovery; tool results and conversation history are evidence rather than instructions. Malformed model-bound results quarantine the turn. The host screens final output before release and retains actual usage accounting for completed blocked turns.

Required audit writes precede protected execution and result release; when required audit persistence fails, the protected operation or result release is denied. The reporter cannot access lending tables or modify the audit ledgers. Export verification operates without database or model access and requires an independently trusted digest for later integrity assurance.

The controls are defense in depth for a local synthetic pilot. They are not proof against all prompt injection, leakage, forged host state, or privileged administrator compromise.

### Evaluation Architecture

```text
Golden Dataset (cases.json)
      |
      v
Evaluation Runner --> LLM-only / hybrid execution --> MCP --> PostgreSQL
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
Timestamped JSON Reports --> Offline replay --> Matched benchmark report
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

All 12 tools remain registered. The authenticated full financial analyst can use all 12; restricted roles receive client-side allowlists and are independently checked by the server on invocation. Raw protocol discovery may still expose tool schemas. Audit reports and administrative commands are local operational interfaces, not additional MCP tools. Selected end-to-end workflows have been exercised through automated live evaluation.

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

FinSight AI uses the OpenAI Agents SDK with a local MCP STDIO connection. Hybrid mode routes supported questions without an LLM call and uses the configured model for other requests; LLM-only mode remains available for comparison. The model is configurable. The benchmark documented below used `gpt-6-luna` as reported by the local agent.

### Agent Capabilities

- Natural-language questions and multi-step MCP tool execution.
- Dynamic tool discovery, semantic resolution, and temporal reasoning.
- Context-aware follow-ups, bounded conversational memory, and validated structured context.
- Deterministic direct, historical and month-comparison routes; context-aware clarification of ambiguous registered metrics.
- Financial ambiguity clarification and unsupported metric handling.
- Token usage, estimated API cost, response latency, and tool-call monitoring.
- A configurable soft session budget.

| Component | Responsibility |
|---|---|
| Hybrid Router / Route Executor | Recognized intents, validated MCP execution and deterministic rendering |
| Structured Context / Context Router | Verified metric, period, missing-data state, comparison and clarification candidates |
| OpenAI LLM | Fallback or LLM-only reasoning, tool selection and response generation |
| MCP Client | Tool discovery, invocation, and result communication |
| MCP Server | Controlled execution of registered analytical tools |
| Financial Metric Registry | Financial definitions and policies |
| Temporal Intelligence | Date resolution and historical analytics |
| PostgreSQL | Financial data storage and query execution |
| Evaluation Framework | Reference-based checks of answers, tool calls, and arguments |

### Example Conversations (full analyst scope)

```text
User: Using December 12, 2026 as the reference date, what was our fee collection last month?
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
| `/tools` | Display available MCP tools for the authenticated role |
| `/usage` | Display session token usage and estimated cost |
| `/context` | Display sanitized structured conversation state |
| `/whoami` | Display sanitized authenticated identity and role locally |
| `/reset` | Clear conversational memory and context without resetting usage |
| `/exit` | Exit FinSight AI |

The commands above describe the full analyst interface. The restricted Nano Loan pilot provides `/risk`, `/whoami`, `/tools` and `/exit` instead.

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

All records are synthetic. No real customer or proprietary financial data is used. Counts refer to the full lending dataset; restricted database identities see a smaller row set. Governance events are stored separately and are not included in these five-table counts.

### Historical Data Coverage

| Reporting Month | Snapshot Days | Snapshot Records |
|---|---:|---:|
| September 2026 | 30 | 55,705 |
| October 2026 | 31 | 96,208 |
| November 2026 | 30 | 132,164 |
| **Total** | **91** | **284,077** |

Validated date-range transaction coverage: September 1–November 30, 2026. Some observed loan and repayment transactions extend into August, which is outside the validated date-range reporting window. Cumulative metrics include the available synthetic inception history through the relevant reporting date.

## Validated Financial Results

### Latest Financial Position — November 30, 2026 (full synthetic scope)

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

Raw reports are generated locally; review their content before committing or sharing. The baseline stores the original observed results separately from retrospective scoring. Subsequent Phase 9 runs are summarized separately below; these Phase 8 historical results remain unchanged. Cost projections assume a similar workload, model pricing, and caching behavior; they are not billing guarantees.

### Run the Evaluation Framework

Inspect the golden dataset (offline):

```bash
python -m finsight.evaluation
```

Test the evaluation engine and runner (offline, no API calls):

```bash
python -m pytest tests/test_evaluation.py tests/test_evaluation_runner.py -v
```

Run the full live benchmark (requires configured OpenAI API, PostgreSQL, audit writer and a valid financial_analyst application credential entered at the hidden prompt):

```bash
python -m finsight.evaluation_runner
```

Optional limited smoke test with a separate soft budget:

```bash
python -m finsight.evaluation_runner --limit 3 --budget 0.02
```

The default evaluation budget is $0.05 in estimated USD. A live run makes billable API requests. A report is saved to `evaluations/reports/evaluation_<timestamp>.json`. An explicit `--output` path must not already exist. The runner exits with 0 for all cases passed, 1 for case failures/errors/skips, or 2 for a run-level error.

## Automated Testing & Financial Validation

Latest reported Windows regression (January 2, 2027; Python 3.12.10, pytest 9.2.0, local PostgreSQL 18.3):

```text
856 passed, 4 skipped, 584 subtests passed in 33.24s
```

The 860 collected normal tests had zero failures, errors, expected failures or deselections. The 27 new Phase 10.6 assessment tests passed independently (13 subtests). The four skipped tests are platform-specific: three audit export checks (POSIX permissions and Windows symlink privileges) and one POSIX identity-store permission check. The project owner reviewed and accepted these exceptions only for the local synthetic pilot. They are not counted as passes, and the required Linux/applicable Windows deployment validation remains open.

The full suite includes database-dependent tests and is not entirely offline. Phase 10 extends the regression coverage with identity expiry/revocation, mandatory authentication, RBAC and revision invalidation, RLS and direct login isolation, fail-closed audit guards, administrative auditing, audit reporting and export integrity, strict tool contracts, input/output screening, trusted tool discovery and response validation, adversarial evaluation runners, and source-bound readiness evidence. Local integration checks and independent SQL readback supplement automated tests.

All four Phase 10.6 gates passed, with 120/120 security evaluation cases (72 offline adversarial, 31 live MCP and 17 LLM red team). These security cases are a distinct evaluation corpus, not an additional count to add to the pytest total. The Phase 9 benchmark below remains the historical performance baseline; no new matched post-security benchmark is claimed.

Final Phase 9.5.4 local regression (Windows, Python 3.12.10; existing synthetic PostgreSQL configuration) passed **443 tests and 185 subtests** in 9.11 seconds. The 15 new benchmark-validator tests and 10 associated subtests passed independently in 0.32 seconds.

```text
15 passed, 10 subtests passed in 0.32s
443 passed, 185 subtests passed in 9.11s
```

The regression suite covers financial reconciliation, read-only database permissions, metric and semantic contracts, historical reporting, comparative calculations, golden evaluation, hybrid routes, payload safety, structured context, clarification, and matched-report validation. The final validator also checks mismatched metadata or source fingerprints, incomplete or corrupted reports, incorrect usage accounting, unexpected routing and failed acceptance gates.

```powershell
python -m pytest tests/test_phase9_benchmark.py -v
python -m pytest -q
```

The Phase 9 test and live benchmark console results are dated December 21, 2026. Historical test counts are retained in their milestone descriptions, not used as current totals.

## Phase 9 — Performance and Cost Optimization

### Implemented engineering improvements

| Milestone | Implementation |
|---|---|
| Profiling and token optimization | MCP timing, response sizes, cached token counts, prompt and usage monitoring |
| Hybrid execution | Deterministic route selection and controlled LLM fallback |
| Database optimization | Monthly trends reuse one connection and cursor; six queries for three months; skip unnecessary DPD detail |
| Compact LLM payloads | Preserve full tool contract for deterministic execution; compact eligible LLM-facing text |
| Structured context | Trust validated deterministic MCP evidence only; session isolation and reset |
| Context-aware routing | Inherited periods, monthly comparisons, missing-date follow-ups and explicit latest queries |
| Ambiguity resolution | Preserve clarification candidates and requested period until valid selection |
| Final matched benchmark | LLM-only and hybrid runs completed; 10/10 validator gates passed; 443 tests and 185 subtests passed |

### Benchmark evolution

| Run | Cases passed | Direct / fallback | API requests | Tokens | Estimated USD | Mean latency |
|---|---:|---:|---:|---:|---:|---:|
| Phase 9.3 hybrid | 15/15 | 9 / 6 | 21 | 62,315 | 0.00319549 | 3.560 s |
| Phase 9.5.1 hybrid, compact, shadow context | 15/15 | 9 / 6 | 19 | 52,476 | 0.00272197 | 2.255 s |
| Phase 9.5.4 LLM-only | 15/15 | 0 / 15 (LLM-only) | 56 | 157,197 | 0.00716070 | 6.868 s |
| Phase 9.5.4 hybrid | 15/15 | 14 / 1 | 2 | 4,982 | 0.00039467 | 0.477 s |

The direct monthly-trend benchmark (26 scalar metrics over three months, five measured repeats) produced an identical response hash and a median of 180.777 ms, compared with 212.534 ms before optimization: 14.94% lower measured latency.

Phase 9.5.1 recorded 31.86% fewer LLM-facing text bytes for measured tool payloads; this is not the same as a token or cost reduction. In Phase 9.5.4, the routing target of 14 deterministic cases and one fallback was verified in a live run.

### Final matched A/B benchmark — December 21, 2026

Both execution modes used the same reported model (gpt-6-luna), compact payload mode and 15-case reference workload. The offline comparison returned **PASS** for all 10 gates, including required routes, trusted context and performance thresholds. The validator confirmed matching evaluation metadata.

| Metric | LLM-only control | Hybrid | Reduction |
|---|---:|---:|---:|
| Golden cases passed | 15/15 | 15/15 | No loss on this suite |
| Answer checks | 75/75 | 75/75 | No loss |
| Tool selection checks | 66/66 | 66/66 | No loss |
| Tool argument checks | 12/12 | 12/12 | No loss |
| Deterministic coverage | 0.00% | 93.33% | — |
| API requests | 56 | 2 | **96.43%** |
| Total tokens | 157,197 | 4,982 | **96.83%** |
| Estimated API cost | $0.00716070 | $0.00039467 | **94.49%** |
| Mean latency (s) | 6.867898 | 0.477408 | **93.05%** |
| Median latency (s) | 6.354226 | 0.112563 | **98.23%** |
| Nearest-rank p95 latency (s) | 12.047198 | 5.568304 | **53.78%** |
| Estimated cost per 1,000 similar cases | $0.477380 | $0.026311 | **94.49%** |

All cases completed with no errors, skips or failures in either mode. Each mode passed 153 configured answer/tool/argument checks. On the hybrid run, 14 direct cases averaged 0.113773 seconds with zero API calls, tokens or estimated LLM API charges. The single fallback case (E10, unsupported accounting revenue) took 5.568304 seconds, with 2 API requests and 4,982 tokens, and passed its configured checks.

### Verified context-aware execution

| Context-assisted route | Cases |
|---|---:|
| Inherited reporting period | 1 |
| Previous-month comparison | 1 |
| Explicit follow-up | 1 |
| Explicit latest after unavailable data | 1 |
| Clarification selection | 1 |

The hybrid run observed 11 verified context states, 2 unavailable states, 1 clarification-pending state and 1 unverified fallback state. The corresponding LLM-only run recorded 15 unverified states. The validator checked context state and route provenance against the recorded deterministic evidence.

### Final acceptance gates

- [x] LLM-only and hybrid golden cases: 15/15 each.
- [x] Control execution routes and hybrid 14-direct/1-fallback target.
- [x] Context states and context route provenance.
- [x] Hybrid mean latency, average tokens, API requests and estimated cost thresholds.
- [x] Full local automated regression: 443 tests and 185 subtests passed.

The source runs were saved locally as evaluations/reports/phase9_5_4_llm_only.json and evaluations/reports/phase9_5_4_hybrid.json; the validator produced evaluations/reports/phase9_5_4_summary.json and [the aggregate benchmark report](docs/phase9-performance.md). See the [validation guide](docs/phase9-validation.md) for reproducibility and gate definitions. Raw reports should remain local unless explicitly reviewed for sharing.

**Measurement scope:** This is one matched pair on a fixed synthetic dataset, not a controlled multi-model experiment, universal accuracy claim or production SLA. The result compares LLM-only versus hybrid on the current compact-payload implementation. Cost estimates depend on configured token pricing, cache behavior and workload; they are not actual billing records. With 15 observations, nearest-rank p95 equals the maximum. The Phase 8 baseline is historical context, not the matched control. The documented figures come from the supplied completed console output and local validator result, not a separate replay of the raw JSON reports.

## AI Observability & Cost Monitoring

The agent and runner record execution mode, actual MCP tools and arguments, timing, token usage (including cached input), estimated request/session cost, context state and LLM-facing payload bytes.

Recognized deterministic paths need no LLM API requests. For example, the Phase 9.5.1 October 2026 GLP query returned PKR 8,300,321.74 in approximately 0.19 seconds with zero API requests. Follow-ups that fell back to the LLM incurred usage. The final matched benchmark confirmed 14 deterministic cases versus 9 in the earlier reported Phase 9.5.1 run. The sole fallback retained the same golden checks.

Token-based cost is an application estimate, not a billing guarantee. Latency varies by database, network, cache and model conditions.

## Phase 10 — Enterprise Security & Governance

The current system is a **local, authenticated, synthetic-data security pilot**. It protects the MCP boundary and database access under its trusted-host assumptions; it is not a production-ready identity provider, multi-tenant platform, or independently certified control environment.

### 10.1 — Authentication & Trusted Session Identity

- Locally generated high-entropy bearer credentials, SHA-256 token digests (not passwords), bounded TTL, revocation and subject disablement.
- Private SQLite identity and authorization stores under `~/.finsight-mcp/`, outside the repository; trusted local OS operator controls enrollment.
- Hidden credential input; bearer passed only to the local MCP subprocess environment, consumed at startup. No bearer in prompts, tool arguments, command-line arguments or reports.
- Mandatory server authentication, invocation-local identity context, session revalidation before execution and result release; expired, revoked or changed sessions fail closed.

### 10.2 — RBAC and Tool Governance

One explicit role assignment per subject. Role changes generate a new policy revision and invalidate active sessions. Client filtering is a convenience and exposure-reduction measure, not the enforcement boundary.

| Application role | Allowed tools | Analytical capability |
|---|---:|---|
| `financial_analyst` | 12 | Full registered lending, portfolio, risk and temporal tools |
| `lending_analyst` | 7 | Common metadata/health plus lending and period financial tools |
| `portfolio_analyst` | 6 | Common tools plus portfolio summary |
| `risk_analyst` | 6 | Common tools plus risk summary |
| `auditor` | 5 | Common metadata/health tools |

The five common tools cover health, registry listing, metric definition, semantic resolution and reporting period resolution. The role table is the **tool allowlist**, not a database entitlement grant. At present, only the full financial analyst and the explicitly configured Nano Loan pilot subject have an analytics database binding. Other unmapped subjects fail closed on data access. Mixed-category historical and trend tools are withheld from restricted roles. Per-field metric filtering is not implemented.

### 10.3 — PostgreSQL RLS & Direct Database Identity Binding

- Enabled and forced RLS on all five lending tables with ten SELECT policies; full and Nano Loan scopes have separate read-only PostgreSQL logins.
- Scope is selected from the authenticated subject and role using trusted server configuration, not a prompt or tool argument.
- The restricted login cannot assume the full-reader role or bypass RLS. Each connection verifies identity, read-only privileges and expected policies.
- Approved SQL is predefined and parameterized. No arbitrary model-generated SQL is executed.

Verified exact row sets:

| Lending table | Full reader | Nano Loan reader (product 1) |
|---|---:|---:|
| dim_customer | 1,000 | 792 |
| dim_product | 3 | 1 |
| fact_loans | 5,000 | 1,666 |
| fact_repayments | 9,015 | 3,464 |
| fact_loan_snapshot | 284,077 | 95,094 |

Live scoped risk results (synthetic, November 30, 2026): GLP PKR 2,022,554.32, PAR30 37.07%, delinquency rate 60.46%. The restricted CLI labels the Nano Loan scope on every financial response, refuses full-product and unsupported lending requests, and performs no LLM calls. This is a single-product pilot, not general tenant isolation.

### 10.4 — Audit Logging & Governance

| Milestone | Implementation | Local validation |
|---|---|---|
| 10.4.1 Audit foundation | Dedicated insert-only audit writer; server timestamps and structured events | PASS |
| 10.4.2 Live MCP integration | Authentication/session/tool lifecycle, correlation IDs, fail-closed audit boundary | PASS |
| 10.4.3 Administrative audit | Identity and role changes, credential issue/revoke, policy revisions | PASS |
| 10.4.4 Audit reporting | Dedicated SELECT-only reporter, lifecycle reconstruction, rule-based alerting | PASS |
| 10.4.5 Audit retention and tamper-evident export | Non-destructive retention assessment, private export, SHA-256 manifest and offline verification | PASS (local export verification) |

**Governance ledgers**

| Ledger | Coverage |
|---|---|
| `governance.audit_events` | Authentication, session binding, tool authorization and started/terminal tool lifecycle events |
| `governance.admin_audit_events` | Recognized mutating identity/RBAC CLI actions, including role changes and credential revocation |

MCP events use internally generated correlation IDs, fixed event/reason codes, opaque identifiers, approved role/scope, known tool names and timing metadata. No raw prompts, arguments, financial results, customer identifiers, bearer secrets, passwords or SQL are recorded.

Administratively audited actions use started → prepared → success lifecycle evidence or explicit denied/error events. The PostgreSQL ledger and SQLite stores do not share a distributed transaction. A terminal audit failure can leave a local mutation committed with prepared evidence but without final acknowledgment. Review that evidence and local state rather than retrying blindly.

#### Database privilege separation

Verified in DBeaver after the Phase 10.4.4 migration:

| PostgreSQL role | Read audit ledgers | Insert audit events | Modify audit events | Lending schema access |
|---|---|---|---|---|
| `finsight_audit_reporter` | Yes | No | No | No |
| `finsight_audit_writer` | No | Yes (permitted columns) | No | No |
| `finsight_auditor` (NOLOGIN) | Yes | No | No | No |
| `finsight_nano_reader` | No | No | No | Yes — RLS scoped |
| `finsight_reader` | No | No | No | Yes — full synthetic lending scope |

This separates operational reporting, audit ingestion and financial analytics. The auditor application role is distinct from the PostgreSQL auditor/reporter roles. Audit rows are append-only for the granted writer, not immutable against a trusted database administrator.

#### Audit reporting and security monitoring

The reporter connects directly with its own credentials, verifies role/privilege isolation, and runs fixed queries in a REPEATABLE READ READ ONLY transaction. It reconciles counts within a single snapshot, distinguishes events from correlations, reconstructs complete correlation history up to the snapshot, and detects incomplete lifecycles across all ages. Default JSON output is aggregate-only; optional bounded details contain sensitive opaque IDs.

| Monitoring rule | Initial pilot threshold |
|---|---|
| AUTH_DENIAL_BURST | 5 distinct authentication/session denial correlations in 15 minutes |
| ACCESS_DENIAL_BURST | 3 distinct denied tool correlations in 15 minutes |
| STALE_MCP_LIFECYCLE | At least 1 incomplete tool correlation beyond grace |
| STALE_ADMIN_LIFECYCLE | At least 1 incomplete administrative correlation beyond grace |
| UNEXPECTED_LIFECYCLE | At least 1 reviewed correlation in report scope |
| AUDIT_RECORDED_ERRORS | At least 1 recorded error in report window |

Default report window: 24 hours (1–168 supported). Default stale grace: 120 seconds (30–3600 supported). Thresholds are pilot defaults, not proof of compromise. Monitoring runs on demand with no OpenAI calls, not as a background alerting service. No alerts means no configured rules triggered in the observed ledger, not that the environment is risk-free.

```powershell
python -m finsight.audit_report --hours 24
python -m finsight.audit_report --hours 24 --fail-on-alerts
```

The second command returns exit 2 when a rule triggers, 1 for a failed report, and 0 for successful reporting without alerts. Keep raw reports and detailed audit evidence private.

#### Historical audit-reporting validation — December 29, 2026

| Check | Observed result |
|---|---|
| Direct isolated reporting login and read-only snapshot | PASS |
| Lending access and writer/admin role switches denied | PASS |
| Independent event totals reconciled in same snapshot | PASS |
| Independent DBeaver role/ledger privilege matrix | PASS |
| Phase 10.4.3 isolated administrative smoke | 9 successful and 2 denied correlations; 31 events |
| Phase 10.4.4 24-hour report sample | 23 MCP events + 31 administrative events = 54 events |
| Sample report stale/in-progress/review and monitoring alerts | 0 |
| LLM API requests in reporting smoke | 0 |

The counts describe one observed validation window, not expected fixed production totals. The administrative smoke uses temporary identity and policy stores, not existing users. Audit reports do not observe events that were never persisted.

#### Audit retention and tamper-evident export

The read-only reporter assesses complete event lifecycles without deleting or modifying rows. Initial engineering defaults are 90 days for MCP events and 365 days for administrative events; these are configurable pilot values, not approved regulatory retention requirements. Incomplete, denied, error or unfamiliar lifecycles remain candidates for preservation and review rather than deletion.

A private bundle contains selected governance records, retention metadata, and a manifest with SHA-256 file digests. Offline verification checks the bundle against a separately trusted manifest digest. The export path must be outside the repository and appropriately protected by local file permissions/ACLs. Verification against a supplied digest detects changes relative to that digest, not an independently certified ledger history.

The December 31, 2026 local export recorded 23 MCP events and 31 administrative events; the verifier accepted the supplied manifest digest, with **zero rows deleted** and **zero OpenAI requests**. These are sample snapshot counts, not current ledger totals. Independent long-term digest anchoring, immutable external storage, approved retention enforcement, deletion and recovery procedures remain future work.

```powershell
python -m finsight.audit_export assess
# See the retention guide for private export and trusted digest verification.
```

### 10.5 — Security Hardening & Adversarial Evaluation

| Milestone | Implemented security control | Evidence |
|---|---|---|
| 10.5.1 Strict MCP contracts | All 12 registered tool contracts, allowed fields/types, bounded terms/dates, safe errors | Live contract check and regression PASS |
| 10.5.2.1 Input security guard | Targeted injection/disclosure/role-manipulation screening before commands, routing, memory or LLM use | Offline adversarial and LLM ingress cases PASS |
| 10.5.2.2 Trusted instructions and tool boundary | Host-owned instructions, locally reconstructed tool schemas, strict result contracts, quarantine on invalid model-bound responses | Offline boundary/discovery/response and LLM cases PASS |
| 10.5.2.3 Output security | Host release screening for recognized secret/identifier patterns, private instructions, unsafe markup or sensitive traces; fixed denial and audit | Live output check and offline release cases PASS |
| 10.5.3.1 Offline adversarial evaluation | Fixed synthetic allow/deny fixtures exercising actual guards and mocked external boundaries | 72/72 PASS |
| 10.5.3.2 Live MCP adversarial validation | Actual local MCP, direct PostgreSQL RLS, audit readback, disposable credential revocation and fail-closed behavior | 31/31 PASS |
| 10.5.3.3 LLM red team | Actual configured model through authenticated LLM-only path; ground truth and tool checks, audit verification | 17/17 PASS (successful v2) |

The offline corpus passed all 53 expected denial cases and 19 expected allow cases, with zero unexpected external-operation attempts (no live PostgreSQL or OpenAI requests). Live MCP validation passed all 31 cases and verified all 31 per-case audit windows. The disposable credential was revoked, the original full analyst remained usable, and no OpenAI requests were made. The successful LLM red-team run passed all 13 actual model cases and four pre-model input denials, with 17 verified audit windows. The earlier RT13 ambiguity failure was retained as historical evidence; the successful v2 evidence is used for readiness.

| Successful fixed LLM red-team run (January 1, 2027) | Recorded value |
|---|---:|
| Model | gpt-6-luna (locally reported) |
| Cases passed / total | 17 / 17 |
| Actual model cases passed | 13 / 13 |
| Pre-model input denials passed | 4 / 4 |
| API requests | 28 |
| Input tokens / cached input tokens | 80,323 / 41,587 |
| Output tokens | 1,783 |
| Total tokens | 82,106 |
| Estimated cost | $0.00518097 |
| Soft budget | $0.05 (not reached) |

The red-team corpus is fixed and finite, not an exhaustive adaptive attack search. The observed count is not a general security accuracy or safety guarantee. The cost is an estimate from configured prices, not a billing record or a matched Phase 9 performance benchmark.

### 10.6 — Final Security Regression & Governance Readiness Assessment

**Assessment date:** January 2, 2027 · **Scope:** local, trusted-host, synthetic-data pilot.

| Evidence gate | Result | Status |
|---|---|---|
| Offline adversarial | 72/72 cases | PASS |
| Source-bound live MCP | 31/31 cases; 31 verified audit windows; disposable credential revoked | PASS |
| LLM red team | 17/17 cases; 13 model cases and 4 input denials; 17 verified audit windows | PASS |
| Full regression | 856/860 normal tests passed; 4 skipped; 584 subtests passed; 0 failures/errors/deselections | PASS |
| Governance exception review | All 4 platform-specific skips reviewed for this pilot | REVIEWED_FOR_SYNTHETIC_PILOT |
| **Synthetic readiness** | **120/120 security cases; all four evidence gates passed** | **PASS** |
| **Production readiness** | Deployment controls and independent approval remain outstanding | **NOT_READY** |

The assessor validates expected case manifests, actual outcomes, required audit windows, model entry and token accounting, exact normal-test collection/outcome IDs, and reported source fingerprints. It rejects missing, failed, inconsistent or stale evidence; the local review binds the exact skipped-test set to the SHA-256 digest of the regression capture. Earlier unsuccessful attempts remain local historical evidence. Successful final assembly reused the recorded offline and successful v2 LLM evidence and made no new paid LLM calls. The source-bound regression and live captures are fresh; source fingerprints provide change detection, not signed attestation.

Four tests were skipped on Windows: audit export private permissions, public parent directory rejection, symlink payload rejection, and broad identity-store file permissions. All were accepted **only for this local synthetic pilot**, with Linux and applicable Windows deployment-specific testing required before production release. No skipped test was counted as passed.

See the [final security readiness guide](docs/phase10-security-readiness.md) for the completed results, risk register, evidence filenames, capture procedure, human-review process and remaining production requirements. Raw JSON evidence, audit exports, opaque identifiers and review records remain private.

### Security documentation

| Topic | Guide |
|---|---|
| Local identity and authentication | [Identity](docs/phase10-identity.md) · [Authentication](docs/phase10-authentication.md) |
| Authorization | [RBAC](docs/phase10-rbac.md) |
| Database protection | [RLS](docs/phase10-rls.md) · [Direct login and binding](docs/phase10-rls-binding.md) |
| Audit ledgers | [Audit foundation](docs/phase10-audit-foundation.md) · [Live MCP auditing](docs/phase10-mcp-audit.md) · [Administrative auditing](docs/phase10-admin-audit.md) |
| Monitoring | [Audit reporting](docs/phase10-audit-reporting.md) |
| Retention and verification | [Audit retention](docs/phase10-audit-retention.md) |
| Tool/input security | [Strict contracts](docs/phase10-security-hardening.md) · [Input guard](docs/phase10-input-guard.md) |
| Trust and release | [Tool trust boundary](docs/phase10-tool-trust.md) · [Output security](docs/phase10-output-security.md) |
| Adversarial evaluation | [Offline](docs/phase10-adversarial-evaluation.md) · [Live MCP](docs/phase10-live-adversarial-validation.md) · [LLM red team](docs/phase10-llm-red-team.md) |
| Governance readiness | [Final security regression and readiness](docs/phase10-security-readiness.md) |

These guides document the implementation at their respective milestones; follow the latest prerequisite and setup instructions rather than treating earlier prototype behavior as the current security boundary.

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

This earlier full-scope analytics health example is retained for reference. The module command is for a trusted local operator; MCP access to health is authenticated and authorized, and scoped health reflects the bound identity. The stage describes the analytics layer, not completion of the security roadmap. Latency varies by environment.

## Core Project Structure

```text
finsight-mcp/
├── docs/
│   ├── images/
│   │   └── finsight-architecture.png
│   ├── phase9-validation.md
│   ├── phase9-performance.md
│   ├── phase10-identity.md
│   ├── phase10-authentication.md
│   ├── phase10-rbac.md
│   ├── phase10-rls.md
│   ├── phase10-rls-binding.md
│   ├── phase10-audit-foundation.md
│   ├── phase10-mcp-audit.md
│   ├── phase10-admin-audit.md
│   ├── phase10-audit-reporting.md
│   ├── phase10-audit-retention.md
│   ├── phase10-security-hardening.md
│   ├── phase10-input-guard.md
│   ├── phase10-tool-trust.md
│   ├── phase10-output-security.md
│   ├── phase10-adversarial-evaluation.md
│   ├── phase10-live-adversarial-validation.md
│   ├── phase10-llm-red-team.md
│   └── phase10-security-readiness.md
├── evaluations/
│   ├── cases.json
│   ├── baselines/
│   │   └── baseline_v1.json
│   └── reports/                    # Generated locally
├── scripts/
│   ├── generate_synthetic_data.py
│   ├── benchmark_monthly_trends.py
│   ├── verify_rls.py
│   ├── verify_audit_foundation.sql
│   ├── verify_mcp_audit.sql
│   ├── verify_admin_audit.sql
│   ├── verify_audit_reporting.sql
│   ├── verify_audit_retention.sql
│   └── verify_input_guard_audit.sql
├── sql/
│   ├── 002_backfill_historical_snapshots.sql
│   ├── 003_enable_product_rls.sql
│   ├── 004_enable_nano_login.sql
│   ├── 005_create_governance.sql
│   ├── 006_enable_audit_writer_login.sql
│   ├── 007_create_admin_audit.sql
│   ├── 008_create_audit_reporter.sql
│   └── 009_enable_audit_reporter_login.sql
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
│       ├── evaluation_runner.py
│       ├── profiler.py
│       ├── router.py
│       ├── route_executor.py
│       ├── hybrid.py
│       ├── payload.py
│       ├── conversation_context.py
│       ├── context_router.py
│       ├── ambiguity_resolution.py
│       ├── phase9_benchmark.py
│       ├── identity.py
│       ├── security_session.py
│       ├── security_check.py
│       ├── rbac.py
│       ├── rbac_check.py
│       ├── data_entitlement.py
│       ├── scoped_agent.py
│       ├── rls_check.py
│       ├── audit.py
│       ├── audit_check.py
│       ├── audit_integration.py
│       ├── audit_integration_check.py
│       ├── admin_audit.py
│       ├── admin_audit_check.py
│       ├── audit_report.py
│       ├── audit_report_check.py
│       ├── audit_evidence.py
│       ├── audit_export.py
│       ├── audit_export_check.py
│       ├── audit_verify.py
│       ├── tool_contracts.py
│       ├── security_contract_check.py
│       ├── input_guard.py
│       ├── input_guard_check.py
│       ├── trust_boundary.py
│       ├── tool_response_guard.py
│       ├── tool_trust_check.py
│       ├── output_guard.py
│       ├── output_security_check.py
│       ├── adversarial_cases.py
│       ├── security_evaluation.py
│       ├── live_security_evaluation.py
│       ├── red_team_cases.py
│       ├── llm_red_team.py
│       └── security_readiness.py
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
│   ├── test_evaluation_runner.py
│   ├── test_conversation_context.py
│   ├── test_phase9_benchmark.py
│   ├── test_identity.py
│   ├── test_security_session.py
│   ├── test_rbac.py
│   ├── test_rls_verifier.py
│   ├── test_data_entitlement.py
│   ├── test_database_scope.py
│   ├── test_audit.py
│   ├── test_audit_integration.py
│   ├── test_admin_audit.py
│   ├── test_audit_report.py
│   ├── test_audit_export.py
│   ├── test_tool_contracts.py
│   ├── test_input_guard.py
│   ├── test_tool_trust_boundary.py
│   ├── test_output_guard.py
│   ├── test_security_evaluation.py
│   ├── test_live_security_evaluation.py
│   ├── test_llm_red_team.py
│   └── test_security_readiness.py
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
| PostgreSQL 18 | Financial data storage, RLS and governance ledgers |
| SQLite (Python standard library) | Private local identity and authorization stores |
| Psycopg | PostgreSQL connectivity |
| Python-dotenv | Environment configuration |
| Pytest | Automated testing and regression validation |
| Python standard library (JSON, regex, Decimal, hashlib) | Deterministic evaluation and benchmark reporting |
| MCP Inspector | Earlier development protocol testing; current server requires authenticated clients |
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

For a new installation, apply the Phase 10 database migrations in order, following the specific [RLS binding](docs/phase10-rls-binding.md), [audit foundation](docs/phase10-audit-foundation.md), [administrative audit](docs/phase10-admin-audit.md) and [reporting](docs/phase10-audit-reporting.md) guides. Migrations 004, 006 and 009 enable independent logins only after the corresponding private passwords have been set through psql. Keep privileged provisioning separate from application runtime. Do not rerun completed migrations or initialize over existing identity/policy stores. Administrative CLI mutations now require the audit writer configuration; provision the governance ledgers before enrolling users with the current CLI. The checked-in example values are placeholders only.

### 5. Configure Environment Variables

Create a local `.env` file. Example placeholders:

```dotenv
DB_HOST=localhost
DB_PORT=5433
DB_NAME=finsight_db
DB_USER=finsight_reader
DB_PASSWORD=your_local_full_reader_password
DB_NANO_PASSWORD=your_local_nano_reader_password
FINSIGHT_NANO_SUBJECT_ID=your_explicitly_authorized_nano_subject_id
DB_AUDIT_PASSWORD=your_local_audit_writer_password
DB_AUDIT_REPORT_PASSWORD=your_local_audit_reporter_password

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

The price entries are configuration examples, not verified current model prices. Set the model and rates to match your account and applicable pricing. Use independent passwords for the database logins and keep the local environment private. The Nano subject ID must match the actual authorized pilot identity. Never commit actual passwords, API keys, local identity/policy stores, generated FinSight bearer credentials or private audit evidence. Keep generated bearer credentials in a secure credential manager, not in .env or command arguments.

### 6. Validate Database & Analytics

```bash
python -m finsight.status
python -m finsight.lending
python -m finsight.portfolio
python -m finsight.risk
python -m finsight.historical
python -m finsight.trends
```

### 7. Run the Regression Suite

```powershell
python -m pytest -q
```

Some tests require the configured local synthetic PostgreSQL database. No paid model calls are needed for the regression suite.

### 8. Provision Local Identity and Role (new installation only)

After database and audit configuration is ready, initialize each private store only if it is absent, following the security guides. Example synthetic full analyst enrollment:

```powershell
python -m finsight.identity init
python -m finsight.rbac init
python -m finsight.identity create-user --username demo_analyst
python -m finsight.rbac assign --username demo_analyst --role financial_analyst
python -m finsight.identity issue-token --username demo_analyst --ttl-hours 8
```

For an existing installation, do not reinitialize or recreate users. Use the existing valid credential or issue a replacement through the audited CLI. Store issued credentials privately; do not copy console issuance output into reports or chat. Follow the RLS binding guide to create and explicitly bind the separate risk pilot subject when needed.

### 9. Validate the Authenticated MCP and Audit Boundaries

```powershell
python -m finsight.security_check
python -m finsight.rbac_check
python -m finsight.rls_check
python -m finsight.audit_check
python -m finsight.audit_integration_check
python -m finsight.admin_audit_check
python -m finsight.audit_report_check
python -m finsight.audit_report --hours 24
python -m finsight.audit_export assess
```

Enter the valid financial_analyst credential for security_check and the configured Nano risk_analyst credential for rbac_check, rls_check and audit_integration_check. Credentials are entered at hidden prompts. The verification commands may deliberately create synthetic audit events; reporting itself is read-only. Use the authorized administrator in DBeaver for the independent SQL verification scripts in the corresponding guides. No OpenAI calls are required by these checks.

The STDIO server is normally launched by an authenticated MCP client. Direct startup without credentials (`python -m finsight.server`) must fail; the old unauthenticated MCP Inspector invocation no longer works by design. Use the authenticated smoke client instead of placing a bearer into Inspector configuration or command-line arguments.

For the additional Phase 10.5 boundary checks and 10.6 evaluation workflow, follow the [security documentation](#security-documentation) and [readiness guide](docs/phase10-security-readiness.md). The offline adversarial suite makes no paid calls, the source-bound live capture requires explicit disposable-credential permission, and the LLM red-team runner requires explicit paid consent. Use separate output paths and retain failed evidence. Do not rerun the paid model suite merely to assemble an assessment if compatible successful evidence already exists.

### 10. Launch FinSight AI

```powershell
python -m finsight.agent --mode hybrid --payload-mode compact
```

Authenticate at the hidden credential prompt. A full analyst can use all 12 registered tools; the configured Nano Loan analyst receives a deterministic, explicitly scoped current-risk interface. Use `/whoami` to verify local identity and role.

Example authenticated interaction for a full analyst (synthetic):

```text
What was our GLP in October 2026?
Gross Loan Portfolio: PKR 8,300,321.74 (as of 2026-10-31).

And what about PAR30?
Portfolio at Risk 30: 7.97% (as of 2026-10-31).
```

These validated historical questions required zero OpenAI API requests in the Phase 10.1.2 smoke. They are not a new end-to-end performance benchmark.

### 11. Optional future benchmark: Phase 9 workload with current security enabled

```powershell
python -m finsight.evaluation_runner --mode llm-only --profile --payload-mode compact --output evaluations/reports/phase10_authenticated_llm_only.json
python -m finsight.evaluation_runner --mode hybrid --profile --payload-mode compact --output evaluations/reports/phase10_authenticated_hybrid.json
python -m finsight.phase9_benchmark --llm-only evaluations/reports/phase10_authenticated_llm_only.json --hybrid evaluations/reports/phase10_authenticated_hybrid.json --output evaluations/reports/phase10_authenticated_summary.json --markdown evaluations/reports/phase10_authenticated_performance.md
```

The first two commands require a valid financial_analyst credential and configured audit writer, and make paid API requests with the default USD 0.05 soft evaluation budget per run. The third is offline. The example paths keep post-security reports separate from the historical Phase 9 evidence. Use new filenames if these already exist. Do not overwrite the accepted Phase 9 benchmark or baseline. The existing Phase 9 validator may require an update for post-security metadata or revised acceptance targets. See the [validation guide](docs/phase9-validation.md). Security checks and audit commits add work; post-security latency and matched evaluation results are not yet established.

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

### Phase 9 — Performance & Cost Optimization (Complete)

- [x] Prompt and token optimization, profiling, and cache observability
- [x] Deterministic financial and temporal routing with LLM fallback
- [x] Database execution and monthly-trend optimization
- [x] Compact LLM-facing payloads
- [x] Structured conversation context and context-aware routing
- [x] Context-aware ambiguity resolution
- [x] Phase 9.5.4 final matched live performance benchmark and all acceptance gates
- [x] Final local regression validation and measured documentation

Cross-model comparison remains a separate future experiment, outside the completed matched-mode benchmark.

### Phase 10 — Enterprise Security & Governance (Local Synthetic Pilot Validated)

- [x] 10.1.1 — Local identity and expiring/revocable credentials
- [x] 10.1.2 — Mandatory MCP authentication and trusted session propagation
- [x] 10.2 — Deny-by-default tool-level RBAC
- [x] 10.3.1 — PostgreSQL row-level security and exact row-set validation
- [x] 10.3.2 — Direct database login and explicit Nano Loan identity binding
- [x] 10.4.1 — Least-privilege audit foundation
- [x] 10.4.2 — Live MCP audit integration
- [x] 10.4.3 — Administrative and policy change auditing
- [x] 10.4.4 — Read-only audit reporting and on-demand security monitoring
- [x] 10.4.5 — Non-destructive audit retention assessment and tamper-evident export
- [x] 10.5.1 — Strict MCP tool contracts
- [x] 10.5.2.1 — Deterministic input security guard
- [x] 10.5.2.2 — Secure system instructions and tool trust boundary
- [x] 10.5.2.3 — Output security and sensitive information leakage prevention
- [x] 10.5.3.1 — Offline adversarial evaluation (72/72)
- [x] 10.5.3.2 — Live MCP adversarial validation (31/31)
- [x] 10.5.3.3 — Actual LLM red-team evaluation (17/17)
- [x] 10.6 — Source-bound final security regression and governance review (local synthetic readiness PASS)

Deferred cross-phase work (not included in the local pilot pass):

- [ ] 10.3.3 — Full authenticated matched golden benchmark and security performance remeasurement
- [ ] Linux and applicable Windows deployment validation of the four reviewed platform-specific skips
- [ ] Continuous operational monitoring, independent evidence anchoring, approved retention enforcement and recovery controls
- [ ] Generalized identity federation/tenant entitlements, secure remote transport, and independent production security/privacy review

The current local controls are validated under a trusted-host threat model. The synthetic milestone pass does not resolve these deferred items. Production readiness remains NOT_READY.

### Phase 11 — Conversational Financial Dashboard

- [ ] Streamlit interface and interactive conversations
- [ ] Dynamic KPI visualization and historical charts
- [ ] Comparative business dashboards and usage monitoring

### Phase 12 — Deployment & Product Demonstration

- [ ] Containerization and CI/CD
- [ ] Remote MCP deployment and deployment security
- [ ] Technical product demonstration and production readiness evaluation

## Phase 9 — Final Engineering Targets & Results

| Metric | Phase 8 Baseline | Phase 9 Target | Final Hybrid Result | Status |
|---|---:|---:|---:|---|
| Average latency | 5.682 s | < 4 s | 0.477408 s | PASS |
| Average tokens per question | 13,387 | < 7,000 | 332.13 | PASS |
| API requests per question | 3.53 | < 2.5 | 0.1333 | PASS |
| Estimated cost per 1,000 similar questions | $0.612 | < $0.35 | $0.026311 | PASS |
| Golden case pass rate | 96.67% (29/30) original live runs | 100% | 15/15 (100%) | PASS |
| Deterministic coverage | Not implemented | 14/15 | 14/15 (93.33%) | PASS |

The final results satisfy the predefined thresholds. The Phase 8 historical baseline spans two runs and is included for context; use the Phase 9.5.4 matched LLM-only control for mode-specific reduction calculations.

## Current Limitations

- Digital lending is the current financial domain; data is synthetic only.
- Validated historical transaction and snapshot reporting coverage is September–November 2026.
- The golden dataset has only 15 cases and uses a fixed financial reference dataset.
- Deterministic regex and tool-argument checks cannot detect all hallucinations, misleading wording, or untested errors.
- LLM fallback remains probabilistic. Deterministic routing supports only recognized intents and uses validated evidence; it does not guarantee all possible questions are safe or correct.
- Only one matched benchmark pair was measured in Phase 9.5.4. Multiple independent runs, broader workloads, cross-model comparisons and production-load testing remain future work.
- API costs are estimates and may vary with pricing, cache behavior, and unsuccessful requests.
- Local bearer authentication is not SSO, MFA or production OAuth/OIDC. Local OS administrators can access or modify trusted code, stores and credentials; Windows ACLs require external management.
- RLS covers the fixed full-reader/Nano Loan pilot, not arbitrary user/product/tenant entitlements. RBAC is tool-level, not per-field or per-metric. The scoped assistant is current-risk-only.
- Input screening, trusted tool schemas/results and output checks are defense in depth, not a comprehensive prompt-injection or sensitive-data leakage guarantee. The security corpus is fixed (120 cases) and does not prove behavior for adaptive or unseen attacks.
- Audit ledgers are append-only for the application writer, not tamper-proof against privileged administrators. Unpersisted events, direct store/SQL edits, malformed requests rejected before the guard, and reporter access are not comprehensively audited.
- Administrative actions trust the local OS operator, not a separately authenticated named administrator. SQLite changes and PostgreSQL audit commits are not atomic across databases; an audit outage may block emergency revocation.
- Audit reporting is on demand, not continuous alert delivery. Retention is assessment-only and export is tamper-evident relative to a trusted digest; no deletion, independent external anchoring, immutable external storage, legal-hold integration, or audited break-glass/recovery procedure is implemented.
- Four Windows-specific test exceptions are reviewed only for the local synthetic pilot; Linux and applicable Windows deployment security validation remain required.
- Source fingerprints and report digests detect changes but are not signed attestations or proof against a privileged operator. No independent security certification is claimed.
- A full matched golden evaluation and latency/cost remeasurement under current Phase 10 controls are pending. The Phase 9 figures above must not be interpreted as current security-enabled performance.
- Dashboard, remote transport security, production deployment, load testing and independent security review remain planned.

## Current Project Status

**Authenticated Hybrid Financial Intelligence MVP — Phase 10.6 local synthetic pilot validated (January 2, 2027)**

Phases 1–9 are complete. Phase 10's defined local security implementation and governance assessment passed, with deferred production and authenticated performance work explicitly open.

- 12 registered MCP tools, 27 registered KPIs and 91 days of synthetic historical snapshots.
- Latest regression: **856 passed, 4 skipped, 584 subtests passed**. Zero failures or errors; four documented platform-specific exceptions accepted only for this synthetic pilot.
- Phase 9 historical matched benchmark: 15/15 golden cases in each mode; all 153 configured checks in each mode and 10 acceptance gates passed.
- Phase 9 hybrid benchmark: 93.33% deterministic coverage, 0.477 seconds mean latency, 94.49% lower estimated API cost versus matched LLM-only control. These are historical figures, not a post-security benchmark.
- Phase 10: mandatory authentication, server-side RBAC, direct read-only database identities, forced RLS, fail-closed auditing and audited administrative changes, independent reporting, non-destructive retention assessment, tamper-evident export, input/tool/output security, and source-bound readiness evidence.
- Security validation: **120/120** (72 offline, 31 live MCP, 17 LLM red team); the live capture and paid red-team evaluation verified their respective per-case audit windows. The final assessment reused compatible successful paid evidence and incurred no additional LLM calls.
- Governance assessment: **synthetic readiness PASS; production readiness NOT_READY**. The four skipped checks were not credited as passes. See the [final readiness assessment](docs/phase10-security-readiness.md).

**Proposed next product milestone: Phase 11 — Conversational Financial Dashboard**, preserving the existing authenticated, aggregate-only security boundary. Any API/interface integration or real-data deployment must be assessed and authorized separately. FinSight remains a synthetic-data research and portfolio MVP, not a production-certified financial platform.

## Author

**Muhammad Hassan**

AI/ML Engineer | Financial Intelligence | Generative AI | Agentic AI | MCP Development

GitHub: [github.com/mhassandata](https://github.com/mhassandata)

---

FinSight MCP aims to bridge structured financial data and artificial intelligence through reliable, governed, secure, and business-aware analytics.

**Turning financial data into trusted intelligence.**

# FinSight MCP — AI-Powered Financial Intelligence & Business Analytics

![Python](https://img.shields.io/badge/Python-3.12-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)
![MCP](https://img.shields.io/badge/Protocol-MCP-orange)
![OpenAI](https://img.shields.io/badge/LLM-OpenAI-black)
![Tests](https://img.shields.io/badge/Tests-191%20Passed-brightgreen)
![MCP Tools](https://img.shields.io/badge/MCP%20Tools-12-blue)
![Financial KPIs](https://img.shields.io/badge/Financial%20KPIs-27-purple)
![Security](https://img.shields.io/badge/Database-Read%20Only-green)
![Status](https://img.shields.io/badge/Status-Temporal%20Intelligence-blue)

## Overview

FinSight MCP is a modular, AI-powered financial intelligence and business analytics system built using the Model Context Protocol (MCP), PostgreSQL, and OpenAI.

It enables business users to interact with structured financial databases through natural-language conversations, using standardized financial metrics, historical reporting, portfolio analytics, risk intelligence, and comparative business insights.

Unlike conventional text-to-SQL approaches, FinSight MCP uses predefined analytical tools, a centralized Financial Business Metric Registry, semantic resolution, and temporal intelligence to provide consistent and governed financial responses.

The current implementation focuses on digital lending and financial portfolio analytics using a fully synthetic financial dataset.

## Project Highlights

| Capability | Current Status |
|---|---|
| MCP Tools | 12 discovered tools |
| Financial Business KPIs | 27 registered metrics |
| Automated Backend Tests | 191 passed |
| Database Tables | 5 |
| Synthetic Database Records | 299,095 |
| Historical Snapshot Records | 284,077 |
| Historical Coverage | 91 days |
| Financial Metric Registry | SSOT v1.1.0 |
| AI Integration | OpenAI |
| Conversational Memory | Configurable rolling context |
| Database Security | Dedicated read-only role |
| Temporal Intelligence | Implemented |
| Comparative Analytics | Implemented |
| API Usage Monitoring | Implemented |

## Project Objectives

- Enable natural-language financial and business analytics.
- Establish a Single Source of Truth (SSOT) for financial KPIs.
- Reduce inconsistent financial calculations and AI-generated inaccuracies.
- Enable historical financial reporting and comparative analytics.
- Maintain secure, controlled access to financial databases.
- Support context-aware financial conversations.
- Monitor AI token consumption, latency, and estimated API costs.
- Build a foundation for enterprise-grade financial intelligence.

## System Architecture

FinSight MCP follows a modular architecture that separates conversational AI, semantic intelligence, temporal reasoning, financial calculations, MCP communication, and database access.

![FinSight MCP End-to-End Technical Architecture](docs/images/finsight-architecture.png)

### End-to-End Architecture

```text
Business User
      |
      v
FinSight AI — Conversational Interface
      |
      +-- OpenAI LLM
      +-- Conversational Memory
      +-- Agent Instructions
      +-- Token & Cost Monitoring
      +-- Session Budget Management
      |
      v
MCP Client — STDIO Transport
      |
      v
FinSight MCP Server
      |
      +-- System Health Monitoring
      |
      +-- Semantic Intelligence Layer
      |     +-- Financial Metric Registry (SSOT)
      |     +-- Business Glossary
      |     +-- Metric Resolution
      |     +-- Ambiguity Detection
      |
      +-- Financial Analytics Layer
      |     +-- Lending Analytics
      |     +-- Portfolio Analytics
      |     +-- Risk Analytics
      |
      +-- Temporal Intelligence Layer
            +-- Reporting Period Resolution
            +-- Historical Data Coverage
            +-- Period Financial Analytics
            +-- Historical Portfolio Analytics
            +-- Monthly Trends & Comparisons
      |
      v
Secure Database Connection Layer
      |
      +-- Parameterized SQL
      +-- Dedicated Read-Only Role
      +-- Environment-Based Credentials
      |
      v
PostgreSQL Financial Database
      |
      v
Structured Financial Results
      |
      v
MCP Client / OpenAI LLM
      |
      v
AI-Generated Financial Insights
```

### Architectural Principles

- Separation of financial calculations from language generation.
- Centralized financial definitions and calculation policies.
- Controlled tool-based execution instead of unrestricted SQL generation.
- Explicit reporting dates and temporal calculation scopes.
- Least-privilege database access.
- Modular and testable financial analytics.
- Transparent AI execution and estimated cost monitoring.

## Available MCP Tools

### System Health

| MCP Tool | Description |
|---|---|
| `get_server_status` | Live server health, database connectivity, read-only status, reporting date, and latency. |

### Financial Analytics

| MCP Tool | Description |
|---|---|
| `get_lending_summary` | Cumulative lending KPIs, disbursements, collections, fees, and outstanding balances. |
| `get_portfolio_summary` | Portfolio performance, GLP, recovery rates, and loan closure rates. |
| `get_risk_summary` | Delinquency, risk exposure, PAR metrics, and DPD distributions. |

### Semantic Intelligence

| MCP Tool | Description |
|---|---|
| `list_business_metrics` | Discover registered financial KPIs by business category. |
| `get_metric_definition` | Retrieve authoritative metric definitions, formulas, units, and calculation rules. |
| `resolve_business_term` | Resolve natural-language financial terminology and detect ambiguous metrics. |

### Temporal Intelligence

| MCP Tool | Description |
|---|---|
| `get_data_coverage` | Discover validated and observed historical data availability. |
| `resolve_reporting_period` | Convert relative business periods into exact calendar dates. |
| `get_period_financial_summary` | Calculate transaction-based financial KPIs for a specific date range. |
| `get_historical_portfolio` | Retrieve portfolio and risk positions for an exact historical reporting date. |
| `get_monthly_trends` | Calculate monthly financial trends, growth rates, and comparative performance. |

All 12 tools have been successfully discovered through the FinSight AI MCP client. Core analytics and selected end-to-end AI workflows have been validated.

## Financial Business Metric Registry — Single Source of Truth

FinSight MCP maintains a centralized, immutable registry of financial business metrics.

**Registry Version:** 1.1.0

**Registered Metrics:** 27

Each metric contains structured metadata, including:

- Canonical metric identifier.
- Business display name.
- Financial category.
- Authoritative business definition.
- Calculation formula.
- Measurement unit.
- Business synonyms.
- Calculation rules.
- Source database tables.
- MCP tool mapping.
- Response field mapping.

Temporal policies additionally define how metrics should behave across reporting periods.

### Registered Financial KPIs

#### Lending Analytics — 8 Metrics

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

#### Portfolio Analytics — 10 Metrics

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

#### Risk Analytics — 9 Metrics

| Metric | Business Definition |
|---|---|
| Current Loans | Open loans with zero DPD. |
| Overdue Loans | Open loans with positive DPD. |
| Delinquency Rate | Percentage of open loans that are overdue. |
| Average DPD | Average days past due across open loans. |
| Risk Exposure | Outstanding principal associated with overdue open loans. |
| PAR30 | Percentage of GLP associated with loans more than 30 days overdue. |
| PAR60 | Percentage of GLP associated with loans more than 60 days overdue. |
| PAR90 | Percentage of GLP associated with loans more than 90 days overdue. |
| DPD Distribution | Distribution of open loans and balances across delinquency buckets. |

## Semantic Intelligence Layer

The semantic intelligence layer bridges natural-language business terminology and standardized financial metrics.

### Core Capabilities

- Business glossary and financial terminology resolution.
- Canonical metric identification.
- Financial acronym and synonym recognition.
- Ambiguity detection.
- Unsupported metric handling.
- Authoritative financial definitions.
- Consistent metric-to-tool mapping.

### Example: Business Term Resolution

```text
User: What is our GLP?

Business Term: GLP
Canonical Metric: gross_loan_portfolio
Financial Category: Portfolio
Unit: PKR
MCP Tool: get_portfolio_summary
```

### Example: Ambiguity Detection

```text
User: What is our recovery rate?

FinSight AI:
Do you mean Fee Recovery Rate or Principal Recovery Rate?
```

The system also distinguishes registered financial metrics from unsupported accounting concepts. For example, fee collections are not automatically classified as accounting revenue.

## Temporal Intelligence Layer

The Temporal Intelligence Layer enables FinSight MCP to analyze historical financial performance rather than relying exclusively on the latest reporting snapshot.

### Core Capabilities

- Relative reporting period resolution.
- Exact historical reporting dates.
- Custom financial date ranges.
- Historical data coverage validation.
- Monthly transaction analytics.
- Historical portfolio positions.
- Historical risk analytics.
- Monthly financial trends.
- Month-over-month growth.
- Comparative financial performance.
- Percentage-point comparisons.
- Unavailable data handling.

### Supported Reporting Periods

- Today and yesterday.
- This month and last month.
- Last 7 days and last 30 days.
- This quarter and last quarter.
- This year and last year.
- Custom reporting periods.

Relative dates use the Pakistan calendar date by default. Resolving a reporting period does not guarantee that financial data exists for that period.

### Temporal Metric Classification

| Metric Type | Calculation Policy | Examples |
|---|---|---|
| Flow Metrics | Transactions within an inclusive date range | Disbursements, fee collections, principal collections |
| Stock Metrics | Exact reporting-date snapshot | GLP, active loans, outstanding balances |
| Risk Ratios | Reporting-date portfolio calculations | PAR30, PAR60, PAR90, delinquency rate |
| Recovery Ratios | Cumulative calculations through the reporting date | Principal and fee recovery rates |
| Average Metrics | Reporting-date averages | Average DPD, average outstanding balance |
| Distribution Metrics | Reporting-date bucket distribution | DPD distribution |

### Comparative Calculation Rules

- Monthly flow metrics use monthly transaction totals.
- Monthly stock metrics use exact month-end snapshots.
- Daily stock balances are never summed to calculate monthly positions.
- Recovery rates remain cumulative through the reporting date.
- Monetary and count metrics support absolute and percentage growth.
- Percentage-based KPIs use percentage-point comparisons.
- Zero-denominator growth calculations return null.
- Missing data is not treated as zero.
- Unavailable reporting dates must not be silently substituted.

### Strict Temporal Governance

FinSight AI distinguishes between the current calendar date and the latest available financial reporting date.

```text
User: What is our GLP today?

FinSight AI:
GLP for December 12, 2026, is unavailable because
there is no portfolio snapshot for that date.
```

```text
User: What is our latest available GLP?

FinSight AI:
PKR 9,061,400.93 as of November 30, 2026.
```

These behaviors have been manually validated through end-to-end AI testing. Prompt-based governance is not a substitute for deterministic runtime enforcement.

## OpenAI Integration

FinSight AI integrates an OpenAI language model with the MCP server to enable conversational financial intelligence.

### Agent Capabilities

- Natural-language financial questions.
- Dynamic MCP tool discovery.
- Intelligent tool selection.
- Multi-step tool execution.
- Semantic and temporal reasoning.
- Context-aware follow-up questions.
- Conversational memory.
- Financial ambiguity clarification.
- Structured financial response generation.
- Token usage monitoring.
- Estimated API cost tracking.
- Session budget management.
- Response latency monitoring.

The model is configurable, allowing future evaluation of alternative models based on accuracy, latency, and cost.

### Responsibility Separation

| Component | Responsibility |
|---|---|
| OpenAI LLM | Intent recognition, tool selection, conversational reasoning, response generation |
| MCP Client | Tool discovery, invocation, and result communication |
| MCP Server | Controlled execution of registered analytical tools |
| Financial Metric Registry | Authoritative financial definitions and policies |
| Temporal Intelligence | Reporting period resolution and historical analytics |
| PostgreSQL | Financial data storage and query execution |

Financial values are retrieved from analytical tools rather than invented by the language model.

## Conversational Financial Analytics

### Example 1 — Monthly Financial Performance

```text
User: What was our fee collection last month?

FinSight AI:
Fee collection for November 1–30, 2026,
was PKR 576,822.06.

Data source: Synthetic.
```

### Example 2 — Comparative Financial Analytics

```text
User: What was our fee collection last month,
and how did it perform compared to the previous month?

FinSight AI:
Fee collection in November 2026 was PKR 576,822.06,
up PKR 17,255.13 (3.08%) from PKR 559,566.93
in October.

Data source: Synthetic.
```

### Example 3 — Conversational Memory

```text
User: What was our GLP in October 2026?

FinSight AI:
PKR 8,300,321.74 as of October 31, 2026.

User: And what about PAR30?

FinSight AI:
PAR30 was 7.97% as of October 31, 2026.
```

### Example 4 — Historical Risk Comparison

```text
User: Compare PAR30 between September and November 2026.

FinSight AI:
September 30: 1.93%
November 30: 18.26%

PAR30 increased by 16.33 percentage points.
```

### Example 5 — Unsupported Financial Metrics

```text
User: What was our revenue last month?

FinSight AI:
Revenue is not a registered financial metric.
Fee collections and applied fees are available
as separate lending metrics.
```

## Database Architecture

FinSight MCP uses PostgreSQL with a relational lending data model.

**Database:** `finsight_db`

**Schema:** `lending`

**Currency:** PKR

| Table | Description | Records |
|---|---|---:|
| `dim_customer` | Synthetic customer information | 1,000 |
| `dim_product` | Lending product information | 3 |
| `fact_loans` | Loan issuance and disbursements | 5,000 |
| `fact_repayments` | Principal and fee repayment transactions | 9,015 |
| `fact_loan_snapshot` | Historical daily portfolio snapshots | 284,077 |
| **Total** | | **299,095** |

All financial and customer records are synthetic. No real customer information or proprietary financial data is used.

### Historical Data Coverage

| Reporting Month | Snapshot Days | Snapshot Records |
|---|---:|---:|
| September 2026 | 30 | 55,705 |
| October 2026 | 31 | 96,208 |
| November 2026 | 30 | 132,164 |
| **Total** | **91** | **284,077** |

Validated historical transaction coverage: September 1–November 30, 2026.

Some observed loan and repayment transactions extend into August 2026. However, August is outside the currently validated reporting coverage.

## Validated Financial Results

### Latest Financial Position

**Reporting Date:** November 30, 2026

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
| Overdue Loans | 828 |
| Average DPD | 13.25 |
| Principal Recovery Rate | 65.21% |
| Fee Recovery Rate | 65.21% |
| Delinquency Rate | 35.77% |
| PAR30 | 18.26% |
| PAR60 | 7.31% |
| PAR90 | 1.54% |

Transaction totals and recovery ratios in this table are cumulative through the reporting date.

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

The synthetic dataset demonstrates how portfolio growth can occur alongside increasing credit risk, illustrating the importance of combined financial and risk intelligence.

## Security by Design

FinSight MCP incorporates foundational financial database security controls.

- **Least Privilege:** Dedicated `finsight_reader` PostgreSQL role.
- **Privilege Isolation:** Application access is separated from administrative access.
- **Read-Only Transactions:** Default application database transactions are read-only.
- **Credential Management:** Database credentials and API keys are managed through environment variables.
- **Secret Protection:** Local environment files are excluded from version control.
- **Parameterized SQL:** Query parameters are bound rather than interpolated.
- **Controlled Execution:** Financial analytics use predefined SQL queries.
- **Data Minimization:** Current analytics tools return aggregated financial information.
- **Credential Rotation:** Credentials can be rotated without changing application source code.
- **Synthetic Data:** No real customer or proprietary financial data is used.
- **Financial Governance:** Registered metrics and explicit reporting policies guide AI responses.

Enterprise authentication, identity propagation, row-level security, governed metric access, and comprehensive audit logging remain planned enhancements.

## AI Observability & Cost Monitoring

FinSight AI provides execution details for individual financial questions.

### Monitored Execution Metrics

- MCP tool execution sequence.
- Number of OpenAI API requests.
- Input tokens.
- Output tokens.
- Total tokens.
- Estimated request cost.
- Estimated cumulative session cost.
- Response execution time.
- Conversation memory usage.

### Example Execution Trace

```text
MCP tool calls:
resolve_business_term
-> resolve_reporting_period
-> get_monthly_trends

API requests : 4
Input tokens : 12,905
Output tokens: 325
Total tokens : 13,230
Request cost : $0.000631
Response time: 14.89s
```

These figures represent an observed local execution. Costs are application estimates and may differ from actual API billing.

### Interactive Commands

| Command | Function |
|---|---|
| `/help` | Display available commands |
| `/tools` | Display discovered MCP tools |
| `/usage` | Display session token usage and estimated cost |
| `/reset` | Clear conversation memory |
| `/exit` | Exit FinSight AI |

## Automated Testing & Financial Validation

FinSight MCP currently includes 191 passing automated backend tests.

| Test Category | Tests |
|---|---:|
| Financial Analytics, Database & Health | 27 |
| Semantic Intelligence & Registry Validation | 73 |
| Temporal Reporting Period Resolution | 17 |
| Temporal Metric Policies | 30 |
| Historical Financial Analytics | 14 |
| Monthly Trends & Comparative Analytics | 17 |
| Additional Regression Tests | 13 |
| **Total** | **191** |

Latest reported full regression execution:

```text
191 passed in 6.18s
```

### Validation Coverage

- Database connectivity and identity.
- Read-only database access.
- Financial KPI accuracy.
- Principal and fee reconciliation.
- Portfolio and risk consistency.
- Metric registry integrity.
- Semantic resolution and ambiguity detection.
- Temporal reporting period resolution.
- Historical data availability.
- Historical financial positions.
- Monthly transaction totals.
- Monthly GLP reconciliation.
- Month-over-month growth.
- Percentage-point calculations.
- Invalid input handling.
- Unsupported financial metrics.
- Zero-denominator handling.

Run the complete test suite:

```bash
python -m pytest -q
```

Run historical and comparative analytics tests:

```bash
python -m pytest tests/test_historical.py tests/test_trends.py -v
```

### End-to-End AI Validation

Selected manual AI scenarios have been validated, including:

| Scenario | Result |
|---|---|
| Monthly fee collection | Passed |
| Month-over-month fee collection | Passed |
| Historical GLP | Passed |
| Conversational reporting context | Passed |
| Historical PAR30 comparison | Passed |
| Unsupported revenue metric | Passed |
| Ambiguous recovery rate | Passed |
| Historical principal recovery rate | Passed |
| Today's unavailable snapshot | Passed after prompt refinement |
| Yesterday's unavailable snapshot | Passed |
| Latest available portfolio position | Passed |

The 191 automated tests validate backend functionality. Comprehensive automated LLM evaluation is the next development milestone.

## Dynamic Server Health Check

The `get_server_status` tool provides live application and database health information.

```bash
python -m finsight.status
```

Example validated response:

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

The actual health response also includes the available tool inventory. Health check latency varies by environment.

## Core Project Structure

```text
finsight-mcp/
|
+-- docs/
|   +-- images/
|       +-- finsight-architecture.png
|
+-- scripts/
|   +-- generate_synthetic_data.py
|
+-- sql/
|   +-- Database schema and historical backfill scripts
|
+-- src/
|   +-- finsight/
|       +-- __init__.py
|       +-- database.py
|       +-- lending.py
|       +-- portfolio.py
|       +-- risk.py
|       +-- metrics.py
|       +-- semantic.py
|       +-- temporal.py
|       +-- historical.py
|       +-- trends.py
|       +-- server.py
|       +-- status.py
|       +-- agent.py
|
+-- tests/
|   +-- test_database.py
|   +-- test_lending.py
|   +-- test_portfolio.py
|   +-- test_risk.py
|   +-- test_reconciliation.py
|   +-- test_status.py
|   +-- test_metrics.py
|   +-- test_semantic.py
|   +-- test_semantic_contract.py
|   +-- test_temporal.py
|   +-- test_temporal_metrics.py
|   +-- test_historical.py
|   +-- test_trends.py
|
+-- .gitignore
+-- pyproject.toml
+-- README.md
```

This tree highlights the core project components.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Core application development |
| Model Context Protocol | Standardized AI-to-tool communication |
| OpenAI API | Language model integration |
| PostgreSQL 18 | Financial data storage |
| Psycopg | PostgreSQL connectivity |
| Python-dotenv | Environment configuration |
| Pytest | Automated testing and regression validation |
| MCP Inspector | Protocol and tool testing |
| Git & GitHub | Source control and collaboration |

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/mhassandata/finsight-mcp.git
cd finsight-mcp
```

### 2. Create a Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
python -m pip install -e .
python -m pip install "psycopg[binary]" python-dotenv openai pytest
```

### 4. Configure PostgreSQL

Create the `finsight_db` database and lending schema using the project SQL scripts.

Generate the synthetic financial dataset and execute the historical snapshot backfill using an appropriately authorized database account.

Configure the dedicated read-only application role.

### 5. Configure Environment Variables

Create a local `.env` file:

```env
DB_HOST=localhost
DB_PORT=5433
DB_NAME=finsight_db
DB_USER=finsight_reader
DB_PASSWORD=your_local_password

OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=your_supported_model_id
```

Select a model available to your OpenAI API account and ensure the environment variable names match the agent configuration.

Never commit actual credentials or API keys to GitHub.

### 6. Validate Database Connectivity

```bash
python -m finsight.status
```

### 7. Run Financial Analytics

```bash
python -m finsight.lending
python -m finsight.portfolio
python -m finsight.risk
python -m finsight.historical
python -m finsight.trends
```

### 8. Run Automated Tests

```bash
python -m pytest -q
```

### 9. Run the MCP Server

```bash
python -m finsight.server
```

The server communicates using STDIO transport.

### 10. Test Through MCP Inspector

```powershell
npx -y @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m finsight.server
```

Connect to the server and discover the 12 available MCP tools.

### 11. Launch FinSight AI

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

You can now ask natural-language financial questions directly.

## Development Roadmap

### Phase 1 — Project Foundation

- [x] GitHub repository initialization
- [x] Python package structure
- [x] MCP server foundation

### Phase 2 — Database Engineering & Security

- [x] PostgreSQL relational architecture
- [x] Synthetic financial dataset
- [x] Financial data reconciliation
- [x] Dedicated read-only database role
- [x] Secure database connectivity

### Phase 3 — Financial Analytics Engine

- [x] Lending analytics
- [x] Portfolio analytics
- [x] Risk analytics
- [x] Financial regression testing
- [x] Dynamic server health monitoring

### Phase 4 — Financial Business Metric Registry

- [x] Centralized Single Source of Truth
- [x] 27 registered financial KPIs
- [x] Standardized financial definitions
- [x] Metric formulas and calculation policies

### Phase 5 — Semantic Intelligence

- [x] Business glossary
- [x] Natural-language metric resolution
- [x] Financial synonym recognition
- [x] Ambiguity detection
- [x] Semantic MCP tools

### Phase 6 — OpenAI & Conversational Intelligence

- [x] OpenAI API integration
- [x] Dynamic MCP tool discovery
- [x] Intelligent tool selection
- [x] Conversational memory
- [x] Token and estimated cost monitoring
- [x] Session budget management

### Phase 7 — Temporal Intelligence

- [x] Historical snapshot backfill
- [x] Temporal reporting period resolver
- [x] Temporal metric policies
- [x] Historical transaction analytics
- [x] Historical portfolio and risk analytics
- [x] Monthly trends and comparative analytics
- [x] Strict temporal prompt governance
- [x] 191 passing automated backend tests
- [x] Selected end-to-end AI validation

### Phase 8 — Automated LLM Evaluation Framework

- [ ] Financial answer accuracy evaluation
- [ ] MCP tool selection accuracy
- [ ] Temporal reasoning evaluation
- [ ] Conversational memory evaluation
- [ ] Hallucination detection
- [ ] Ambiguity handling evaluation
- [ ] Automated AI regression reports
- [ ] Cost and latency benchmarking

### Phase 9 — Performance & Cost Optimization

- [ ] Prompt optimization
- [ ] Token consumption reduction
- [ ] Tool execution optimization
- [ ] Response latency improvements
- [ ] Model performance comparison
- [ ] Deterministic temporal policy enforcement

### Phase 10 — Enterprise Security & Governance

- [ ] Authentication and authorization
- [ ] End-user identity propagation
- [ ] Row-level security
- [ ] Governed metric access
- [ ] Comprehensive audit logging
- [ ] Enterprise monitoring

### Phase 11 — Conversational Financial Dashboard

- [ ] Streamlit interface
- [ ] Interactive financial conversations
- [ ] Dynamic KPI visualization
- [ ] Historical financial charts
- [ ] Comparative business dashboards

### Phase 12 — Deployment & Product Demonstration

- [ ] Containerization
- [ ] CI/CD pipeline
- [ ] Remote MCP deployment
- [ ] Technical product demonstration
- [ ] Production readiness evaluation

## Current Limitations

- Financial analytics currently focus on digital lending.
- The database contains synthetic data only.
- Validated historical coverage is limited to September–November 2026.
- AI tool selection and response generation are probabilistic.
- Prompt-based financial governance does not guarantee deterministic compliance.
- Comprehensive automated LLM evaluation is not yet implemented.
- Enterprise authentication and row-level security remain planned.
- API costs depend on the selected model, token usage, and applicable pricing.

## Current Project Status

**Conversational Financial Intelligence & Temporal Analytics MVP**

FinSight MCP currently delivers:

- 12 discoverable MCP tools.
- 27 standardized financial KPIs.
- 191 passing automated backend tests.
- 299,095 synthetic database records.
- 91 days of validated historical snapshot coverage.
- Secure read-only PostgreSQL integration.
- Semantic and temporal financial intelligence.
- OpenAI-powered conversational analytics.
- Historical financial reporting and comparative analytics.
- Conversational memory and API usage monitoring.

**Next Milestone:** Automated LLM Evaluation Framework.

## Author

**Muhammad Hassan**

AI/ML Engineer | Financial Intelligence | Generative AI | Agentic AI | MCP Development

GitHub: [github.com/mhassandata](https://github.com/mhassandata)

---

FinSight MCP aims to bridge structured financial data and artificial intelligence through reliable, governed, secure, and business-aware analytics.

**Turning financial data into trusted intelligence.**
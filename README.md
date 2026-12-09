# FinSight MCP — Financial Intelligence & Business Analytics Server

![Python](https://img.shields.io/badge/Python-3.12-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)
![MCP](https://img.shields.io/badge/Protocol-MCP-orange)
![Tests](https://img.shields.io/badge/Tests-27%20Passed-brightgreen)
![Security](https://img.shields.io/badge/Database-Read%20Only-green)
![Status](https://img.shields.io/badge/Status-Analytics%20MVP-blue)

## Overview

FinSight MCP is a modular, database-connected financial intelligence server built using the Model Context Protocol (MCP). It enables MCP-compatible AI applications to access structured, validated, and governed financial analytics through predefined tools.


![FinSight MCP End-to-End Technical Architecture](docs/images/finsight-architecture.png)


The project bridges financial databases and AI applications, with a focus on financial accuracy, business metric consistency, secure database access, and reliable analytics.

The current implementation focuses on digital lending and financial portfolio analytics using synthetic financial data.

## Project Objectives

- Enable conversational financial and business analytics through MCP.
- Provide reliable and standardized financial KPIs.
- Reduce inconsistent financial calculations and AI-generated inaccuracies.
- Establish secure, read-only access to financial databases.
- Develop reusable analytics tools for AI applications.
- Build a foundation for enterprise-grade financial intelligence.

## Architecture & Technical Workflow

FinSight MCP follows a modular architecture that separates AI interaction, MCP tool execution, financial calculations, database connectivity, and access control.

![FinSight MCP End-to-End Technical Architecture](docs/images/finsight-architecture.png)

### Development Workflow

1. **Version Control:** Git and GitHub for source code management.
2. **MCP Server:** Python-based server using the Model Context Protocol SDK.
3. **Database Engineering:** PostgreSQL relational schema and synthetic financial data generation.
4. **Access Control:** Dedicated read-only PostgreSQL role.
5. **Database Integration:** Psycopg and environment-based credential management.
6. **Analytics Layer:** Predefined SQL queries and reusable Python analytics modules.
7. **Protocol Testing:** Tool discovery and execution through MCP Inspector.
8. **Automated Validation:** Financial regression, security, reconciliation, and health check tests.

### End-to-End AI Workflow

```text
Business User
      |
      v
AI Assistant / LLM
      |
      v
MCP Client
      |
      v
FinSight MCP Server
      |
      +-- Server Health Check
      +-- Lending Analytics
      +-- Portfolio Analytics
      +-- Risk Analytics
      |
      v
Secure Database Connection Layer
      |
      v
PostgreSQL Database
      |
      v
Structured Financial Results
      |
      v
AI-Generated Business Response
```

The MCP-to-PostgreSQL workflow is implemented and tested. AI assistant integration and natural-language response generation represent the next development phase.

## Available MCP Tools

| MCP Tool | Description | Status |
|---|---|---|
| `get_server_status` | Dynamic database connectivity, server health, read-only status, reporting date, and latency. | Implemented |
| `get_lending_summary` | Lending KPIs, disbursements, fees, collections, and outstanding balances. | Implemented |
| `get_portfolio_summary` | Portfolio performance, GLP, recovery rates, and loan closure rates. | Implemented |
| `get_risk_summary` | Delinquency, risk exposure, PAR metrics, and DPD bucket distribution. | Implemented |

All four tools have been successfully tested through MCP Inspector.

## Financial Analytics Capabilities

### Lending Analytics

- Total loans
- Total disbursement amount
- Applied fees
- Principal collections
- Fee collections
- Outstanding principal
- Outstanding fees
- Total outstanding balance

### Portfolio Analytics

- Active and closed loans
- Gross Loan Portfolio (GLP)
- Outstanding principal and fees
- Average outstanding balance
- Principal recovery rate
- Fee recovery rate
- Loan closure rate

### Risk Analytics

- Current and overdue loans
- Delinquency rate
- Average Days Past Due (DPD)
- Risk exposure
- Portfolio at Risk (PAR30, PAR60, PAR90)
- DPD bucket distribution
- Outstanding balances by delinquency bucket

## Database Architecture

FinSight MCP uses PostgreSQL with a relational lending data model.

**Database:** `finsight_db`

**Schema:** `lending`

| Table | Description | Records |
|---|---|---:|
| `dim_customer` | Synthetic customer information | 1,000 |
| `dim_product` | Lending product information | 3 |
| `fact_loans` | Loan issuance and disbursements | 5,000 |
| `fact_repayments` | Principal and fee repayment transactions | 9,015 |
| `fact_loan_snapshot` | Daily loan portfolio snapshots | 132,164 |
| **Total** | | **147,182** |

All records are synthetically generated. No real customer or proprietary financial data is used.

## Validated Financial Results

The following results were validated against PostgreSQL reference queries using the synthetic dataset.

**Reporting Date:** November 30, 2026

**Currency:** PKR

### Lending Performance

| Metric | Value |
|---|---:|
| Total Loans | 5,000 |
| Total Disbursement | 26,048,000.00 |
| Applied Fees | 2,604,800.00 |
| Principal Collections | 16,986,599.07 |
| Fee Collections | 1,698,659.07 |
| Outstanding Principal | 9,061,400.93 |
| Outstanding Fees | 906,140.93 |
| Total Outstanding | 9,967,541.86 |

### Portfolio Performance

| Metric | Value |
|---|---:|
| Active Loans | 2,315 |
| Closed Loans | 2,685 |
| Gross Loan Portfolio | PKR 9,061,400.93 |
| Average Outstanding Balance | PKR 4,305.63 |
| Principal Recovery Rate | 65.21% |
| Fee Recovery Rate | 65.21% |
| Loan Closure Rate | 53.70% |

### Risk Performance

| Metric | Value |
|---|---:|
| Current Loans | 1,487 |
| Overdue Loans | 828 |
| Delinquency Rate | 35.77% |
| Average DPD | 13.25 |
| Risk Exposure | PKR 2,962,675.13 |
| PAR30 | 18.26% |
| PAR60 | 7.31% |
| PAR90 | 1.54% |

### DPD Bucket Distribution

| DPD Bucket | Loan Count | Outstanding Principal (PKR) |
|---|---:|---:|
| 0 DPD | 1,487 | 6,098,725.80 |
| 1–30 DPD | 399 | 1,308,075.13 |
| 31–60 DPD | 251 | 992,650.00 |
| 61–90 DPD | 139 | 522,100.00 |
| 91+ DPD | 39 | 139,850.00 |
| **Total** | **2,315** | **9,061,400.93** |

## Financial Metric Definitions

| Metric | Calculation |
|---|---|
| Gross Loan Portfolio | Sum of outstanding principal for open loans. |
| Total Outstanding | Outstanding principal + outstanding fees. |
| Principal Recovery Rate | Principal collections / Total disbursements × 100. |
| Fee Recovery Rate | Fee collections / Applied fees × 100. |
| Loan Closure Rate | Closed loans / Total loans × 100. |
| Delinquency Rate | Overdue open loans / Total open loans × 100. |
| Risk Exposure | Outstanding principal of open loans with DPD greater than zero. |
| PAR30 | Outstanding principal of open loans with DPD > 30 / GLP × 100. |
| PAR60 | Outstanding principal of open loans with DPD > 60 / GLP × 100. |
| PAR90 | Outstanding principal of open loans with DPD > 90 / GLP × 100. |

These definitions represent the current project's calculation rules. Institution-specific accounting and risk policies may require additional configuration.

## Security by Design

FinSight MCP incorporates foundational database security controls.

- **Least Privilege:** Dedicated `finsight_reader` role with SELECT permissions on lending tables.
- **Privilege Isolation:** Application access is separated from administrative database access.
- **Read-Only Transactions:** Default database transactions are configured as read-only.
- **Credential Management:** Database credentials are managed through environment variables.
- **Secret Protection:** Local environment files are excluded from version control.
- **Parameterized SQL:** Parameter binding is used where query inputs are required.
- **Controlled Query Execution:** Financial analytics use predefined SQL rather than unrestricted AI-generated queries.
- **Data Privacy:** Analytics tools return aggregated financial metrics.
- **Credential Rotation:** Database credentials can be rotated without modifying application source code.
- **Error Handling:** Database health check failures return controlled responses without exposing passwords or raw database errors.

Enterprise authentication, identity propagation, row-level security, and audit logging remain planned enhancements.

## Automated Testing & Financial Validation

FinSight MCP includes 27 automated tests covering database connectivity, access permissions, financial accuracy, cross-module reconciliation, and failure handling.

| Test Category | Tests | Result |
|---|---:|---|
| Database & Security | 4 | Passed |
| Lending Analytics | 6 | Passed |
| Portfolio Analytics | 5 | Passed |
| Risk Analytics | 6 | Passed |
| Cross-module Reconciliation | 4 | Passed |
| Server Health Check | 2 | Passed |
| **Total** | **27** | **Passed** |

Latest local test execution:

```text
27 passed in 3.47s
```

**Test Pass Rate: 100%**

The test suite validates:

- PostgreSQL connectivity and database identity.
- Read-only database access and table permissions.
- Principal and fee reconciliation.
- Financial KPI accuracy.
- Portfolio and risk metric consistency.
- PAR threshold consistency.
- DPD bucket reconciliation.
- Database failure handling.

Run the automated tests:

```bash
python -m pytest -v
```

The current regression tests use a fixed synthetic dataset as their financial reference baseline.

## Dynamic Server Health Check

The server provides live database health information through the `get_server_status` MCP tool.

Run the health check independently:

```bash
python -m finsight.status
```

Example validated response:

```json
{
    "server_name": "FinSight MCP",
    "status": "healthy",
    "stage": "financial_analytics",
    "database_connected": true,
    "database_name": "finsight_db",
    "database_user": "finsight_reader",
    "read_only": true,
    "health_check_latency_ms": 132.7,
    "latest_report_date": "2026-11-30",
    "data_source": "synthetic"
}
```

The health check latency varies by system and database conditions.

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
|
+-- src/
|   +-- finsight/
|       +-- __init__.py
|       +-- database.py
|       +-- lending.py
|       +-- portfolio.py
|       +-- risk.py
|       +-- server.py
|       +-- status.py
|
+-- tests/
|   +-- test_database.py
|   +-- test_lending.py
|   +-- test_portfolio.py
|   +-- test_reconciliation.py
|   +-- test_risk.py
|   +-- test_status.py
|
+-- .gitignore
+-- pyproject.toml
+-- README.md
```

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Core application development |
| Model Context Protocol | AI-to-tool communication |
| PostgreSQL 18 | Financial data storage |
| Psycopg | PostgreSQL connectivity |
| Python-dotenv | Environment configuration |
| Pytest | Automated testing and regression validation |
| MCP Inspector | MCP protocol and tool testing |
| Git & GitHub | Version control and collaboration |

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
python -m pip install "psycopg[binary]" python-dotenv pytest
```

### 4. Configure PostgreSQL

Create the `finsight_db` database and lending schema using the project SQL scripts.

Configure a dedicated read-only database role and load the synthetic dataset using an appropriately authorized database account.

Create a local `.env` file:

```env
DB_HOST=localhost
DB_PORT=5433
DB_NAME=finsight_db
DB_USER=finsight_reader
DB_PASSWORD=your_local_password
```

Adjust the database port according to your PostgreSQL installation.

Never commit actual database credentials to GitHub.

### 5. Run Analytics Modules

```bash
python -m finsight.lending
python -m finsight.portfolio
python -m finsight.risk
python -m finsight.status
```

### 6. Run the MCP Server

```bash
python -m finsight.server
```

The server communicates over the STDIO transport.

### 7. Test Through MCP Inspector

```powershell
npx -y @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m finsight.server
```

Connect to the server, discover the available tools, and execute the financial analytics tools.

## Development Roadmap

### Phase 1 — Project Foundation

- [x] GitHub repository initialization
- [x] Python package structure
- [x] MCP server foundation

### Phase 2 — Database Engineering

- [x] PostgreSQL relational architecture
- [x] Synthetic financial data generation
- [x] Financial data reconciliation

### Phase 3 — Database Integration & Security

- [x] Dedicated read-only database role
- [x] Secure database connectivity
- [x] Environment-based credential management

### Phase 4 — Financial Analytics

- [x] Lending Analytics
- [x] Portfolio Analytics
- [x] Risk Analytics
- [x] MCP Inspector validation

### Phase 5 — Reliability & Testing

- [x] Automated financial regression tests
- [x] Database security tests
- [x] Cross-module reconciliation tests
- [x] Dynamic server health checks
- [x] Database failure handling

### Phase 6 — Semantic Intelligence Layer

- [ ] Centralized Business Metric Registry
- [ ] Financial terminology and business glossary
- [ ] Standardized metric definitions and formulas
- [ ] Business term resolution
- [ ] Ambiguity detection and clarification
- [ ] Semantic MCP tools

### Phase 7 — AI / LLM Integration

- [ ] MCP-compatible AI assistant integration
- [ ] Natural-language financial questions
- [ ] Intelligent tool selection
- [ ] Context-aware financial responses
- [ ] Conversational analytics demonstration

### Phase 8 — Enterprise Security & Governance

- [ ] Authentication and authorization
- [ ] End-user identity propagation
- [ ] Row-level security
- [ ] Audit logging and monitoring
- [ ] Governed metric access

### Phase 9 — Deployment & Product Demonstration

- [ ] Containerization
- [ ] CI/CD pipeline
- [ ] Remote MCP deployment
- [ ] Performance benchmarking
- [ ] Technical product demonstration

## Future Use Cases

FinSight MCP is designed to support future financial intelligence applications, including:

- Conversational lending analytics
- Executive financial reporting
- Credit portfolio monitoring
- Financial risk analysis
- Business intelligence assistants
- Financial metric governance
- AI-powered decision support
- Enterprise financial data accessibility

## Current Project Status

**Financial Analytics MVP — Implemented and Tested**

- 4 operational MCP tools
- 3 financial analytics modules
- 5 relational database tables
- 147,182 synthetic records
- 27 passing automated tests
- Dynamic server health monitoring
- Read-only database integration

The next development milestone is the Semantic Intelligence Layer, followed by AI assistant integration.

## Author

**Muhammad Hassan**

AI/ML Engineer | Financial Analytics | Generative AI | Agentic AI | MCP Development

GitHub: [github.com/mhassandata](https://github.com/mhassandata)

---

*FinSight MCP aims to bridge structured financial data and AI applications through reliable, secure, and business-aware analytics.*

**Turning financial data into trusted intelligence.**
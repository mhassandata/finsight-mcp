# FinSight MCP

### Financial Intelligence for Conversational Business Analytics

FinSight MCP is an open-source Model Context Protocol (MCP) server designed to connect AI assistants with financial databases, enabling secure, accurate, and context-aware business analytics.

The initial implementation focuses on digital lending, allowing AI applications to retrieve validated financial KPIs through structured MCP tools without requiring users to write SQL.

## Current Features

- MCP server built using the official Python MCP SDK.
- PostgreSQL database integration.
- Dedicated read-only database role.
- Financial data warehouse with five relational tables.
- Reproducible synthetic financial data generation.
- Financial balance reconciliation and validation.
- Lending Analytics MCP Tool.
- End-to-end testing through MCP Inspector.
- Environment-based credential management.

## Architecture

AI Assistant → MCP Server → Financial Business Logic → Secure Database Connection → PostgreSQL

The architecture separates MCP tool execution, financial calculations, and database connectivity to support future scalability and enterprise integrations.

## Available MCP Tools

| Tool | Description | Status |
|---|---|---|
| `get_server_status` | Returns server development status | Implemented |
| `get_lending_summary` | Retrieves validated lending and portfolio KPIs | Implemented |
| `get_portfolio_summary` | Provides portfolio performance analytics | Planned |
| `get_risk_summary` | Provides delinquency and portfolio risk analytics | Planned |

## Financial Metrics

The lending analytics tool currently supports:

- Total loan count
- Total disbursement
- Applied fee
- Principal collection
- Fee collection
- Open and closed loans
- Outstanding principal
- Outstanding fee
- Total outstanding balance

## Synthetic Financial Dataset

The current development dataset contains:

| Dataset | Records |
|---|---:|
| Customers | 1,000 |
| Loan products | 3 |
| Loans | 5,000 |
| Repayment transactions | 9,015 |
| Daily loan snapshots | 132,164 |
| **Total records** | **147,182** |

All financial data is synthetic. No proprietary employer data or real customer information is used.

## Validated Financial Results

Reporting date: November 30, 2026.

| Financial KPI | Value |
|---|---:|
| Total disbursement | PKR 26,048,000.00 |
| Applied fee | PKR 2,604,800.00 |
| Principal collection | PKR 16,986,599.07 |
| Fee collection | PKR 1,698,659.07 |
| Outstanding principal | PKR 9,061,400.93 |
| Outstanding fee | PKR 906,140.93 |
| Total outstanding | PKR 9,967,541.86 |
| Financial balance mismatches | 0 |

The final-day financial balances have been reconciled across all 5,000 synthetic loans, and the lending analytics tool has been successfully tested through MCP Inspector.

## Technology Stack

- Python 3.12
- MCP Python SDK 2.3.0
- PostgreSQL 18
- Psycopg 3
- Python-dotenv
- Pytest
- MCP Inspector
- Git and GitHub

## Getting Started

Clone the repository and create a Python virtual environment.

Install the project dependencies using the configuration provided in `pyproject.toml`.

Create the PostgreSQL database and lending schema, execute the database creation scripts, and generate the synthetic dataset.

Configure your local `.env` file with the appropriate database connection parameters and dedicated read-only credentials.

Start the MCP server using stdio transport and connect through MCP Inspector or a compatible MCP client.

Never commit database passwords, API keys, authentication tokens, or confidential data.

## Security and Governance

The current prototype implements:

- Dedicated read-only PostgreSQL credentials.
- Verified restrictions on INSERT, UPDATE, and DELETE operations across lending tables.
- Predefined financial analytics queries.
- Aggregate-level financial responses.
- Local environment-based credential management.

Enterprise-level identity propagation, row-level security, multi-tenant authorization, remote authentication, and comprehensive audit logging are planned for future releases.

## Development Roadmap

- [x] MCP server foundation
- [x] PostgreSQL database architecture
- [x] Synthetic financial data generation
- [x] Financial data reconciliation
- [x] Read-only database access
- [x] Python database integration
- [x] Lending Analytics MCP Tool
- [x] End-to-end MCP Inspector testing
- [ ] Portfolio Analytics MCP Tool
- [ ] Risk Analytics MCP Tool
- [ ] Semantic intelligence and business metric definitions
- [ ] Context-aware clarification of ambiguous business questions
- [ ] Enterprise authentication and authorization
- [ ] Audit logging and observability
- [ ] Interactive analytics visualization
- [ ] Remote MCP deployment

## Project Vision

FinSight MCP aims to bridge the gap between enterprise financial data and AI-powered decision-making by combining secure data access, domain-specific business intelligence, and conversational analytics.

The long-term vision is to extend beyond digital lending into payments, revenue intelligence, customer analytics, and enterprise financial decision support.

## Project Status

Active development | Working local prototype | Digital Lending Analytics

The current version supports local stdio communication. Production deployment and enterprise security capabilities are not yet implemented.

## Collaboration

Open to technical discussions, contributions, feedback, and collaboration in MCP development, FinTech analytics, enterprise AI integrations, and conversational business intelligence.

Built at the intersection of Financial Intelligence, Data Engineering, and Agentic AI.
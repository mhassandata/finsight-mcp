from mcp.server import MCPServer

from finsight.status import status
from finsight.lending import lending_summary
from finsight.portfolio import portfolio_summary
from finsight.risk import risk_summary

from finsight.metrics import (
    list_business_metrics as discover_metrics,
    get_metric_definition as metric_definition,
)

from finsight.semantic import (
    resolve_business_term as resolve_term,
)


mcp = MCPServer("FinSight MCP")


# ==========================================
# SERVER HEALTH
# ==========================================

@mcp.tool()
def get_server_status() -> dict:
    """
    Return live server health, database connectivity,
    read-only status, latest reporting date, and
    available MCP tools.
    """
    return status()


# ==========================================
# FINANCIAL ANALYTICS TOOLS
# ==========================================

@mcp.tool()
def get_lending_summary() -> dict:
    """
    Return financial lending KPIs as of the latest
    available reporting date.

    Includes total loans, disbursements, applied fees,
    principal collections, fee collections, and
    outstanding balances.

    Currency: PKR. Data source: synthetic.
    """
    return lending_summary()


@mcp.tool()
def get_portfolio_summary() -> dict:
    """
    Return lending portfolio performance metrics.

    Includes active loans, closed loans, gross loan
    portfolio, outstanding balances, average balance,
    principal recovery rate, fee recovery rate,
    and loan closure rate.

    Currency: PKR. Data source: synthetic.
    """
    return portfolio_summary()


@mcp.tool()
def get_risk_summary() -> dict:
    """
    Return portfolio risk and delinquency metrics.

    Includes current loans, overdue loans, delinquency
    rate, average DPD, risk exposure, PAR30, PAR60,
    PAR90, and DPD bucket distribution.

    PAR thresholds use days past due greater than
    30, 60, and 90 respectively.

    Currency: PKR. Data source: synthetic.
    """
    return risk_summary()


# ==========================================
# SEMANTIC INTELLIGENCE TOOLS
# ==========================================

@mcp.tool()
def list_business_metrics(
    category: str | None = None,
) -> dict:
    """
    Discover registered financial business metrics.

    Supported categories:
    - lending
    - portfolio
    - risk

    Omit category to discover all available metrics.

    Returns canonical metric IDs, display names,
    units, categories, and mapped analytics tools.

    Use this tool to discover supported KPIs before
    answering unfamiliar financial questions.
    """
    return discover_metrics(category)


@mcp.tool()
def get_metric_definition(metric_id: str) -> dict:
    """
    Retrieve the authoritative business definition
    of a registered financial metric.

    Returns its formula, unit, synonyms, calculation
    rules, source tables, mapped analytics tool,
    and response key.

    Use the canonical metric ID from the business
    metric registry.

    This tool returns metadata, not financial values.
    """
    return metric_definition(metric_id)


@mcp.tool()
def resolve_business_term(term: str) -> dict:
    """
    Resolve a financial business term to a
    standardized metric.

    Possible statuses:
    - resolved
    - ambiguous
    - not_found
    - invalid_input

    Extract the relevant business term from the
    user's question before calling this tool.

    If ambiguous, present the clarification question
    to the user instead of guessing a metric.

    If resolved, use the returned MCP tool and
    response key to retrieve the financial value.

    This tool resolves terminology; it does not
    execute financial analytics queries.
    """
    return resolve_term(term)


if __name__ == "__main__":
    mcp.run(transport="stdio")
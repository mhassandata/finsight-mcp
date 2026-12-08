from mcp.server import MCPServer

from finsight.status import status
from finsight.lending import lending_summary
from finsight.portfolio import portfolio_summary
from finsight.risk import risk_summary


mcp = MCPServer("FinSight MCP")


@mcp.tool()
def get_server_status() -> dict:
    """Return FinSight MCP server development status."""
    return status()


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
    portfolio (GLP), outstanding balances, average
    outstanding balance, principal recovery rate,
    fee recovery rate, and loan closure rate.

    Currency: PKR. Data source: synthetic.
    """
    return portfolio_summary()


@mcp.tool()
def get_risk_summary() -> dict:
    """
    Return lending portfolio risk and delinquency metrics.

    Includes current loans, overdue loans, delinquency
    rate, average days past due (DPD), risk exposure,
    PAR30, PAR60, PAR90, and DPD bucket distribution.

    PAR thresholds use days past due greater than
    30, 60, and 90 respectively.

    Currency: PKR. Data source: synthetic.
    """
    return risk_summary()


if __name__ == "__main__":
    mcp.run(transport="stdio")
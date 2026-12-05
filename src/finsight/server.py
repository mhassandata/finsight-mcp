from mcp.server import MCPServer

from finsight.status import status
from finsight.lending import lending_summary


mcp = MCPServer("FinSight MCP")


@mcp.tool()
def get_server_status() -> dict:
    """Return development server status."""
    return status()


@mcp.tool()
def get_lending_summary() -> dict:
    """
    Return lending portfolio KPIs in PKR
    as of the latest available snapshot date.

    Includes disbursements, collections,
    outstanding balances, and loan statuses.

    All data is synthetic.
    """
    return lending_summary()


if __name__ == "__main__":
    mcp.run(transport="stdio")
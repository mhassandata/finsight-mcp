from mcp.server import MCPServer
from finsight.status import status

mcp = MCPServer("FinSight MCP")

@mcp.tool()
def get_server_status() -> dict:
    """Return development server status; no financial data is queried."""
    return status()

if __name__ == "__main__":
    mcp.run(transport="stdio")

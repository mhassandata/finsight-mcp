"""End-to-end authenticated STDIO smoke test; no LLM calls."""
import asyncio
from pathlib import Path
import sys

from finsight.identity import AUTH_FAILURE, AuthenticationError
from finsight.security_session import prompt_authenticated_session

EXPECTED_TOOLS = {
    "get_server_status", "get_lending_summary", "get_portfolio_summary",
    "get_risk_summary", "list_business_metrics", "get_metric_definition",
    "resolve_business_term", "get_data_coverage", "resolve_reporting_period",
    "get_period_financial_summary", "get_historical_portfolio", "get_monthly_trends",
}


async def verify_connection():
    session = prompt_authenticated_session()
    principal = session.require_active()
    print("Authentication successful.")
    print("Authenticated user:", principal.username)
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.route_executor import decode_mcp_result

    set_tracing_disabled(True)
    root = Path(__file__).resolve().parents[2]
    async with MCPServerStdio(name="FinSight MCP security smoke test",
                              params=session.stdio_params(root),
                              cache_tools_list=False,
                              client_session_timeout_seconds=30) as server:
        tools = await server.list_tools()
        if {tool.name for tool in tools} != EXPECTED_TOOLS:
            raise RuntimeError("Unexpected tool inventory")
        session.require_active()
        result = decode_mcp_result(await server.call_tool("get_server_status", {}))
        session.require_active()
        if not (result.get("status") == "healthy"
                and result.get("database_connected") is True
                and result.get("read_only") is True
                and result.get("data_source") == "synthetic"):
            raise RuntimeError("Unexpected health or data-source contract")
        print("Authenticated MCP connection successful.")
        print("Discovered tools:", len(tools))
        print("Database health: healthy, read-only, synthetic")
        print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(verify_connection())
        return 0
    except AuthenticationError:
        print(AUTH_FAILURE, file=sys.stderr)
        return 1
    except Exception as error:
        # Do not print parameters or exception text that might include secrets.
        print("Security smoke test failed:", type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

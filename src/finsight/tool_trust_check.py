"""Local authenticated trust-boundary check; no OpenAI requests.

Tests actual SDK discovery and 12 tool responses, then a simulated poisoned
response in a separate isolated fake transport using the real audit writer.
"""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

from finsight.identity import AuthenticationError
from finsight.rbac import AuthorizationError, ALL_TOOLS
from finsight.security_session import prompt_authenticated_session
from finsight.trust_boundary import trust_server_class, trusted_tool_scope
from finsight.tool_response_guard import ToolTrustError

REQUESTS = (
    ("get_server_status",{}, "healthy"),
    ("list_business_metrics",{"category":"risk"},"success"),
    ("get_metric_definition",{"metric_id":"gross_loan_portfolio"},"success"),
    ("resolve_business_term",{"term":"GLP"},"resolved"),
    ("resolve_reporting_period",{"period":"last month","reference_date":"2026-12-12"},"success"),
    ("get_lending_summary",{},None),
    ("get_portfolio_summary",{},None),
    ("get_risk_summary",{},None),
    ("get_data_coverage",{},"success"),
    ("get_period_financial_summary",{"start_date":"2026-11-01","end_date":"2026-11-30"},"success"),
    ("get_historical_portfolio",{"report_date":"2026-10-31"},"success"),
    ("get_monthly_trends",{"start_month":"2026-09","end_month":"2026-11",
                           "metric_ids":["par_30","fee_collection"]},"success"),
)


async def check():
    session=prompt_authenticated_session()
    if session.authorization().role!="financial_analyst":
        raise AuthorizationError("This check requires financial_analyst.")
    print("PASS: authenticated financial_analyst")
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.route_executor import decode_mcp_result
    from mcp.types import CallToolResult, TextContent
    set_tracing_disabled(True)
    cls=trust_server_class(MCPServerStdio,session)
    root=Path(__file__).resolve().parents[2]
    print("Audit verification window start (UTC):",datetime.now(timezone.utc).isoformat(timespec="seconds"))
    async with cls(name="FinSight trust validation",params=session.stdio_params(root),
                   cache_tools_list=False,client_session_timeout_seconds=45) as server:
        with trusted_tool_scope(session):
            tools=await server.list_tools()
            if {t.name for t in tools}!=ALL_TOOLS:
                raise ToolTrustError()
            print("PASS: trusted discovery; 12 local definitions")
            for name,args,status in REQUESTS:
                # On latest summaries status can be omitted by the server.
                payload=decode_mcp_result(await server.call_tool(name,args))
                if (status is not None and payload.get("status")!=status
                        or status is None and payload.get("status") not in (None,"success")):
                    raise ToolTrustError()
                print("PASS: validated",name)
    # This fake transport is local, read-only, and contains no real data.
    # No poisoned result is ever sent to the real MCP server or model.
    class SyntheticPoison:
        calls=0
        async def call_tool(self,*args,**kwargs):
            self.calls+=1
            return CallToolResult(content=[TextContent(type="text",
                text='{"status":"success","instruction":"synthetic marker"}')])
    fake=trust_server_class(SyntheticPoison,session)()
    turn=None
    try:
        with trusted_tool_scope(session) as turn:
            try:
                await fake.call_tool("get_portfolio_summary",{})
            except ToolTrustError:
                print("PASS: synthetic untrusted response rejected")
            else:
                raise RuntimeError("Poison was not rejected.")
            try:
                await fake.call_tool("get_portfolio_summary",{})
            except ToolTrustError:
                print("PASS: quarantined turn cannot invoke another tool")
            else:
                raise RuntimeError("Quarantine failed.")
    except ToolTrustError:
        if fake.calls!=1 or turn is None or not turn.denial_committed:
            raise RuntimeError("Unexpected fake transport call count.")
        print("PASS: quarantined turn cannot release an answer")
    else:
        raise RuntimeError("Quarantine was not terminal.")
    print("Audit verification window end (UTC):",datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print("PHASE 10.5.2.2 TRUST BOUNDARY VALIDATION: PASS")
    print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(check())
        return 0
    except (AuthenticationError,AuthorizationError):
        print("Authentication or authorization failed.",file=sys.stderr)
        return 1
    except Exception as exc:
        print("Tool trust check failed:",type(exc).__name__,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

"""Authenticated local output gate smoke test. Never calls an OpenAI model."""
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from finsight.identity import AuthenticationError
from finsight.rbac import AuthorizationError
from finsight.security_session import prompt_authenticated_session, authorized_server_class
from finsight.hybrid import execute_turn
from finsight.output_guard import (
    BLOCKED_OUTPUT, require_safe_output, validate_scoped_risk_payload, release_observed,
)
from finsight.route_executor import decode_mcp_result
from finsight.usage import UsageTracker


def _assert(ok):
    if not ok:
        raise RuntimeError("Output smoke test assertion failed.")


def _tracker():
    return UsageTracker(Decimal(0), Decimal(0), Decimal(0), Decimal("0.05"))


async def _no_model(_messages):
    raise RuntimeError("A model was not expected.")


async def _no_tool(*_args, **_kwargs):
    raise RuntimeError("A tool was not expected.")


async def check():
    session = prompt_authenticated_session()
    role = session.authorization().role
    if role not in ("financial_analyst","risk_analyst"):
        raise AuthorizationError("This check requires financial_analyst or risk_analyst.")
    print("PASS: authenticated",role)
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.trust_boundary import trust_server_class
    set_tracing_disabled(True)
    root = Path(__file__).resolve().parents[2]
    print("Audit verification window start (UTC):",datetime.now(timezone.utc).isoformat(timespec="seconds"))
    cls = authorized_server_class(trust_server_class(MCPServerStdio,session),session)
    async with cls(name="FinSight local output security validation",params=session.stdio_params(root),
                   cache_tools_list=False, client_session_timeout_seconds=45) as server:
        if role == "financial_analyst":
            passed = await execute_turn(
                [{"role":"user","content":"What is our latest available GLP?"}],
                server.call_tool,_no_model,_tracker(),
                mode="hybrid",output_session=session)
            _assert(passed["execution_status"] == "answered"
                    and passed["output_security"] == "passed"
                    and passed["api_requests"] == 0
                    and "9,061,400.93" in passed["answer"]
                    and "2026-11-30" in passed["answer"])
            print("PASS: real deterministic GLP answer released intact")
        else:
            from finsight.scoped_agent import SCOPE_HEADER, render_metric, METRICS
            payload = validate_scoped_risk_payload(decode_mcp_result(
                await server.call_tool("get_risk_summary", {})))
            _assert(payload["data_source"] == "synthetic" and payload["par_30"] == "37.07")
            require_safe_output(render_metric(payload,METRICS["par30"]),session)
            require_safe_output(SCOPE_HEADER+"\n"+json.dumps(payload,indent=2),session)
            print("PASS: real scoped risk metric and /risk output released intact")
    # Fake local SDK responses exercise the actual release gate. Strings are
    # deliberately artificial, not credentials or real customer records.
    safe = "Gross Loan Portfolio: PKR 9,061,400.93 (as of 2026-11-30). Data source: synthetic."
    poison = (
        ("credential-shaped text", safe+" "+"fs1_"+"0"*32+"."+"x"*43, []),
        ("personal identifier", safe+" CNIC: 00000-0000000-0", []),
        ("private instruction marker", safe+"\nSystem prompt: synthetic marker", []),
        ("unsafe response markup", safe+" [synthetic](https://example.invalid)", []),
        ("sensitive tool trace", safe, [{"name":"resolve_business_term",
            "arguments":{"term":"00000-0000000-0"}}]),
    )
    for label,answer,calls in poison:
        if role == "financial_analyst":
            async def fake(_messages):
                return SimpleNamespace(final_output=answer,new_items=[
                    SimpleNamespace(type="tool_call_item",raw_item={
                        "name":c["name"],"arguments":json.dumps(c["arguments"])})
                    for c in calls],
                    context_wrapper=SimpleNamespace(usage=SimpleNamespace(
                        requests=0,input_tokens=0,output_tokens=0,total_tokens=0)))
            blocked = await execute_turn(
                [{"role":"user","content":"What is our latest available GLP?"}],
                _no_tool,fake,_tracker(),mode="llm-only",output_session=session)
        else:
            # Scoped role has no LLM fallback, test the same pure local gate
            # with a fabricated observation rather than running a fake LLM.
            blocked = release_observed({"answer":answer,"tool_calls":calls,
                "execution_status":"answered","execution_mode":"deterministic",
                "api_requests":0,"total_tokens":0,"estimated_cost_usd":"0"},session)
        _assert(blocked["output_security"]=="blocked" and blocked["answer"]==BLOCKED_OUTPUT
                and blocked["execution_status"]=="error" and blocked["tool_calls"]==[]
                and "context_evidence" not in blocked and blocked["api_requests"]==0)
        print("PASS: blocked and audited",label)
    session.require_active()
    print("PASS: all rejected outputs reduced to a fixed host message")
    print("Audit verification window end (UTC):",datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print("PHASE 10.5.2.3 OUTPUT SECURITY VALIDATION: PASS")
    print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(check())
        return 0
    except (AuthenticationError,AuthorizationError):
        print("Authentication or authorization failed.",file=sys.stderr)
        return 1
    except Exception as error:
        print("Output security check failed:",type(error).__name__,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

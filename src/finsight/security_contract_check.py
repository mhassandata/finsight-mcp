"""Live, local MCP application-contract validation. No OpenAI calls."""
import asyncio
from pathlib import Path
import sys
from datetime import datetime, timezone

from finsight.identity import AuthenticationError
from finsight.rbac import AuthorizationError
from finsight.security_session import prompt_authenticated_session
from finsight.tool_contracts import INVALID_ARGUMENTS

MARKER = "finsight synthetic validation marker"


class CheckError(RuntimeError):
    pass


def _field(value, field, default=None):
    return value.get(field, default) if isinstance(value, dict) else getattr(value, field, default)


def _explicit_invalid(result):
    if not (_field(result, "isError", False) or _field(result, "is_error", False)):
        return False
    texts = [_field(block, "text", "") for block in (_field(result, "content", []) or [])
             if _field(block, "type") == "text"]
    return (any(INVALID_ARGUMENTS in text for text in texts if isinstance(text, str))
            and all(MARKER not in str(text) for text in texts))


async def check():
    session = prompt_authenticated_session()
    if session.authorization().role != "financial_analyst":
        raise CheckError("This smoke test requires a financial_analyst credential.")
    print("PASS: authenticated financial_analyst")
    print("Audit verification window start (UTC):",
          datetime.now(timezone.utc).isoformat(timespec="seconds"))

    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.route_executor import decode_mcp_result
    set_tracing_disabled(True)
    root = Path(__file__).resolve().parents[2]
    async with MCPServerStdio(name="FinSight security contracts",
                              params=session.stdio_params(root),
                              cache_tools_list=False,
                              client_session_timeout_seconds=45) as server:
        valid = decode_mcp_result(await server.call_tool("resolve_business_term", {"term": "GLP"}))
        if (valid.get("status") != "resolved" or
                valid.get("metric", {}).get("metric_id") != "gross_loan_portfolio" or
                "input_term" in valid or "normalized_term" in valid):
            raise CheckError("Valid metric resolution or reflection minimization failed.")
        session.require_active()
        print("PASS: known metric resolves without user-input echoes")

        miss = decode_mcp_result(await server.call_tool("resolve_business_term", {"term": MARKER}))
        if (miss.get("status") != "not_found" or MARKER in str(miss)
                or "input_term" in miss or "normalized_term" in miss):
            raise CheckError("Unknown term reflected input or returned wrong status.")
        session.require_active()
        print("PASS: unknown term returns not_found without reflection")

        for name, args, label in (
            ("resolve_business_term", {"term": "GLP\n" + MARKER}, "control characters"),
            ("resolve_business_term", {"term": "A" * 129}, "oversized term"),
            ("get_historical_portfolio", {"report_date": "2026-11-30; " + MARKER}, "malformed date"),
        ):
            # Valid JSON and correct argument types intentionally reach the
            # application guard instead of failing transport schema parsing.
            result = await server.call_tool(name, args)
            if not _explicit_invalid(result):
                raise CheckError("Expected a fixed invalid-argument tool error: " + label)
            session.require_active()
            print("PASS: rejected " + label)

        after = decode_mcp_result(await server.call_tool("resolve_business_term", {"term": "PAR30"}))
        if after.get("status") != "resolved" or after.get("metric", {}).get("metric_id") != "par_30":
            raise CheckError("Valid tool call did not recover after invalid inputs.")
        session.require_active()
        print("PASS: session remains usable for valid requests")

    print("Audit verification window end (UTC):",
          datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print("PHASE 10.5.1 LIVE MCP CONTRACT VALIDATION: PASS")
    print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(check())
        return 0
    except CheckError as exc:
        print("Contract check failed:", str(exc), file=sys.stderr)
        return 1
    except (AuthenticationError, AuthorizationError):
        print("Authentication or authorization failed.", file=sys.stderr)
        return 1
    except Exception as exc:
        print("Contract check failed:", type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

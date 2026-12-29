"""Live audit integration smoke check; no LLM/paid API requests.

Use a fresh demo_risk credential. Confirm the committed events independently
from the read-only auditor query in scripts/verify_mcp_audit.sql.
"""
import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from decimal import Decimal

from finsight.audit_integration import AUDIT_UNAVAILABLE
from finsight.data_entitlement import resolve_entitlement, require_nano_scope
from finsight.identity import AuthenticationError, AUTH_FAILURE
from finsight.rbac import AuthorizationError, DENIED
from finsight.security_session import CREDENTIAL_ENV, prompt_authenticated_session


class CheckError(RuntimeError):
    pass


def startup_probe(session, root, *, missing=False, outage=False):
    """Isolated child only; do not modify database roles or secrets on disk."""
    params = session.stdio_params(root)
    env = dict(os.environ)
    # Use the same trusted configuration as a local subprocess. Do not pass
    # OpenAI credentials or the analytics-reader passwords to this probe.
    for key in ("OPENAI_API_KEY", "DB_PASSWORD", "DB_NANO_PASSWORD",
                CREDENTIAL_ENV):
        env.pop(key, None)
    env.update(params["env"])
    env.pop("DB_PASSWORD", None)
    env.pop("DB_NANO_PASSWORD", None)
    if missing:
        env.pop(CREDENTIAL_ENV, None)
    if outage:
        # An explicitly empty env value wins over dotenv's default loading.
        env["DB_AUDIT_PASSWORD"] = ""
    result = subprocess.run(
        [params["command"], *params["args"]],
        cwd=params["cwd"], env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=45, text=True, encoding="utf-8", errors="replace",
    )
    if (result.returncode != 1 or result.stdout.strip()
            or AUTH_FAILURE not in result.stderr):
        raise CheckError("Expected denied server startup without protocol output.")
    if (AUDIT_UNAVAILABLE in result.stderr) != outage:
        raise CheckError("Startup audit diagnostic did not match the probe.")
    session.require_active()


async def check():
    start = datetime.now(timezone.utc).isoformat(timespec="seconds")
    session = prompt_authenticated_session()
    principal = session.require_active()
    assignment = session.authorization()
    entitlement = resolve_entitlement(principal, assignment.role, os.environ)
    if assignment.role != "risk_analyst" or not entitlement.scoped:
        raise AuthorizationError(DENIED)
    print("PASS: authenticated risk_analyst (Nano Loan only)")
    print("Audit verification window start (UTC):", start)

    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.route_executor import decode_mcp_result
    from finsight.rls_check import explicit_denial
    set_tracing_disabled(True)
    root = Path(__file__).resolve().parents[2]

    # Use an unfiltered client to verify the actual server boundary.
    async with MCPServerStdio(name="FinSight audit integration check",
                              params=session.stdio_params(root),
                              cache_tools_list=False,
                              client_session_timeout_seconds=45) as server:
        payload = require_nano_scope(decode_mcp_result(
            await server.call_tool("get_risk_summary", {})))
        session.require_active()
        if (payload.get("report_date") != "2026-11-30"
                or Decimal(str(payload.get("gross_loan_portfolio"))) != Decimal("2022554.32")
                or Decimal(str(payload.get("par_30"))) != Decimal("37.07")):
            raise CheckError("Scoped synthetic reference metrics changed.")
        print("PASS: allowed scoped risk result returned")
        denied = await server.call_tool("get_lending_summary", {})
        if not explicit_denial(denied):
            raise CheckError("Expected explicit server-side lending denial.")
        session.require_active()
        print("PASS: unauthorized lending call denied")

    startup_probe(session, root, missing=True)
    print("PASS: missing credential denied before MCP startup")
    startup_probe(session, root, outage=True)
    print("PASS: required audit writer configuration unavailable; valid credential denied")
    print("Audit verification window end (UTC):",
          datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
    print("Live MCP boundary check: PASS")
    print("Persisted event readback: run scripts/verify_mcp_audit.sql as the local administrator")
    print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(check())
        return 0
    except CheckError as err:
        print("MCP audit integration check failed:", str(err), file=sys.stderr)
        return 1
    except (AuthenticationError, AuthorizationError):
        print("Authentication or authorization failed.", file=sys.stderr)
        return 1
    except Exception as err:
        print("MCP audit integration check failed:", type(err).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

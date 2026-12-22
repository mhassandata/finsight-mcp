"""Verify a real scoped PostgreSQL login and authenticated MCP data binding."""
import asyncio
from pathlib import Path
import os
import sys

from finsight.data_entitlement import resolve_entitlement, require_nano_scope
from finsight.database import connect_entitlement
from finsight.identity import AuthenticationError
from finsight.rbac import AuthorizationError, DENIED
from finsight.security_session import prompt_authenticated_session

EXPECTED = {
    "dim_customer": 792, "dim_product": 1, "fact_loans": 1666,
    "fact_repayments": 3464, "fact_loan_snapshot": 95094,
}


class CheckError(RuntimeError):
    pass


def check_direct(entitlement):
    from psycopg.errors import InsufficientPrivilege
    from finsight.risk import RISK_QUERY, DPD_QUERY, serialize_row

    with connect_entitlement(entitlement) as conn:
        row = conn.execute("""
            SELECT current_user AS effective_user, session_user AS login_user,
                   current_setting('transaction_read_only') AS read_only
        """).fetchone()
        if (row["effective_user"], row["login_user"], row["read_only"]) != (
            entitlement.database_role, entitlement.database_role, "on"
        ):
            raise CheckError("Wrong database identity")
        for table, expected in EXPECTED.items():
            observed = conn.execute(f"SELECT count(*) AS n FROM lending.{table}").fetchone()["n"]
            if observed != expected:
                raise CheckError(f"Reference scope count mismatch: {table}")
            print(f"  {table}: {observed:,}")
        try:
            with conn.transaction():
                conn.execute("SET ROLE finsight_reader")
        except InsufficientPrivilege:
            print("PASS: restricted login cannot SET ROLE to full reader")
        else:
            raise CheckError("Restricted login could switch to full reader")
        try:
            with conn.transaction():
                conn.execute("SET LOCAL row_security=off")
                conn.execute("SELECT count(*) FROM lending.fact_loans").fetchone()
        except InsufficientPrivilege:
            print("PASS: restricted login cannot bypass RLS")
        else:
            raise CheckError("Restricted login bypassed RLS")
        summary = conn.execute(RISK_QUERY).fetchone()
        if summary is None:
            raise CheckError("No scoped reference risk data")
        buckets = conn.execute(DPD_QUERY, (summary["report_date"],)).fetchall()
        expected_risk = {"data_source": "synthetic", "currency": "PKR",
                         **serialize_row(summary),
                         "dpd_distribution": [serialize_row(b) for b in buckets]}
    print("PASS: direct scoped PostgreSQL login (not SET ROLE simulation)")
    return expected_risk


def explicit_denial(result):
    def field(obj, key, default=None):
        return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)
    err = field(result, "is_error", False) or field(result, "isError", False)
    return bool(err) and any(
        DENIED.casefold() in str(field(block, "text", "")).casefold()
        for block in (field(result, "content", []) or [])
    )


async def check():
    session = prompt_authenticated_session()
    principal = session.require_active()
    entitlement = resolve_entitlement(principal, session.authorization().role, os.environ)
    if not entitlement.scoped:
        raise AuthorizationError(DENIED)
    print("Authentication successful.")
    print("Authorized data scope: Nano Loan only (product 1)")
    direct = check_direct(entitlement)
    session.require_active()

    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.route_executor import decode_mcp_result
    set_tracing_disabled(True)
    root = Path(__file__).resolve().parents[2]

    # Unfiltered raw client proves denial at the server boundary.
    async with MCPServerStdio(name="FinSight RLS live verification",
                              params=session.stdio_params(root),
                              cache_tools_list=False,
                              client_session_timeout_seconds=30) as server:
        health = require_nano_scope(decode_mcp_result(
            await server.call_tool("get_server_status", {})))
        if (health.get("status") != "healthy" or health.get("read_only") is not True
                or health.get("database_user") != entitlement.database_role):
            raise CheckError("MCP database scope mismatch")
        payload = require_nano_scope(decode_mcp_result(
            await server.call_tool("get_risk_summary", {})))
        if {k: val for k, val in payload.items() if k != "data_scope"} != direct:
            raise CheckError("MCP risk results differ from scoped direct database results")
        session.require_active()
        print("PASS: MCP database identity and exact scoped risk results")
        print("Scoped latest report date:", payload["report_date"])
        print("Scoped GLP (PKR):", payload["gross_loan_portfolio"])
        print("Scoped PAR30 (%):", payload["par_30"])
        result = await server.call_tool("get_lending_summary", {})
        if not explicit_denial(result):
            raise CheckError("Expected explicit RBAC denial")
        session.require_active()
        print("PASS: MCP denies unauthorized lending tool")
    print("PHASE 10.3.2 DIRECT LOGIN / MCP BINDING: PASS")
    print("OpenAI requests: 0")


def main():
    try:
        asyncio.run(check())
        return 0
    except CheckError as error:
        print("RLS binding check failed:", str(error), file=sys.stderr)
        return 1
    except (AuthenticationError, AuthorizationError):
        print("Authentication or authorization failed.", file=sys.stderr)
        return 1
    except Exception as error:
        print("RLS binding check failed:", type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

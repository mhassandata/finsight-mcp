"""Local synthetic smoke check for the application service. No paid calls."""
import argparse
import asyncio
import sys

from finsight.application_service import ApplicationError, login_interactive


def _need(condition):
    if not condition:
        raise ApplicationError("Application smoke assertion failed.")


async def check(expected_role):
    app = login_interactive(allow_paid=False)
    try:
        view = app.view()
        _need(view.role == expected_role and not view.paid_enabled)
        print("PASS: authenticated", view.role)
        health = await app.health()
        _need(health.status == "healthy" and health.latest_snapshot_date == "2026-11-30")
        print("PASS: correct read-only synthetic scope and date")
        if view.role == "financial_analyst":
            glp = await app.submit("What was our GLP in October 2026?")
            _need(glp.status == "answered" and "8,300,321.74" in glp.answer
                  and glp.execution_path == "deterministic"
                  and glp.session.context_state == "verified")
            print("PASS: historical portfolio through authenticated MCP")
            par = await app.submit("And what about PAR30?")
            _need(par.status == "answered" and "7.97%" in par.answer
                  and "2026-10-31" in par.answer and par.execution_path == "deterministic"
                  and par.session.context_state == "verified")
            print("PASS: inherited October reporting period")
        else:
            glp = await app.submit("What is our GLP?")
            _need(glp.status == "answered" and "2,022,554.32" in glp.answer
                  and glp.session.data_scope == "nano_loan" and "Nano Loan only" in glp.answer)
            par = await app.submit("What is our PAR30?")
            _need(par.status == "answered" and "37.07%" in par.answer
                  and par.session.data_scope == "nano_loan")
            print("PASS: scoped GLP and PAR30")
            denied = await app.submit("Show me the GLP for all Products?")
            _need(denied.status == "unsupported" and denied.mcp_attempts == 0
                  and "PKR" not in denied.answer)
            print("PASS: full-product request denied without tool or model call")
        before = app.view().usage
        reset = app.reset()
        _need(reset.memory_turns == 0 and reset.context_state == "empty"
              and reset.usage == before and before.api_requests == 0
              and before.total_tokens == 0 and before.estimated_cost_usd == "0")
        print("PASS: reset clears memory, preserves usage")
        print("OpenAI requests:", before.api_requests)
    finally:
        app.close()
    print("PHASE 11.1 LOCAL APPLICATION SERVICE: PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True, choices=("financial_analyst", "risk_analyst"))
    args = parser.parse_args()
    try:
        asyncio.run(check(args.role))
        return 0
    except Exception:
        print("Application service validation failed. Check local identity, role and synthetic MCP configuration.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Execute conservative route plans against MCP, without making LLM requests.

Only plans created by the conservative local planners are executed. The existing agent can
handle pre-execution fallback; after an MCP error, never silently substitute
a newer date or fabricate a result.
"""
import argparse
import asyncio
from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import re
import sys
from time import perf_counter
from typing import Any, Awaitable, Callable

from finsight.metrics import METRIC_REGISTRY, REGISTRY_VERSION
from finsight.conversation_context import capture_validated_route
from finsight.context_router import plan_context_route
from finsight.router import route_question
from finsight.temporal import resolve_reporting_period

ToolCaller = Callable[[str, dict], Awaitable[Any]]
LATEST_TOOLS = frozenset({
    "get_lending_summary", "get_portfolio_summary", "get_risk_summary",
})
ANALYTICS_TOOLS = LATEST_TOOLS | {
    "get_historical_portfolio", "get_period_financial_summary", "get_monthly_trends",
}
ALLOWED_TOOLS = ANALYTICS_TOOLS | {
    "resolve_business_term", "resolve_reporting_period",
}


class RouteContractError(ValueError):
    """A tool response does not meet the expected versioned FinSight contract."""


def _field(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def decode_mcp_result(result: Any) -> dict:
    """Read a structured result or one unambiguous JSON text block."""
    if _field(result, "isError", False) or _field(result, "is_error", False):
        raise RouteContractError("MCP reported a tool error.")
    structured = _field(result, "structuredContent")
    if structured is None:
        structured = _field(result, "structured_content")
    content = _field(result, "content")
    if structured is not None:
        payload = structured
    elif content is not None:
        if not isinstance(content, list) or len(content) != 1:
            raise RouteContractError("Expected exactly one JSON content block.")
        block = content[0]
        if _field(block, "type") != "text" or not isinstance(_field(block, "text"), str):
            raise RouteContractError("Expected JSON text content.")
        payload = json.loads(_field(block, "text"))
    elif isinstance(result, dict):
        payload = result  # Direct JSON object, useful for adapters and tests.
    else:
        raise RouteContractError("No supported MCP payload was returned.")
    if isinstance(payload, dict) and set(payload) == {"result"}:
        payload = payload["result"]  # Some SDK result schemas wrap return values.
    if not isinstance(payload, dict):
        raise RouteContractError("Expected a JSON object from MCP.")
    return payload


def _date(value) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise RouteContractError("Missing or invalid ISO reporting date.")
    return date.fromisoformat(value)


def _month_range(start_month, end_month):
    current = _date(start_month + "-01")
    end = _date(end_month + "-01")
    while current <= end:
        yield current.isoformat()[:7], current.isoformat(), current.replace(
            day=monthrange(current.year, current.month)[1]).isoformat()
        if current == end:
            break
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)


def _number(value, unit):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise RouteContractError("Invalid scalar metric value.")
    value = Decimal(str(value))
    if not value.is_finite():
        raise RouteContractError("Non-finite metric value.")
    if unit == "loans" and (value < 0 or value != value.to_integral_value()):
        raise RouteContractError("Loan count must be a non-negative integer.")
    return value


def _format(value, unit):
    if value is None:
        return "not defined (null)"
    if unit == "loans":
        return f"{value:,.0f} loans"
    if unit == "PKR":
        return f"PKR {value:,.2f}"
    if unit == "percent":
        return f"{value:,.2f}%"
    if unit == "days":
        return f"{value:,.2f} days"
    raise RouteContractError("Unsupported scalar metric unit.")


def _validate_period(payload, arguments):
    if payload.get("status") != "success" or payload.get("period") != arguments["period"]:
        raise RouteContractError("Period resolution was unsuccessful or mismatched.")
    reference = _date(payload.get("reference_date"))
    if "reference_date" in arguments and reference.isoformat() != arguments["reference_date"]:
        raise RouteContractError("Reference date mismatch.")
    expected = resolve_reporting_period(arguments["period"], reference)
    if (payload.get("start_date"), payload.get("end_date")) != (
        expected.start_date.isoformat(), expected.end_date.isoformat()
    ):
        raise RouteContractError("Resolved period dates do not match the requested period.")


def _validate_semantic(plan, payload):
    if payload.get("registry_version") != REGISTRY_VERSION:
        raise RouteContractError("Live and local registry versions differ.")
    if plan["status"] == "clarification":
        candidates = payload.get("candidates", [])
        wanted = {candidate["metric_id"] for candidate in plan["candidates"]}
        if payload.get("status") != "ambiguous" or (
            {candidate["metric_id"] for candidate in candidates} != wanted
        ):
            raise RouteContractError("Live ambiguity differs from the plan.")
        return
    metric = METRIC_REGISTRY[plan["metric_id"]]
    actual = payload.get("metric", {})
    if payload.get("status") != "resolved" or any(
        actual.get(key) != value for key, value in {
            "metric_id": metric.metric_id, "unit": metric.unit,
            "mcp_tool": metric.mcp_tool, "response_key": metric.response_key,
        }.items()
    ):
        raise RouteContractError("Live metric definition differs from the plan.")
    if actual.get("temporal", {}).get("temporal_scope") != metric.temporal.temporal_scope:
        raise RouteContractError("Live temporal policy differs from the plan.")


def _period_label(arguments):
    if "report_date" in arguments:
        return f"on {arguments['report_date']}"
    if "start_date" in arguments:
        return f"from {arguments['start_date']} through {arguments['end_date']}"
    if "start_month" in arguments:
        return f"for {arguments['start_month']} through {arguments['end_month']}"
    return "for the latest available reporting date"


def _trend_answer(plan, metric, arguments, payload):
    if (payload.get("start_month"), payload.get("end_month")) != (
        arguments["start_month"], arguments["end_month"]
    ):
        raise RouteContractError("Trend response period mismatch.")
    if payload.get("metric_units", {}).get(metric.metric_id) != metric.unit:
        raise RouteContractError("Trend response unit mismatch.")
    rows = payload.get("monthly_results")
    expected = list(_month_range(arguments["start_month"], arguments["end_month"]))
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise RouteContractError("Incomplete monthly data.")
    values = []
    for row, (month, first, last) in zip(rows, expected):
        if (row.get("report_month"), row.get("start_date"), row.get("end_date"),
                row.get("report_date")) != (month, first, last, last):
            raise RouteContractError("Monthly result date mismatch.")
        if metric.metric_id not in row.get("metrics", {}):
            raise RouteContractError("Requested metric is missing from monthly result.")
        values.append(_number(row["metrics"][metric.metric_id], metric.unit))

    first, last = values[0], values[-1]
    scope_label = (
        "monthly totals" if metric.temporal.temporal_scope == "date_range"
        else "cumulative month-end rates" if metric.temporal.temporal_scope == "cumulative_as_of_date"
        else "month-end positions"
    )
    lines = [
        f"**{metric.display_name} ({scope_label})**",
        f"- {expected[0][0]}: {_format(first, metric.unit)}",
        f"- {expected[-1][0]}: {_format(last, metric.unit)}",
    ]
    if first is None or last is None:
        lines.append("Change cannot be calculated because an endpoint is null.")
    else:
        diff = last - first
        if metric.unit == "percent":
            lines.append(f"Change: {diff:+,.2f} percentage points.")
        else:
            change = (
                f"PKR {diff:+,.2f}" if metric.unit == "PKR"
                else f"{diff:+,.0f} loans" if metric.unit == "loans"
                else f"{diff:+,.2f} days"
            )
            lines.append(f"Absolute change: {change}.")
            if first == 0:
                lines.append("Relative growth is undefined because the baseline is zero.")
            else:
                growth = (Decimal(100) * diff / first).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)
                lines.append(f"Relative growth: {growth:+,.2f}%.")
    if len(expected) > 2:
        lines.append("This compares the requested endpoints, not month-over-month growth.")
    lines.append("Data source: synthetic.")
    return "\n".join(lines)


def _validate_unavailable(name, arguments, payload):
    if name == "get_historical_portfolio":
        if payload.get("report_date") != arguments["report_date"]:
            raise RouteContractError("Unavailable snapshot date mismatch.")
    elif name == "get_period_financial_summary":
        requested = payload.get("requested_period", {})
        if any(requested.get(k) != arguments[k] for k in ("start_date", "end_date")):
            raise RouteContractError("Unavailable financial period mismatch.")
    elif name == "get_monthly_trends":
        if "requested_start_month" in payload or "requested_end_month" in payload:
            if (payload.get("requested_start_month"), payload.get("requested_end_month")) != (
                arguments["start_month"], arguments["end_month"]
            ):
                raise RouteContractError("Unavailable trend period mismatch.")
        elif not (isinstance(payload.get("report_month"), str) and
                  arguments["start_month"] <= payload["report_month"] <= arguments["end_month"]):
            raise RouteContractError("Unavailable trend month mismatch.")


def _analytics_answer(plan, name, arguments, payload):
    metric = METRIC_REGISTRY[plan["metric_id"]]
    status = payload.get("status")
    if status in {"data_unavailable", "no_data"}:
        _validate_unavailable(name, arguments, payload)
        return "unavailable", (
            f"{metric.display_name} is unavailable {_period_label(arguments)}. "
            "No other reporting date or zero value was substituted."
        )
    if (name in LATEST_TOOLS and status not in {None, "success"}) or (
        name not in LATEST_TOOLS and status != "success"
    ):
        raise RouteContractError("The analytics tool did not report success.")
    if payload.get("data_source") != "synthetic" or payload.get("currency") != "PKR":
        raise RouteContractError("Expected the configured synthetic PKR dataset.")
    if name == "get_monthly_trends":
        if payload.get("calculation_scope") != "monthly_trends":
            raise RouteContractError("Expected monthly trends calculation scope.")
        return "answered", _trend_answer(plan, metric, arguments, payload)

    if name == "get_period_financial_summary":
        if payload.get("calculation_scope") != "date_range" or (
            payload.get("start_date"), payload.get("end_date")
        ) != (arguments["start_date"], arguments["end_date"]):
            raise RouteContractError("Financial flow response period mismatch.")
        label = f"from {arguments['start_date']} through {arguments['end_date']}"
    else:
        actual = _date(payload.get("report_date")).isoformat()
        if name == "get_historical_portfolio":
            if payload.get("calculation_scope") != "as_of_date" or actual != arguments["report_date"]:
                raise RouteContractError("Historical response date mismatch.")
            if metric.temporal.temporal_scope == "cumulative_as_of_date" and (
                payload.get("recovery_rate_scope") != "cumulative_as_of_date"
            ):
                raise RouteContractError("Historical recovery calculation scope mismatch.")
        cumulative = metric.temporal.temporal_scope == "cumulative_as_of_date" or (
            name in LATEST_TOOLS and metric.temporal.temporal_scope == "date_range"
        )
        label = f"{'cumulative ' if cumulative else ''}as of {actual}"
    key = plan["result_key"]
    if key not in payload:
        raise RouteContractError("Requested metric is missing from the result.")
    value = _number(payload[key], metric.unit)
    return "answered", (
        f"**{metric.display_name}: {_format(value, metric.unit)}** "
        f"({label}). Data source: synthetic."
    )


async def execute_question(
    question: str, call_tool: ToolCaller, *, has_context: bool = False,
    conversation_context=None,
) -> dict:
    """Execute a locally planned, single-metric route; no LLM is invoked."""
    start = perf_counter()
    plan = None
    if has_context and conversation_context is not None:
        plan = plan_context_route(question, conversation_context)
    if plan is None:
        plan = route_question(question, has_context=has_context)
    calls, profile, results = [], [], []
    result = {"route": plan, "tool_calls": calls, "mcp_profile": profile}

    def finish(status, answer):
        # Context metadata is extracted only after existing MCP validation.
        if status in {"answered", "unavailable", "clarification"}:
            evidence = capture_validated_route(plan, calls, results, status)
            if evidence is not None:
                result["context_evidence"] = evidence
        return {**result, "status": status, "answer": answer,
                "latency_seconds": round(perf_counter() - start, 6),
                "api_requests": 0, "input_tokens": 0, "output_tokens": 0,
                "total_tokens": 0, "estimated_cost_usd": "0.00000000"}

    if plan["status"] == "fallback":
        return finish("fallback", None)
    if plan.get("unit") == "distribution":
        # Keep rich distribution formatting in the existing agent.
        return finish("fallback", None)

    try:
        for step in plan["steps"]:
            name = step["name"]
            if name not in ALLOWED_TOOLS:
                raise RouteContractError("Tool is not in the route executor allowlist.")
            arguments = dict(step["arguments"])
            for argument, binding in step.get("arguments_from", {}).items():
                source = results[binding["step_index"]]
                if source.get("status") != "success":
                    raise RouteContractError("A dependency failed.")
                arguments[argument] = source[binding["result_key"]]
            calls.append({"name": name, "arguments": dict(arguments)})
            tool_start = perf_counter()
            entry = {"name": name, "response_bytes": None, "decoded_payload_bytes": None,
                     "status": "transport_error"}
            try:
                raw = await call_tool(name, arguments)
                entry["status"] = "invalid_response"
                payload = decode_mcp_result(raw)
                entry["decoded_payload_bytes"] = len(json.dumps(
                    payload, ensure_ascii=False, default=str).encode("utf-8"))
                entry["status"] = "returned"
            finally:
                entry["latency_seconds"] = round(perf_counter() - tool_start, 6)
                profile.append(entry)
            results.append(payload)

            if name == "resolve_business_term":
                _validate_semantic(plan, payload)
                if plan["status"] == "clarification":
                    return finish("clarification", plan["reason"])
            elif name == "resolve_reporting_period":
                _validate_period(payload, arguments)
            else:
                status, answer = _analytics_answer(plan, name, arguments, payload)
                return finish(status, answer)
        raise RouteContractError("Route did not produce a terminal result.")
    except (RouteContractError, ValueError, InvalidOperation, TypeError,
            KeyError, IndexError, AttributeError, ArithmeticError):
        return finish("error", "The MCP response could not be validated. No financial value was returned.")
    except Exception:
        # Do not expose connection strings, credentials or raw driver exceptions.
        return finish("error", "An MCP call failed. No financial value was returned.")


async def main(questions: list[str]):
    # Import the existing SDK only for the real local MCP smoke test.
    from agents.mcp import MCPServerStdio
    root = Path(__file__).resolve().parents[2]
    from dotenv import load_dotenv
    load_dotenv(root / ".env")
    async with MCPServerStdio(
        name="FinSight Route Executor",
        params={"command": sys.executable, "args": ["-m", "finsight.server"],
                "cwd": str(root)},
        cache_tools_list=True,
        client_session_timeout_seconds=30,
    ) as server:
        for question in questions:
            result = await execute_question(question, server.call_tool)
            print("\nQuestion:", question)
            print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="*", help="Independent questions, each quoted")
    args = parser.parse_args()
    asyncio.run(main(args.question or [
        "What is our latest available GLP?",
        "What was our fee collection last month?",
        "What was our PAR30 in October 2026?",
        "Compare PAR30 between September and November 2026",
        "What is our GLP today?",
        "What is our latest recovery rate?",
        "And what about PAR60?",
    ]))

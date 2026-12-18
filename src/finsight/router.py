"""Offline, conservative MCP route planning.

A plan describes calls to execute later. It never executes tools, retrieves
financial values, claims data coverage, or makes OpenAI requests.
"""
from calendar import monthrange
from datetime import date
import json
import re

from finsight.metrics import METRIC_REGISTRY, REGISTRY_VERSION
from finsight.semantic import resolve_business_term

RELATIVE_PERIODS = frozenset({
    "today", "yesterday", "this month", "last month", "last 7 days",
    "last 30 days", "this quarter", "last quarter", "this year", "last year",
})
MONTHS = {
    name.lower(): i
    for i, name in enumerate(
        ("January", "February", "March", "April", "May", "June",
         "July", "August", "September", "October", "November", "December"),
        1,
    )
}


def _step(name: str, arguments: dict, **metadata) -> dict:
    return {"name": name, "arguments": arguments, **metadata}


def _fallback(reason: str) -> dict:
    return {
        "status": "fallback", "reason": reason, "steps": [],
        "registry_version": REGISTRY_VERSION,
    }


def _date(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Expected YYYY-MM-DD.")
    return date.fromisoformat(value)


def _month(value: str) -> tuple[date, date]:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}", value):
        raise ValueError("Expected YYYY-MM.")
    start = _date(value + "-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])


def plan_route(term: str, scope: str, **parameters) -> dict:
    """Plan tools for one exact registry term and an explicit temporal intent.

    Supported structured scopes:
      latest: no parameters
      as_of: report_date (stock, snapshot metrics, cumulative ratios)
      range: start_date and end_date (flow metrics)
      month: month (YYYY-MM; month-end for snapshot metrics)
      relative: period and optional reference_date (YYYY-MM-DD)
      monthly_comparison: start_month, end_month (YYYY-MM; ascending)

    Relative routes intentionally defer actual date resolution to MCP.
    Unsupported or uncertain requests are handed back to the existing agent.
    """
    if not isinstance(term, str) or not term.strip():
        return _fallback("A non-empty exact business term is required.")
    if not isinstance(scope, str):
        return _fallback("An explicit supported scope is required.")

    required = {
        "latest": set(),
        "as_of": {"report_date"},
        "range": {"start_date", "end_date"},
        "month": {"month"},
        "relative": {"period"},
        "monthly_comparison": {"start_month", "end_month"},
    }
    if scope not in required:
        return _fallback("Unsupported temporal scope.")
    allowed = required[scope] | ({"reference_date"} if scope == "relative" else set())
    if not required[scope] <= parameters.keys() <= allowed:
        return _fallback("Missing or conflicting temporal arguments.")

    semantic = resolve_business_term(term)
    semantic_step = _step("resolve_business_term", {"term": term})
    if semantic["status"] == "ambiguous":
        return {
            "status": "clarification",
            "reason": semantic["clarification_question"],
            "candidates": semantic["candidates"],
            "context_intent": {"scope": scope, "parameters": dict(parameters)},
            "registry_version": REGISTRY_VERSION,
            "steps": [semantic_step],
        }
    if semantic["status"] != "resolved":
        return _fallback("No unambiguous registered metric matches the term.")

    metric = METRIC_REGISTRY[semantic["metric"]["metric_id"]]
    flow = metric.temporal.temporal_scope == "date_range"
    snapshot = metric.temporal.temporal_scope in {
        "as_of_date", "cumulative_as_of_date",
    }
    steps = [semantic_step]
    result_key = metric.metric_id

    try:
        if scope == "latest":
            steps.append(_step(metric.mcp_tool, {}))
            result_key = metric.response_key

        elif scope == "as_of":
            report_date = _date(parameters["report_date"]).isoformat()
            if not snapshot:
                return _fallback("Historical cumulative flow is not an exact-date snapshot metric.")
            steps.append(_step("get_historical_portfolio", {"report_date": report_date}))

        elif scope == "range":
            start = _date(parameters["start_date"])
            end = _date(parameters["end_date"])
            if start > end:
                return _fallback("Start date must not be after end date.")
            if not flow:
                return _fallback("A date range cannot be summed for a snapshot metric.")
            steps.append(_step("get_period_financial_summary", {
                "start_date": start.isoformat(), "end_date": end.isoformat(),
            }))

        elif scope == "month":
            start, end = _month(parameters["month"])
            if flow:
                steps.append(_step("get_period_financial_summary", {
                    "start_date": start.isoformat(), "end_date": end.isoformat(),
                }))
            elif snapshot:
                steps.append(_step("get_historical_portfolio", {
                    "report_date": end.isoformat(),
                }))
            else:
                return _fallback("Unrecognized temporal policy.")

        elif scope == "relative":
            period = parameters["period"]
            if not isinstance(period, str) or period not in RELATIVE_PERIODS:
                return _fallback("Unsupported relative reporting period.")
            args = {"period": period}
            if "reference_date" in parameters:
                args["reference_date"] = _date(parameters["reference_date"]).isoformat()
            steps.append(_step("resolve_reporting_period", args))
            # The executor must use the real, successful MCP period result.
            if flow:
                tool = "get_period_financial_summary"
                keys = {"start_date": "start_date", "end_date": "end_date"}
            elif snapshot:
                tool = "get_historical_portfolio"
                keys = {"report_date": "end_date"}
            else:
                return _fallback("Unrecognized temporal policy.")
            steps.append(_step(tool, {}, arguments_from={
                key: {"step_index": 1, "result_key": source}
                for key, source in keys.items()
            }))

        elif scope == "monthly_comparison":
            start, _ = _month(parameters["start_month"])
            end, _ = _month(parameters["end_month"])
            if start >= end:
                return _fallback("A comparison requires at least two chronological months.")
            if metric.unit == "distribution":
                return _fallback("Monthly trend tools support scalar metrics only.")
            steps.append(_step("get_monthly_trends", {
                "start_month": parameters["start_month"],
                "end_month": parameters["end_month"],
                "metric_ids": [metric.metric_id],
            }))
    except (ValueError, TypeError, OverflowError) as error:
        return _fallback(f"Invalid reporting period: {error}")

    return {
        "status": "planned",
        "registry_version": REGISTRY_VERSION,
        "metric_id": metric.metric_id,
        "unit": metric.unit,
        "scope": scope,
        "context_intent": {"scope": scope, "parameters": dict(parameters)},
        "result_key": result_key,
        "comparison_rule": metric.temporal.comparison_rule,
        "steps": steps,
        "requires_live_results": True,
    }


def _named_date(value: str) -> str:
    """Parse only explicit ISO or English month/day/year dates."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return _date(value).isoformat()
    match = re.fullmatch(r"([a-z]+) (\d{1,2})(?:,)? (\d{4})", value)
    if not match or match[1] not in MONTHS:
        raise ValueError("An explicit calendar date is required.")
    return date(int(match[3]), MONTHS[match[1]], int(match[2])).isoformat()


def route_question(question: str, *, has_context: bool = False) -> dict:
    """Match explicit single-metric English requests, not arbitrary substrings.

    For safety, all conversation-dependent requests use the existing agent.
    """
    if has_context:
        return _fallback("Conversation context requires the existing agent.")
    if not isinstance(question, str) or not question.strip() or len(question) > 400:
        return _fallback("Unsupported question format.")
    q = re.sub(r"\s+", " ", question.strip().lower())
    q = re.sub(r"[?.]$", "", q).strip()
    prefix = r"(?:what (?:is|was|were|are) (?:our |the )?|show (?:our |the )?)"
    named_date = r"(?:[a-z]+ \d{1,2}(?:,)? \d{4}|\d{4}-\d{2}-\d{2})"
    relative = "|".join(map(re.escape, sorted(RELATIVE_PERIODS, key=len, reverse=True)))

    # Reference dates are explicitly supplied by the caller; never invented.
    reference = re.fullmatch(rf"using ({named_date}) as (?:the |a )?reference date, (.+)", q)
    if reference:
        try:
            ref_date = _named_date(reference[1])
        except ValueError:
            return _fallback("Invalid explicit reference date.")
        match = re.fullmatch(prefix + rf"(.+?) ({relative})", reference[2])
        if match:
            return plan_route(match[1], "relative", period=match[2], reference_date=ref_date)
        return _fallback("Explicit reference date needs a supported relative period.")

    match = re.fullmatch(prefix + r"latest( available| cumulative)? (.+)", q)
    if match:
        plan = plan_route(match[2], "latest")
        if (match[1] == " cumulative" and plan["status"] == "planned" and
                METRIC_REGISTRY[plan["metric_id"]].temporal.current_scope
                != "cumulative_to_latest_snapshot"):
            return _fallback("A cumulative request cannot be answered with a stock metric.")
        return plan
    match = re.fullmatch(prefix + rf"(.+) as of ({named_date})", q)
    if match:
        try:
            return plan_route(match[1], "as_of", report_date=_named_date(match[2]))
        except ValueError:
            return _fallback("Invalid explicit reporting date.")

    # Metric term or an exact request for the number of issued loans.
    # The latter maps to the registry's total_loans flow metric.
    loan_prefix = r"how many loans (?:were|are) (?:disbursed|issued)"
    if re.match(loan_prefix + r" from ", q):
        q = re.sub(r"^" + loan_prefix + r" from ", "show total loans from ", q, count=1)
    match = re.fullmatch(prefix + rf"(.+) from ({named_date}) to ({named_date})", q)
    if match:
        try:
            return plan_route(match[1], "range", start_date=_named_date(match[2]),
                              end_date=_named_date(match[3]))
        except ValueError:
            return _fallback("Invalid date range.")
    # Explicit shared year: e.g. "from April 1 to May 31, 2025".
    match = re.fullmatch(prefix + r"(.+) from ([a-z]+ \d{1,2}) to ([a-z]+ \d{1,2})(?:,)? (\d{4})", q)
    if match:
        try:
            return plan_route(match[1], "range",
                              start_date=_named_date(f"{match[2]} {match[4]}"),
                              end_date=_named_date(f"{match[3]} {match[4]}"))
        except ValueError:
            return _fallback("Invalid date range.")

    match = re.fullmatch(prefix + r"(.+) in ([a-z]+) (\d{4})", q)
    if match and match[2] in MONTHS:
        return plan_route(match[1], "month", month=f"{match[3]}-{MONTHS[match[2]]:02d}")
    match = re.fullmatch(prefix + r"(.+) in (\d{4}-\d{2})", q)
    if match:
        return plan_route(match[1], "month", month=match[2])
    match = re.fullmatch(prefix + rf"(.+?) ({relative})", q)
    if match:
        return plan_route(match[1], "relative", period=match[2])

    # The only accepted comparison format clause requests the two endpoint
    # values and their percentage-point delta. Reject it for non-rate metrics.
    point_clause = False
    clause = re.fullmatch(r"(compare .+)\. include both values and the percentage[ -]point change", q)
    if clause:
        q = clause[1]
        point_clause = True

    def comparison(term, first, last):
        plan = plan_route(term, "monthly_comparison", start_month=first, end_month=last)
        if point_clause and plan["status"] == "planned" and plan["unit"] != "percent":
            return _fallback("Percentage-point changes require a percentage metric.")
        return plan

    match = re.fullmatch(r"compare (.+) between (\d{4}-\d{2}) and (\d{4}-\d{2})", q)
    if match:
        return comparison(match[1], match[2], match[3])
    match = re.fullmatch(r"compare (.+) between ([a-z]+) and ([a-z]+) (\d{4})", q)
    if match and match[2] in MONTHS and match[3] in MONTHS:
        return comparison(match[1], f"{match[4]}-{MONTHS[match[2]]:02d}",
                          f"{match[4]}-{MONTHS[match[3]]:02d}")
    match = re.fullmatch(r"compare (.+) between ([a-z]+) (\d{4}) and ([a-z]+) (\d{4})", q)
    if match and match[2] in MONTHS and match[4] in MONTHS:
        return comparison(match[1], f"{match[3]}-{MONTHS[match[2]]:02d}",
                          f"{match[5]}-{MONTHS[match[4]]:02d}")
    return _fallback("Request needs contextual or more flexible interpretation.")


if __name__ == "__main__":
    examples = [
        "What is our latest available GLP?",
        "What was our fee collection last month?",
        "What was our PAR60 in September 2026?",
        "Compare PAR90 between 2026-09 and 2026-11",
        "What is our GLP today?",
        "What is our latest recovery rate?",
        "Explain why GLP changed and forecast next month.",
    ]
    for question in examples:
        print(question)
        print(json.dumps(route_question(question), indent=2))

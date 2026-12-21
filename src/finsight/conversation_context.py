"""Session-local, validated context based on validated deterministic MCP evidence.

No amounts, financial answers, prompts, credentials, database rows, or raw
tool responses are stored. Only validated evidence can be used by the conservative follow-up planner.
"""
from collections import Counter
from copy import deepcopy
from datetime import date
import json
import re

from finsight.metrics import METRIC_REGISTRY, REGISTRY_VERSION
from finsight.temporal import resolve_reporting_period

CONTEXT_SCHEMA_VERSION = "1.0.0"
RELATIVE_PERIODS = frozenset({
    "today", "yesterday", "this month", "last month", "last 7 days",
    "last 30 days", "this quarter", "last quarter", "this year", "last year",
})
LATEST_TOOLS = frozenset({"get_lending_summary", "get_portfolio_summary", "get_risk_summary"})
ANALYTICS_TOOLS = LATEST_TOOLS | {
    "get_historical_portfolio", "get_period_financial_summary", "get_monthly_trends",
}
VALIDATED_RESULTS = frozenset({"answered", "unavailable", "clarification"})
STATE_BY_STATUS = {
    "answered": "verified",
    "unavailable": "unavailable",
    "clarification": "clarification_pending",
}


def _iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Expected ISO date")
    return date.fromisoformat(value).isoformat()


def _iso_month(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("Expected ISO month")
    _iso_date(value + "-01")
    return value


def _period(scope, parameters, *, resolved=False):
    """Whitelist canonical temporal metadata; reject extra/untrusted fields."""
    if not isinstance(scope, str) or not isinstance(parameters, dict):
        raise ValueError("Invalid temporal scope")
    fields = {
        "latest": set(),
        "as_of": {"report_date"},
        "range": {"start_date", "end_date"},
        "month": {"month"},
        "relative": {"period"},
        "monthly_comparison": {"start_month", "end_month"},
    }
    if scope not in fields or (resolved and scope in {"month", "relative"}):
        raise ValueError("Unknown temporal scope")
    optional = {"reference_date"} if scope == "relative" else set()
    if resolved and scope == "latest":
        optional = {"report_date"}
    if not fields[scope] <= set(parameters) <= fields[scope] | optional:
        raise ValueError("Invalid temporal parameters")
    clean = {}
    for key, value in parameters.items():
        if key == "period":
            if not isinstance(value, str) or value not in RELATIVE_PERIODS:
                raise ValueError("Invalid relative period")
            clean[key] = value
        elif key in {"month", "start_month", "end_month"}:
            clean[key] = _iso_month(value)
        else:
            clean[key] = _iso_date(value)
    if scope == "range" and clean["start_date"] > clean["end_date"]:
        raise ValueError("Reversed date range")
    if scope == "monthly_comparison" and clean["start_month"] >= clean["end_month"]:
        raise ValueError("Invalid comparison range")
    return {"scope": scope, "parameters": clean}


def _resolution(payload):
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise ValueError("Relative period not validated")
    period = payload["period"]
    reference = _iso_date(payload["reference_date"])
    start, end = _iso_date(payload["start_date"]), _iso_date(payload["end_date"])
    if period not in RELATIVE_PERIODS:
        raise ValueError("Unsupported relative period")
    expected = resolve_reporting_period(period, date.fromisoformat(reference))
    if (start, end) != (expected.start_date.isoformat(), expected.end_date.isoformat()):
        raise ValueError("Relative period dates mismatch")
    return {"period": period, "reference_date": reference, "start_date": start, "end_date": end}


def _metric_id(value):
    if not isinstance(value, str) or value not in METRIC_REGISTRY:
        raise ValueError("Unregistered metric")
    return value


def _clean_evidence(evidence):
    """Validate and rebuild the safe JSON schema; never copy arbitrary fields."""
    if not isinstance(evidence, dict) or evidence.get("registry_version") != REGISTRY_VERSION:
        raise ValueError("Invalid evidence or registry version")
    status = evidence["execution_status"]
    if status not in VALIDATED_RESULTS:
        raise ValueError("Invalid validated result status")
    requested = evidence["requested"]
    req = _period(requested["scope"], requested["parameters"])
    tools = evidence["evidence_tools"]
    if not isinstance(tools, (list, tuple)) or not tools or tools[0] != "resolve_business_term":
        raise ValueError("Missing semantic provenance")
    if any(not isinstance(t, str) or t not in ANALYTICS_TOOLS | {
            "resolve_business_term", "resolve_reporting_period"} for t in tools):
        raise ValueError("Unrecognized provenance")
    candidates = evidence.get("candidate_metric_ids", [])
    metric_id = evidence.get("metric_id")
    resolved = evidence.get("resolved")
    relative = evidence.get("relative_resolution")
    if not isinstance(candidates, (list, tuple)):
        raise ValueError("Invalid candidate list")

    if status == "clarification":
        if (metric_id is not None or resolved is not None or relative is not None
                or list(tools) != ["resolve_business_term"]):
            raise ValueError("Clarification cannot establish an analytics result")
        candidates = sorted({_metric_id(m) for m in candidates})
        if len(candidates) < 2:
            raise ValueError("Clarification requires at least two candidates")
        clean_resolved = clean_relative = None
    else:
        metric_id = _metric_id(metric_id)
        if candidates or not isinstance(resolved, dict):
            raise ValueError("Resolved metric requires a resolved scope")
        clean_resolved = _period(resolved["scope"], resolved["parameters"], resolved=True)
        scope, values = clean_resolved["scope"], clean_resolved["parameters"]
        terminal = tools[-1]
        metric = METRIC_REGISTRY[metric_id]
        expected_terminal = {
            "latest": metric.mcp_tool,
            "as_of": "get_historical_portfolio",
            "range": "get_period_financial_summary",
            "monthly_comparison": "get_monthly_trends",
        }[scope]
        if terminal != expected_terminal:
            raise ValueError("Resolved scope / tool mismatch")
        if scope == "latest" and status == "answered" and "report_date" not in values:
            raise ValueError("Latest result lacks a reporting date")
        if scope == "latest" and status == "unavailable" and values:
            raise ValueError("Unavailable latest data cannot establish a date")
        flow = metric.temporal.temporal_scope == "date_range"
        requested_scope = req["scope"]
        rp = req["parameters"]
        clean_relative = None
        expected_tools = ["resolve_business_term"]
        if requested_scope == "relative":
            if not isinstance(relative, dict):
                raise ValueError("Relative intent lacks validated resolver evidence")
            clean_relative = _resolution({"status": "success", **relative})
            if clean_relative["period"] != rp["period"] or (
                    "reference_date" in rp and rp["reference_date"] != clean_relative["reference_date"]):
                raise ValueError("Relative reference or period mismatch")
            expected_tools.append("resolve_reporting_period")
            if flow:
                expect = _period("range", {k: clean_relative[k] for k in ("start_date", "end_date")})
            else:
                expect = _period("as_of", {"report_date": clean_relative["end_date"]})
        elif relative is not None:
            raise ValueError("Unexpected relative evidence")
        elif requested_scope == "month":
            from calendar import monthrange
            first = date.fromisoformat(rp["month"] + "-01")
            last = first.replace(day=monthrange(first.year, first.month)[1])
            expect = (_period("range", {"start_date": first.isoformat(), "end_date": last.isoformat()})
                      if flow else _period("as_of", {"report_date": last.isoformat()}))
        elif requested_scope == "latest":
            expect = clean_resolved if scope == "latest" else req
        else:
            expect = req
        if expect != clean_resolved or (scope == "range" and not flow) or (scope == "as_of" and flow):
            raise ValueError("Requested and executed scopes do not match")
        if list(tools) != expected_tools + [expected_terminal]:
            raise ValueError("Unexpected tool sequence")
        candidates = []

    return {
        "registry_version": REGISTRY_VERSION,
        "execution_status": status,
        "metric_id": metric_id,
        "candidate_metric_ids": candidates,
        "requested": req,
        "resolved": clean_resolved,
        "relative_resolution": clean_relative,
        "evidence_tools": list(tools),
        "data_available": True if status == "answered" else False if status == "unavailable" else None,
    }


def capture_validated_route(plan, calls, results, status):
    """Called only after the existing executor validates actual MCP results.

    Failure to build optional context never changes financial outputs. In
    particular, context cannot be made from an LLM answer or an unexecuted plan.
    Only whitelisted identifiers, dates and tool names leave this function.
    """
    try:
        if status not in VALIDATED_RESULTS or plan["registry_version"] != REGISTRY_VERSION:
            return None
        if len(calls) != len(results) or len(calls) != len(plan["steps"]):
            return None
        names = [call["name"] for call in calls]
        if names != [step["name"] for step in plan["steps"]]:
            return None
        evidence = {
            "registry_version": REGISTRY_VERSION, "execution_status": status,
            "requested": plan["context_intent"], "metric_id": None,
            "candidate_metric_ids": [], "resolved": None, "relative_resolution": None,
            "evidence_tools": names,
        }
        if status == "clarification":
            if plan["status"] != "clarification" or results[0]["status"] != "ambiguous":
                return None
            evidence["candidate_metric_ids"] = [c["metric_id"] for c in results[0]["candidates"]]
            if set(evidence["candidate_metric_ids"]) != {c["metric_id"] for c in plan["candidates"]}:
                return None
        else:
            if plan["status"] != "planned" or results[0]["status"] != "resolved":
                return None
            evidence["metric_id"] = plan["metric_id"]
            if results[0]["metric"]["metric_id"] != evidence["metric_id"]:
                return None
            name, args, payload = names[-1], calls[-1]["arguments"], results[-1]
            if name in LATEST_TOOLS:
                fields = {"report_date": payload["report_date"]} if status == "answered" else {}
                scope = "latest"
            elif name == "get_historical_portfolio":
                scope, fields = "as_of", {"report_date": args["report_date"]}
            elif name == "get_period_financial_summary":
                scope, fields = "range", {k: args[k] for k in ("start_date", "end_date")}
            elif name == "get_monthly_trends":
                scope, fields = "monthly_comparison", {k: args[k] for k in ("start_month", "end_month")}
            else:
                return None
            evidence["resolved"] = {"scope": scope, "parameters": fields}
            if "resolve_reporting_period" in names:
                evidence["relative_resolution"] = _resolution(results[names.index("resolve_reporting_period")])
        return _clean_evidence(evidence)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return None


class ConversationContext:
    """One in-memory context per CLI session or evaluation conversation ID.

    Context tracking deliberately invalidates prior trusted context after LLM-only,
    fallback or error turns. It does not attempt to infer intent from free text.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self._turn = 0
        self._state = "empty"
        self._source = None
        self._evidence = None

    def snapshot(self):
        return {
            "schema_version": CONTEXT_SCHEMA_VERSION,
            "registry_version": REGISTRY_VERSION,
            "turn": self._turn,
            "state": self._state,
            "source": self._source,
            "evidence": deepcopy(self._evidence),
        }

    def routing_evidence(self):
        """Only the immediate validated result can supply routing evidence."""
        if self._turn < 1 or self._state not in {"verified", "unavailable"}:
            return None
        if self._source != "validated_deterministic_mcp":
            return None
        try:
            evidence = _clean_evidence(self._evidence)
            if STATE_BY_STATUS[evidence["execution_status"]] != self._state:
                return None
            return self._turn, evidence
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return None

    def clarification_evidence(self):
        """Return only a live-validated immediate pending ambiguity, not an answer."""
        if (self._turn < 1 or self._state != "clarification_pending" or
                self._source != "validated_deterministic_mcp"):
            return None
        try:
            evidence = _clean_evidence(self._evidence)
            if evidence["execution_status"] != "clarification":
                return None
            return self._turn, evidence
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return None

    def mark_error(self):
        self._turn += 1
        self._state, self._source, self._evidence = "error", "execution_error", None
        return self.snapshot()

    def observe(self, observed):
        if not isinstance(observed, dict):
            return self.mark_error()
        if observed.get("execution_status") == "error":
            return self.mark_error()
        self._turn += 1
        self._state, self._source, self._evidence = "unverified", "unverified_execution", None
        if observed.get("execution_mode") != "deterministic":
            return self.snapshot()
        try:
            evidence = _clean_evidence(observed.get("context_evidence"))
            if evidence["execution_status"] != observed["execution_status"]:
                raise ValueError("Execution status mismatch")
            if evidence["metric_id"] != observed.get("route_metric_id"):
                raise ValueError("Metric mismatch")
            if evidence["metric_id"] is not None and evidence["requested"]["scope"] != observed.get("route_scope"):
                raise ValueError("Requested scope mismatch")
            if [c["name"] for c in observed["tool_calls"]] != evidence["evidence_tools"]:
                raise ValueError("Tool provenance mismatch")
            self._state = STATE_BY_STATUS[evidence["execution_status"]]
            self._source = "validated_deterministic_mcp"
            self._evidence = evidence
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            pass
        return self.snapshot()


def summarize_context(rows, *, context_routing=False):
    states = Counter(row["conversation_context"]["state"] for row in rows
                     if isinstance(row.get("conversation_context"), dict))
    return {"observed_turns": sum(states.values()), "states": dict(sorted(states.items())),
            "mode": "context_aware" if context_routing else "shadow_only",
            "schema_version": CONTEXT_SCHEMA_VERSION}


def demo():
    print(json.dumps(ConversationContext().snapshot(), indent=2))
    print("Structured context is populated by validated deterministic MCP execution; no API or DB calls made.")


if __name__ == "__main__":
    demo()

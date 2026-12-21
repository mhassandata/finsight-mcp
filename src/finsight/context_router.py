"""Strict, local follow-up planning from the immediately preceding validated turn.

The registry and existing MCP executor remain the authority. This module
does not query data, reuse old values, or interpret free-form history.
A pending clarification can be resolved only by an explicit candidate selection.
"""
from calendar import monthrange
from datetime import date
import re

from finsight.conversation_context import ConversationContext
from finsight.ambiguity_resolution import plan_pending_clarification
from finsight.metrics import METRIC_REGISTRY
from finsight.router import plan_route, route_question
from finsight.semantic import resolve_business_term


def _annotate(plan, kind, turn):
    if plan["status"] != "planned" or plan.get("unit") == "distribution":
        return None
    return {**plan, "context_route": kind, "context_parent_turn": turn}


def _whole_month(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (first.day == 1 and first.year == last.year and first.month == last.month
            and last.day == monthrange(last.year, last.month)[1]):
        return first.isoformat()[:7]
    return None


def _previous_month(month):
    first = date.fromisoformat(month + "-01")
    if first.month == 1:
        return date(first.year - 1, 12, 1).isoformat()[:7]
    return first.replace(month=first.month - 1).isoformat()[:7]


def _comparison_month(evidence):
    """Only compare a known complete reporting month, never a partial range."""
    scope = evidence["resolved"]["scope"]
    params = evidence["resolved"]["parameters"]
    if scope == "range":
        return _whole_month(params["start_date"], params["end_date"])
    if scope != "as_of":
        return None
    if evidence["requested"]["scope"] == "month":
        return evidence["requested"]["parameters"]["month"]
    relative = evidence["relative_resolution"]
    if relative:
        return _whole_month(relative["start_date"], relative["end_date"])
    return None


def plan_context_route(question, context):
    """Return a normal validated plan or None; caller then uses original fallback.

    Context must be the session-owned object, not a dict from the LLM/user.
    Explicit requests can override a previous verified or unavailable period.
    Other inheritance requires a verified predecessor and compatible semantics.
    """
    if not isinstance(context, ConversationContext):
        return None
    if not isinstance(question, str) or not question.strip() or len(question) > 400:
        return None
    # Pending ambiguity is a separate path; never inherit guessed metrics.
    if context.clarification_evidence() is not None:
        return plan_pending_clarification(question, context)
    validated = context.routing_evidence()
    if validated is None:
        return None
    turn, evidence = validated
    status = evidence["execution_status"]
    q = re.sub(r"\s+", " ", question.strip().lower())
    q = re.sub(r"[?.]$", "", q).strip()
    try:
        # A fully self-contained explicit question does not inherit the date
        # or metric. Implicit relative expressions are left to the existing
        # agent rather than silently changing a prior reference-date anchor.
        direct = route_question(question)
        if direct["status"] == "planned":
            if (direct["scope"] != "relative" or
                    "reference_date" in direct["context_intent"]["parameters"]):
                return _annotate(direct, "explicit_followup", turn)
            return None
        if direct["status"] == "clarification":
            # A fully specified new ambiguous question can start a new pending
            # clarification in a verified conversation, without looking up
            # financial values or inheriting an old date. All options must
            # support the stated period; relative dates need explicit anchors.
            request = direct["context_intent"]
            scope, params = request["scope"], request["parameters"]
            if scope == "relative" and "reference_date" not in params:
                return None
            if all(plan_route(c["metric_id"], scope, **params)["status"] == "planned"
                   for c in direct["candidates"]):
                return {**direct, "context_route": "explicit_clarification",
                        "context_parent_turn": turn}
            return None

        # Explicit alternative after an unavailable result only. The user
        # must name the same registered metric and explicitly request latest.
        alternative = re.fullmatch(r"what (?:is|was) (?:our |the )?latest(?: available)? (.+) instead", q)
        if alternative and status == "unavailable":
            plan = plan_route(alternative[1], "latest")
            if plan.get("metric_id") == evidence["metric_id"]:
                return _annotate(plan, "explicit_latest_after_unavailable", turn)
            return None

        # Do not infer any metric or period after an unavailable result.
        if status != "answered":
            return None

        if q in {"compare it with the previous month", "compare it to the previous month",
                 "compare with the previous month"}:
            month = _comparison_month(evidence)
            if month is None:
                return None
            plan = plan_route(evidence["metric_id"], "monthly_comparison",
                              start_month=_previous_month(month), end_month=month)
            return _annotate(plan, "previous_month_comparison", turn)

        match = re.fullmatch(r"(?:(?:and )?what about|and) (.{1,120})", q)
        if not match:
            return None
        semantic = resolve_business_term(match[1])
        if semantic.get("status") != "resolved":
            return None
        next_metric = METRIC_REGISTRY[semantic["metric"]["metric_id"]]
        previous = METRIC_REGISTRY[evidence["metric_id"]]
        previous_flow = previous.temporal.temporal_scope == "date_range"
        next_flow = next_metric.temporal.temporal_scope == "date_range"
        # Do not convert a stock date into a transaction interval or vice versa.
        if previous_flow != next_flow or next_metric.unit == "distribution":
            return None
        scope = evidence["resolved"]["scope"]
        params = evidence["resolved"]["parameters"]
        if scope == "range" and next_flow:
            plan = plan_route(next_metric.metric_id, "range", **params)
        elif scope in {"as_of", "latest"} and not next_flow and "report_date" in params:
            # Pin even a latest snapshot to the actual validated report date.
            plan = plan_route(next_metric.metric_id, "as_of", report_date=params["report_date"])
        else:
            # No silent reuse of multi-month comparisons or cumulative flows.
            return None
        return _annotate(plan, "inherited_reporting_period", turn)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None

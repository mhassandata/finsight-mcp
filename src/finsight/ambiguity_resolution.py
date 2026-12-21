"""Resolve an explicit selection from the immediately preceding validated ambiguity.

No inference from LLM text, fuzzy lookup, ordinal position, value matching, or
new temporal arguments. The selected canonical metric is re-resolved live by
the normal executor; no cached financial values are reused.
"""
import re
from types import MappingProxyType

from finsight.conversation_context import ConversationContext
from finsight.metrics import METRIC_REGISTRY
from finsight.router import plan_route
from finsight.semantic import resolve_business_term

# Short labels are a curated capability of this specific ambiguity pair.
# They are not global synonyms, and they cannot select a metric in another
# candidate set. New ambiguity families must explicitly declare safe labels.
RECOVERY_CANDIDATES = frozenset({"principal_recovery_rate", "fee_recovery_rate"})
RECOVERY_SHORT_LABELS = MappingProxyType({
    "principal": "principal_recovery_rate",
    "fee": "fee_recovery_rate",
    "fees": "fee_recovery_rate",
})


def _selection_text(question):
    """Accept one exact label with small, explicitly allowed polite wrappers."""
    if not isinstance(question, str) or not question.strip() or len(question) > 160:
        return None
    # Reject multi-line messages and uncertain question-mark endings.
    if "\n" in question or "\r" in question:
        return None
    q = re.sub(r"[ \t]+", " ", question.strip().casefold())
    if q.endswith((".", "!")):
        q = q[:-1].strip()
    q = re.sub(r",? please$", "", q).strip()
    q = re.sub(r"^please,? ", "", q)
    q = re.sub(r"^(?:i mean|select|choose|use) ", "", q)
    q = re.sub(r"^the ", "", q).strip()
    if not re.fullmatch(r"[a-z][a-z0-9_ -]{0,99}", q):
        return None
    return q


def plan_pending_clarification(question, context):
    """Produce a standard single-metric route, or None for existing fallback."""
    if not isinstance(context, ConversationContext):
        return None
    pending = context.clarification_evidence()
    if pending is None:
        return None
    label = _selection_text(question)
    if label is None:
        return None
    turn, evidence = pending
    try:
        candidates = frozenset(evidence["candidate_metric_ids"])
        if len(candidates) < 2 or not candidates <= METRIC_REGISTRY.keys():
            return None
        # Use explicit global glossary resolution first. A globally resolved
        # noncandidate is never allowed to override the pending question.
        semantic = resolve_business_term(label)
        if semantic["status"] == "resolved":
            metric_id = semantic["metric"]["metric_id"]
        elif semantic["status"] == "not_found" and candidates == RECOVERY_CANDIDATES:
            metric_id = RECOVERY_SHORT_LABELS.get(label)
        else:
            return None
        if metric_id not in candidates:
            return None
        requested = evidence["requested"]
        scope, parameters = requested["scope"], dict(requested["parameters"])
        # Clarification stores requested intent, not a resolved clock anchor.
        # Implicit relative dates may have changed while the user was deciding.
        if scope == "relative" and "reference_date" not in parameters:
            return None
        plan = plan_route(metric_id, scope, **parameters)
        if (plan["status"] != "planned" or plan.get("metric_id") != metric_id or
                plan.get("unit") == "distribution"):
            return None
        return {**plan, "context_route": "clarification_selection",
                "context_parent_turn": turn}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None

import json
import re
import unicodedata

from types import MappingProxyType

from finsight.metrics import (
    METRIC_REGISTRY,
    REGISTRY_VERSION,
    get_metric_definition,
)


# ==========================================
# TEXT NORMALIZATION
# ==========================================

def normalize_text(text: str) -> str:
    """Normalize business terminology for consistent matching."""

    text = unicodedata.normalize("NFKC", text)
    text = text.casefold().strip()

    # Normalize punctuation and underscores
    text = re.sub(r"[\W_]+", " ", text)

    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()

    return text


# ==========================================
# BUSINESS GLOSSARY
# ==========================================

def build_business_glossary() -> dict:
    """Build terminology index from the central metric registry."""

    glossary = {}

    for metric_id, metric in METRIC_REGISTRY.items():

        terms = (
            metric_id,
            metric.display_name,
            *metric.synonyms,
        )

        for term in terms:

            normalized = normalize_text(term)

            if normalized:
                glossary.setdefault(
                    normalized, set()
                ).add(metric_id)

    return {
        term: tuple(sorted(metric_ids))
        for term, metric_ids in glossary.items()
    }


BUSINESS_GLOSSARY = MappingProxyType(
    build_business_glossary()
)


# ==========================================
# RESULT BUILDERS
# ==========================================

def build_candidate(metric_id: str) -> dict:
    """Return a concise candidate metric description."""

    metric = METRIC_REGISTRY[metric_id]

    return {
        "metric_id": metric.metric_id,
        "display_name": metric.display_name,
        "category": metric.category,
        "definition": metric.definition,
        "unit": metric.unit,
        "mcp_tool": metric.mcp_tool,
        "response_key": metric.response_key,
    }


def build_resolved_result(
    original_term: str,
    normalized_term: str,
    metric_id: str,
    match_type: str,
) -> dict:
    """Build the response for a unique metric match."""

    return {
        "status": "resolved",
        "registry_version": REGISTRY_VERSION,
        "input_term": original_term,
        "normalized_term": normalized_term,
        "match_type": match_type,
        "metric": get_metric_definition(metric_id),
    }


def build_ambiguous_result(
    original_term: str,
    normalized_term: str,
    metric_ids: tuple[str, ...],
) -> dict:
    """Build a response requiring business clarification."""

    candidates = [
        build_candidate(metric_id)
        for metric_id in metric_ids
    ]

    names = [
        candidate["display_name"]
        for candidate in candidates
    ]

    if len(names) == 2:
        question = (
            f"Do you mean {names[0]} or {names[1]}?"
        )
    else:
        question = (
            "Which metric do you mean: "
            + ", ".join(names)
            + "?"
        )

    return {
        "status": "ambiguous",
        "registry_version": REGISTRY_VERSION,
        "input_term": original_term,
        "normalized_term": normalized_term,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "requires_clarification": True,
        "clarification_question": question,
    }


# ==========================================
# BUSINESS TERM RESOLUTION
# ==========================================

def resolve_business_term(term: str) -> dict:
    """
    Resolve a business term to a registered financial metric.

    Possible statuses:
        resolved
        ambiguous
        not_found
        invalid_input
    """

    if not isinstance(term, str) or not term.strip():
        return {
            "status": "invalid_input",
            "message": "A non-empty business term is required.",
        }

    normalized = normalize_text(term)

    if not normalized:
        return {
            "status": "invalid_input",
            "message": "No valid business terminology found.",
        }

    # 1. Exact canonical metric ID match
    canonical_id = term.strip().casefold()

    if canonical_id in METRIC_REGISTRY:
        return build_resolved_result(
            term,
            normalized,
            canonical_id,
            "metric_id",
        )

    # 2. Exact glossary match
    matched_ids = BUSINESS_GLOSSARY.get(
        normalized, ()
    )

    if len(matched_ids) == 1:
        return build_resolved_result(
            term,
            normalized,
            matched_ids[0],
            "glossary",
        )

    if len(matched_ids) > 1:
        return build_ambiguous_result(
            term,
            normalized,
            matched_ids,
        )

    # 3. Unsupported business terminology
    return {
        "status": "not_found",
        "registry_version": REGISTRY_VERSION,
        "input_term": term,
        "normalized_term": normalized,
        "message": (
            "No registered financial metric matches "
            "the supplied business term."
        ),
        "recommended_action": "list_business_metrics",
    }


# ==========================================
# BUSINESS GLOSSARY DISCOVERY
# ==========================================

def list_business_terms() -> dict:
    """Return available business terminology and metric mappings."""

    terms = [
        {
            "term": term,
            "metric_ids": list(metric_ids),
            "ambiguous": len(metric_ids) > 1,
        }
        for term, metric_ids in sorted(
            BUSINESS_GLOSSARY.items()
        )
    ]

    return {
        "status": "success",
        "registry_version": REGISTRY_VERSION,
        "total_terms": len(terms),
        "ambiguous_terms": sum(
            item["ambiguous"] for item in terms
        ),
        "terms": terms,
    }


# ==========================================
# LOCAL DEMONSTRATION
# ==========================================

if __name__ == "__main__":

    examples = [
        "GLP",
        "Open loans",
        "PAR30",
        "Average overdue days",
        "Loan aging",
        "Recovery rate",
        "Collection rate",
        "Customer lifetime value",
        "",
    ]

    for term in examples:

        print(f"\nBusiness term: {term!r}")

        result = resolve_business_term(term)

        print(json.dumps(result, indent=4))

        print("-" * 60)
import pytest

from finsight.metrics import METRIC_REGISTRY

from finsight.semantic import (
    BUSINESS_GLOSSARY,
    normalize_text,
    resolve_business_term,
    list_business_terms,
)


@pytest.mark.parametrize(
    "term, expected",
    [
        (" GLP ", "glp"),
        ("PAR_30", "par 30"),
        ("Recovery Rate", "recovery rate"),
        ("  Open   Loans  ", "open loans"),
        ("PAR-90", "par 90"),
    ],
)
def test_text_normalization(term, expected):
    assert normalize_text(term) == expected


@pytest.mark.parametrize(
    "term, expected_metric",
    [
        ("GLP", "gross_loan_portfolio"),
        ("Open loans", "active_loans"),
        ("PAR30", "par_30"),
        ("PAR 60", "par_60"),
        ("PAR-90", "par_90"),
        ("Average overdue days", "avg_dpd"),
        ("Loan aging", "dpd_distribution"),
        ("Principal recovery", "principal_recovery_rate"),
        ("Fee recovery", "fee_recovery_rate"),
    ],
)
def test_metric_resolution(term, expected_metric):

    result = resolve_business_term(term)

    assert result["status"] == "resolved"

    assert (
        result["metric"]["metric_id"]
        == expected_metric
    )


@pytest.mark.parametrize(
    "term",
    [
        "Recovery rate",
        "Collection rate",
    ],
)
def test_ambiguity_detection(term):

    result = resolve_business_term(term)

    assert result["status"] == "ambiguous"
    assert result["requires_clarification"] is True
    assert result["candidate_count"] == 2
    assert result["clarification_question"]

    candidates = {
        candidate["metric_id"]
        for candidate in result["candidates"]
    }

    assert candidates == {
        "principal_recovery_rate",
        "fee_recovery_rate",
    }


def test_unknown_business_term():

    result = resolve_business_term(
        "Customer lifetime value"
    )

    assert result["status"] == "not_found"


@pytest.mark.parametrize(
    "term",
    ["", "   ", "!!!", None, 123],
)
def test_invalid_input(term):

    result = resolve_business_term(term)

    assert result["status"] == "invalid_input"


def test_canonical_metric_resolution():

    for metric_id in METRIC_REGISTRY:

        result = resolve_business_term(metric_id)

        assert result["status"] == "resolved"

        assert (
            result["metric"]["metric_id"]
            == metric_id
        )


def test_glossary_integrity():

    for term, metric_ids in BUSINESS_GLOSSARY.items():

        assert term
        assert metric_ids

        for metric_id in metric_ids:
            assert metric_id in METRIC_REGISTRY


def test_business_glossary_statistics():

    result = list_business_terms()

    assert result["status"] == "success"

    assert (
        result["total_terms"]
        == len(BUSINESS_GLOSSARY)
    )

    assert result["ambiguous_terms"] >= 2


def test_deterministic_resolution():

    first = resolve_business_term("Recovery rate")
    second = resolve_business_term("Recovery rate")

    assert first == second
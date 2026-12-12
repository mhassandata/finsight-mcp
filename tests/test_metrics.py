import pytest

from finsight.metrics import (
    METRIC_REGISTRY,
    REGISTRY_VERSION,
    list_business_metrics,
    get_metric_definition,
)


def test_registry_version():
    assert REGISTRY_VERSION == "1.1.0"


def test_total_registered_metrics():
    assert len(METRIC_REGISTRY) == 27


def test_unique_metric_ids():
    ids = [
        metric.metric_id
        for metric in METRIC_REGISTRY.values()
    ]

    assert len(ids) == len(set(ids))


def test_metric_completeness():
    for metric_id, metric in METRIC_REGISTRY.items():

        assert metric_id == metric.metric_id
        assert metric.display_name
        assert metric.definition
        assert metric.formula
        assert metric.unit
        assert metric.category
        assert metric.synonyms
        assert metric.calculation_rules
        assert metric.source_tables
        assert metric.mcp_tool
        assert metric.response_key


@pytest.mark.parametrize(
    "category, expected_count",
    [
        ("lending", 8),
        ("portfolio", 10),
        ("risk", 9),
    ],
)
def test_category_metrics(category, expected_count):

    result = list_business_metrics(category)

    assert result["status"] == "success"
    assert result["total_metrics"] == expected_count

    assert all(
        metric["category"] == category
        for metric in result["metrics"]
    )


def test_invalid_category():
    result = list_business_metrics("insurance")

    assert result["status"] == "invalid_category"


def test_metric_definition():
    result = get_metric_definition("gross_loan_portfolio")

    assert result["status"] == "success"
    assert result["unit"] == "PKR"
    assert result["mcp_tool"] == "get_portfolio_summary"
    assert result["response_key"] == "gross_loan_portfolio"


def test_unknown_metric():
    result = get_metric_definition("unknown_metric")

    assert result["status"] == "not_found"


def test_registry_immutability():
    with pytest.raises(TypeError):
        METRIC_REGISTRY["new_metric"] = None


def test_par_definition():
    for threshold in (30, 60, 90):

        metric = METRIC_REGISTRY[f"par_{threshold}"]

        assert metric.unit == "percent"
        assert metric.mcp_tool == "get_risk_summary"

        assert (
            f"DPD > {threshold}"
            in metric.formula
        )


def test_valid_tool_mappings():

    valid_tools = {
        "get_lending_summary",
        "get_portfolio_summary",
        "get_risk_summary",
    }

    for metric in METRIC_REGISTRY.values():
        assert metric.mcp_tool in valid_tools
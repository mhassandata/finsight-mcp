from decimal import Decimal, ROUND_HALF_UP

import pytest

from finsight.metrics import METRIC_REGISTRY

from finsight.lending import lending_summary
from finsight.portfolio import portfolio_summary
from finsight.risk import risk_summary


@pytest.fixture(scope="module")
def analytics_outputs():

    return {
        "get_lending_summary": lending_summary(),
        "get_portfolio_summary": portfolio_summary(),
        "get_risk_summary": risk_summary(),
    }


def rounded_percentage(numerator, denominator):

    if denominator == 0:
        return None

    return (
        Decimal("100") * numerator / denominator
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


@pytest.mark.parametrize(
    "metric_id",
    tuple(METRIC_REGISTRY.keys()),
)
def test_metric_response_contract(
    metric_id,
    analytics_outputs,
):

    metric = METRIC_REGISTRY[metric_id]

    assert metric.mcp_tool in analytics_outputs

    output = analytics_outputs[metric.mcp_tool]

    assert metric.response_key in output

    value = output[metric.response_key]

    if metric.unit == "distribution":

        assert isinstance(value, list)

    elif metric.unit == "loans":

        assert type(value) is int
        assert value >= 0

    elif metric.unit in ("PKR", "percent", "days"):

        # These metrics have values in the reference dataset.
        assert value is not None

        numeric_value = Decimal(str(value))

        assert numeric_value.is_finite()
        assert numeric_value >= 0

        if metric.unit == "percent":
            assert numeric_value <= 100

        if metric.unit == "PKR":
            assert output["currency"] == "PKR"

    else:
        pytest.fail(f"Unsupported unit: {metric.unit}")


def test_principal_recovery_formula(analytics_outputs):

    lending = analytics_outputs["get_lending_summary"]
    portfolio = analytics_outputs["get_portfolio_summary"]

    expected = rounded_percentage(
        Decimal(lending["principal_collection"]),
        Decimal(lending["total_disbursement"]),
    )

    actual = Decimal(
        portfolio["principal_recovery_rate"]
    )

    assert actual == expected


def test_fee_recovery_formula(analytics_outputs):

    lending = analytics_outputs["get_lending_summary"]
    portfolio = analytics_outputs["get_portfolio_summary"]

    expected = rounded_percentage(
        Decimal(lending["fee_collection"]),
        Decimal(lending["total_applied_fee"]),
    )

    actual = Decimal(
        portfolio["fee_recovery_rate"]
    )

    assert actual == expected


def test_delinquency_formula(analytics_outputs):

    risk = analytics_outputs["get_risk_summary"]

    expected = rounded_percentage(
        Decimal(risk["overdue_loans"]),
        Decimal(risk["active_loans"]),
    )

    assert Decimal(risk["delinquency_rate"]) == expected


def test_closure_rate_formula(analytics_outputs):

    portfolio = analytics_outputs["get_portfolio_summary"]

    expected = rounded_percentage(
        Decimal(portfolio["closed_loans"]),
        Decimal(portfolio["total_loans"]),
    )

    assert Decimal(portfolio["loan_closure_rate"]) == expected


@pytest.mark.parametrize(
    "threshold, included_buckets",
    [
        (30, ("31-60 DPD", "61-90 DPD", "91+ DPD")),
        (60, ("61-90 DPD", "91+ DPD")),
        (90, ("91+ DPD",)),
    ],
)
def test_par_formula(
    threshold,
    included_buckets,
    analytics_outputs,
):

    risk = analytics_outputs["get_risk_summary"]

    outstanding = sum(
        (
            Decimal(bucket["outstanding_principal"])
            for bucket in risk["dpd_distribution"]
            if bucket["dpd_bucket"] in included_buckets
        ),
        Decimal("0"),
    )

    expected = rounded_percentage(
        outstanding,
        Decimal(risk["gross_loan_portfolio"]),
    )

    assert Decimal(risk[f"par_{threshold}"]) == expected
from decimal import Decimal

import pytest

from finsight.metrics import METRIC_REGISTRY

from finsight.trends import (
    get_monthly_trends,
    calculate_change,
)


@pytest.fixture(scope="module")
def monthly_trends():

    return get_monthly_trends(
        "2026-09",
        "2026-11",
        [
            "total_disbursement",
            "fee_collection",
            "gross_loan_portfolio",
            "active_loans",
            "par_30",
        ],
    )


def test_monthly_trend_results(monthly_trends):

    assert monthly_trends["status"] == "success"
    assert monthly_trends["total_months"] == 3

    september, october, november = (
        monthly_trends["monthly_results"]
    )

    assert september["report_month"] == "2026-09"
    assert october["report_month"] == "2026-10"
    assert november["report_month"] == "2026-11"

    assert september["mom_comparison"] is None

    assert Decimal(
        november["metrics"]["gross_loan_portfolio"]
    ) == Decimal("9061400.93")

    comparison = november["mom_comparison"]

    assert comparison["gross_loan_portfolio"]["growth_pct"] == "9.17"
    assert comparison["fee_collection"]["growth_pct"] == "3.08"
    assert comparison["total_disbursement"]["growth_pct"] == "-5.11"
    assert comparison["active_loans"]["growth_pct"] == "12.60"
    assert comparison["par_30"]["percentage_point_change"] == "10.29"

    assert comparison["par_30"]["growth_pct"] is None


def test_specific_metric_selection():

    result = get_monthly_trends(
        "2026-09",
        "2026-11",
        ["fee_collection"],
    )

    assert result["status"] == "success"

    for month in result["monthly_results"]:

        assert set(month["metrics"]) == {"fee_collection"}

    values = [
        Decimal(month["metrics"]["fee_collection"])
        for month in result["monthly_results"]
    ]

    assert values == [
        Decimal("421807.92"),
        Decimal("559566.93"),
        Decimal("576822.06"),
    ]


def test_all_registered_scalar_metrics():

    metric_ids = [
        metric_id
        for metric_id, metric in METRIC_REGISTRY.items()
        if metric.unit != "distribution"
    ]

    assert len(metric_ids) == 26

    result = get_monthly_trends(
        "2026-09",
        "2026-11",
        metric_ids,
    )

    assert result["status"] == "success"

    for month in result["monthly_results"]:

        assert set(month["metrics"]) == set(metric_ids)


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-11", "2026-09"),
        ("invalid-month", "2026-11"),
        ("2026-13", "2026-11"),
    ],
)
def test_invalid_month_range(start, end):

    result = get_monthly_trends(start, end)

    assert result["status"] == "invalid_period"


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-08", "2026-11"),
        ("2026-09", "2026-12"),
    ],
)
def test_unavailable_month_range(start, end):

    result = get_monthly_trends(start, end)

    assert result["status"] == "data_unavailable"


@pytest.mark.parametrize(
    "metric_id",
    ["revenue", "dpd_distribution"],
)
def test_unsupported_metric(metric_id):

    result = get_monthly_trends(
        "2026-09",
        "2026-11",
        [metric_id],
    )

    assert result["status"] == "unsupported_metrics"


@pytest.mark.parametrize(
    "metric_ids",
    [[], "fee_collection", [123]],
)
def test_invalid_metric_selection(metric_ids):

    result = get_monthly_trends(
        "2026-09",
        "2026-11",
        metric_ids,
    )

    assert result["status"] == "invalid_metrics"


@pytest.mark.parametrize(
    "current,previous,unit,absolute,growth,points",
    [
        ("120", "100", "PKR", "20.00", "20.00", None),
        ("50", "100", "loans", "-50.00", "-50.00", None),
        ("18.26", "7.97", "percent", None, None, "10.29"),
        ("100", "0", "PKR", "100.00", None, None),
    ],
)
def test_comparison_calculations(
    current, previous, unit, absolute, growth, points
):

    result = calculate_change(
        current,
        previous,
        unit,
    )

    assert result["absolute_change"] == absolute
    assert result["growth_pct"] == growth
    assert result["percentage_point_change"] == points
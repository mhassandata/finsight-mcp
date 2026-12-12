import pytest
from dataclasses import FrozenInstanceError

from finsight.metrics import (
    METRIC_REGISTRY,
    get_metric_definition,
    list_business_metrics,
)


@pytest.mark.parametrize(
    "metric_id, metric_type, temporal_scope",
    [
        ("total_loans", "flow", "date_range"),
        ("total_disbursement", "flow", "date_range"),
        ("total_applied_fee", "flow", "date_range"),
        ("principal_collection", "flow", "date_range"),
        ("fee_collection", "flow", "date_range"),
        ("outstanding_principal", "stock", "as_of_date"),
        ("outstanding_fee", "stock", "as_of_date"),
        ("total_outstanding", "stock", "as_of_date"),
        ("active_loans", "stock", "as_of_date"),
        ("closed_loans", "stock", "as_of_date"),
        ("portfolio_total_loans", "stock", "as_of_date"),
        ("gross_loan_portfolio", "stock", "as_of_date"),
        ("portfolio_outstanding_fee", "stock", "as_of_date"),
        ("portfolio_total_outstanding", "stock", "as_of_date"),
        ("current_loans", "stock", "as_of_date"),
        ("overdue_loans", "stock", "as_of_date"),
        ("risk_exposure", "stock", "as_of_date"),
        ("loan_closure_rate", "ratio", "as_of_date"),
        ("delinquency_rate", "ratio", "as_of_date"),
        ("par_30", "ratio", "as_of_date"),
        ("par_60", "ratio", "as_of_date"),
        ("par_90", "ratio", "as_of_date"),
        ("principal_recovery_rate", "ratio", "cumulative_as_of_date"),
        ("fee_recovery_rate", "ratio", "cumulative_as_of_date"),
        ("avg_outstanding_balance", "average", "as_of_date"),
        ("avg_dpd", "average", "as_of_date"),
        ("dpd_distribution", "distribution", "as_of_date"),
    ],
)
def test_temporal_policy(metric_id, metric_type, temporal_scope):
    policy = METRIC_REGISTRY[metric_id].temporal
    assert policy.metric_type == metric_type
    assert policy.temporal_scope == temporal_scope
    assert policy.current_scope
    assert policy.aggregation
    assert policy.period_rule
    assert policy.comparison_rule
    assert get_metric_definition(metric_id)["temporal"]["temporal_scope"] == temporal_scope


def test_temporal_policy_immutable():
    with pytest.raises(FrozenInstanceError):
        METRIC_REGISTRY["fee_collection"].temporal.metric_type = "stock"


def test_discovery_exposes_temporal_policy():
    rows = list_business_metrics()["metrics"]
    assert len(rows) == 27
    for row in rows:
        policy = METRIC_REGISTRY[row["metric_id"]].temporal
        assert row["metric_type"] == policy.metric_type
        assert row["temporal_scope"] == policy.temporal_scope
        assert row["current_scope"] == policy.current_scope


def test_current_scope_remains_explicit():
    assert METRIC_REGISTRY["fee_collection"].temporal.current_scope == "cumulative_to_latest_snapshot"
    assert METRIC_REGISTRY["gross_loan_portfolio"].temporal.current_scope == "latest_snapshot"
    assert METRIC_REGISTRY["principal_recovery_rate"].temporal.current_scope == "cumulative_to_latest_snapshot"

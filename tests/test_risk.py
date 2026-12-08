from decimal import Decimal

from finsight.risk import risk_summary


def test_risk_loan_counts():
    result = risk_summary()

    assert result["active_loans"] == 2315
    assert result["overdue_loans"] == 828
    assert result["current_loans"] == 1487

    assert (
        result["current_loans"] + result["overdue_loans"]
        == result["active_loans"]
    )


def test_delinquency_rate():
    result = risk_summary()

    assert Decimal(result["delinquency_rate"]) == (
        Decimal("35.77")
    )


def test_par_metrics():
    result = risk_summary()

    par30 = Decimal(result["par_30"])
    par60 = Decimal(result["par_60"])
    par90 = Decimal(result["par_90"])

    assert par30 == Decimal("18.26")
    assert par60 == Decimal("7.31")
    assert par90 == Decimal("1.54")

    assert 0 <= par90 <= par60 <= par30 <= 100


def test_dpd_bucket_counts():
    result = risk_summary()

    total = sum(
        bucket["loan_count"]
        for bucket in result["dpd_distribution"]
    )

    assert total == result["active_loans"]


def test_dpd_bucket_balances():
    result = risk_summary()

    total = sum(
        Decimal(bucket["outstanding_principal"])
        for bucket in result["dpd_distribution"]
    )

    assert total == Decimal(result["gross_loan_portfolio"])


def test_risk_exposure():
    result = risk_summary()

    overdue_principal = sum(
        Decimal(bucket["outstanding_principal"])
        for bucket in result["dpd_distribution"]
        if bucket["dpd_bucket"] != "0 DPD"
    )

    assert overdue_principal == Decimal(result["risk_exposure"])
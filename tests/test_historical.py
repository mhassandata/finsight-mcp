from decimal import Decimal

import pytest

from finsight.historical import (
    get_data_coverage,
    get_period_financial_summary,
    get_historical_portfolio,
)


def test_historical_data_coverage():

    result = get_data_coverage()

    assert result["status"] == "success"

    coverage = {
        row["data_source"]: row
        for row in result["observed_data_coverage"]
    }

    snapshots = coverage["portfolio_snapshots"]

    assert snapshots["start_date"] == "2026-09-01"
    assert snapshots["end_date"] == "2026-11-30"
    assert snapshots["snapshot_days"] == 91
    assert snapshots["total_records"] == 284077

    assert coverage["loan_disbursements"]["total_records"] == 5000
    assert coverage["loan_repayments"]["total_records"] == 9015


@pytest.mark.parametrize(
    "start,end,loans,disbursement,principal,fee",
    [
        (
            "2026-09-01", "2026-09-30",
            1215, "6375300.00",
            "4218082.92", "421807.92",
        ),
        (
            "2026-10-01", "2026-10-31",
            1303, "6880700.00",
            "5595670.68", "559566.93",
        ),
        (
            "2026-11-01", "2026-11-30",
            1254, "6529300.00",
            "5768220.81", "576822.06",
        ),
    ],
)
def test_monthly_financial_summary(
    start, end, loans, disbursement, principal, fee
):

    result = get_period_financial_summary(start, end)

    assert result["status"] == "success"
    assert result["calculation_scope"] == "date_range"
    assert result["total_loans"] == loans

    assert Decimal(result["total_disbursement"]) == Decimal(disbursement)
    assert Decimal(result["principal_collection"]) == Decimal(principal)
    assert Decimal(result["fee_collection"]) == Decimal(fee)

    assert Decimal(result["total_collection"]) == (
        Decimal(principal) + Decimal(fee)
    )


@pytest.mark.parametrize(
    "report_date,total,active,closed,glp,overdue,par30",
    [
        (
            "2026-09-30", 2443, 1705, 738,
            "7015292.42", 288, "1.93",
        ),
        (
            "2026-10-31", 3746, 2056, 1690,
            "8300321.74", 589, "7.97",
        ),
        (
            "2026-11-30", 5000, 2315, 2685,
            "9061400.93", 828, "18.26",
        ),
    ],
)
def test_historical_portfolio(
    report_date, total, active, closed, glp, overdue, par30
):

    result = get_historical_portfolio(report_date)

    assert result["status"] == "success"
    assert result["report_date"] == report_date
    assert result["portfolio_total_loans"] == total
    assert result["active_loans"] == active
    assert result["closed_loans"] == closed
    assert result["overdue_loans"] == overdue

    assert Decimal(result["gross_loan_portfolio"]) == Decimal(glp)
    assert Decimal(result["par_30"]) == Decimal(par30)

    assert (
        result["current_loans"] + result["overdue_loans"]
        == result["active_loans"]
    )

    assert sum(
        bucket["loan_count"]
        for bucket in result["dpd_distribution"]
    ) == active

    assert sum(
        Decimal(bucket["outstanding_principal"])
        for bucket in result["dpd_distribution"]
    ) == Decimal(glp)


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-11-30", "2026-09-01"),
        ("invalid-date", "2026-11-30"),
    ],
)
def test_invalid_period(start, end):

    result = get_period_financial_summary(start, end)

    assert result["status"] == "invalid_period"


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-08-01", "2026-08-31"),
        ("2026-12-01", "2026-12-31"),
    ],
)
def test_unavailable_transaction_period(start, end):

    result = get_period_financial_summary(start, end)

    assert result["status"] == "data_unavailable"


def test_unavailable_snapshot():

    result = get_historical_portfolio("2026-12-10")

    assert result["status"] == "data_unavailable"


def test_invalid_snapshot_date():

    result = get_historical_portfolio("invalid-date")

    assert result["status"] == "invalid_date"


def test_monthly_glp_reconciliation():

    september = get_historical_portfolio("2026-09-30")
    october = get_historical_portfolio("2026-10-31")
    november = get_historical_portfolio("2026-11-30")

    october_flows = get_period_financial_summary(
        "2026-10-01", "2026-10-31"
    )

    november_flows = get_period_financial_summary(
        "2026-11-01", "2026-11-30"
    )

    for opening, flows, closing in (
        (september, october_flows, october),
        (october, november_flows, november),
    ):

        expected = (
            Decimal(opening["gross_loan_portfolio"])
            + Decimal(flows["total_disbursement"])
            - Decimal(flows["principal_collection"])
        )

        assert expected == Decimal(
            closing["gross_loan_portfolio"]
        )
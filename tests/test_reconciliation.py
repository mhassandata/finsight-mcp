from decimal import Decimal

from finsight.lending import lending_summary
from finsight.portfolio import portfolio_summary
from finsight.risk import risk_summary


def test_reporting_date_consistency():
    lending = lending_summary()
    portfolio = portfolio_summary()
    risk = risk_summary()

    assert (
        lending["report_date"]
        == portfolio["report_date"]
        == risk["report_date"]
    )


def test_active_loan_consistency():
    lending = lending_summary()
    portfolio = portfolio_summary()
    risk = risk_summary()

    assert (
        lending["open_loans"]
        == portfolio["active_loans"]
        == risk["active_loans"]
    )


def test_principal_consistency():
    lending = lending_summary()
    portfolio = portfolio_summary()
    risk = risk_summary()

    assert (
        Decimal(lending["outstanding_principal"])
        == Decimal(portfolio["gross_loan_portfolio"])
        == Decimal(risk["gross_loan_portfolio"])
    )


def test_outstanding_balance_consistency():
    lending = lending_summary()
    portfolio = portfolio_summary()

    assert (
        Decimal(lending["total_outstanding"])
        == Decimal(portfolio["total_outstanding"])
    )
from decimal import Decimal

from finsight.portfolio import portfolio_summary


def test_portfolio_loan_counts():
    result = portfolio_summary()

    assert result["total_loans"] == 5000
    assert result["active_loans"] == 2315
    assert result["closed_loans"] == 2685


def test_gross_loan_portfolio():
    result = portfolio_summary()

    assert Decimal(result["gross_loan_portfolio"]) == (
        Decimal("9061400.93")
    )


def test_loan_closure_rate():
    result = portfolio_summary()

    assert Decimal(result["loan_closure_rate"]) == (
        Decimal("53.70")
    )


def test_recovery_rates():
    result = portfolio_summary()

    principal = Decimal(result["principal_recovery_rate"])
    fee = Decimal(result["fee_recovery_rate"])

    assert 0 <= principal <= 100
    assert 0 <= fee <= 100

    assert principal == Decimal("65.21")
    assert fee == Decimal("65.21")


def test_portfolio_outstanding():
    result = portfolio_summary()

    principal = Decimal(result["gross_loan_portfolio"])
    fee = Decimal(result["outstanding_fee"])
    total = Decimal(result["total_outstanding"])

    assert principal + fee == total
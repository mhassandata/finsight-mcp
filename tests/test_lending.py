from decimal import Decimal

from finsight.lending import lending_summary


def test_lending_metadata():
    result = lending_summary()

    assert result["currency"] == "PKR"
    assert result["data_source"] == "synthetic"


def test_total_loans():
    result = lending_summary()

    assert result["total_loans"] == 5000


def test_total_disbursement():
    result = lending_summary()

    assert Decimal(result["total_disbursement"]) == (
        Decimal("26048000.00")
    )


def test_principal_reconciliation():
    result = lending_summary()

    disbursement = Decimal(result["total_disbursement"])
    collection = Decimal(result["principal_collection"])
    outstanding = Decimal(result["outstanding_principal"])

    assert disbursement - collection == outstanding


def test_fee_reconciliation():
    result = lending_summary()

    applied_fee = Decimal(result["total_applied_fee"])
    collection = Decimal(result["fee_collection"])
    outstanding = Decimal(result["outstanding_fee"])

    assert applied_fee - collection == outstanding


def test_total_outstanding():
    result = lending_summary()

    principal = Decimal(result["outstanding_principal"])
    fee = Decimal(result["outstanding_fee"])
    total = Decimal(result["total_outstanding"])

    assert principal + fee == total
from datetime import date, datetime
from decimal import Decimal

from finsight.database import get_connection


def portfolio_summary() -> dict:
    """Return portfolio performance metrics."""

    query = """
        WITH latest_date AS (
            SELECT MAX(report_date) AS report_date
            FROM lending.fact_loan_snapshot
        ),
        portfolio AS (
            SELECT
                report_date,
                COUNT(*) AS total_loans,

                COUNT(*) FILTER (
                    WHERE loan_status = 'open'
                ) AS active_loans,

                COUNT(*) FILTER (
                    WHERE loan_status = 'closed'
                ) AS closed_loans,

                COALESCE(
                    SUM(outstanding_principal) FILTER (
                        WHERE loan_status = 'open'
                    ), 0
                ) AS gross_loan_portfolio,

                COALESCE(
                    SUM(outstanding_fee) FILTER (
                        WHERE loan_status = 'open'
                    ), 0
                ) AS outstanding_fee,

                COALESCE(
                    SUM(outstanding_principal + outstanding_fee)
                    FILTER (WHERE loan_status = 'open'), 0
                ) AS total_outstanding,

                ROUND(
                    AVG(outstanding_principal + outstanding_fee)
                    FILTER (WHERE loan_status = 'open'), 2
                ) AS avg_outstanding_balance,

                ROUND(
                    100.0 * COUNT(*) FILTER (
                        WHERE loan_status = 'closed'
                    ) / NULLIF(COUNT(*), 0), 2
                ) AS loan_closure_rate

            FROM lending.fact_loan_snapshot
            WHERE report_date = (
                SELECT report_date FROM latest_date
            )
            GROUP BY report_date
        ),
        loans AS (
            SELECT
                SUM(disbursement_amount) AS disbursement,
                SUM(applied_fee) AS applied_fee
            FROM lending.fact_loans
            WHERE loan_datetime::date <= (
                SELECT report_date FROM latest_date
            )
        ),
        repayments AS (
            SELECT
                SUM(principal_collection) AS principal_paid,
                SUM(fee_collection) AS fee_paid
            FROM lending.fact_repayments
            WHERE repayment_datetime::date <= (
                SELECT report_date FROM latest_date
            )
        )
        SELECT
            p.*,
            ROUND(
                100.0 * COALESCE(r.principal_paid, 0)
                / NULLIF(l.disbursement, 0), 2
            ) AS principal_recovery_rate,

            ROUND(
                100.0 * COALESCE(r.fee_paid, 0)
                / NULLIF(l.applied_fee, 0), 2
            ) AS fee_recovery_rate

        FROM portfolio p
        CROSS JOIN loans l
        CROSS JOIN repayments r;
    """

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            result = cursor.fetchone()

    if result is None:
        return {
            "status": "no_data",
            "message": "No portfolio data available."
        }

    return {
        "currency": "PKR",
        "data_source": "synthetic",
        **{
            key: str(value)
            if isinstance(value, (Decimal, date, datetime))
            else value
            for key, value in result.items()
        }
    }


if __name__ == "__main__":
    import json

    print(json.dumps(portfolio_summary(), indent=4))
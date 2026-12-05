from finsight.database import get_connection


def lending_summary() -> dict:
    query = """
        WITH latest_date AS (
            SELECT MAX(report_date) AS report_date
            FROM lending.fact_loan_snapshot
        ),
        loans AS (
            SELECT
                COUNT(*) AS total_loans,
                SUM(disbursement_amount) AS total_disbursement,
                SUM(applied_fee) AS total_applied_fee
            FROM lending.fact_loans
            WHERE loan_datetime::date <=
                (SELECT report_date FROM latest_date)
        ),
        repayments AS (
            SELECT
                SUM(principal_collection) AS principal_collection,
                SUM(fee_collection) AS fee_collection
            FROM lending.fact_repayments
            WHERE repayment_datetime::date <=
                (SELECT report_date FROM latest_date)
        ),
        portfolio AS (
            SELECT
                COUNT(*) FILTER (
                    WHERE loan_status = 'open'
                ) AS open_loans,
                COUNT(*) FILTER (
                    WHERE loan_status = 'closed'
                ) AS closed_loans,
                SUM(outstanding_principal) AS outstanding_principal,
                SUM(outstanding_fee) AS outstanding_fee,
                SUM(outstanding_principal + outstanding_fee)
                    AS total_outstanding
            FROM lending.fact_loan_snapshot
            WHERE report_date =
                (SELECT report_date FROM latest_date)
        )
        SELECT *
        FROM latest_date
        CROSS JOIN loans
        CROSS JOIN repayments
        CROSS JOIN portfolio;
    """

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            result = cursor.fetchone()

    return {
        "currency": "PKR",
        "data_source": "synthetic",
        **{
            key: str(value) if hasattr(value, "as_tuple")
            or hasattr(value, "isoformat") else value
            for key, value in result.items()
        }
    }


if __name__ == "__main__":
    print(lending_summary())
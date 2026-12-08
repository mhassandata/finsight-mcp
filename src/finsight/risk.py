import json
from datetime import date, datetime
from decimal import Decimal

from finsight.database import get_connection


RISK_QUERY = """
    WITH active_portfolio AS (
        SELECT *
        FROM lending.fact_loan_snapshot
        WHERE report_date = (
            SELECT MAX(report_date)
            FROM lending.fact_loan_snapshot
        )
        AND loan_status = 'open'
    )
    SELECT
        report_date,

        COUNT(*) AS active_loans,

        COUNT(*) FILTER (
            WHERE days_past_due = 0
        ) AS current_loans,

        COUNT(*) FILTER (
            WHERE days_past_due > 0
        ) AS overdue_loans,

        ROUND(
            100.0 * COUNT(*) FILTER (
                WHERE days_past_due > 0
            ) / NULLIF(COUNT(*), 0), 2
        ) AS delinquency_rate,

        ROUND(AVG(days_past_due), 2) AS avg_dpd,

        SUM(outstanding_principal)
            AS gross_loan_portfolio,

        COALESCE(
            SUM(outstanding_principal) FILTER (
                WHERE days_past_due > 0
            ), 0
        ) AS risk_exposure,

        ROUND(
            100.0 * COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE days_past_due > 30
                ), 0
            ) / NULLIF(SUM(outstanding_principal), 0), 2
        ) AS par_30,

        ROUND(
            100.0 * COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE days_past_due > 60
                ), 0
            ) / NULLIF(SUM(outstanding_principal), 0), 2
        ) AS par_60,

        ROUND(
            100.0 * COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE days_past_due > 90
                ), 0
            ) / NULLIF(SUM(outstanding_principal), 0), 2
        ) AS par_90

    FROM active_portfolio
    GROUP BY report_date;
"""


DPD_QUERY = """
    WITH risk_buckets AS (
        SELECT
            loan_id,
            outstanding_principal,
            outstanding_fee,

            CASE
                WHEN days_past_due = 0 THEN '0 DPD'
                WHEN days_past_due <= 30 THEN '1-30 DPD'
                WHEN days_past_due <= 60 THEN '31-60 DPD'
                WHEN days_past_due <= 90 THEN '61-90 DPD'
                ELSE '91+ DPD'
            END AS dpd_bucket,

            CASE
                WHEN days_past_due = 0 THEN 1
                WHEN days_past_due <= 30 THEN 2
                WHEN days_past_due <= 60 THEN 3
                WHEN days_past_due <= 90 THEN 4
                ELSE 5
            END AS bucket_order

        FROM lending.fact_loan_snapshot
        WHERE report_date = %s
        AND loan_status = 'open'
    )
    SELECT
        dpd_bucket,
        COUNT(*) AS loan_count,
        SUM(outstanding_principal) AS outstanding_principal,
        SUM(outstanding_fee) AS outstanding_fee,
        SUM(outstanding_principal + outstanding_fee)
            AS total_outstanding

    FROM risk_buckets
    GROUP BY dpd_bucket, bucket_order
    ORDER BY bucket_order;
"""


def serialize_row(row: dict) -> dict:
    """Convert database values into JSON-compatible values."""
    return {
        key: str(value)
        if isinstance(value, (Decimal, date, datetime))
        else value
        for key, value in row.items()
    }


def risk_summary() -> dict:
    """Return overall portfolio risk and DPD distribution."""

    with get_connection() as conn:
        conn.isolation_level = (
            __import__("psycopg").IsolationLevel.REPEATABLE_READ
        )

        with conn.cursor() as cursor:

            cursor.execute(RISK_QUERY)
            summary = cursor.fetchone()

            if summary is None:
                return {
                    "status": "no_data",
                    "message": "No active portfolio data available."
                }

            cursor.execute(
                DPD_QUERY,
                (summary["report_date"],)
            )

            buckets = cursor.fetchall()

    return {
        "currency": "PKR",
        "data_source": "synthetic",
        **serialize_row(summary),
        "dpd_distribution": [
            serialize_row(row) for row in buckets
        ]
    }


if __name__ == "__main__":
    print(json.dumps(risk_summary(), indent=4))
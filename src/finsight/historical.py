import json
from datetime import date, datetime
from decimal import Decimal

from finsight.database import get_connection
from finsight.temporal import custom_reporting_period


# ==========================================
# VALIDATED TRANSACTION COVERAGE
# ==========================================

# Certified reporting window for the current
# synthetic development dataset.

TRANSACTION_START = date(2026, 9, 1)
TRANSACTION_END = date(2026, 11, 30)


# ==========================================
# SERIALIZATION
# ==========================================

def serialize_row(row: dict) -> dict:

    return {
        key: str(value)
        if isinstance(value, (Decimal, date, datetime))
        else value
        for key, value in row.items()
    }


# ==========================================
# HISTORICAL DATA COVERAGE
# ==========================================

def get_data_coverage() -> dict:
    """Return observed and validated historical coverage."""

    query = """
        SELECT
            'loan_disbursements' AS data_source,
            MIN(loan_datetime)::date AS start_date,
            MAX(loan_datetime)::date AS end_date,
            COUNT(*) AS total_records,
            NULL::bigint AS snapshot_days
        FROM lending.fact_loans

        UNION ALL

        SELECT
            'loan_repayments',
            MIN(repayment_datetime)::date,
            MAX(repayment_datetime)::date,
            COUNT(*),
            NULL::bigint
        FROM lending.fact_repayments

        UNION ALL

        SELECT
            'portfolio_snapshots',
            MIN(report_date),
            MAX(report_date),
            COUNT(*),
            COUNT(DISTINCT report_date)
        FROM lending.fact_loan_snapshot;
    """

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(query)
            rows = cursor.fetchall()

    return {
        "status": "success",
        "data_source": "synthetic",
        "currency": "PKR",

        "validated_transaction_coverage": {
            "start_date": TRANSACTION_START.isoformat(),
            "end_date": TRANSACTION_END.isoformat(),
        },

        "observed_data_coverage": [
            serialize_row(row)
            for row in rows
        ],
    }


# ==========================================
# PERIOD FINANCIAL ANALYTICS
# ==========================================

PERIOD_FINANCIAL_QUERY = """
    WITH disbursements AS (

        SELECT
            COUNT(*) AS total_loans,

            COALESCE(
                SUM(disbursement_amount), 0
            ) AS total_disbursement,

            COALESCE(
                SUM(applied_fee), 0
            ) AS total_applied_fee

        FROM lending.fact_loans

        WHERE loan_datetime >= %s::date
          AND loan_datetime < %s::date + 1
    ),

    collections AS (

        SELECT
            COALESCE(
                SUM(principal_collection), 0
            ) AS principal_collection,

            COALESCE(
                SUM(fee_collection), 0
            ) AS fee_collection

        FROM lending.fact_repayments

        WHERE repayment_datetime >= %s::date
          AND repayment_datetime < %s::date + 1
    )

    SELECT
        d.*,
        c.*,

        c.principal_collection + c.fee_collection
            AS total_collection

    FROM disbursements d
    CROSS JOIN collections c;
"""


def get_period_financial_summary(
    start_date: str,
    end_date: str,
) -> dict:
    """Calculate financial flow metrics for a covered period."""

    # Validate requested dates
    try:

        period = custom_reporting_period(
            start_date,
            end_date,
        )

    except (ValueError, TypeError):

        return {
            "status": "invalid_period",
            "message": "Invalid reporting date range.",
        }

    start = period.start_date
    end = period.end_date

    # Prevent unsupported historical reporting
    if (
        start < TRANSACTION_START
        or end > TRANSACTION_END
    ):

        return {
            "status": "data_unavailable",

            "requested_period": {
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },

            "available_period": {
                "start_date": TRANSACTION_START.isoformat(),
                "end_date": TRANSACTION_END.isoformat(),
            },

            "message": (
                "The requested period is outside "
                "validated transaction coverage."
            ),
        }

    with get_connection() as conn:
        with conn.cursor() as cursor:
            return _read_period_financial_summary(cursor, start, end)


def _read_period_financial_summary(
    cursor,
    start: date,
    end: date,
) -> dict:
    """Read a validated date range with a caller-owned cursor.

    Callers must validate transaction coverage before calling this helper.
    The cursor and transaction remain owned by the caller.
    """

    cursor.execute(
        PERIOD_FINANCIAL_QUERY,
        (start, end, start, end),
    )
    result = cursor.fetchone()

    return {
        "status": "success",
        "data_source": "synthetic",
        "currency": "PKR",
        "calculation_scope": "date_range",

        "start_date": start.isoformat(),
        "end_date": end.isoformat(),

        "period_days": (end - start).days + 1,

        **serialize_row(result),
    }

# ==========================================
# HISTORICAL PORTFOLIO AND RISK ANALYTICS
# ==========================================

HISTORICAL_PORTFOLIO_QUERY = """
    WITH requested_date AS (
        SELECT %s::date AS report_date
    ),

    portfolio AS (
        SELECT
            COUNT(*) AS portfolio_total_loans,

            COUNT(*) FILTER (
                WHERE loan_status = 'open'
            ) AS active_loans,

            COUNT(*) FILTER (
                WHERE loan_status = 'closed'
            ) AS closed_loans,

            COUNT(*) FILTER (
                WHERE loan_status = 'open'
                AND days_past_due = 0
            ) AS current_loans,

            COUNT(*) FILTER (
                WHERE loan_status = 'open'
                AND days_past_due > 0
            ) AS overdue_loans,

            COALESCE(
                SUM(outstanding_principal), 0
            ) AS outstanding_principal,

            COALESCE(
                SUM(outstanding_fee), 0
            ) AS outstanding_fee,

            COALESCE(
                SUM(outstanding_principal + outstanding_fee), 0
            ) AS total_outstanding,

            COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE loan_status = 'open'
                ), 0
            ) AS gross_loan_portfolio,

            COALESCE(
                SUM(outstanding_fee) FILTER (
                    WHERE loan_status = 'open'
                ), 0
            ) AS portfolio_outstanding_fee,

            COALESCE(
                SUM(outstanding_principal + outstanding_fee)
                FILTER (WHERE loan_status = 'open'), 0
            ) AS portfolio_total_outstanding,

            ROUND(
                AVG(outstanding_principal + outstanding_fee)
                FILTER (WHERE loan_status = 'open'), 2
            ) AS avg_outstanding_balance,

            ROUND(
                AVG(days_past_due)
                FILTER (WHERE loan_status = 'open'), 2
            ) AS avg_dpd,

            COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE loan_status = 'open'
                    AND days_past_due > 0
                ), 0
            ) AS risk_exposure,

            COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE loan_status = 'open'
                    AND days_past_due > 30
                ), 0
            ) AS par30_principal,

            COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE loan_status = 'open'
                    AND days_past_due > 60
                ), 0
            ) AS par60_principal,

            COALESCE(
                SUM(outstanding_principal) FILTER (
                    WHERE loan_status = 'open'
                    AND days_past_due > 90
                ), 0
            ) AS par90_principal

        FROM lending.fact_loan_snapshot

        WHERE report_date = (
            SELECT report_date FROM requested_date
        )
    ),

    cumulative_loans AS (
        SELECT
            COALESCE(
                SUM(disbursement_amount), 0
            ) AS disbursement,

            COALESCE(
                SUM(applied_fee), 0
            ) AS applied_fee

        FROM lending.fact_loans

        WHERE loan_datetime < (
            SELECT report_date + 1
            FROM requested_date
        )
    ),

    cumulative_collections AS (
        SELECT
            COALESCE(
                SUM(principal_collection), 0
            ) AS principal_paid,

            COALESCE(
                SUM(fee_collection), 0
            ) AS fee_paid

        FROM lending.fact_repayments

        WHERE repayment_datetime < (
            SELECT report_date + 1
            FROM requested_date
        )
    )

    SELECT
        p.*,

        ROUND(
            100.0 * p.closed_loans
            / NULLIF(p.portfolio_total_loans, 0),
            2
        ) AS loan_closure_rate,

        ROUND(
            100.0 * p.overdue_loans
            / NULLIF(p.active_loans, 0),
            2
        ) AS delinquency_rate,

        ROUND(
            100.0 * p.par30_principal
            / NULLIF(p.gross_loan_portfolio, 0),
            2
        ) AS par_30,

        ROUND(
            100.0 * p.par60_principal
            / NULLIF(p.gross_loan_portfolio, 0),
            2
        ) AS par_60,

        ROUND(
            100.0 * p.par90_principal
            / NULLIF(p.gross_loan_portfolio, 0),
            2
        ) AS par_90,

        ROUND(
            100.0 * c.principal_paid
            / NULLIF(l.disbursement, 0),
            2
        ) AS principal_recovery_rate,

        ROUND(
            100.0 * c.fee_paid
            / NULLIF(l.applied_fee, 0),
            2
        ) AS fee_recovery_rate

    FROM portfolio p

    CROSS JOIN cumulative_loans l
    CROSS JOIN cumulative_collections c;
"""


def get_historical_portfolio(
    report_date: str,
) -> dict:
    """
    Return historical portfolio and risk metrics
    for an exact reporting date.
    """

    from psycopg import IsolationLevel

    # Validate reporting date
    try:
        requested_date = date.fromisoformat(report_date)

    except (ValueError, TypeError):

        return {
            "status": "invalid_date",
            "message": "Use YYYY-MM-DD date format.",
        }

    with get_connection() as conn:

        # Consistent database snapshot across queries
        conn.isolation_level = IsolationLevel.REPEATABLE_READ
        conn.read_only = True

        with conn.cursor() as cursor:
            return _read_historical_portfolio(
                cursor,
                requested_date,
                include_dpd=True,
            )


def _read_historical_portfolio(
    cursor,
    requested_date: date,
    *,
    include_dpd: bool = True,
) -> dict:
    """Read an exact snapshot with a caller-owned cursor.

    The caller must establish a read-only repeatable-read transaction.
    Scalar-only consumers can skip the separate DPD distribution query.
    The public historical API always includes the full distribution.
    """

    cursor.execute(
        HISTORICAL_PORTFOLIO_QUERY,
        (requested_date,),
    )
    result = cursor.fetchone()

    # Do not substitute another reporting date.
    if result is None or result["portfolio_total_loans"] == 0:
        return {
            "status": "data_unavailable",
            "report_date": requested_date.isoformat(),
            "message": (
                "No portfolio snapshot is available "
                "for the requested date."
            ),
        }

    # Avoid mutating the cursor's returned row.
    result = dict(result)

    # Remove internal calculation fields.
    for key in (
        "par30_principal",
        "par60_principal",
        "par90_principal",
    ):
        result.pop(key, None)

    response = {
        "status": "success",
        "data_source": "synthetic",
        "currency": "PKR",
        "calculation_scope": "as_of_date",
        "recovery_rate_scope": "cumulative_as_of_date",
        "report_date": requested_date.isoformat(),
        **serialize_row(result),
    }

    if include_dpd:
        from finsight.risk import DPD_QUERY

        cursor.execute(DPD_QUERY, (requested_date,))
        response["dpd_distribution"] = [
            serialize_row(bucket)
            for bucket in cursor.fetchall()
        ]

    return response


# ==========================================
# LOCAL TESTING
# ==========================================

if __name__ == "__main__":

    print("\nHISTORICAL DATA COVERAGE")
    print("=" * 55)

    print(
        json.dumps(
            get_data_coverage(),
            indent=4,
        )
    )

    print("\nNOVEMBER FINANCIAL PERFORMANCE")
    print("=" * 55)

    print(
        json.dumps(
            get_period_financial_summary(
                "2026-11-01",
                "2026-11-30",
            ),
            indent=4,
        )
    )
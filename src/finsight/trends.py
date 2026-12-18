import json
import re

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from psycopg import IsolationLevel

from finsight.database import get_connection
from finsight.metrics import METRIC_REGISTRY

from finsight.historical import (
    TRANSACTION_START,
    TRANSACTION_END,
    _read_period_financial_summary,
    _read_historical_portfolio,
)


# ==========================================
# METRIC CONFIGURATION
# ==========================================

FLOW_METRICS = frozenset({
    "total_loans",
    "total_disbursement",
    "total_applied_fee",
    "principal_collection",
    "fee_collection",
})

DEFAULT_METRICS = (
    "total_loans",
    "total_disbursement",
    "principal_collection",
    "fee_collection",
    "gross_loan_portfolio",
    "active_loans",
    "overdue_loans",
    "principal_recovery_rate",
    "fee_recovery_rate",
    "delinquency_rate",
    "par_30",
    "par_60",
    "par_90",
)


# ==========================================
# MONTH UTILITIES
# ==========================================

def parse_month(month: str) -> date:
    """Convert YYYY-MM into the first day of the month."""

    if not isinstance(month, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}", month
    ):
        raise ValueError("Use YYYY-MM format.")

    return date.fromisoformat(f"{month}-01")


def get_month_end(month: date) -> date:

    last_day = monthrange(
        month.year, month.month
    )[1]

    return month.replace(day=last_day)


def next_month(month: date) -> date:

    if month.month == 12:
        return date(month.year + 1, 1, 1)

    return date(
        month.year,
        month.month + 1,
        1,
    )


def round_decimal(value: Decimal) -> str:

    return str(
        value.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    )


# ==========================================
# MONTH-OVER-MONTH COMPARISON
# ==========================================

def calculate_change(
    current,
    previous,
    unit: str,
) -> dict:

    if current is None or previous is None:
        return {
            "absolute_change": None,
            "growth_pct": None,
            "percentage_point_change": None,
        }

    current = Decimal(str(current))
    previous = Decimal(str(previous))

    difference = current - previous

    # Percentage-based KPIs are compared
    # using percentage points.

    if unit == "percent":

        return {
            "absolute_change": None,
            "growth_pct": None,
            "percentage_point_change": (
                round_decimal(difference)
            ),
        }

    growth = None

    if previous != 0:

        growth = round_decimal(
            difference / previous * 100
        )

    return {
        "absolute_change": round_decimal(difference),
        "growth_pct": growth,
        "percentage_point_change": None,
    }


# ==========================================
# MONTHLY TREND ANALYTICS
# ==========================================

def get_monthly_trends(
    start_month: str,
    end_month: str,
    metric_ids: list[str] | None = None,
) -> dict:

    """
    Return monthly financial trends and
    month-over-month comparisons.

    Flow metrics:
        Aggregate transactions within each month.

    Stock metrics:
        Use the exact month-end snapshot.

    Recovery rates:
        Use cumulative transactions through month-end.

    Risk ratios:
        Calculate at month-end.
    """

    # Validate requested months

    try:

        start = parse_month(start_month)
        end = parse_month(end_month)

        if start > end:
            raise ValueError(
                "Start month cannot be after end month."
            )

    except (ValueError, TypeError) as error:

        return {
            "status": "invalid_period",
            "message": str(error),
        }

    # Validate available reporting coverage

    if (
        start < TRANSACTION_START
        or get_month_end(end) > TRANSACTION_END
    ):

        return {
            "status": "data_unavailable",
            "requested_start_month": start_month,
            "requested_end_month": end_month,
            "available_start_date": (
                TRANSACTION_START.isoformat()
            ),
            "available_end_date": (
                TRANSACTION_END.isoformat()
            ),
            "message": (
                "Requested months are outside "
                "validated financial coverage."
            ),
        }

    # Select registered financial metrics

    selected_metrics = (
        list(DEFAULT_METRICS)
        if metric_ids is None
        else metric_ids
    )

    if (
        not isinstance(selected_metrics, list)
        or not selected_metrics
        or not all(
            isinstance(m, str)
            for m in selected_metrics
        )
    ):
        return {
            "status": "invalid_metrics",
            "message": "Provide a non-empty list of metric IDs.",
        }

    selected_metrics = list(
        dict.fromkeys(selected_metrics)
    )

    unsupported = [
        metric_id
        for metric_id in selected_metrics
        if (
            metric_id not in METRIC_REGISTRY
            or METRIC_REGISTRY[metric_id].unit
            == "distribution"
        )
    ]

    if unsupported:

        return {
            "status": "unsupported_metrics",
            "metrics": unsupported,
            "message": (
                "Only registered scalar financial "
                "metrics support monthly comparisons."
            ),
        }

    # Initialize monthly results

    monthly_results = []
    previous_metrics = None
    current_month = start

    # All months share one consistent, read-only database snapshot.
    # Both flow and exact month-end portfolio checks are retained,
    # even when the requested metrics are flow-only or stock-only.
    # The monthly tool accepts scalar metrics only: no DPD buckets needed.
    with get_connection() as conn:
        conn.isolation_level = IsolationLevel.REPEATABLE_READ
        conn.read_only = True

        with conn.cursor() as cursor:
            while current_month <= end:

                month_start = current_month
                month_end = get_month_end(current_month)

                # Monthly financial flows

                flows = _read_period_financial_summary(
                    cursor, month_start, month_end,
                )

                if flows["status"] != "success":

                    return {
                        "status": "data_unavailable",
                        "report_month": (
                            current_month.strftime("%Y-%m")
                        ),
                        "details": flows,
                    }

                # Month-end portfolio and risk position

                portfolio = _read_historical_portfolio(
                    cursor, month_end, include_dpd=False,
                )

                if portfolio["status"] != "success":

                    return {
                        "status": "data_unavailable",
                        "report_month": (
                            current_month.strftime("%Y-%m")
                        ),
                        "details": portfolio,
                    }

                # Retrieve canonical metric values

                current_metrics = {}

                for metric_id in selected_metrics:

                    source = (
                        flows
                        if metric_id in FLOW_METRICS
                        else portfolio
                    )

                    if metric_id not in source:

                        return {
                            "status": "contract_error",
                            "metric_id": metric_id,
                            "message": (
                                "Registered metric is missing "
                                "from the analytics response."
                            ),
                        }

                    current_metrics[metric_id] = source[metric_id]

                # Calculate changes against previous month

                comparisons = {}

                if previous_metrics is not None:

                    for metric_id in selected_metrics:

                        unit = METRIC_REGISTRY[metric_id].unit

                        comparisons[metric_id] = calculate_change(
                            current=current_metrics[metric_id],
                            previous=previous_metrics[metric_id],
                            unit=unit,
                        )

                # Store monthly financial results

                monthly_results.append({
                    "report_month": (
                        current_month.strftime("%Y-%m")
                    ),
                    "start_date": month_start.isoformat(),
                    "end_date": month_end.isoformat(),
                    "report_date": month_end.isoformat(),
                    "metrics": current_metrics,
                    "mom_comparison": (
                        comparisons
                        if previous_metrics is not None
                        else None
                    ),
                })

                previous_metrics = current_metrics

                if current_month == end:
                    break

                current_month = next_month(current_month)

    # Return structured financial trends

    return {
        "status": "success",
        "currency": "PKR",
        "data_source": "synthetic",
        "calculation_scope": "monthly_trends",

        "start_month": start_month,
        "end_month": end_month,
        "total_months": len(monthly_results),

        "metric_units": {
            metric_id: METRIC_REGISTRY[metric_id].unit
            for metric_id in selected_metrics
        },

        "calculation_rules": {
            "flow_metrics": "monthly_transaction_totals",
            "stock_metrics": "exact_month_end_snapshot",
            "recovery_rates": "cumulative_as_of_month_end",
            "risk_ratios": "month_end_snapshot",
            "ratio_comparison": "percentage_points",
            "zero_previous_value": "null_growth",
        },

        "monthly_results": monthly_results,
    }


# ==========================================
# LOCAL TESTING
# ==========================================

if __name__ == "__main__":

    result = get_monthly_trends(
        "2026-09",
        "2026-11",
        metric_ids=[
            "total_disbursement",
            "fee_collection",
            "gross_loan_portfolio",
            "active_loans",
            "par_30",
        ],
    )

    print(json.dumps(result, indent=4))
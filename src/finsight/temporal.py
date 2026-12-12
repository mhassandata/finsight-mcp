from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class ReportingPeriod:
    start_date: date
    end_date: date
    label: str


def resolve_reporting_period(
    period: str,
    reference_date: date
) -> ReportingPeriod:

    period = period.strip().lower()
    today = reference_date
    month_start = today.replace(day=1)

    if period == "today":
        start = end = today

    elif period == "yesterday":
        start = end = today - timedelta(days=1)

    elif period == "this month":
        start = month_start
        end = today

    elif period == "last month":
        end = month_start - timedelta(days=1)
        start = end.replace(day=1)

    elif period == "last 30 days":
        start = today - timedelta(days=30)
        end = today - timedelta(days=1)

    elif period == "last 7 days":
        start = today - timedelta(days=7)
        end = today - timedelta(days=1)

    elif period == "this year":
        start = date(today.year, 1, 1)
        end = today

    elif period == "last year":
        start = date(today.year - 1, 1, 1)
        end = date(today.year - 1, 12, 31)

    elif period in ("this quarter", "last quarter"):
        quarter_month = ((today.month - 1) // 3) * 3 + 1
        quarter_start = date(today.year, quarter_month, 1)

        if period == "this quarter":
            start = quarter_start
            end = today
        else:
            end = quarter_start - timedelta(days=1)
            previous_month = ((end.month - 1) // 3) * 3 + 1
            start = date(end.year, previous_month, 1)

    else:
        raise ValueError(
            f"Unsupported reporting period: {period}"
        )

    return ReportingPeriod(start, end, period)


def custom_reporting_period(
    start_date: str,
    end_date: str
) -> ReportingPeriod:

    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)

    if start > end:
        raise ValueError(
            "Start date cannot be after end date."
        )

    return ReportingPeriod(start, end, "custom")
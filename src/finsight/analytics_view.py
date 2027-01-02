"""Typed, bounded, aggregate-only visualization boundary for the synthetic pilot.

No database, credentials, UI, chart parsing, model calls or raw tool arguments.
Financial values come from MCP, not from chat text or invented placeholders.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType

from finsight.tool_response_guard import (
    _parse, _shape, _unwrap, _same, _validate_payload, ToolTrustError, MAX_RESULT_BYTES, _json,
)
from finsight.output_guard import validate_scoped_risk_payload
from finsight.data_entitlement import require_nano_scope
from finsight.metrics import METRIC_REGISTRY

# Explicit certified synthetic window, intentionally not a production date selector.
MONTHS = ("2026-09", "2026-10", "2026-11")
TREND_IDS = (
    "total_disbursement", "principal_collection", "fee_collection",
    "gross_loan_portfolio", "active_loans", "par_30", "par_60", "par_90",
)
RISK_IDS = ("gross_loan_portfolio", "active_loans", "current_loans",
            "overdue_loans", "delinquency_rate", "par_30", "par_60", "par_90")
FLOW_IDS = ("total_disbursement", "principal_collection", "fee_collection")
BUCKET_ORDER = ("0 DPD", "1-30 DPD", "31-60 DPD", "61-90 DPD", "91+ DPD")
OUTPUT_IDS = frozenset(TREND_IDS + RISK_IDS)
UNITS = MappingProxyType({k: METRIC_REGISTRY[k].unit for k in OUTPUT_IDS})


@dataclass(frozen=True, slots=True)
class MetricValue:
    metric_id: str
    value: Decimal | None


@dataclass(frozen=True, slots=True)
class MonthPoint:
    month: str
    metrics: tuple[MetricValue, ...]


@dataclass(frozen=True, slots=True)
class Bucket:
    name: str
    loans: int
    principal: Decimal


@dataclass(frozen=True, slots=True)
class AnalyticsView:
    data_scope: str
    report_date: str
    start_month: str | None
    end_month: str | None
    kpis: tuple[MetricValue, ...]
    monthly: tuple[MonthPoint, ...]
    buckets: tuple[Bucket, ...]
    status: str = "success"


def selection(scope, start, end):
    """Reject any extra scope, partial or out-of-window period before querying."""
    if scope == "nano_loan":
        if start is None and end is None:
            return None
    elif scope == "all_products":
        if type(start) is str and type(end) is str and start in MONTHS and end in MONTHS and start <= end:
            return start, end
    raise ValueError("Invalid dashboard reporting selection.")


def month_end(month):
    y, m = map(int, month.split("-"))
    return date(y, m, monthrange(y, m)[1]).isoformat()


def _get(obj, key):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def payload(raw):
    """Strictly compare both MCP representations; direct dict for local doubles."""
    if _get(raw, "isError") or _get(raw, "is_error"):
        raise ToolTrustError()
    content = _get(raw, "content")
    structured = _get(raw, "structuredContent")
    if structured is None:
        structured = _get(raw, "structured_content")
    p = None
    if content is not None:
        if type(content) is not list or len(content) > 1:
            raise ToolTrustError()
        if content:
            if _get(content[0], "type") != "text":
                raise ToolTrustError()
            p = _parse(_get(content[0], "text"))
    if structured is not None:
        _shape(structured)
        s = _unwrap(structured)
        if len(_json(s).encode("utf-8")) > MAX_RESULT_BYTES:
            raise ToolTrustError()
        if p is not None:
            _same(p, s)
        p = s
    if content is None and structured is None and type(raw) is dict:
        _shape(raw)
        p = _unwrap(raw)
        if len(_json(p).encode("utf-8")) > MAX_RESULT_BYTES:
            raise ToolTrustError()
    if p is None:
        raise ToolTrustError()
    return p


def _value(v, unit):
    if v is None:
        if unit == "loans":
            raise ToolTrustError()
        return None
    if type(v) not in (str, int, float, Decimal):
        raise ToolTrustError()
    d = Decimal(str(v))
    if not d.is_finite() or d < 0 or d > Decimal("1000000000000000000"):
        raise ToolTrustError()
    if unit == "loans" and d != d.to_integral_value():
        raise ToolTrustError()
    if unit == "percent" and d > 100:
        raise ToolTrustError()
    return d


def _metrics(p, ids):
    return tuple(MetricValue(k, _value(p[k], UNITS[k])) for k in ids)


def _buckets(p):
    rows = {r["dpd_bucket"]: r for r in p["dpd_distribution"]}
    out = []
    for b in BUCKET_ORDER:
        if b in rows:
            row = rows[b]
            principal = _value(row["outstanding_principal"], "PKR")
            if principal is None:
                raise ToolTrustError()
            out.append(Bucket(b, int(_value(row["loan_count"], "loans")), principal))
    if sum(b.loans for b in out) != p["active_loans"]:
        raise ToolTrustError()
    # The snapshot GLP and DPD buckets represent the same open principal.
    if sum((b.principal for b in out), Decimal(0)) != _value(p["gross_loan_portfolio"], "PKR"):
        raise ToolTrustError()
    return tuple(out)


def unavailable(scope, report, dates):
    return AnalyticsView(scope, report, *(dates or (None, None)), (), (), (), "unavailable")


def scoped_view(raw, latest):
    p = payload(raw)
    # The server adds data_source/scope even to an empty scoped result.
    # This fixed subset is safe to show as unavailable; no error text escapes.
    if p.get("status") == "no_data":
        require_nano_scope(p)
        if not set(p) <= {"status", "message", "data_scope", "data_source"}:
            raise ToolTrustError()
        return unavailable("nano_loan", latest, None)
    clean = validate_scoped_risk_payload(p)
    if clean["report_date"] != latest:
        raise ToolTrustError()
    return AnalyticsView("nano_loan", latest, None, None,
                         _metrics(clean, RISK_IDS), (), _buckets(clean))


def full_view(trend_raw, snapshot_raw, start, end):
    dates = selection("all_products", start, end)
    report = month_end(end)
    args = {"start_month": start, "end_month": end, "metric_ids": list(TREND_IDS)}
    trend = _validate_payload("get_monthly_trends", payload(trend_raw), args)
    if trend.get("status") == "data_unavailable":
        return unavailable("all_products", report, dates)
    if trend.get("status") != "success":
        raise ToolTrustError()
    snap = _validate_payload("get_historical_portfolio", payload(snapshot_raw), {"report_date": report})
    if snap.get("status") == "data_unavailable":
        return unavailable("all_products", report, dates)
    if snap.get("status") != "success":
        raise ToolTrustError()
    points = tuple(MonthPoint(r["report_month"], _metrics(r["metrics"], TREND_IDS))
                   for r in trend["monthly_results"])
    last = {m.metric_id:m.value for m in points[-1].metrics}
    risk = _metrics(snap, RISK_IDS)
    for m in risk:
        if m.metric_id in last and last[m.metric_id] != m.value:
            raise ToolTrustError()
    # Display flow cards for the SELECTED interval; stocks remain end-of-period.
    totals = []
    for k in FLOW_IDS:
        vs = [next(m.value for m in row.metrics if m.metric_id == k) for row in points]
        totals.append(MetricValue(k, None if any(v is None for v in vs) else sum(vs, Decimal(0))))
    return AnalyticsView("all_products", report, start, end,
                         risk + tuple(totals), points, _buckets(snap))

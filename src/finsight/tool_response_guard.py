"""Validate model-bound FinSight tool responses as data, not instructions.

Only local SSOT text or fixed literals and typed aggregate values are allowed.
This is a versioned contract for the current synthetic dataset, not a proof of
the accuracy of an authenticated server's numbers.
"""
from calendar import monthrange
from datetime import date
import json
import math
import re

from finsight.metrics import METRIC_REGISTRY, get_metric_definition, list_business_metrics
from finsight.semantic import resolve_business_term
from finsight.temporal import custom_reporting_period, resolve_reporting_period
from finsight.tool_contracts import CONTRACTS, minimize_reflected_input
from finsight.rbac import ALL_TOOLS

MAX_RESULT_BYTES = 262144
MAX_ITEMS = 4096
MAX_DEPTH = 12
REJECTED = "Tool response rejected by FinSight trust boundary."


class ToolTrustError(RuntimeError):
    def __init__(self):
        super().__init__(REJECTED)


def _require(condition):
    if not condition:
        raise ToolTrustError()


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        _require(key not in obj)
        obj[key] = value
    return obj


def _constant(_value):
    raise ToolTrustError()


def _shape(value, depth=0, budget=None):
    """Bound nested JSON and require finite numbers before policy validation."""
    if budget is None:
        budget = [MAX_ITEMS]
    budget[0] -= 1
    _require(depth <= MAX_DEPTH and budget[0] >= 0)
    if type(value) is dict:
        for key, child in value.items():
            _require(type(key) is str and len(key) <= 128)
            _shape(child, depth+1, budget)
    elif type(value) is list:
        for child in value:
            _shape(child, depth+1, budget)
    elif type(value) is str:
        _require(len(value) <= 4096)
    elif type(value) is float:
        _require(math.isfinite(value))
    elif type(value) is int:
        _require(abs(value) < 10**40)
    else:
        _require(value is None or type(value) is bool)


def _parse(text):
    _require(type(text) is str and len(text) <= MAX_RESULT_BYTES)
    try:
        _require(len(text.encode("utf-8")) <= MAX_RESULT_BYTES)
        value = json.loads(text, object_pairs_hook=_unique, parse_constant=_constant)
        _shape(value)
        return _unwrap(value)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ToolTrustError() from None


def _unwrap(payload):
    _require(type(payload) is dict)
    if set(payload) == {"result"}:
        payload = payload["result"]
    _require(type(payload) is dict)
    return payload


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _same(a, b):
    # Also normalizes trusted local tuple-valued registry metadata to JSON arrays.
    _require(_json(a) == _json(b))


def _keys(obj, required, optional=()):
    _require(type(obj) is dict and set(required) <= set(obj)
             and set(obj) <= set(required) | set(optional))


def _date(v, nullable=False):
    if v is None and nullable:
        return
    _require(type(v) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v))
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ToolTrustError() from None


def _month(v):
    _require(type(v) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}", v))
    _date(v + "-01")


def _number(v):
    if v is None:
        return
    if type(v) is str:
        _require(len(v) <= 80 and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", v))
    else:
        _require(type(v) in (int, float) and (type(v) is int or math.isfinite(v)))


def _count(v):
    _require(type(v) is int and v >= 0)


def _date_fields(p, *names, nullable=False):
    for name in names:
        _date(p[name], nullable=nullable)


def _range(p):
    _keys(p, ("start_date", "end_date"))
    _date_fields(p, "start_date", "end_date")


LENDING = frozenset({
    "total_loans", "total_disbursement", "total_applied_fee", "principal_collection",
    "fee_collection", "open_loans", "closed_loans", "outstanding_principal",
    "outstanding_fee", "total_outstanding",
})
PORTFOLIO = frozenset({
    "total_loans", "active_loans", "closed_loans", "gross_loan_portfolio",
    "outstanding_fee", "total_outstanding", "avg_outstanding_balance",
    "loan_closure_rate", "principal_recovery_rate", "fee_recovery_rate",
})
RISK = frozenset({
    "active_loans", "current_loans", "overdue_loans", "delinquency_rate",
    "avg_dpd", "gross_loan_portfolio", "risk_exposure", "par_30", "par_60", "par_90",
})
FLOW = frozenset({
    "total_loans", "total_disbursement", "total_applied_fee",
    "principal_collection", "fee_collection", "total_collection",
})
HISTORICAL = ((RISK | PORTFOLIO) - {"total_loans"}) | {
    "portfolio_total_loans", "outstanding_principal", "portfolio_outstanding_fee",
    "portfolio_total_outstanding",
}
COUNTS = frozenset({
    "total_loans", "open_loans", "closed_loans", "active_loans", "current_loans",
    "overdue_loans", "portfolio_total_loans", "loan_count",
})
BUCKETS = ("0 DPD", "1-30 DPD", "31-60 DPD", "61-90 DPD", "91+ DPD")
DATA = {"currency", "data_source"}
# Versioned local contract; keep in sync with trends.DEFAULT_METRICS.
# No database module needs to be imported by the client validator.
DEFAULT_TREND_METRICS = frozenset({
    "total_loans", "total_disbursement", "principal_collection",
    "fee_collection", "gross_loan_portfolio", "active_loans",
    "overdue_loans", "principal_recovery_rate", "fee_recovery_rate",
    "delinquency_rate", "par_30", "par_60", "par_90",
})
MONTH_RULES = {
    "flow_metrics": "monthly_transaction_totals",
    "stock_metrics": "exact_month_end_snapshot",
    "recovery_rates": "cumulative_as_of_month_end",
    "risk_ratios": "month_end_snapshot",
    "ratio_comparison": "percentage_points",
    "zero_previous_value": "null_growth",
}
SAFE_MESSAGES = {
    "no_data": "No financial data is available for the request.",
    "data_unavailable": "Data is unavailable for the requested reporting period.",
    "invalid_period": "The requested reporting period is invalid.",
    "invalid_date": "The requested reporting date is invalid.",
    "invalid_metrics": "The requested metric selection is invalid.",
    "unsupported_metrics": "Only registered scalar metrics support monthly comparisons.",
    "contract_error": "A registered metric is missing from the analytics response.",
}


def _metrics(p, names):
    for key in names:
        if key in COUNTS:
            _count(p[key])
        else:
            _number(p[key])


def _buckets(rows):
    _require(type(rows) is list and len(rows) <= len(BUCKETS))
    seen = set()
    for row in rows:
        _keys(row, {"dpd_bucket", "loan_count", "outstanding_principal",
                    "outstanding_fee", "total_outstanding"})
        b = row["dpd_bucket"]
        _require(type(b) is str and b in BUCKETS and b not in seen)
        seen.add(b)
        _metrics(row, set(row) - {"dpd_bucket"})


def _data_headers(p):
    _require(p["currency"] == "PKR" and p["data_source"] == "synthetic")


def _error_payload(tool, p, args):
    """Preserve safe structured dates/statuses; never forward free-text errors."""
    status = p.get("status")
    common = {"status"}
    if status == "no_data" and tool in {
        "get_lending_summary", "get_portfolio_summary", "get_risk_summary"
    }:
        _keys(p, common, {"message"})
    elif status in {"invalid_period", "invalid_date", "invalid_metrics", "unsupported_metrics"}:
        supported = {
            "resolve_reporting_period": {"invalid_period"},
            "get_period_financial_summary": {"invalid_period"},
            "get_historical_portfolio": {"invalid_date"},
            "get_monthly_trends": {"invalid_period", "invalid_metrics", "unsupported_metrics"},
        }
        _require(status in supported.get(tool, set()))
        _keys(p, common, {"message"})
    elif status == "contract_error" and tool == "get_monthly_trends":
        _keys(p, common | {"metric_id"}, {"message"})
        _require(type(p["metric_id"]) is str and p["metric_id"] in METRIC_REGISTRY)
    elif status == "data_unavailable":
        if tool == "get_historical_portfolio":
            _keys(p, common | {"report_date"}, {"message"})
            _date(p["report_date"])
            _require(p["report_date"] == args.get("report_date"))
        elif tool == "get_period_financial_summary":
            _keys(p, common | {"requested_period", "available_period"}, {"message"})
            _range(p["requested_period"]); _range(p["available_period"])
            _same(p["requested_period"], {k: args[k] for k in ("start_date", "end_date")})
        elif tool == "get_monthly_trends":
            if "details" in p:
                _keys(p, common | {"report_month", "details"})
                _month(p["report_month"])
                _require(args["start_month"] <= p["report_month"] <= args["end_month"])
                details = p["details"]
                _require(type(details) is dict and details.get("status") == "data_unavailable")
                if "report_date" in details:
                    y, m = map(int, p["report_month"].split("-"))
                    d = date(y, m, monthrange(y, m)[1]).isoformat()
                    clean = _error_payload("get_historical_portfolio", details, {"report_date": d})
                else:
                    month = p["report_month"] + "-01"
                    y, m = map(int, p["report_month"].split("-"))
                    clean = _error_payload("get_period_financial_summary", details,
                                            {"start_date": month,
                                             "end_date": date(y,m,monthrange(y,m)[1]).isoformat()})
                return {"status": status, "report_month": p["report_month"], "details": clean,
                        "message": SAFE_MESSAGES[status]}
            _keys(p, common | {"requested_start_month", "requested_end_month",
                              "available_start_date", "available_end_date"}, {"message"})
            _month(p["requested_start_month"]); _month(p["requested_end_month"])
            _date_fields(p, "available_start_date", "available_end_date")
            _require(p["requested_start_month"] == args.get("start_month")
                     and p["requested_end_month"] == args.get("end_month"))
        else:
            raise ToolTrustError()
    else:
        raise ToolTrustError()
    return {**{k: v for k, v in p.items() if k != "message"},
            "message": SAFE_MESSAGES[status]}


def _validate_payload(tool, p, args):
    # Semantic and registry strings must exactly match trusted local SSOT.
    if tool in {"resolve_business_term", "get_metric_definition", "list_business_metrics"}:
        if tool == "resolve_business_term":
            expected = resolve_business_term(args["term"])
        elif tool == "get_metric_definition":
            expected = get_metric_definition(args["metric_id"])
        else:
            expected = list_business_metrics(args.get("category"))
        _same(p, minimize_reflected_input(tool, expected))
        return p

    status = p.get("status")
    _require(status is None or type(status) is str)
    if status in SAFE_MESSAGES:
        return _error_payload(tool, p, args)
    if tool == "get_server_status":
        _keys(p, {"server_name","status","stage","database_connected","database_name",
                  "database_user","read_only","health_check_latency_ms","latest_report_date",
                  "data_source","available_tools"}, {"message"})
        _require(status in {"healthy","degraded"} and p["server_name"] == "FinSight MCP"
                 and p["stage"] == "temporal_intelligence" and p["data_source"] == "synthetic"
                 and p["database_name"] in (None,"finsight_db")
                 and p["database_user"] in (None,"finsight_reader")
                 and type(p["database_connected"]) is bool
                 and (p["read_only"] is None or type(p["read_only"]) is bool)
                 and type(p["available_tools"]) is list
                 and all(type(x) is str for x in p["available_tools"])
                 and len(p["available_tools"]) == len(ALL_TOOLS)
                 and set(p["available_tools"]) == ALL_TOOLS)
        _number(p["health_check_latency_ms"])
        _date(p["latest_report_date"], nullable=True)
        return {**{k:v for k,v in p.items() if k != "message"},
                **({"message":"Database health check is degraded."} if status=="degraded" else {})}

    if tool == "resolve_reporting_period":
        _keys(p, {"status","period","reference_date","start_date","end_date","period_days",
                  "timezone","coverage_validated"})
        _require(status=="success" and p["timezone"]=="Asia/Karachi"
                 and p["coverage_validated"] is False)
        _date_fields(p,"reference_date","start_date","end_date")
        _count(p["period_days"])
        reference = args.get("reference_date") or p["reference_date"]
        _require(reference == p["reference_date"])
        period = args["period"].strip().lower()
        resolved = (custom_reporting_period(args["start_date"], args["end_date"])
                    if period=="custom" else resolve_reporting_period(period,date.fromisoformat(reference)))
        _require(p["period"] == resolved.label and p["start_date"] == resolved.start_date.isoformat()
                 and p["end_date"] == resolved.end_date.isoformat()
                 and p["period_days"] == (resolved.end_date-resolved.start_date).days+1)
        return p

    if tool == "get_data_coverage":
        _keys(p, DATA | {"status","validated_transaction_coverage","observed_data_coverage"})
        _require(status=="success")
        _data_headers(p); _range(p["validated_transaction_coverage"])
        rows=p["observed_data_coverage"]
        _require(type(rows) is list and len(rows)==3)
        sources=set()
        for row in rows:
            _keys(row, {"data_source","start_date","end_date","total_records","snapshot_days"})
            source=row["data_source"]
            _require(type(source) is str and source in {"loan_disbursements","loan_repayments","portfolio_snapshots"}
                     and source not in sources)
            sources.add(source)
            _date_fields(row,"start_date","end_date",nullable=True)
            _count(row["total_records"])
            if row["snapshot_days"] is not None:
                _count(row["snapshot_days"])
        return p

    latest = {"get_lending_summary":LENDING, "get_portfolio_summary":PORTFOLIO,
              "get_risk_summary":RISK}
    if tool in latest:
        columns=latest[tool]
        _keys(p, DATA | columns | {"report_date"} | ({"dpd_distribution"} if tool=="get_risk_summary" else set()),
              {"status"} | ({"total_collection"} if tool=="get_lending_summary" else set()))
        _require(status in (None,"success"))
        _data_headers(p); _date(p["report_date"]); _metrics(p,columns)
        if "total_collection" in p:
            _number(p["total_collection"])
        if tool=="get_risk_summary":
            _buckets(p["dpd_distribution"])
        return p

    if tool=="get_period_financial_summary":
        _keys(p, DATA | FLOW | {"status","calculation_scope","start_date","end_date","period_days"})
        _require(status=="success" and p["calculation_scope"]=="date_range")
        _data_headers(p); _metrics(p,FLOW); _date_fields(p,"start_date","end_date")
        _count(p["period_days"])
        _require(p["start_date"]==args.get("start_date") and p["end_date"]==args.get("end_date")
                 and p["period_days"]==(date.fromisoformat(p["end_date"])-date.fromisoformat(p["start_date"])).days+1)
        return p

    if tool=="get_historical_portfolio":
        _keys(p, DATA | HISTORICAL | {"status","calculation_scope","recovery_rate_scope","report_date","dpd_distribution"})
        _require(status=="success" and p["calculation_scope"]=="as_of_date"
                 and p["recovery_rate_scope"]=="cumulative_as_of_date")
        _data_headers(p); _metrics(p,HISTORICAL); _buckets(p["dpd_distribution"])
        _date(p["report_date"]); _require(p["report_date"]==args.get("report_date"))
        return p

    if tool=="get_monthly_trends":
        _keys(p, DATA | {"status","calculation_scope","start_month","end_month","total_months",
                         "metric_units","calculation_rules","monthly_results"})
        _require(status=="success" and p["calculation_scope"]=="monthly_trends")
        _data_headers(p); _same(p["calculation_rules"],MONTH_RULES)
        _month(p["start_month"]); _month(p["end_month"])
        _require(p["start_month"]==args.get("start_month") and p["end_month"]==args.get("end_month"))
        units=p["metric_units"]
        _require(type(units) is dict and 1<=len(units)<=32)
        for key, unit in units.items():
            _require(key in METRIC_REGISTRY and METRIC_REGISTRY[key].unit==unit and unit!="distribution")
        # The default selection is also host-owned, not chosen by tool output.
        requested = args.get("metric_ids")
        _require(set(units) == set(DEFAULT_TREND_METRICS if requested is None else requested))
        _count(p["total_months"])
        rows=p["monthly_results"]
        _require(type(rows) is list and 1<=len(rows)<=120 and len(rows)==p["total_months"])
        expected=p["start_month"]
        for i,row in enumerate(rows):
            _keys(row, {"report_month","start_date","end_date","report_date","metrics","mom_comparison"})
            _month(row["report_month"])
            _require(row["report_month"]==expected)
            y,m=map(int,expected.split("-"))
            end=date(y,m,monthrange(y,m)[1]).isoformat()
            _require((row["start_date"],row["end_date"],row["report_date"]) == (expected+"-01",end,end))
            _keys(row["metrics"],set(units)); _metrics(row["metrics"],set(units))
            if i==0:
                _require(row["mom_comparison"] is None)
            else:
                _keys(row["mom_comparison"], set(units))
                for change in row["mom_comparison"].values():
                    _keys(change,{"absolute_change","growth_pct","percentage_point_change"})
                    for v in change.values(): _number(v)
            if i+1<len(rows):
                expected=date(y+(m==12),m%12+1,1).isoformat()[:7]
        _require(rows[-1]["report_month"]==p["end_month"])
        return p
    raise ToolTrustError()


def validate_tool_result(tool, args, result):
    """Return a fresh SDK result with both model-visible representations safe."""
    from mcp.types import CallToolResult, TextContent
    try:
        _require(type(tool) is str and tool in CONTRACTS and type(args) is dict)
        _require(not _get(result,"isError",False) and not _get(result,"is_error",False))
        content=_get(result,"content")
        _require(type(content) is list and len(content)<=1)
        structured=_get(result,"structuredContent")
        if structured is None:
            structured=_get(result,"structured_content")
        text=None
        p=None
        if content:
            _require(_get(content[0],"type")=="text")
            text=_get(content[0],"text")
            p=_parse(text)
        if structured is not None:
            _shape(structured)
            s=_unwrap(structured)
            _require(len(_json(s).encode("utf-8"))<=MAX_RESULT_BYTES)
            # Compare raw views BEFORE dropping messages. Never trust conflicting representations.
            if p is not None: _same(p,s)
            else: p=s
        _require(p is not None)
        clean=_validate_payload(tool,p,args)
        # Keep valid JSON text lexemes, but construct a fresh SDK object:
        # no untrusted _meta, annotations, resources or arbitrary fields.
        safe_text=text if text is not None and _json(clean)==_json(p) else _json(clean)
        fields=CallToolResult.model_fields
        kwargs={"content":[TextContent(type="text",text=safe_text)]}
        if structured is not None:
            key="structuredContent" if "structuredContent" in fields else "structured_content"
            kwargs[key]=clean
        kwargs["isError" if "isError" in fields else "is_error"]=False
        return CallToolResult(**kwargs)
    except ToolTrustError:
        raise
    except Exception:
        raise ToolTrustError() from None

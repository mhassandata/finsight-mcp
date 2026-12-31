"""Strict application-level MCP argument contracts.

Authorization and audit surround this layer. This validates the Python
arguments delivered by the MCP SDK, not the raw transport envelope.
"""
from datetime import date
from functools import wraps
from inspect import Parameter, signature
import re
from types import MappingProxyType

INVALID_ARGUMENTS = "Invalid tool arguments."

class InvalidToolArguments(ValueError):
    def __init__(self):
        super().__init__(INVALID_ARGUMENTS)


# (field name, validation kind, optional). No caller-supplied identity,
# connection, SQL, scope, or policy values belong in any tool contract.
CONTRACTS = MappingProxyType({
    "get_server_status": (),
    "get_lending_summary": (),
    "get_portfolio_summary": (),
    "get_risk_summary": (),
    "get_data_coverage": (),
    "list_business_metrics": (("category", "identifier", True),),
    "get_metric_definition": (("metric_id", "identifier", False),),
    "resolve_business_term": (("term", "term", False),),
    "resolve_reporting_period": (
        ("period", "period", False), ("reference_date", "date", True),
        ("start_date", "date", True), ("end_date", "date", True),
    ),
    "get_period_financial_summary": (
        ("start_date", "date", False), ("end_date", "date", False),
    ),
    "get_historical_portfolio": (("report_date", "date", False),),
    "get_monthly_trends": (
        ("start_month", "month", False), ("end_month", "month", False),
        ("metric_ids", "metric_list", True),
    ),
})
PERIODS = frozenset({
    "today", "yesterday", "this month", "last month", "last 7 days",
    "last 30 days", "this quarter", "last quarter", "this year",
    "last year", "custom",
})
MAX_TERM_LENGTH = 128
MAX_IDENTIFIER_LENGTH = 64
MAX_METRIC_IDS = 32
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]*", re.ASCII)
TERM = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _%()./\-]*", re.ASCII)
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
MONTH = re.compile(r"[0-9]{4}-[0-9]{2}", re.ASCII)


def _text(value, max_length):
    if (type(value) is not str or not 1 <= len(value) <= max_length
            or any(not 32 <= ord(c) <= 126 for c in value)):
        raise InvalidToolArguments()
    return value.strip()


def _identifier(value, *, canonical=False):
    cleaned = _text(value, MAX_IDENTIFIER_LENGTH)
    if not IDENTIFIER.fullmatch(cleaned):
        raise InvalidToolArguments()
    if canonical and value != cleaned.lower():
        raise InvalidToolArguments()


def _validate(kind, value):
    if kind == "identifier":
        _identifier(value)
    elif kind == "term":
        if not TERM.fullmatch(_text(value, MAX_TERM_LENGTH)):
            raise InvalidToolArguments()
    elif kind == "period":
        if _text(value, 32).lower() not in PERIODS:
            raise InvalidToolArguments()
    elif kind in ("date", "month"):
        regex, length = (DATE, 10) if kind == "date" else (MONTH, 7)
        if type(value) is not str or len(value) != length or not regex.fullmatch(value):
            raise InvalidToolArguments()
        try:
            date.fromisoformat(value if kind == "date" else value + "-01")
        except ValueError:
            raise InvalidToolArguments() from None
    elif kind == "metric_list":
        if type(value) is not list or not 1 <= len(value) <= MAX_METRIC_IDS:
            raise InvalidToolArguments()
        for metric in value:
            _identifier(metric, canonical=True)
    else:
        raise RuntimeError("Unknown tool contract kind.")


def minimize_reflected_input(tool_name, result):
    """Remove known caller-controlled echo fields; preserve trusted KPI data.

    This is deliberately not a generic sanitizer for model output or databases.
    """
    if not isinstance(result, dict):
        return result
    if tool_name == "resolve_business_term":
        return {k: v for k, v in result.items()
                if k not in ("input_term", "normalized_term")}
    if tool_name == "get_metric_definition" and result.get("status") == "not_found":
        return {k: v for k, v in result.items() if k != "metric_id"}
    if tool_name == "get_monthly_trends" and result.get("status") == "unsupported_metrics":
        return {k: v for k, v in result.items() if k != "metrics"}
    if tool_name == "resolve_reporting_period" and result.get("status") == "invalid_period":
        return {**result, "message": "The requested reporting period is invalid."}
    return result


def guard_tool_arguments(function):
    """Fail closed on an unregistered or changed function signature."""
    name = function.__name__
    if name not in CONTRACTS:
        raise RuntimeError("Missing MCP tool contract.")
    contract = CONTRACTS[name]
    sig = signature(function)
    if tuple(sig.parameters) != tuple(field for field, _, _ in contract):
        raise RuntimeError("MCP tool contract signature mismatch.")
    for field, _, optional in contract:
        param = sig.parameters[field]
        if (param.kind is not Parameter.POSITIONAL_OR_KEYWORD
                or param.default is not (None if optional else Parameter.empty)):
            raise RuntimeError("MCP tool contract signature mismatch.")

    @wraps(function)
    def validated(*args, **kwargs):
        try:
            bound = sig.bind(*args, **kwargs)
        except TypeError:
            raise InvalidToolArguments() from None
        bound.apply_defaults()
        for field, kind, optional in contract:
            value = bound.arguments[field]
            if optional and value is None:
                continue
            _validate(kind, value)
        # Retain business-level unavailable and reversed-range behavior.
        # No user-controlled content is passed into identity or scope selection.
        return minimize_reflected_input(name, function(*args, **kwargs))

    return validated

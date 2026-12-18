"""LLM-only, reversible MCP text payload compaction and byte telemetry.

Raw MCP results, structured content, tool arguments and deterministic paths
remain unchanged. No financial value, status, date or metric rule is removed.
"""
import json
from contextlib import contextmanager
from contextvars import ContextVar

PAYLOAD_MODES = ("original", "compact")
KNOWN_TOOLS = frozenset({
    "get_server_status", "get_lending_summary", "get_portfolio_summary",
    "get_risk_summary", "list_business_metrics", "get_metric_definition",
    "resolve_business_term", "get_data_coverage", "resolve_reporting_period",
    "get_period_financial_summary", "get_historical_portfolio", "get_monthly_trends",
})
METRIC_COLUMNS = (
    "metric_id", "display_name", "category", "unit", "mcp_tool",
    "metric_type", "temporal_scope", "current_scope",
)
_LIST_KEYS = {"status", "registry_version", "total_metrics", "category", "metrics"}
_OK_STATUSES = {"success", "resolved", "ambiguous"}
_SCOPE = ContextVar("finsight_llm_payload_scope", default=None)


def _get(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _reject_constant(value):
    raise ValueError(f"Non-JSON constant: {value}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _parse(text):
    return json.loads(text, object_pairs_hook=_unique_object,
                      parse_constant=_reject_constant)


def _minify_json(text):
    """Remove only insignificant JSON whitespace, preserving all number lexemes."""
    output = []
    in_string = escaped = False
    for char in text:
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
            output.append(char)
        elif char not in " \t\r\n":
            output.append(char)
    return "".join(output)


def _columnar_discovery(payload):
    """Convert the known registry discovery schema into lossless named rows."""
    if not isinstance(payload, dict) or set(payload) != _LIST_KEYS:
        return None
    if (payload["status"] != "success" or
            not isinstance(payload["registry_version"], str) or
            not isinstance(payload["category"], str) or
            type(payload["total_metrics"]) is not int):
        return None
    rows = payload["metrics"]
    if not isinstance(rows, list) or not rows or len(rows) != payload["total_metrics"]:
        return None
    if any(not isinstance(row, dict) or set(row) != set(METRIC_COLUMNS)
           or not all(isinstance(row[key], str) for key in METRIC_COLUMNS)
           for row in rows):
        return None
    return {
        **{key: value for key, value in payload.items() if key != "metrics"},
        "metrics_format": "Each metric_rows entry follows metric_columns order.",
        "metric_columns": list(METRIC_COLUMNS),
        "metric_rows": [[row[key] for key in METRIC_COLUMNS] for row in rows],
    }


def compact_text(tool_name, text):
    """Return a strictly smaller equivalent representation, or original text.

    Only metric discovery has a different, self-describing structure.
    All other known successful JSON responses keep their exact field structure.
    Errors, unknown schemas and non-JSON content are not rewritten.
    """
    if tool_name not in KNOWN_TOOLS or not isinstance(text, str):
        return text, "unknown_tool"
    try:
        parsed = _parse(text)
    except (ValueError, TypeError, RecursionError):
        return text, "non_json"
    if not isinstance(parsed, dict):
        return text, "unsupported_shape"
    wrapped = set(parsed) == {"result"} and isinstance(parsed["result"], dict)
    payload = parsed["result"] if wrapped else parsed
    # Preserve business-level errors, missing data, and degraded status exactly.
    if "status" in payload and (not isinstance(payload["status"], str)
                                or payload["status"] not in _OK_STATUSES):
        return text, "business_status"

    proposed = _minify_json(text)
    strategy = "json_minify"
    if tool_name == "list_business_metrics":
        discovery = _columnar_discovery(payload)
        if discovery is not None:
            encoded = json.dumps(
                {"result": discovery} if wrapped else discovery,
                ensure_ascii=False, separators=(",", ":"),
            )
            if len(encoded.encode("utf-8")) < len(proposed.encode("utf-8")):
                proposed, strategy = encoded, "registry_columns"
    if len(proposed.encode("utf-8")) >= len(text.encode("utf-8")):
        return text, "already_compact"
    return proposed, strategy


def expand_discovery(payload):
    """Recover the original registry list from a compact discovery response."""
    if isinstance(payload, dict) and set(payload) == {"result"}:
        return {"result": expand_discovery(payload["result"])}
    if not isinstance(payload, dict) or "metric_rows" not in payload:
        return payload
    columns = payload["metric_columns"]
    rows = payload["metric_rows"]
    if columns != list(METRIC_COLUMNS) or len(rows) != payload["total_metrics"]:
        raise ValueError("Invalid compact discovery schema")
    return {
        **{key: value for key, value in payload.items()
           if key not in ("metrics_format", "metric_columns", "metric_rows")},
        "metrics": [dict(zip(columns, row, strict=True)) for row in rows],
    }


def adapt_result(tool_name, result, mode, *, structured_selected=False):
    """Return (SDK result, metadata) without mutating the original SDK object.

    This adapter uses the SDK text-content path only. If structured content is
    selected, or content is mixed/unrecognized, pass through without claiming
    text-byte savings. The original structured content and metadata are retained.
    """
    if mode not in PAYLOAD_MODES:
        raise ValueError("Unsupported payload mode")
    record = {"name": tool_name, "strategy": "unmeasured",
              "original_text_bytes": None, "llm_text_bytes": None,
              "compacted": False}
    if structured_selected:
        record["strategy"] = "structured_passthrough"
        return result, record
    content = _get(result, "content")
    if not isinstance(content, (list, tuple)) or len(content) != 1:
        record["strategy"] = "mixed_or_empty_content"
        return result, record
    block = content[0]
    text = _get(block, "text")
    if _get(block, "type") != "text" or not isinstance(text, str):
        record["strategy"] = "non_text_content"
        return result, record
    try:
        size = len(text.encode("utf-8"))
    except UnicodeError:
        record["strategy"] = "unencodable_text"
        return result, record
    record.update(original_text_bytes=size, llm_text_bytes=size)
    if _get(result, "isError", False) or _get(result, "is_error", False):
        record["strategy"] = "mcp_error"
        return result, record
    if mode == "original":
        record["strategy"] = "original"
        return result, record
    try:
        compacted, strategy = compact_text(tool_name, text)
        record["strategy"] = strategy
        if compacted == text:
            return result, record
        # SDK tool calls return pydantic MCP types. Only copy the text block;
        # do not reconstruct SDK schemas or alter structuredContent.
        if not callable(getattr(block, "model_copy", None)) or not callable(
                getattr(result, "model_copy", None)):
            record["strategy"] = "unsupported_sdk_type"
            return result, record
        updated_block = block.model_copy(update={"text": compacted})
        updated_result = result.model_copy(update={"content": [updated_block]})
    except (ValueError, TypeError, AttributeError, RecursionError, UnicodeError):
        record["strategy"] = "adapter_passthrough"
        return result, record
    record.update(llm_text_bytes=len(compacted.encode("utf-8")), compacted=True)
    return updated_result, record


@contextmanager
def llm_payload_scope(mode, records):
    """Activate transformation only in Runner.run's task context."""
    if mode not in PAYLOAD_MODES:
        raise ValueError("Unsupported payload mode")
    token = _SCOPE.set((mode, records))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def payload_server_class(base_class):
    """Compose with the existing raw MCP profiler without editing that profiler."""
    class PayloadServer(base_class):
        async def call_tool(self, *args, **kwargs):
            # Base class (possibly profiled) observes the raw tool response first.
            result = await super().call_tool(*args, **kwargs)
            scope = _SCOPE.get()
            if scope is None:
                return result
            mode, records = scope
            tool_name = args[0] if args else kwargs.get("tool_name", kwargs.get("name"))
            adapted, record = adapt_result(
                tool_name, result, mode,
                structured_selected=bool(getattr(self, "use_structured_content", False)),
            )
            records.append(record)
            return adapted
    return PayloadServer


def summarize_payload(records):
    measured = [r for r in records if r["original_text_bytes"] is not None]
    before = sum(r["original_text_bytes"] for r in measured)
    after = sum(r["llm_text_bytes"] for r in measured)
    return {
        "observed_llm_tool_calls": len(records),
        "measured_single_text_calls": len(measured),
        "unmeasured_calls": len(records) - len(measured),
        "compacted_calls": sum(int(r["compacted"]) for r in records),
        "original_text_bytes": before,
        "llm_text_bytes": after,
        "saved_text_bytes": before - after,
        "text_reduction_pct": round(100 * (before - after) / before, 2) if before else None,
        "measurement_scope": "Single MCP text block UTF-8 bytes; excludes API envelope and tokens",
    }


def demo():
    """Measure representative responses generated by the local SSOT (no database/API)."""
    from finsight.metrics import list_business_metrics, get_metric_definition
    from finsight.semantic import resolve_business_term
    examples = [
        ("list_business_metrics", list_business_metrics()),
        ("list_business_metrics", list_business_metrics("risk")),
        ("resolve_business_term", resolve_business_term("GLP")),
        ("resolve_business_term", resolve_business_term("recovery rate")),
        ("resolve_business_term", resolve_business_term("revenue")),
        ("get_metric_definition", get_metric_definition("par_30")),
    ]
    rows = []
    for name, payload in examples:
        # Representative pretty-printed serialization, not observed API data.
        original = json.dumps(payload, ensure_ascii=False, indent=2)
        compacted, strategy = compact_text(name, original)
        assert expand_discovery(json.loads(compacted)) == json.loads(original)
        rows.append({
            "name": name, "status": payload["status"], "strategy": strategy,
            "original_text_bytes": len(original.encode("utf-8")),
            "llm_text_bytes": len(compacted.encode("utf-8")),
            "compacted": original != compacted,
        })
    print(json.dumps({"examples": rows, "summary": summarize_payload(rows),
                      "note": "Representative offline serialization only; live evaluation measures actual MCP text."},
                     indent=2))


if __name__ == "__main__":
    demo()

"""Opt-in client-side MCP profiling and offline evaluation report analysis."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import perf_counter

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def latency_stats(values):
    """Seconds; P95 uses nearest-rank (conservative for small samples)."""
    values = sorted(values)
    if not values:
        return {"count": 0, "mean_seconds": None, "p50_seconds": None,
                "p95_seconds": None, "max_seconds": None}
    return {"count": len(values), "mean_seconds": round(mean(values), 6),
            "p50_seconds": round(median(values), 6),
            "p95_seconds": round(values[ceil(.95 * len(values)) - 1], 6),
            "max_seconds": round(values[-1], 6)}


def response_size(result):
    """Serialized MCP response bytes, not wire bytes or model tokens."""
    try:
        if hasattr(result, "model_dump_json"):
            text = result.model_dump_json()
        else:
            text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        return len(text.encode("utf-8"))
    except Exception:
        return None  # Profiling must not break a successful tool call.


class ToolProfiler:
    def __init__(self):
        self._events = []

    def reset(self):
        self._events.clear()

    def snapshot(self):
        return [dict(event) for event in self._events]

    async def measure(self, name, operation):
        start = perf_counter()
        try:
            result = await operation()
        except Exception:
            self._events.append({"name": name, "latency_seconds": round(perf_counter()-start, 6),
                                 "response_bytes": None, "status": "exception"})
            raise
        elapsed = perf_counter() - start
        error = (result.get("isError", result.get("is_error", False)) if isinstance(result, dict)
                 else getattr(result, "isError", getattr(result, "is_error", False)))
        self._events.append({"name": name, "latency_seconds": round(elapsed, 6),
                             "response_bytes": response_size(result),
                             "status": "mcp_error" if error else "returned"})
        return result


def profiled_server_class(base, profiler):
    """Subclass SDK transport without changing tool schemas or results."""
    class ProfiledServer(base):
        async def call_tool(self, *args, **kwargs):
            name = args[0] if args else kwargs.get("tool_name", kwargs.get("name", "unknown"))
            method = super().call_tool
            return await profiler.measure(str(name), lambda: method(*args, **kwargs))
    return ProfiledServer


def profile_report(report):
    """Summarize completed evaluation cases; preserve unavailable telemetry as null."""
    rows = [r for r in report["cases"] if r["status"] in {"passed", "failed"}]
    n = len(rows)
    latencies = [r["latency_seconds"] for r in rows if "latency_seconds" in r]
    input_tokens = sum(r.get("input_tokens", 0) for r in rows)
    output_tokens = sum(r.get("output_tokens", 0) for r in rows)
    total_tokens = sum(r.get("total_tokens", 0) for r in rows)
    requests = sum(r.get("api_requests", 0) for r in rows)
    cost = sum((Decimal(r.get("estimated_cost_usd", "0")) for r in rows), Decimal(0))
    cached = sum(r["cached_input_tokens"] for r in rows) if n and all("cached_input_tokens" in r for r in rows) else None
    calls = defaultdict(int)
    for r in rows:
        for call in r.get("tool_calls", []):
            calls[call["name"]] += 1
    timed = [r for r in rows if "mcp_profile" in r]
    events = defaultdict(list)
    case_details = []
    for r in timed:
        entries = r["mcp_profile"]
        for event in entries:
            events[event["name"]].append(event)
        tool_seconds = sum(e["latency_seconds"] for e in entries)
        wall = r.get("latency_seconds")
        case_details.append({"case_id": r["case_id"], "mcp_calls": len(entries),
                             "mcp_total_seconds": round(tool_seconds, 6),
                             "non_mcp_wall_seconds_estimate": round(max(0, wall-tool_seconds), 6) if wall is not None else None})
    tool_profiles = {}
    for name, records in sorted(events.items()):
        sizes = [e["response_bytes"] for e in records if e["response_bytes"] is not None]
        tool_profiles[name] = {**latency_stats([e["latency_seconds"] for e in records]),
                               "total_seconds": round(sum(e["latency_seconds"] for e in records), 6),
                               "response_bytes_measured_calls": len(sizes),
                               "mean_response_bytes": round(mean(sizes), 2) if sizes else None,
                               "transport_errors": sum(e["status"] != "returned" for e in records)}
    return {"model": report.get("model"), "completed_cases": n,
            "passed_cases": sum(r["status"] == "passed" for r in rows),
            "total_report_cases": len(report["cases"]),
            "latency": latency_stats(latencies),
            "api_requests": requests, "api_requests_per_case": round(requests/n, 3) if n else None,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "total_tokens": total_tokens, "tokens_per_case": round(total_tokens/n, 2) if n else None,
            "cached_input_tokens": cached,
            "cache_hit_pct": round(100*cached/input_tokens, 2) if cached is not None and input_tokens else None,
            "estimated_cost_usd_completed_cases": str(cost),
            "estimated_cost_per_1000_cases_usd": str(round(cost*1000/n, 6)) if n else None,
            "tool_call_counts": dict(sorted(calls.items())),
            "mcp_profiled_cases": len(timed),
            "mcp_tool_profiles": tool_profiles if timed else None,
            "slowest_cases": [{"case_id": r["case_id"], "latency_seconds": r["latency_seconds"],
                               "total_tokens": r.get("total_tokens")} for r in sorted(
                                   (r for r in rows if "latency_seconds" in r), key=lambda r: r["latency_seconds"], reverse=True)[:5]],
            "case_mcp_breakdown": case_details if timed else None,
            "measurement_notes": ["MCP timings include client/server transport, server execution and any database work.",
                                  "Non-MCP wall time is a residual estimate, not isolated LLM latency; assumes sequential calls.",
                                  "Response bytes are serialized MCP payload size, not network bytes or tokens.",
                                  "Business-level unavailable statuses may be successful MCP returns.",
                                  "Historical reports without profiling cannot provide tool timings or cache usage.",
                                  "Cost covers completed cases only and uses configured price estimates."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Evaluation JSON (default: newest report by filename)")
    args = parser.parse_args()
    path = args.report
    if path is None:
        reports = sorted((PROJECT_ROOT / "evaluations" / "reports").glob("evaluation_*.json"))
        if not reports:
            parser.error("No evaluation reports found; pass --report explicitly")
        path = reports[-1]
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    print(f"Report: {path}")
    print(json.dumps(profile_report(report), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

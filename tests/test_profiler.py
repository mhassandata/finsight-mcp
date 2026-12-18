import asyncio
from types import SimpleNamespace

import pytest

from finsight.profiler import (ToolProfiler, latency_stats, profile_report,
                               profiled_server_class, response_size)


def test_latency_stats():
    assert latency_stats([3, 1, 2, 4]) == {"count": 4, "mean_seconds": 2.5,
        "p50_seconds": 2.5, "p95_seconds": 4, "max_seconds": 4}


def test_empty_stats():
    assert latency_stats([])["p95_seconds"] is None


def test_unicode_payload_size():
    assert response_size({"text": "é"}) == len('{"text":"é"}'.encode('utf-8'))


def test_unserializable_payload():
    assert response_size(object()) is None


def test_sdk_serialization():
    assert response_size(SimpleNamespace(model_dump_json=lambda: '{"ok":true}')) == 11


def test_profiler_passthrough_and_reset():
    profiler = ToolProfiler()
    result = {"status": "data_unavailable"}
    async def operation(): return result
    assert asyncio.run(profiler.measure("portfolio", operation)) is result
    event = profiler.snapshot()[0]
    assert event["name"] == "portfolio" and event["status"] == "returned"
    assert event["latency_seconds"] >= 0 and event["response_bytes"] > 0
    profiler.reset()
    assert profiler.snapshot() == []


def test_profiler_exception_preserved():
    profiler = ToolProfiler()
    async def operation(): raise RuntimeError("private message")
    with pytest.raises(RuntimeError): asyncio.run(profiler.measure("tool", operation))
    assert profiler.snapshot()[0]["status"] == "exception"
    assert "private message" not in str(profiler.snapshot())


def test_mcp_error():
    profiler = ToolProfiler()
    async def operation(): return SimpleNamespace(isError=True)
    asyncio.run(profiler.measure("tool", operation))
    assert profiler.snapshot()[0]["status"] == "mcp_error"


def test_subclass_forwards_arguments_and_result():
    profiler = ToolProfiler()
    class Base:
        async def call_tool(self, tool_name, arguments=None):
            return {"name": tool_name, "arguments": arguments}
    server = profiled_server_class(Base, profiler)()
    assert asyncio.run(server.call_tool("one", {"x": 2})) == {"name": "one", "arguments": {"x": 2}}
    assert asyncio.run(server.call_tool(tool_name="two", arguments={})) == {"name": "two", "arguments": {}}
    assert [e["name"] for e in profiler.snapshot()] == ["one", "two"]


def sample_report():
    return {"model": "test", "cases": [
        {"case_id": "E01", "status": "passed", "latency_seconds": 2, "input_tokens": 100,
         "output_tokens": 10, "total_tokens": 110, "api_requests": 2, "estimated_cost_usd": "0.001",
         "tool_calls": [{"name": "one"}]},
        {"case_id": "E02", "status": "failed", "latency_seconds": 4, "input_tokens": 200,
         "output_tokens": 20, "total_tokens": 220, "api_requests": 4, "estimated_cost_usd": "0.003",
         "tool_calls": [{"name": "one"}, {"name": "two"}]},
        {"case_id": "E03", "status": "skipped"}]}


def test_old_report_no_invented_telemetry():
    out = profile_report(sample_report())
    assert out["completed_cases"] == 2 and out["passed_cases"] == 1
    assert out["total_tokens"] == 330 and out["api_requests_per_case"] == 3
    assert out["cached_input_tokens"] is None and out["mcp_tool_profiles"] is None
    assert out["tool_call_counts"] == {"one": 2, "two": 1}
    assert out["estimated_cost_per_1000_cases_usd"] == "2.000000"
    assert out["slowest_cases"][0]["case_id"] == "E02"


def test_profiled_report():
    report = sample_report()
    for row in report["cases"][:2]:
        row["cached_input_tokens"] = 50
        row["mcp_profile"] = [{"name": "one", "latency_seconds": .25,
                               "response_bytes": 100, "status": "returned"}]
    out = profile_report(report)
    assert out["mcp_profiled_cases"] == 2 and out["cache_hit_pct"] == 33.33
    assert out["mcp_tool_profiles"]["one"]["total_seconds"] == .5
    assert out["case_mcp_breakdown"][0]["non_mcp_wall_seconds_estimate"] == 1.75


def test_partial_cache_coverage_is_unknown():
    report = sample_report()
    report["cases"][0]["cached_input_tokens"] = 50
    assert profile_report(report)["cached_input_tokens"] is None


def test_empty_report():
    out = profile_report({"cases": []})
    assert out["latency"]["count"] == 0 and out["tokens_per_case"] is None
    assert out["estimated_cost_per_1000_cases_usd"] is None

import asyncio
from types import SimpleNamespace

from finsight.evaluation import load_cases
from finsight.evaluation_runner import extract_tool_calls, run_cases, summarize


def test_extract_actual_tool_calls():
    result = SimpleNamespace(new_items=[
        SimpleNamespace(type="message_output_item", raw_item={"name": "fake"}),
        SimpleNamespace(type="tool_call_item", raw_item={"name": "first", "arguments": '{"x": 1}'}),
        SimpleNamespace(type="tool_call_item", raw_item=SimpleNamespace(name="second", arguments='invalid json')),
    ])
    assert extract_tool_calls(result) == [
        {"name": "first", "arguments": {"x": 1}},
        {"name": "second", "arguments": "invalid json"},
    ]


def test_conversation_context_and_isolation():
    cases = load_cases()[:4]
    captured = []
    async def execute(messages):
        captured.append(messages)
        return {"answer": "actual model answer", "tool_calls": [], "latency_seconds": 1.0}
    rows = asyncio.run(run_cases(cases, execute, lambda: False))
    assert [len(m) for m in captured] == [1, 1, 3, 1]
    assert captured[2][1] == {"role": "assistant", "content": "actual model answer"}
    assert all(row["status"] == "failed" for row in rows)


def test_passed_case_and_report():
    case = load_cases()[0]
    async def execute(messages):
        return {"answer": case["reference_answer"], "tool_calls": case["required_tools"],
                "estimated_cost_usd": "0.0005", "latency_seconds": 2.0,
                "api_requests": 3, "total_tokens": 1000}
    rows = asyncio.run(run_cases([case], execute, lambda: False))
    result = summarize(rows)
    assert result["passed"] == 1
    assert result["case_pass_rate_pct"] == 100
    assert result["estimated_cost_usd"] == "0.0005"
    assert result["total_tokens"] == 1000


def test_soft_budget_stops_future_cases():
    cases = load_cases()[:3]
    called = []
    async def execute(messages):
        called.append(messages)
        return {"answer": "", "tool_calls": []}
    rows = asyncio.run(run_cases(cases, execute, lambda: bool(called)))
    assert len(called) == 1
    assert [r["status"] for r in rows] == ["failed", "skipped", "skipped"]
    assert summarize(rows)["skipped"] == 2


def test_error_aborts_remaining_cases():
    async def execute(messages):
        raise RuntimeError("secret must not appear")
    rows = asyncio.run(run_cases(load_cases()[:3], execute, lambda: False))
    assert [r["status"] for r in rows] == ["error", "skipped", "skipped"]
    assert rows[0]["error_type"] == "RuntimeError"
    assert "secret" not in str(rows)
    assert summarize(rows)["evaluated_pass_rate_pct"] is None


def test_skipped_cases_do_not_inflate_pass_rate():
    rows = [{"status": "passed", "checks": [], "latency_seconds": 1}, {"status": "skipped"}]
    result = summarize(rows)
    assert result["case_pass_rate_pct"] == 50
    assert result["evaluated_pass_rate_pct"] == 100

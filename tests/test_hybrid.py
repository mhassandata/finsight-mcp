"""Offline integration tests; mock tool and SDK responses, never paid requests."""
from decimal import Decimal
from types import SimpleNamespace
import unittest

from finsight.hybrid import MODES, execute_turn
from finsight.evaluation import load_cases, evaluate_case
from finsight.evaluation_runner import run_cases, summarize, extract_tool_calls
from finsight.metrics import METRIC_REGISTRY
from finsight.router import route_question
from finsight.semantic import resolve_business_term
from finsight.temporal import resolve_reporting_period
from finsight.usage import UsageTracker
from datetime import date


def tracker():
    return UsageTracker(Decimal("1"), Decimal("0.5"), Decimal("2"),
                        budget_usd=Decimal("0.05"))


def user(q):
    return [{"role": "user", "content": q}]


def sdk_result(answer="Stub model answer"):
    return SimpleNamespace(
        final_output=answer,
        new_items=[SimpleNamespace(
            type="tool_call_item",
            raw_item={"name": "get_historical_portfolio",
                      "arguments": '{"report_date":"2026-10-31"}'},
        )],
        context_wrapper=SimpleNamespace(usage=SimpleNamespace(
            requests=2, input_tokens=1000, output_tokens=100, total_tokens=1100,
            input_tokens_details=SimpleNamespace(cached_tokens=200),
        )),
    )


def data(**fields):
    return {"currency": "PKR", "data_source": "synthetic", **fields}


class FakeProfiler:
    def __init__(self):
        self.entries = []
        self.reset_count = 0

    def reset(self):
        self.entries.clear()
        self.reset_count += 1

    def snapshot(self):
        return [dict(row) for row in self.entries]


class FakeMCP:
    def __init__(self, profiler=None, fail=False):
        self.calls = []
        self.profiler = profiler
        self.fail = fail

    async def call_tool(self, name, args):
        self.calls.append({"name": name, "arguments": dict(args)})
        if self.profiler is not None:
            self.profiler.entries.append({"name": name, "status": "returned",
                                          "response_bytes": 123, "latency_seconds": .01})
        if name == "resolve_business_term":
            return resolve_business_term(args["term"])
        if self.fail:
            raise RuntimeError("hidden database credential")
        if name == "resolve_reporting_period":
            reference = date.fromisoformat(args.get("reference_date", "2026-12-17"))
            resolved = resolve_reporting_period(args["period"], reference)
            return {"status": "success", "period": args["period"],
                    "reference_date": reference.isoformat(),
                    "start_date": resolved.start_date.isoformat(),
                    "end_date": resolved.end_date.isoformat()}
        if name == "get_portfolio_summary":
            return data(report_date="2026-11-30", gross_loan_portfolio="9061400.93")
        if name == "get_lending_summary":
            return data(report_date="2026-11-30", fee_collection="1698659.07")
        if name == "get_risk_summary":
            return data(report_date="2026-11-30", par_90="1.54")
        if name == "get_historical_portfolio":
            report_date = args["report_date"]
            if report_date == "2026-10-31":
                return data(status="success", calculation_scope="as_of_date",
                            report_date=report_date, gross_loan_portfolio="8300321.74")
            if report_date == "2026-12-12":
                return {"status": "data_unavailable", "report_date": report_date}
            raise AssertionError("Unexpected date")
        if name == "get_period_financial_summary":
            return data(status="success", calculation_scope="date_range",
                        start_date=args["start_date"], end_date=args["end_date"],
                        fee_collection="576822.06", total_loans=2557)
        if name == "get_monthly_trends":
            assert args == {"start_month":"2026-09", "end_month":"2026-11",
                            "metric_ids":["par_30"]}
            return data(status="success", calculation_scope="monthly_trends",
                        start_month="2026-09", end_month="2026-11",
                        metric_units={"par_30":"percent"},
                        monthly_results=[
                            {"report_month": month, "start_date": month+"-01",
                             "end_date": month+"-"+day, "report_date": month+"-"+day,
                             "metrics":{"par_30":value}}
                            for month, day, value in [
                                ("2026-09","30","1.93"), ("2026-10","31","7.97"),
                                ("2026-11","30","18.26"),
                            ]
                        ])
        raise AssertionError(f"Unexpected tool: {name}")


class TestHybrid(unittest.IsolatedAsyncioTestCase):
    async def forbidden_llm(self, messages):
        self.fail("LLM must not be invoked for a deterministic request")

    async def test_direct_route_has_no_paid_usage_and_counts_question(self):
        mcp, usage = FakeMCP(), tracker()
        observed = await execute_turn(user("What is our latest GLP?"), mcp.call_tool,
                                      self.forbidden_llm, usage)
        self.assertEqual(observed["execution_mode"], "deterministic")
        self.assertEqual(observed["execution_status"], "answered")
        self.assertEqual(observed["tool_calls"], mcp.calls)
        self.assertIn("PKR 9,061,400.93", observed["answer"])
        self.assertEqual(usage.questions, 1)
        self.assertEqual(usage.requests, 0)
        self.assertEqual(usage.total_cost, Decimal("0"))
        self.assertEqual(observed["total_tokens"], 0)

    async def test_llm_only_bypasses_direct_router(self):
        mcp, usage = FakeMCP(), tracker()
        captured = []
        async def llm(messages):
            captured.append(messages)
            return sdk_result()
        messages = user("What is our latest GLP?")
        observed = await execute_turn(messages, mcp.call_tool, llm, usage, mode="llm-only")
        self.assertEqual(mcp.calls, [])
        self.assertEqual(captured, [messages])
        self.assertEqual(observed["execution_mode"], "llm_only")
        self.assertEqual(observed["api_requests"], 2)
        self.assertEqual(observed["cached_input_tokens"], 200)
        self.assertEqual(usage.total_cost, Decimal("0.0011"))

    async def test_fallback_preserves_history_and_actual_sdk_calls(self):
        mcp, usage = FakeMCP(), tracker()
        previous = [{"role":"user", "content":"What was GLP in October 2026?"},
                    {"role":"assistant", "content":"GLP: PKR 123 as of 2026-10-31. Synthetic."}]
        messages = previous + user("And PAR30?")
        async def llm(context):
            self.assertEqual(context, messages)
            return sdk_result("Stub historical answer")
        observed = await execute_turn(messages, mcp.call_tool, llm, usage)
        self.assertEqual(observed["execution_mode"], "llm_fallback")
        self.assertEqual(mcp.calls, [])
        self.assertEqual(observed["tool_calls"], [
            {"name":"get_historical_portfolio", "arguments":{"report_date":"2026-10-31"}}])
        self.assertEqual(usage.questions, 1)

    async def test_profiler_snapshot_is_reset_per_turn(self):
        profiler, usage = FakeProfiler(), tracker()
        mcp = FakeMCP(profiler)
        profiler.entries.append({"name":"stale"})
        first = await execute_turn(user("What is our latest GLP?"), mcp.call_tool,
                                   self.forbidden_llm, usage, profiler=profiler)
        self.assertEqual([p["name"] for p in first["mcp_profile"]],
                         ["resolve_business_term", "get_portfolio_summary"])
        self.assertEqual(len(first["route_mcp_profile"]), 2)
        second = await execute_turn(user("What is our latest PAR90?"), mcp.call_tool,
                                    self.forbidden_llm, usage, profiler=profiler)
        self.assertEqual(profiler.reset_count, 2)
        self.assertEqual(second["mcp_profile"][-1]["name"], "get_risk_summary")
        self.assertEqual(first["mcp_profile"][-1]["name"], "get_portfolio_summary")

    async def test_direct_error_never_falls_back(self):
        mcp = FakeMCP(fail=True)
        result = await execute_turn(user("What is our latest GLP?"), mcp.call_tool,
                                    self.forbidden_llm, tracker())
        self.assertEqual(result["execution_status"], "error")
        self.assertEqual(result["execution_mode"], "deterministic")
        self.assertNotIn("credential", result["answer"])
        self.assertEqual(len(result["tool_calls"]), 2)

    async def test_soft_budget_rejects_turn(self):
        mcp, usage = FakeMCP(), tracker()
        usage.total_cost = usage.budget_usd
        with self.assertRaises(RuntimeError):
            await execute_turn(user("What is our latest GLP?"), mcp.call_tool,
                               self.forbidden_llm, usage)
        self.assertEqual(mcp.calls, [])

    async def test_llm_failure_propagates(self):
        async def failure(messages):
            raise RuntimeError("failed paid request")
        with self.assertRaises(RuntimeError):
            await execute_turn(user("Explain risk"), FakeMCP().call_tool, failure, tracker())

    async def test_independent_golden_routes_against_unchanged_evaluator(self):
        # Use a fixture MCP server, not reference answers or expected tool calls
        # as observed evidence. All calls are performed against the fake server.
        checked = []
        for case in load_cases():
            plan = route_question(case["question"], has_context=case["turn"] > 1)
            if plan["status"] == "fallback":
                continue
            with self.subTest(case=case["id"]):
                result = await execute_turn(user(case["question"]), FakeMCP().call_tool,
                                            self.forbidden_llm, tracker())
                score = evaluate_case(case, result["answer"], result["tool_calls"])
                self.assertTrue(score["passed"], score["failed_checks"])
                checked.append(case["id"])
        self.assertGreater(len(checked), 0)

    async def test_run_cases_error_keeps_evidence_aborts(self):
        cases = load_cases()[:2]
        mcp, usage = FakeMCP(fail=True), tracker()
        async def run(messages):
            return await execute_turn(messages, mcp.call_tool, self.forbidden_llm, usage)
        rows = await run_cases(cases, run, lambda: usage.budget_exceeded)
        self.assertEqual([r["status"] for r in rows], ["error", "skipped"])
        self.assertEqual(rows[0]["error_type"], "RouteExecutionError")
        self.assertEqual(len(rows[0]["tool_calls"]), 2)
        self.assertEqual(summarize(rows)["execution_modes"]["deterministic"]["errors"], 1)

    async def test_mixed_execution_summary(self):
        cases = load_cases()[:3]
        mcp, usage = FakeMCP(), tracker()
        seen = []
        async def stub_llm(messages):
            seen.append(messages)
            return sdk_result("Stub model response")
        async def run(messages):
            return await execute_turn(messages, mcp.call_tool, stub_llm, usage)
        rows = await run_cases(cases, run, lambda: usage.budget_exceeded)
        report = summarize(rows)
        self.assertEqual([r["execution_mode"] for r in rows],
                         ["deterministic", "deterministic", "llm_fallback"])
        self.assertEqual(len(seen), 1)
        self.assertIn("576,822.06", seen[0][1]["content"])
        self.assertEqual(report["execution_modes"]["deterministic"]["api_requests"], 0)
        self.assertEqual(report["execution_modes"]["llm_fallback"]["api_requests"], 2)
        self.assertEqual(report["api_requests"], 2)
        self.assertEqual(report["passed"], 2)
        self.assertEqual(report["failed"], 1)


class TestRouterSyntax(unittest.TestCase):
    def test_reference_date_explicit_and_not_inferred(self):
        plan = route_question("Using March 4, 2025 as the reference date, what was our fee collection last month?")
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["steps"][1]["arguments"],
                         {"period":"last month","reference_date":"2025-03-04"})
        implicit = route_question("What was our fee collection last month?")
        self.assertNotIn("reference_date", implicit["steps"][1]["arguments"])

    def test_invalid_reference_and_nonrelative_fallback(self):
        for question in (
            "Using February 30, 2025 as the reference date, what is our GLP today?",
            "Using 2025-04-01 as reference date, what is our latest GLP?",
        ):
            self.assertEqual(route_question(question)["status"], "fallback")

    def test_named_as_of_date(self):
        plan = route_question("What was our GLP as of February 29, 2024?")
        self.assertEqual(plan["steps"][-1]["arguments"], {"report_date":"2024-02-29"})

    def test_shared_year_flow_range(self):
        plan = route_question("Show fee collection from April 1 to May 31, 2025")
        self.assertEqual(plan["steps"][-1]["arguments"],
                         {"start_date":"2025-04-01","end_date":"2025-05-31"})

    def test_count_issued_loans_across_years(self):
        plan = route_question("How many loans were issued from December 1, 2024 to January 31, 2025?")
        self.assertEqual(plan["metric_id"], "total_loans")
        self.assertEqual(plan["steps"][-1]["arguments"],
                         {"start_date":"2024-12-01","end_date":"2025-01-31"})

    def test_no_inferred_year_or_cross_year_reversal(self):
        for question in ("Show fee collection from December 1 to January 31, 2025",
                         "Show fee collection from April 1 to May 31"):
            self.assertEqual(route_question(question)["status"], "fallback")

    def test_percentage_point_clause_only_for_percent(self):
        question = "Compare PAR60 between March and May 2025. Include both values and the percentage-point change."
        self.assertEqual(route_question(question)["status"], "planned")
        self.assertEqual(route_question(question.replace("PAR60", "GLP"))["status"], "fallback")

    def test_no_extra_instructions_or_context_routing(self):
        self.assertEqual(route_question("Show fee collection in 2025-04 and predict next month.")["status"], "fallback")
        self.assertEqual(route_question("What is our latest GLP?", has_context=True)["status"], "fallback")

    def test_cumulative_qualifier_does_not_route_stocks(self):
        self.assertEqual(route_question("What is our latest cumulative GLP?")["status"], "fallback")
        self.assertEqual(route_question("What is our latest cumulative fee collection?")["status"], "planned")

    def test_sdk_extract_compatibility(self):
        self.assertEqual(extract_tool_calls(sdk_result()), [
            {"name": "get_historical_portfolio", "arguments":{"report_date":"2026-10-31"}}])

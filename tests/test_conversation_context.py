"""Offline regression tests for shadow-only structured conversation context."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from finsight.conversation_context import ConversationContext, summarize_context
from finsight.evaluation import load_cases
from finsight.evaluation_runner import run_cases
from finsight.hybrid import execute_turn
from finsight.metrics import REGISTRY_VERSION
from finsight.semantic import resolve_business_term
from finsight.temporal import resolve_reporting_period
from finsight.usage import UsageTracker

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


class TestConversationContext(unittest.IsolatedAsyncioTestCase):
    async def forbidden_llm(self, messages):
        self.fail("Direct requests must not incur paid usage")

    async def observed(self, question, mcp=None):
        usage = tracker()
        result = await execute_turn(user(question), (mcp or FakeMCP()).call_tool,
                                    self.forbidden_llm, usage)
        self.assertEqual(usage.requests, 0)
        return result

    async def capture(self, question):
        result = await self.observed(question)
        snapshot = ConversationContext().observe(result)
        self.assertNotEqual(snapshot["state"], "unverified")
        return snapshot

    def test_empty_and_reset(self):
        context = ConversationContext()
        empty = context.snapshot()
        self.assertEqual(empty["state"], "empty")
        self.assertEqual(empty["registry_version"], REGISTRY_VERSION)
        self.assertIsNone(empty["evidence"])
        context.mark_error()
        self.assertEqual(context.snapshot()["turn"], 1)
        context.reset()
        self.assertEqual(context.snapshot(), empty)

    async def test_latest_verified_without_financial_values(self):
        snapshot = await self.capture("What is our latest available GLP?")
        self.assertEqual(snapshot["state"], "verified")
        e = snapshot["evidence"]
        self.assertEqual(e["metric_id"], "gross_loan_portfolio")
        self.assertEqual(e["requested"], {"scope": "latest", "parameters": {}})
        self.assertEqual(e["resolved"], {"scope": "latest", "parameters": {"report_date": "2026-11-30"}})
        self.assertTrue(e["data_available"])
        self.assertNotIn("9061400", json.dumps(snapshot))
        self.assertNotIn("PKR", json.dumps(snapshot))

    async def test_month_resolves_to_exact_month_end(self):
        e = (await self.capture("What was our GLP in October 2026?"))["evidence"]
        self.assertEqual(e["requested"]["parameters"], {"month":"2026-10"})
        self.assertEqual(e["resolved"], {"scope":"as_of","parameters":{"report_date":"2026-10-31"}})

    async def test_custom_flow_range(self):
        e = (await self.capture("How many loans were disbursed from October 1 to November 30, 2026?"))["evidence"]
        self.assertEqual(e["metric_id"], "total_loans")
        self.assertEqual(e["requested"], e["resolved"])
        self.assertEqual(e["resolved"]["parameters"], {"start_date":"2026-10-01","end_date":"2026-11-30"})

    async def test_explicit_relative_reference(self):
        e = (await self.capture("Using December 12, 2026 as the reference date, what was our fee collection last month?"))["evidence"]
        self.assertEqual(e["relative_resolution"], {"period":"last month", "reference_date":"2026-12-12", "start_date":"2026-11-01","end_date":"2026-11-30"})
        self.assertEqual(e["resolved"]["scope"], "range")

    async def test_implicit_reference_comes_from_tool(self):
        e = (await self.capture("What was our fee collection last month?"))["evidence"]
        self.assertEqual(e["requested"]["parameters"], {"period": "last month"})
        self.assertEqual(e["relative_resolution"]["reference_date"], "2026-12-17")

    async def test_unavailable_keeps_requested_not_latest_date(self):
        s = await self.capture("Using December 12, 2026 as the reference date, what is our GLP today?")
        self.assertEqual(s["state"], "unavailable")
        self.assertFalse(s["evidence"]["data_available"])
        self.assertEqual(s["evidence"]["resolved"]["parameters"], {"report_date":"2026-12-12"})
        self.assertNotIn("2026-11-30", json.dumps(s))

    async def test_ambiguity_stores_candidates_not_chosen_metric(self):
        s = await self.capture("What is our recovery rate as of November 30, 2026?")
        self.assertEqual(s["state"], "clarification_pending")
        e = s["evidence"]
        self.assertIsNone(e["metric_id"])
        self.assertIsNone(e["resolved"])
        self.assertIsNone(e["data_available"])
        self.assertEqual(e["candidate_metric_ids"], ["fee_recovery_rate","principal_recovery_rate"])
        self.assertEqual(e["requested"]["parameters"], {"report_date":"2026-11-30"})
        self.assertEqual(e["evidence_tools"], ["resolve_business_term"])

    async def test_comparison_retains_both_endpoints(self):
        e = (await self.capture("Compare PAR30 between September and November 2026. Include both values and the percentage-point change."))["evidence"]
        self.assertEqual(e["metric_id"], "par_30")
        self.assertEqual(e["resolved"], {"scope":"monthly_comparison","parameters":{"start_month":"2026-09","end_month":"2026-11"}})
        self.assertNotIn("18.26", json.dumps(e))

    async def test_transport_error_invalidates_context(self):
        context = ConversationContext()
        context.observe(await self.observed("What is our latest GLP?"))
        result = await self.observed("What is our latest GLP?", FakeMCP(fail=True))
        self.assertNotIn("context_evidence", result)
        s = context.observe(result)
        self.assertEqual(s["turn"], 2)
        self.assertEqual(s["state"], "error")
        self.assertIsNone(s["evidence"])
        self.assertNotIn("credential", json.dumps(s))

    async def test_wrong_payload_never_creates_evidence(self):
        class BrokenMCP(FakeMCP):
            async def call_tool(self, name, args):
                p = await super().call_tool(name, args)
                if name == "get_historical_portfolio":
                    p["report_date"] = "2026-11-30"
                return p
        result = await self.observed("What was our GLP in October 2026?", BrokenMCP())
        self.assertEqual(result["execution_status"], "error")
        self.assertNotIn("context_evidence", result)

    async def test_fallback_unchanged_and_not_trusted(self):
        context = ConversationContext()
        context.observe(await self.observed("What was our GLP in October 2026?"))
        messages = user("What was our GLP in October 2026?") + [
            {"role":"assistant","content":"PKR 8,300,321.74"},
            {"role":"user","content":"And what about PAR30?"}]
        async def llm(m):
            self.assertEqual(m, messages)
            return sdk_result("PAR30 was 7.97% on October 31, 2026.")
        result = await execute_turn(messages, FakeMCP().call_tool, llm, tracker())
        self.assertEqual(result["execution_mode"], "llm_fallback")
        s = context.observe(result)
        self.assertEqual(s["state"], "unverified")
        self.assertIsNone(s["evidence"])

    async def test_llm_cannot_supply_trusted_evidence(self):
        result = await self.observed("What is our latest GLP?")
        result["execution_mode"] = "llm_only"
        self.assertEqual(ConversationContext().observe(result)["state"], "unverified")

    async def test_extra_fields_never_stored(self):
        result = await self.observed("What is our latest GLP?")
        result["context_evidence"]["raw_tool_response"] = {"secret":"PRIVATE_VALUE"}
        result["context_evidence"]["resolved"]["secret"] = "PRIVATE_VALUE"
        self.assertNotIn("PRIVATE_VALUE", json.dumps(ConversationContext().observe(result)))

    async def test_corrupt_provenance_rejected(self):
        result = await self.observed("What is our latest GLP?")
        for change in ("registry_version", "metric_id", "tools", "scope"):
            with self.subTest(change=change):
                r = deepcopy(result)
                if change == "registry_version":
                    r["context_evidence"]["registry_version"] = "bad"
                elif change == "metric_id":
                    r["route_metric_id"] = "par_90"
                elif change == "tools":
                    r["tool_calls"] = []
                else:
                    r["route_scope"] = "range"
                self.assertEqual(ConversationContext().observe(r)["state"], "unverified")

    async def test_session_isolation_and_copy(self):
        a, b = ConversationContext(), ConversationContext()
        s = a.observe(await self.observed("What is our latest GLP?"))
        s["evidence"]["metric_id"] = "par_90"
        self.assertEqual(a.snapshot()["evidence"]["metric_id"], "gross_loan_portfolio")
        self.assertEqual(b.snapshot()["state"], "empty")
        before = a.snapshot()
        a.reset()
        self.assertEqual(before["state"], "verified")
        self.assertEqual(a.snapshot()["state"], "empty")

    async def test_evaluation_group_isolation_and_fallback(self):
        cases_by_id = {c["id"]:c for c in load_cases()}
        cases = [cases_by_id[i] for i in ("E01","E04","E05")]
        async def llm(messages):
            return sdk_result("PAR30 was 7.97% on October 31, 2026. Synthetic.")
        async def execute(messages):
            return await execute_turn(messages, FakeMCP().call_tool, llm, tracker())
        with patch("finsight.evaluation_runner.evaluate_case", return_value={"passed": True}):
            rows = await run_cases(cases, execute, lambda: False)
        self.assertEqual([r["conversation_context"]["state"] for r in rows], ["verified","verified","unverified"])
        self.assertEqual([r["conversation_context"]["turn"] for r in rows], [1,1,2])
        self.assertEqual(summarize_context(rows)["states"], {"unverified":1,"verified":2})

    async def test_evaluation_skipped_rows_have_no_context(self):
        cases = load_cases()[:2]
        rows = await run_cases(cases, self.forbidden_llm, lambda: True)
        self.assertEqual(summarize_context(rows)["observed_turns"], 0)
        self.assertTrue(all("conversation_context" not in r for r in rows))

    async def test_evaluation_exception_observes_attempt_once(self):
        async def failed(messages):
            raise RuntimeError("Private error")
        rows = await run_cases(load_cases()[:2], failed, lambda: False)
        self.assertEqual(rows[0]["conversation_context"]["state"], "error")
        self.assertEqual(rows[0]["conversation_context"]["turn"], 1)
        self.assertEqual(rows[1]["status"], "skipped")
        self.assertNotIn("Private error", json.dumps(rows))


if __name__ == "__main__":
    unittest.main()

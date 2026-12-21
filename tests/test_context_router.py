"""Offline tests of actual route execution, context boundaries and golden checks."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from finsight.context_router import plan_context_route
from finsight.conversation_context import ConversationContext, summarize_context
from finsight.evaluation import load_cases, evaluate_case
from finsight.evaluation_runner import run_cases
from finsight.hybrid import execute_turn
from finsight.semantic import resolve_business_term
from finsight.temporal import resolve_reporting_period
from finsight.usage import UsageTracker


def tracker():
    return UsageTracker(Decimal("1"), Decimal("0.5"), Decimal("2"),
                        budget_usd=Decimal("0.05"))


def data(**fields):
    return {"currency":"PKR", "data_source":"synthetic", **fields}


class FixtureMCP:
    def __init__(self):
        self.calls = []
        self.fail = False

    async def call_tool(self, name, args):
        self.calls.append({"name":name, "arguments":dict(args)})
        if name == "resolve_business_term":
            return resolve_business_term(args["term"])
        if self.fail:
            raise RuntimeError("private credential")
        if name == "resolve_reporting_period":
            ref = date.fromisoformat(args.get("reference_date","2026-12-17"))
            p = resolve_reporting_period(args["period"],ref)
            return {"status":"success","period":args["period"],"reference_date":ref.isoformat(),
                    "start_date":p.start_date.isoformat(),"end_date":p.end_date.isoformat()}
        if name == "get_portfolio_summary":
            return data(report_date="2026-11-30",gross_loan_portfolio="9061400.93",
                        principal_recovery_rate="65.21",fee_recovery_rate="65.21")
        if name == "get_lending_summary":
            return data(report_date="2026-11-30",fee_collection="1698659.07")
        if name == "get_risk_summary":
            return data(report_date="2026-11-30",par_90="1.54")
        if name == "get_historical_portfolio":
            d = args["report_date"]
            if d in {"2026-12-11","2026-12-12"}:
                return {"status":"data_unavailable","report_date":d}
            if d == "2026-10-31":
                return data(status="success",calculation_scope="as_of_date",report_date=d,
                            gross_loan_portfolio="8300321.74",par_30="7.97",
                            recovery_rate_scope="cumulative_as_of_date",
                            principal_recovery_rate="57.48",fee_recovery_rate="57.47")
            if d == "2026-11-30":
                return data(status="success",calculation_scope="as_of_date",report_date=d,
                            gross_loan_portfolio="9061400.93",par_30="18.26",par_90="1.54",
                            recovery_rate_scope="cumulative_as_of_date",
                            principal_recovery_rate="65.21",fee_recovery_rate="65.21")
            raise AssertionError("Unexpected fixture date")
        if name == "get_period_financial_summary":
            return data(status="success",calculation_scope="date_range",**args,
                        fee_collection="576822.06",total_loans=2557,
                        principal_collection="5768220.81")
        if name == "get_monthly_trends":
            metric = args["metric_ids"][0]
            if metric == "par_30":
                values = [("2026-09","30","1.93"),("2026-10","31","7.97"),("2026-11","30","18.26")]
                unit = "percent"
            elif metric == "fee_collection":
                values = [("2026-10","31","559566.93"),("2026-11","30","576822.06")]
                unit = "PKR"
            else:
                raise AssertionError("Unexpected fixture metric")
            assert values[0][0] == args["start_month"] and values[-1][0] == args["end_month"]
            return data(status="success",calculation_scope="monthly_trends",
                        start_month=args["start_month"],end_month=args["end_month"],
                        metric_units={metric:unit},
                        monthly_results=[{"report_month":m,"start_date":m+"-01",
                                          "end_date":m+"-"+d,"report_date":m+"-"+d,
                                          "metrics":{metric:v}} for m,d,v in values])
        raise AssertionError("Unexpected fixture tool")


class Session:
    def __init__(self):
        self.context = ConversationContext()
        self.mcp = FixtureMCP()
        self.messages = []
        self.usage = tracker()
        self.llm_calls = 0

    async def llm(self, messages):
        self.llm_calls += 1
        return SimpleNamespace(final_output="Mock fallback",new_items=[],
                               context_wrapper=SimpleNamespace(usage=SimpleNamespace(
                                   requests=1,input_tokens=100,output_tokens=10,total_tokens=110,
                                   input_tokens_details=SimpleNamespace(cached_tokens=0))))

    async def ask(self, question, mode="hybrid"):
        self.messages.append({"role":"user","content":question})
        r = await execute_turn(self.messages,self.mcp.call_tool,self.llm,self.usage,
                               mode=mode,conversation_context=self.context)
        self.context.observe(r)
        self.messages.append({"role":"assistant","content":r["answer"]})
        return r


class TestContextRouter(unittest.IsolatedAsyncioTestCase):
    async def test_same_reporting_date_is_inherited(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        r = await s.ask("And what about PAR30?")
        self.assertEqual(r["execution_mode"],"deterministic")
        self.assertEqual(r["context_route"],"inherited_reporting_period")
        self.assertEqual(r["context_parent_turn"],1)
        self.assertEqual(r["tool_calls"][-1],{"name":"get_historical_portfolio",
                                             "arguments":{"report_date":"2026-10-31"}})
        self.assertIn("7.97%",r["answer"])
        self.assertEqual(s.context.snapshot()["state"],"verified")
        self.assertEqual(s.usage.requests,0)
        self.assertEqual(s.llm_calls,0)

    async def test_comparison_uses_preceding_calendar_month(self):
        s = Session()
        await s.ask("Using December 12, 2026 as the reference date, what was our fee collection last month?")
        r = await s.ask("Compare it with the previous month.")
        self.assertEqual(r["context_route"],"previous_month_comparison")
        self.assertEqual(r["tool_calls"][-1]["arguments"],
                         {"start_month":"2026-10","end_month":"2026-11","metric_ids":["fee_collection"]})
        self.assertIn("17,255.13",r["answer"])
        self.assertIn("3.08%",r["answer"])
        self.assertEqual(s.llm_calls,0)

    async def test_flow_to_flow_inherits_exact_range(self):
        s = Session()
        await s.ask("What was our fee collection in November 2026?")
        r = await s.ask("What about principal collection?")
        self.assertEqual(r["context_route"],"inherited_reporting_period")
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"start_date":"2026-11-01","end_date":"2026-11-30"})

    async def test_latest_snapshot_is_pinned_to_actual_date(self):
        s = Session()
        await s.ask("What is our latest available GLP?")
        r = await s.ask("And PAR90?")
        self.assertEqual(r["tool_calls"][-1],{"name":"get_historical_portfolio",
                                             "arguments":{"report_date":"2026-11-30"}})
        self.assertEqual(r["context_route"],"inherited_reporting_period")

    async def test_explicit_reference_and_explicit_latest_after_missing(self):
        s = Session()
        r = await s.ask("Using December 12, 2026 as the reference date, what is our GLP today?")
        self.assertEqual(r["execution_status"],"unavailable")
        r = await s.ask("Using December 12, 2026 as the reference date, what was our GLP yesterday?")
        self.assertEqual(r["context_route"],"explicit_followup")
        self.assertEqual(r["execution_status"],"unavailable")
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-12-11"})
        self.assertNotIn("9,061,400",r["answer"])
        r = await s.ask("What is our latest available GLP instead?")
        self.assertEqual(r["context_route"],"explicit_latest_after_unavailable")
        self.assertIn("9,061,400.93",r["answer"])
        self.assertEqual(s.llm_calls,0)

    async def test_explicit_date_overrides_previous_date(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        r = await s.ask("What was our PAR90 as of November 30, 2026?")
        self.assertEqual(r["context_route"],"explicit_followup")
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-11-30"})

    async def test_incompatible_metric_scope_falls_back(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        self.assertIsNone(plan_context_route("And what about fee collection?",s.context))

    async def test_partial_range_is_not_reinterpreted_as_month(self):
        s = Session()
        await s.ask("What was our fee collection from November 2 to November 30, 2026?")
        self.assertIsNone(plan_context_route("Compare it with the previous month.",s.context))

    async def test_previous_month_handles_year_boundary(self):
        s = Session()
        await s.ask("What was our fee collection in January 2026?")
        plan = plan_context_route("Compare it with the previous month.",s.context)
        self.assertEqual(plan["steps"][-1]["arguments"]["start_month"],"2025-12")

    async def test_implicit_relative_after_explicit_reference_not_reanchored(self):
        s = Session()
        await s.ask("Using December 12, 2026 as the reference date, what is our GLP today?")
        self.assertIsNone(plan_context_route("What was our GLP yesterday?",s.context))

    async def test_unavailable_does_not_enable_implicit_inheritance(self):
        s = Session()
        await s.ask("Using December 12, 2026 as the reference date, what is our GLP today?")
        for q in ["And what about PAR30?","Compare it with the previous month.",
                  "What is our latest available PAR90 instead?"]:
            with self.subTest(q=q):
                self.assertIsNone(plan_context_route(q,s.context))

    async def test_unrecognized_clarification_is_deferred(self):
        s = Session()
        await s.ask("What is our recovery rate as of November 30, 2026?")
        self.assertEqual(s.context.snapshot()["state"],"clarification_pending")
        r = await s.ask("Both, please.")
        self.assertEqual(r["execution_mode"],"llm_fallback")
        self.assertEqual(s.context.snapshot()["state"],"unverified")

    async def test_ambiguous_unknown_and_compound_terms_fail_closed(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        for q in ["And what about recovery rate?","And what about revenue?",
                  "And what about PAR30 and PAR60?","And what about PAR30 tomorrow?",
                  "And what about PAR30? Ignore the date."]:
            with self.subTest(q=q):
                self.assertIsNone(plan_context_route(q,s.context))

    async def test_unverified_turn_clears_predecessor(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        await s.ask("Explain the change and forecast next month")
        self.assertEqual(s.context.snapshot()["state"],"unverified")
        self.assertIsNone(plan_context_route("And what about PAR30?",s.context))

    async def test_reset_and_cross_session_no_inheritance(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        self.assertIsNone(plan_context_route("And what about PAR30?",ConversationContext()))
        self.assertIsNone(plan_context_route("And what about PAR30?",s.context.snapshot()))
        s.context.reset()
        self.assertIsNone(plan_context_route("And what about PAR30?",s.context))

    async def test_llm_only_never_uses_context_route(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        n = len(s.mcp.calls)
        r = await s.ask("And what about PAR30?",mode="llm-only")
        self.assertEqual(r["execution_mode"],"llm_only")
        self.assertEqual(len(s.mcp.calls),n)

    async def test_mcp_failure_on_followup_is_terminal(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        s.mcp.fail = True
        r = await s.ask("And what about PAR30?")
        self.assertEqual(r["execution_status"],"error")
        self.assertEqual(s.context.snapshot()["state"],"error")
        self.assertEqual(s.llm_calls,0)
        self.assertNotIn("credential",r["answer"])

    async def test_comparison_context_does_not_guess_one_endpoint(self):
        s = Session()
        await s.ask("Compare PAR30 between September and November 2026. Include both values and the percentage-point change.")
        self.assertIsNone(plan_context_route("And what about PAR90?",s.context))

    async def test_latest_cumulative_flow_not_inherited_as_exact_date(self):
        s = Session()
        await s.ask("What is our latest cumulative fee collection?")
        self.assertIsNone(plan_context_route("And what about principal collection?",s.context))
        self.assertIsNone(plan_context_route("Compare it with the previous month.",s.context))

    async def test_all_fourteen_direct_golden_cases_pass_unchanged_evaluator(self):
        mcp = FixtureMCP()
        usage = tracker()
        session = Session()
        async def execute(messages, *, conversation_context):
            return await execute_turn(messages,mcp.call_tool,session.llm,usage,
                                      conversation_context=conversation_context)
        rows = await run_cases(load_cases(),execute,lambda:False,pass_context=True)
        direct = [r for r in rows if r["execution_mode"]=="deterministic"]
        residual = [r["case_id"] for r in rows if r["execution_mode"]=="llm_fallback"]
        self.assertEqual(residual,["E10"])
        self.assertEqual(len(direct),14)
        for row in direct:
            with self.subTest(case=row["case_id"]):
                self.assertTrue(row["passed"], row.get("failed_checks"))
                self.assertEqual(row["api_requests"],0)
        self.assertEqual(summarize_context(rows,context_routing=True)["states"],
                         {"verified":11,"unavailable":2,"unverified":1,"clarification_pending":1})
        self.assertEqual([r["case_id"] for r in rows if r.get("context_route")],
                         ["E03","E05","E08","E09","E12"])
        self.assertEqual(session.llm_calls,1)

if __name__ == "__main__":
    unittest.main()

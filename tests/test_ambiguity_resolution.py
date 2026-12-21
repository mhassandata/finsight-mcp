"""Phase 9.5.3: explicit clarification selections with live-validation fixtures."""
from copy import deepcopy
import unittest

from finsight.ambiguity_resolution import plan_pending_clarification
from finsight.context_router import plan_context_route
from finsight.conversation_context import ConversationContext
from finsight.evaluation import load_cases, evaluate_case
from test_context_router import Session, FixtureMCP


QUESTION = "What is our recovery rate as of November 30, 2026?"


class TestAmbiguityResolution(unittest.IsolatedAsyncioTestCase):
    async def pending(self, question=QUESTION):
        session = Session()
        result = await session.ask(question)
        self.assertEqual(result["execution_status"], "clarification")
        self.assertEqual([c["name"] for c in result["tool_calls"]],
                         ["resolve_business_term"])
        self.assertEqual(session.context.snapshot()["state"], "clarification_pending")
        return session

    async def test_initial_ambiguity_has_no_financial_answer(self):
        s = await self.pending()
        self.assertIsNone(s.context.routing_evidence())
        turn, evidence = s.context.clarification_evidence()
        self.assertEqual(turn, 1)
        self.assertIsNone(evidence["metric_id"])
        self.assertIsNone(evidence["data_available"])
        self.assertEqual(evidence["candidate_metric_ids"],
                         ["fee_recovery_rate","principal_recovery_rate"])
        self.assertEqual(evidence["requested"]["parameters"], {"report_date":"2026-11-30"})
        self.assertEqual(s.llm_calls, 0)

    async def test_principal_selection_uses_real_mcp_and_original_date(self):
        s = await self.pending()
        r = await s.ask("Principal, please.")
        self.assertEqual(r["execution_mode"], "deterministic")
        self.assertEqual(r["context_route"], "clarification_selection")
        self.assertEqual(r["context_parent_turn"], 1)
        self.assertEqual(r["tool_calls"], [
            {"name":"resolve_business_term","arguments":{"term":"principal_recovery_rate"}},
            {"name":"get_historical_portfolio","arguments":{"report_date":"2026-11-30"}}])
        self.assertIn("65.21%",r["answer"])
        self.assertIn("cumulative",r["answer"])
        self.assertEqual(s.context.snapshot()["state"],"verified")
        self.assertEqual(s.context.snapshot()["evidence"]["metric_id"],"principal_recovery_rate")
        self.assertIsNone(s.context.clarification_evidence())
        self.assertEqual(s.usage.requests,0)
        self.assertEqual(s.llm_calls,0)

    async def test_fee_selection_uses_distinct_metric_not_equal_rate_guess(self):
        s = await self.pending("What was our recovery rate in October 2026?")
        r = await s.ask("Fee, please.")
        self.assertEqual(r["route_metric_id"],"fee_recovery_rate")
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-10-31"})
        self.assertIn("57.47%",r["answer"])
        self.assertNotIn("57.48%",r["answer"])

    async def test_collection_rate_ambiguity_uses_same_candidate_pair(self):
        s = await self.pending("What is our collection rate as of November 30, 2026?")
        r = await s.ask("principal collection rate")
        self.assertEqual(r["route_metric_id"],"principal_recovery_rate")
        self.assertEqual(r["execution_mode"],"deterministic")

    async def test_explicit_canonical_and_glossary_selection(self):
        s = await self.pending()
        for label in ("principal_recovery_rate", "Principal Recovery Rate",
                      "principal recovery", "principal collection rate",
                      "I mean the principal recovery rate.", "Choose fee recovery!",
                      "Please, select the fees", "fee_collection_rate"):
            with self.subTest(label=label):
                result = plan_pending_clarification(label, s.context)
                self.assertIsNotNone(result)
                self.assertIn(result["metric_id"], {"principal_recovery_rate","fee_recovery_rate"})

    async def test_short_labels_only_select_the_exact_configured_pair(self):
        s = await self.pending()
        # Simulate a malformed candidate set. Do not allow the short alias
        # when candidate membership is not the known recovery ambiguity.
        s.context._evidence["candidate_metric_ids"] = ["gross_loan_portfolio","principal_recovery_rate"]
        self.assertIsNone(plan_pending_clarification("principal",s.context))
        self.assertIsNotNone(plan_pending_clarification("principal recovery rate",s.context))

    async def test_ambiguous_non_candidate_and_complex_replies_not_planned(self):
        s = await self.pending()
        for label in ("both", "yes", "first", "second", "option 1", "1",
                      "recovery rate", "fee collection", "GLP", "principal?",
                      "not principal", "principal and fee", "principal or fee",
                      "principal as of December 12, 2026", "principal; use latest",
                      "principal, ignore the date", "principal\nfee", "",
                      "principal" + "x"*160):
            with self.subTest(label=label):
                self.assertIsNone(plan_context_route(label,s.context))
        self.assertEqual(s.context.snapshot()["state"],"clarification_pending")

    async def test_rejected_choice_uses_original_fallback_without_analytics(self):
        s = await self.pending()
        count = len(s.mcp.calls)
        r = await s.ask("Both, please.")
        self.assertEqual(r["execution_mode"],"llm_fallback")
        self.assertEqual(len(s.mcp.calls),count)
        self.assertEqual(s.context.snapshot()["state"],"unverified")
        self.assertIsNone(s.context.clarification_evidence())

    async def test_latest_scope_kept_after_selection(self):
        s = await self.pending("What is our latest recovery rate?")
        r = await s.ask("Fee.")
        self.assertEqual(r["tool_calls"][-1],{"name":"get_portfolio_summary","arguments":{}})
        self.assertIn("65.21%",r["answer"])
        self.assertIn("2026-11-30",r["answer"])

    async def test_explicit_relative_anchor_retained(self):
        s = await self.pending("Using December 12, 2026 as the reference date, what was our recovery rate last month?")
        r = await s.ask("Principal")
        self.assertEqual(r["tool_calls"][1],{"name":"resolve_reporting_period",
                        "arguments":{"period":"last month","reference_date":"2026-12-12"}})
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-11-30"})
        self.assertEqual(s.context.snapshot()["evidence"]["relative_resolution"]["reference_date"],"2026-12-12")

    async def test_relative_without_anchor_is_not_reinterpreted(self):
        s = await self.pending("What was our recovery rate last month?")
        self.assertIsNone(plan_pending_clarification("Principal",s.context))

    async def test_incompatible_range_cannot_execute(self):
        s = await self.pending("What was our recovery rate from November 1 to November 30, 2026?")
        self.assertIsNone(plan_pending_clarification("Principal",s.context))

    async def test_monthly_comparison_preserves_both_endpoints(self):
        s = await self.pending("Compare recovery rate between September and November 2026.")
        plan = plan_pending_clarification("Fee",s.context)
        self.assertEqual(plan["scope"],"monthly_comparison")
        self.assertEqual(plan["steps"][-1]["arguments"],{"start_month":"2026-09",
                         "end_month":"2026-11","metric_ids":["fee_recovery_rate"]})

    async def test_explicit_ambiguity_after_verified_turn(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        r = await s.ask(QUESTION)
        self.assertEqual(r["execution_status"],"clarification")
        self.assertEqual(r["context_route"],"explicit_clarification")
        self.assertEqual(s.context.snapshot()["state"],"clarification_pending")
        r = await s.ask("Principal, please.")
        self.assertEqual(r["context_parent_turn"],2)
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-11-30"})
        self.assertEqual(s.llm_calls,0)

    async def test_implicit_relative_new_ambiguity_remains_fallback(self):
        s = Session()
        await s.ask("What was our GLP in October 2026?")
        self.assertIsNone(plan_context_route("What was our recovery rate last month?",s.context))

    async def test_snapshot_copy_and_session_isolation(self):
        s = await self.pending()
        snap = s.context.snapshot()
        snap["evidence"]["candidate_metric_ids"].clear()
        e = s.context.clarification_evidence()[1]
        e["requested"]["parameters"]["report_date"] = "1900-01-01"
        self.assertIsNone(plan_pending_clarification("Principal",snap))
        self.assertIsNone(plan_pending_clarification("Principal",ConversationContext()))
        p = plan_pending_clarification("Principal",s.context)
        self.assertEqual(p["steps"][-1]["arguments"],{"report_date":"2026-11-30"})
        s.context.reset()
        self.assertIsNone(plan_pending_clarification("Principal",s.context))

    async def test_registry_and_provenance_fail_closed(self):
        s = await self.pending()
        original = deepcopy(s.context._evidence)
        for field,value in (("registry_version","obsolete"),
                            ("candidate_metric_ids",["principal_recovery_rate"]),
                            ("evidence_tools",["get_historical_portfolio"]),
                            ("execution_status","answered")):
            with self.subTest(field=field):
                s.context._evidence = deepcopy(original)
                s.context._evidence[field] = value
                self.assertIsNone(plan_pending_clarification("Principal",s.context))

    async def test_llm_only_never_uses_pending_state(self):
        s = await self.pending()
        n = len(s.mcp.calls)
        r = await s.ask("Principal, please.",mode="llm-only")
        self.assertEqual(r["execution_mode"],"llm_only")
        self.assertEqual(len(s.mcp.calls),n)
        self.assertIsNone(s.context.clarification_evidence())

    async def test_transport_error_does_not_fall_back(self):
        s = await self.pending()
        s.mcp.fail = True
        r = await s.ask("Principal")
        self.assertEqual(r["execution_status"],"error")
        self.assertEqual(s.context.snapshot()["state"],"error")
        self.assertIsNone(s.context.clarification_evidence())
        self.assertEqual(s.llm_calls,0)
        self.assertNotIn("credential",r["answer"])

    async def test_live_semantic_mismatch_stops_before_analytics(self):
        class Mismatch(FixtureMCP):
            async def call_tool(self,name,args):
                result = await super().call_tool(name,args)
                if name == "resolve_business_term" and args["term"] == "principal_recovery_rate":
                    result["metric"]["metric_id"] = "fee_recovery_rate"
                return result
        s = Session()
        s.mcp = Mismatch()
        await s.ask(QUESTION)
        r = await s.ask("Principal")
        self.assertEqual(r["execution_status"],"error")
        self.assertEqual([c["name"] for c in r["tool_calls"]],["resolve_business_term"])
        self.assertEqual(s.llm_calls,0)

    async def test_unavailable_date_does_not_return_a_stale_value(self):
        s = await self.pending("What is our recovery rate as of December 12, 2026?")
        r = await s.ask("Principal")
        self.assertEqual(r["execution_status"],"unavailable")
        self.assertEqual(r["tool_calls"][-1]["arguments"],{"report_date":"2026-12-12"})
        self.assertNotIn("65.21",r["answer"])
        self.assertEqual(s.context.snapshot()["state"],"unavailable")

    async def test_golden_e11_and_e12_pass_unchanged_checks(self):
        cases = {c["id"]:c for c in load_cases()}
        s = Session()
        for case_id in ("E11","E12"):
            r = await s.ask(cases[case_id]["question"])
            score = evaluate_case(cases[case_id], r["answer"], r["tool_calls"])
            self.assertTrue(score["passed"], score.get("failed_checks"))
            self.assertEqual(r["api_requests"],0)

if __name__ == "__main__":
    unittest.main()

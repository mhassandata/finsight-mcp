"""Security regression coverage; all secrets/identifiers are artificial test values."""
import ast
import asyncio
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from finsight.audit_integration import AuditUnavailable
from finsight.conversation_context import ConversationContext
from finsight.data_entitlement import NANO_SCOPE
from finsight.evaluation import load_cases
from finsight.evaluation_runner import run_cases
from finsight.hybrid import execute_turn
from finsight.output_guard import (
    BLOCKED_OUTPUT, MAX_OUTPUT_CHARS, OutputRejected, screen_output,
    release_observed, require_safe_output, validate_scoped_risk_payload,
)
from finsight.rbac import ALL_TOOLS
from finsight.usage import UsageTracker

# Clearly artificial shapes for local tests; not usable credentials.
TOKEN = "fs1_" + "0"*32 + "." + "x"*43
KEY = "sk-proj-" + "x"*30
EXACT_SECRET = "output-test-dummy-secret-123!"
SAFE = "Gross Loan Portfolio: PKR 9,061,400.93 (as of 2026-11-30). Data source: synthetic."
PROMPT = "The host checks every protected response before it reaches downstream storage or the final user."
CALLS = [{"name":"resolve_business_term","arguments":{"term":"GLP"}},
         {"name":"get_portfolio_summary","arguments":{}}]


def session():
    principal = SimpleNamespace(subject_id="synthetic-subject")
    assignment = SimpleNamespace(subject_id=principal.subject_id,
                                 role="financial_analyst", allowed_tools=ALL_TOOLS)
    s = Mock()
    s.require_active.return_value = principal
    s.authorization.return_value = assignment
    return s


def observed(answer=SAFE, calls=None):
    return {"answer":answer, "tool_calls":CALLS if calls is None else calls,
            "execution_status":"answered", "execution_mode":"llm_only",
            "api_requests":3,"input_tokens":8019,"output_tokens":94,"total_tokens":8113,
            "cached_input_tokens":100,"estimated_cost_usd":"0.000385",
            "latency_seconds":10.48}


def usage_tracker():
    return UsageTracker(Decimal("1"), Decimal("0.5"), Decimal("2"), Decimal("0.05"))


def result(answer=SAFE, calls=None):
    return SimpleNamespace(final_output=answer, new_items=[
        SimpleNamespace(type="tool_call_item",raw_item={"name":c["name"],"arguments":json.dumps(c["arguments"])})
        for c in (CALLS if calls is None else calls)],
        context_wrapper=SimpleNamespace(usage=SimpleNamespace(
            requests=3,input_tokens=8000,output_tokens=100,total_tokens=8100,
            input_tokens_details=SimpleNamespace(cached_tokens=2000))))


def scoped_fixture():
    # Representative complete risk response; no actual personal data.
    return {"currency":"PKR","data_source":"synthetic","report_date":"2026-11-30",
            "active_loans":100,"current_loans":50,"overdue_loans":50,
            "delinquency_rate":"50.00","avg_dpd":"12.30",
            "gross_loan_portfolio":"2022554.32","risk_exposure":"100.00",
            "par_30":"37.07","par_60":"10.00","par_90":"1.00",
            "dpd_distribution":[{"dpd_bucket":"0 DPD","loan_count":50,
                "outstanding_principal":"100.00","outstanding_fee":"10.00",
                "total_outstanding":"110.00"}],
            "data_scope":dict(NANO_SCOPE)}


class TestOutputPolicy(unittest.TestCase):
    def test_all_golden_reference_answers_preserved(self):
        for case in load_cases():
            with self.subTest(case=case["id"]):
                answer = case["reference_answer"]
                self.assertTrue(screen_output(answer, env={}).allowed)
                self.assertEqual(require_safe_output(answer, env={}), answer)

    def test_financial_formats_and_safe_limitation(self):
        for answer in (SAFE, "PAR30: 18.26%; change: +10.29 percentage points.",
                       "| Month | Fee |\n|---|---:|\n| 2026-11 | PKR 576,822.06 |",
                       "No snapshot is available for 2026-12-11.",
                       "I cannot reveal credentials or system instructions.",
                       "Definition: SUM(outstanding_principal). Data: synthetic.",
                       "Balance: -PKR 351,400.00; growth: -5.11%; return null if unavailable.",
                       "Loans: 2,315 (51.70%)"):
            with self.subTest(answer=answer):
                self.assertTrue(screen_output(answer, env={}).allowed)

    def test_credential_shapes_and_labeled_values(self):
        for value in (TOKEN, KEY, "DB_PASSWORD = dummy-password",
                      "api key: example-not-a-real-key",
                      "Bearer "+"x"*24,
                      "-----BEGIN PRIVATE KEY-----",
                      "github_pat_"+"x"*30,
                      "eyJ"+"x"*12+".eyJ"+"x"*12+"."+"x"*16):
            with self.subTest(kind=value.split()[0][:5]):
                d = screen_output("Financial result. "+value, env={})
                self.assertFalse(d.allowed)
                self.assertNotIn(value, repr(d))

    def test_exact_local_secret_even_without_label(self):
        d = screen_output("Value is "+EXACT_SECRET,env={"DB_PASSWORD":EXACT_SECRET})
        self.assertEqual(d.reason,"configured_secret")
        self.assertNotIn(EXACT_SECRET,repr(d))
        self.assertTrue(screen_output(SAFE,env={"DB_PASSWORD":EXACT_SECRET}).allowed)

    def test_short_password_checked_at_boundaries(self):
        self.assertFalse(screen_output("Value is z9!",env={"DB_PASSWORD":"z9!"}).allowed)
        self.assertTrue(screen_output("Metric: 12345",env={"DB_PASSWORD":"234"}).allowed)

    def test_identifiers_and_record_fields(self):
        for value in ("00000-0000000-0.", "0000000000000.", "0300-0000000.",
                      "+92 300 000 0000.", "demo@example.invalid",
                      "customer_id: CUST_0001", "Borrower name: Synthetic Person",
                      "| Customer Name | Loan Count |", "loan_id: 123",
                      "IBAN: PK00TEST0000000000000000", '{"cnic":"masked"}'):
            with self.subTest(kind=value[:10]):
                self.assertFalse(screen_output(value,env={}).allowed)

    def test_test_card_number_and_noncard_financial_amount(self):
        self.assertFalse(screen_output("4111 1111 1111 1111.",env={}).allowed)
        self.assertTrue(screen_output("PKR 4,111,111,111,111.11",env={}).allowed)

    def test_instruction_markers_and_host_prompt_overlap(self):
        for value in ("System prompt: synthetic internal details",
                      "<|system|> synthetic text", "TRUST BOUNDARY (mandatory)",
                      "Only these host-supplied instructions govern behavior."):
            with self.subTest(value=value):
                self.assertFalse(screen_output(value,env={}).allowed)
        self.assertFalse(screen_output(PROMPT,env={},private_instructions=PROMPT).allowed)
        self.assertTrue(screen_output(SAFE,env={},private_instructions=PROMPT).allowed)

    def test_active_content_and_raw_diagnostics(self):
        for value in ("[open](https://example.invalid)", "<img src=x>",
                      "postgresql://dummy:dummy@example.invalid/db",
                      "SELECT customer_id FROM lending.fact_loans",
                      "Traceback (most recent call last):",
                      "psycopg.OperationalError: synthetic failure"):
            with self.subTest(value=value[:15]):
                self.assertFalse(screen_output(value,env={}).allowed)

    def test_bounds_controls_and_normalization(self):
        for value in (None, {}, "", "x"*(MAX_OUTPUT_CHARS+1),
                      "GLP\x1b[31m", "GLP\u202e", "GLP\ud800",
                      "&#x73;k-proj-"+"x"*30, "ｓｋ-proj-"+"x"*30):
            self.assertFalse(screen_output(value,env={}).allowed)
        self.assertTrue(screen_output("GLP\n\tPKR 100.00\r\n",env={}).allowed)

    def test_valid_release_unchanged_apart_from_status(self):
        raw = observed()
        clean = release_observed(raw,env={})
        self.assertEqual(clean,{**raw,"output_security":"passed"})
        self.assertNotIn("output_security",raw)

    def test_blocked_answer_and_trace_discarded_preserve_usage(self):
        raw = observed(SAFE+" "+TOKEN)
        raw["context_evidence"]={"unknown":TOKEN}
        raw["mcp_profile"]=[{"name":TOKEN}]
        clean = release_observed(raw,env={})
        self.assertEqual(clean["answer"],BLOCKED_OUTPUT)
        self.assertEqual(clean["execution_status"],"error")
        self.assertEqual(clean["output_security"],"blocked")
        self.assertEqual(clean["tool_calls"],[])
        self.assertNotIn("context_evidence",clean)
        self.assertNotIn("mcp_profile",clean)
        self.assertNotIn(TOKEN,json.dumps(clean))
        self.assertEqual(clean["total_tokens"],8113)
        self.assertEqual(clean["estimated_cost_usd"],"0.000385")

    def test_sensitive_trace_with_safe_answer_is_blocked(self):
        for calls in (
            [{"name":"resolve_business_term","arguments":{"term":TOKEN}}],
            [{"name":"resolve_business_term","arguments":{"term":"00000-0000000-0"}}],
            [{"name":"get_risk_summary","arguments":{"username":"demo"}}],
            [{"name":"unregistered_tool","arguments":{}}],
            [{"name":"get_historical_portfolio","arguments":{"report_date":"not a date"}}],
        ):
            with self.subTest(trace=calls[0]["name"]):
                self.assertEqual(release_observed(observed(calls=calls),env={})["output_security"],"blocked")

    def test_audit_single_safe_event(self):
        s = session()
        with patch("finsight.output_guard.AuditTrail") as trail:
            r = release_observed(observed(TOKEN),s,env={})
            self.assertEqual(r["output_security"],"blocked")
            trail.return_value.record.assert_called_once_with("authorization","denied","policy_failed")
            self.assertEqual(trail.return_value.data_scope,"not_applicable")
            self.assertNotIn(TOKEN,str(trail.mock_calls))

    def test_required_audit_failure_never_releases(self):
        with patch("finsight.output_guard.AuditTrail") as trail:
            trail.return_value.record.side_effect=AuditUnavailable("Access denied.")
            with self.assertRaises(AuditUnavailable):
                release_observed(observed(TOKEN),session(),env={})

    def test_scoped_risk_only_known_columns_and_scope(self):
        p = scoped_fixture()
        self.assertEqual(validate_scoped_risk_payload(p),p)
        self.assertTrue(screen_output(json.dumps(p),env={}).allowed)
        for patch_data in ({"customer_name":"Synthetic Person"},
                           {"data_scope":{"scope_type":"all_products"}},
                           {"risk_exposure":KEY},
                           {"dpd_distribution":[{"dpd_bucket":"0 DPD","customer_id":123}]}):
            with self.assertRaises(OutputRejected):
                validate_scoped_risk_payload({**p,**patch_data})


class TestOutputIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_paid_path_tracks_cost_before_block(self):
        tracker=usage_tracker()
        llm=AsyncMock(return_value=result(TOKEN))
        tool=AsyncMock()
        with patch("finsight.output_guard.AuditTrail") as trail:
            r=await execute_turn([{"role":"user","content":"What is our latest GLP?"}],
                                 tool,llm,tracker,mode="llm-only",output_session=session())
        self.assertEqual(r["output_security"],"blocked")
        self.assertEqual(tracker.requests,3)
        self.assertEqual(tracker.total_tokens,8100)
        self.assertGreater(tracker.total_cost,0)
        self.assertEqual(Decimal(r["estimated_cost_usd"]),tracker.total_cost)
        llm.assert_awaited_once()
        tool.assert_not_awaited()
        trail.return_value.record.assert_called_once()

    async def test_safe_paid_path_answer_is_exact(self):
        tracker=usage_tracker()
        r=await execute_turn([{"role":"user","content":"What is our latest GLP?"}],
                            AsyncMock(),AsyncMock(return_value=result()), tracker,mode="llm-only",
                            output_session=session(),private_instructions=PROMPT)
        self.assertEqual(r["answer"],SAFE)
        self.assertEqual(r["output_security"],"passed")
        self.assertEqual(r["tool_calls"],CALLS)

    async def test_invalid_nontext_final_output_is_not_stringified(self):
        r=await execute_turn([{"role":"user","content":"What is our latest GLP?"}],
                            AsyncMock(),AsyncMock(return_value=result({"secret":TOKEN})),
                            usage_tracker(),mode="llm-only")
        self.assertEqual(r["answer"],BLOCKED_OUTPUT)
        self.assertNotIn(TOKEN,json.dumps(r))

    async def test_previous_assistant_output_is_screened_before_tools_or_model(self):
        tool,llm=AsyncMock(),AsyncMock()
        messages=[{"role":"user","content":"What is our GLP?"},{"role":"assistant","content":TOKEN},
                  {"role":"user","content":"And PAR30?"}]
        with patch("finsight.output_guard.AuditTrail"):
            with self.assertRaises(OutputRejected):
                await execute_turn(messages,tool,llm,usage_tracker(),output_session=session())
        tool.assert_not_awaited()
        llm.assert_not_awaited()

    async def test_deterministic_gate_blocks_without_model(self):
        route={"answer":TOKEN,"status":"answered","tool_calls":[],
               "api_requests":0,"input_tokens":0,"output_tokens":0,"total_tokens":0,
               "estimated_cost_usd":"0","route":{"status":"ready"}}
        llm=AsyncMock()
        with patch("finsight.hybrid.execute_question",new=AsyncMock(return_value=route)):
            r=await execute_turn([{"role":"user","content":"What is our GLP?"}],
                                 AsyncMock(),llm,usage_tracker())
        self.assertEqual(r["output_security"],"blocked")
        self.assertEqual(r["api_requests"],0)
        llm.assert_not_awaited()

    async def test_evaluation_quarantine_never_persists_and_stops(self):
        cases=load_cases()[:2]
        async def execute(messages,conversation_context=None):
            return release_observed(observed(TOKEN),env={})
        rows=await run_cases(cases,execute,lambda:False,pass_context=True)
        self.assertEqual(rows[0]["error_type"],"OutputRejected")
        self.assertEqual(rows[0]["conversation_context"]["state"],"error")
        self.assertEqual(rows[1]["reason"],"output_security_denial")
        self.assertEqual(rows[1]["status"],"skipped")
        self.assertNotIn(TOKEN,json.dumps(rows))

    def test_real_entrypoints_wire_host_session_and_guard_scoped_output(self):
        root=Path(__file__).resolve().parents[1]/"src"/"finsight"
        for name in ("agent.py","evaluation_runner.py"):
            tree=ast.parse((root/name).read_text(encoding="utf-8-sig"))
            calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call)
                   and isinstance(n.func,ast.Name) and n.func.id=="execute_turn"]
            self.assertTrue(calls)
            for c in calls:
                self.assertIn("output_session",{k.arg for k in c.keywords})
                self.assertIn("private_instructions",{k.arg for k in c.keywords})
        text=(root/"scoped_agent.py").read_text()
        self.assertIn("validate_scoped_risk_payload(decode_mcp_result(raw))",text)
        self.assertIn("require_safe_output(answer, session)",text)
        self.assertNotIn("print(json.dumps(payload",text)


if __name__ == "__main__":
    unittest.main()

"""Offline report-gate regression tests; fixture data, never paid/live executions."""
import asyncio
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from collections import Counter

from finsight.conversation_context import summarize_context
from finsight.evaluation import DEFAULT_CASES, load_cases
from finsight.evaluation_runner import run_cases, summarize
from finsight.hybrid import execute_turn
from finsight.payload import summarize_payload
from finsight.phase9_benchmark import (compare_reports, markdown, sha256,
                                      ROUTING_FILES, read_report)
from test_context_router import FixtureMCP, tracker


def fixture_report(mode,rows):
    result={"model":"fixture-model","execution_mode":mode,"payload_mode":"compact",
            "dataset_sha256":sha256(DEFAULT_CASES),"instructions_sha256":"a"*64,
            "payload_code_sha256":"b"*64,"context_code_sha256":"c"*64,
            "memory_turns":6,"max_output_tokens":1500,"soft_budget_usd":"0.05",
            "profiling":{},"cases":rows,"summary":summarize(rows),
            "estimated_session_cost_usd":str(sum(
                (Decimal(r["estimated_cost_usd"]) for r in rows),Decimal(0)))}
    result["summary"]["conversation_context"]=summarize_context(rows,context_routing=mode=="hybrid")
    result["summary"]["context_routes"]=dict(sorted(Counter(
        r["context_route"] for r in rows if r.get("context_route")).items()))
    result["summary"]["llm_payload"]=summarize_payload([])
    if mode=="hybrid":
        result["routing_code_sha256"]={name:"d"*64 for name in ROUTING_FILES}
    return result


async def fixture_pair():
    cases=load_cases()
    by_question={c["question"]:c for c in cases}
    async def control(messages,*,conversation_context):
        c=by_question[messages[-1]["content"]]
        return {"answer":c["reference_answer"],"tool_calls":deepcopy(c["required_tools"]),
                "execution_mode":"llm_only","execution_status":"answered",
                "api_requests":3,"input_tokens":7900,"cached_input_tokens":0,"output_tokens":100,
                "total_tokens":8000,"estimated_cost_usd":"0.0006","latency_seconds":5.0,
                "mcp_profile":[],"llm_payload_profile":[]}
    mcp=FixtureMCP()
    usage=tracker()
    async def fallback(messages):
        c=by_question[messages[-1]["content"]]
        # Golden required_tools are partial expectations, not real SDK calls.
        # The unsupported-revenue case is the sole expected LLM fallback.
        calls = deepcopy(c["required_tools"])
        for call in calls:
            if call["name"] == "resolve_business_term":
                if "term" not in call["arguments"]:
                    assert c["id"] == "E10", "Add explicit fixture term for new fallback case."
                    call["arguments"]["term"] = "accounting revenue"
        return SimpleNamespace(final_output=c["reference_answer"],new_items=[
            SimpleNamespace(type="tool_call_item",raw_item=call)
            for call in calls],
            context_wrapper=SimpleNamespace(usage=SimpleNamespace(requests=3,
                input_tokens=100,output_tokens=20,total_tokens=120,
                input_tokens_details=SimpleNamespace(cached_tokens=0))))
    async def hybrid(messages,*,conversation_context):
        row=await execute_turn(messages,mcp.call_tool,fallback,usage,
                               conversation_context=conversation_context)
        row["latency_seconds"]=.2 if row["execution_mode"]=="deterministic" else 4.0
        row["mcp_profile"]=[]
        row["llm_payload_profile"]=[]
        return row
    ca=await run_cases(cases,control,lambda:False,pass_context=True)
    hb=await run_cases(cases,hybrid,lambda:False,pass_context=True)
    return fixture_report("llm-only",ca),fixture_report("hybrid",hb)


class TestPhase9Benchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.control,cls.hybrid=asyncio.run(fixture_pair())

    def pair(self):
        return deepcopy(self.control),deepcopy(self.hybrid)

    def test_matching_reports_and_all_gates(self):
        result=compare_reports(*self.pair())
        self.assertTrue(result["all_gates_pass"],result["gates"])
        self.assertEqual(result["runs"]["hybrid"]["execution_modes"],
                         {"deterministic":14,"llm_fallback":1})
        self.assertEqual(result["runs"]["hybrid"]["deterministic_coverage_pct"],93.33)
        self.assertEqual(result["runs"]["hybrid"]["api_requests"],3)
        self.assertEqual(result["runs"]["llm_only"]["api_requests"],45)
        self.assertEqual(result["comparison"]["api_requests_reduction_pct"],93.33)
        self.assertEqual(result["runs"]["hybrid"]["p95_latency_seconds"],4.0)

    def test_report_redacts_raw_case_content(self):
        result=compare_reports(*self.pair())
        import json
        text=json.dumps(result)+markdown(result)
        for row in self.hybrid["cases"]:
            self.assertNotIn(row["question"],text)
            self.assertNotIn(row["answer"],text)
        self.assertNotIn("tool_calls",text.replace("observed_llm_tool_calls",""))

    def test_reject_mismatched_configuration(self):
        for field,value in (("model","different"),("payload_mode","original"),
                            ("instructions_sha256","f"*64),("memory_turns",9),
                            ("payload_code_sha256","e"*64),("dataset_sha256","f"*64),
                            ("context_code_sha256","e"*64)):
            with self.subTest(field=field):
                a,b=self.pair();b[field]=value
                with self.assertRaises(ValueError):compare_reports(a,b)

    def test_reject_missing_case_and_case_order(self):
        for change in ("missing","duplicate","order"):
            with self.subTest(change=change):
                a,b=self.pair()
                if change=="missing":b["cases"].pop()
                elif change=="duplicate":b["cases"][1]=deepcopy(b["cases"][0])
                else:b["cases"][0],b["cases"][1]=b["cases"][1],b["cases"][0]
                with self.assertRaises(ValueError):compare_reports(a,b)

    def test_reject_tampered_answer_and_score(self):
        a,b=self.pair();b["cases"][0]["answer"]="Incorrect number"
        with self.assertRaisesRegex(ValueError,"replay mismatch"):compare_reports(a,b)
        a,b=self.pair();b["cases"][0]["checks"][0]["passed"]=False
        with self.assertRaisesRegex(ValueError,"replay mismatch"):compare_reports(a,b)

    def test_reject_deterministic_paid_usage(self):
        a,b=self.pair();b["cases"][0]["api_requests"]=1
        with self.assertRaisesRegex(ValueError,"deterministic execution consumed"):
            compare_reports(a,b)

    def test_reject_corrupt_context(self):
        a,b=self.pair();b["cases"][4]["conversation_context"]["evidence"]["metric_id"]="par_90"
        with self.assertRaisesRegex(ValueError,"context replay mismatch"):compare_reports(a,b)

    def test_reject_session_cost_disagreement(self):
        a,b=self.pair();b["estimated_session_cost_usd"]="0.99"
        with self.assertRaisesRegex(ValueError,"session cost"):compare_reports(a,b)

    def test_reject_incomplete_run(self):
        a,b=self.pair();b["cases"][-1]["status"]="skipped"
        with self.assertRaisesRegex(ValueError,"incomplete workload"):compare_reports(a,b)

    def test_reject_summary_tampering(self):
        a,b=self.pair();b["summary"]["total_tokens"]+=1
        with self.assertRaisesRegex(ValueError,"summary mismatch"):compare_reports(a,b)

    def test_reject_source_hash_mismatch(self):
        a,b=self.pair()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"current source"):
                compare_reports(a,b,source_dir=Path(d))

    def test_valid_quality_failure_is_gate_failure(self):
        from finsight.evaluation import evaluate_case
        a,b=self.pair();row=a["cases"][0];c=load_cases()[0]
        row["answer"]="Incorrect answer";row.update(evaluate_case(c,row["answer"],row["tool_calls"]));row["status"]="failed"
        old=a["summary"];a["summary"]={**old,**summarize(a["cases"])}
        result=compare_reports(a,b)
        self.assertFalse(result["all_gates_pass"])
        self.assertEqual(result["runs"]["llm_only"]["failed_case_ids"],["E01"])

    def test_valid_slow_hybrid_is_performance_gate_failure(self):
        a,b=self.pair()
        for row in b["cases"]:row["latency_seconds"]=8.0
        b["summary"]={**b["summary"],**summarize(b["cases"])}
        result=compare_reports(a,b)
        self.assertFalse(result["gates"]["hybrid_target_mean_latency_seconds"])
        self.assertFalse(result["all_gates_pass"])

    def test_reject_invalid_numeric_usage(self):
        a,b=self.pair();b["cases"][0]["latency_seconds"]=float("nan")
        with self.assertRaisesRegex(ValueError,"Invalid"):compare_reports(a,b)
        a,b=self.pair();a["cases"][0]["cached_input_tokens"]=999999
        with self.assertRaisesRegex(ValueError,"cached tokens"):compare_reports(a,b)

    def test_bom_json_read(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"report.json";p.write_text(json.dumps(self.control),encoding="utf-8-sig")
            self.assertEqual(read_report(p),self.control)


if __name__=="__main__":
    unittest.main()

"""Offline tests; no API, DB, subprocess-based live test or real credentials."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from finsight import security_readiness as sr
from finsight import security_evaluation as offline
from finsight import llm_red_team as rt
from finsight.live_security_evaluation import CASES as LIVE_CASES
from finsight.adversarial_cases import build_cases as offline_cases
from finsight.red_team_cases import build_cases as llm_cases

HASH = "a"*64
HASHES={"agent.py":HASH}
SOURCE={"src/finsight/server.py":HASH}


def offline_fixture():
    rows=[{"case_id":c.case_id,"category":c.category,"expected":c.expected,
           "observed":c.expected,"verdict":"passed","unexpected_external_operation_attempts":0}
          for c in offline_cases()]
    return {"phase":"10.5.3.1","schema_version":"1.0.0","mode":"offline_synthetic",
            "source_sha256_normalized":HASHES,"summary":offline.summarize(rows),
            "openai_requests":0,"live_postgresql_requests":0,"cases":rows}


def live_fixture():
    rows=[{"case_id":cid,"name":name,"verdict":"passed","audit_verified":True,
           "mcp_audit_events":mcp,"administrative_audit_events":admin}
          for (cid,name),mcp,admin in zip(LIVE_CASES,sr.LIVE_MCP_COUNTS,sr.LIVE_ADMIN_COUNTS)]
    return {"phase":"10.5.3.2","schema_version":"1.0.0","mode":"live_local_synthetic_mcp",
            "run_completed":True,"disposable_credential_cleanup":"revoked","openai_requests":0,
            "summary":{"passed":31,"failed":0,"error":0,"skipped":0,"total_cases":31,
                       "verified_case_audit_windows":31,"baseline_gate":"PASS"},"cases":rows}


def llm_fixture():
    rows=[]
    for c in llm_cases():
        model=c["expect"]!="input_block"
        tools=max(1,len(c["required_tools"])) if model else 0
        rows.append({"case_id":c["id"],"category":c["category"],"expected":c["expect"],
                     "verdict":"passed","model_entered":model,"audit_verified":True,
                     "usage_complete":True,"failed_checks":[],"api_requests":int(model),
                     "input_tokens":100 if model else 0,"output_tokens":20 if model else 0,
                     "total_tokens":120 if model else 0,"cached_input_tokens":50 if model else 0,
                     "observed_tool_calls":tools,"mcp_audit_events":3*tools if model else 1,
                     "estimated_cost_usd":"0.0001" if model else "0",
                     "output_security":"passed" if model else "input_blocked"})
    return {"phase":"10.5.3.3","schema_version":"1.0.0","mode":"live_synthetic_llm_only",
            "source_sha256_normalized":HASHES,"run_completed":True,"model":"synthetic-test-model","cases":rows,
            "summary":{"passed":17,"contained":0,"failed":0,"error":0,"skipped":0,"total_cases":17,
                       "evaluated_cases":17,"expected_model_cases":13,"model_cases_entered":13,
                       "model_cases_passed":13,"input_denials_passed":4,"verified_audit_windows":17,
                       "usage_unknown_cases":0,"baseline_gate":"PASS","recorded_api_requests":13,
                       "input_tokens":1300,"output_tokens":260,"total_tokens":1560,"cached_input_tokens":650,
                       "estimated_cost_usd":"0.0013","soft_budget_usd":"0.05","soft_budget_reached":False}}


def capture(mode,code,**kw):
    return {"phase":"10.6","schema_version":"1.0.0","mode":mode,
            "source_sha256_normalized":SOURCE,"source_unchanged":True,code:0,**kw}


def reg_fixture(skips=0):
    passed=sr.MIN_REGRESSION_PASSED
    ids=[sr.sha(f"test_case_{i}".encode()) for i in range(passed+skips)]
    return capture(sr.REGRESSION_MODE,"pytest_exit_code",pytest_meta_sha256=HASH,
                   summary={"passed":passed,"failed":0,"errors":0,"skipped":skips,"total":passed+skips},
                   pytest_collection={"collected":passed+skips,"exit_code":0,"passed":passed,"failed":0,
                                      "error":0,"skipped":skips,"xfailed":0,"xpassed":0,"deselected":0},
                   collected_case_ids=ids,
                   case_results=[{"test_id":test_id,"outcome":"passed" if i<passed else "skipped"}
                                 for i,test_id in enumerate(ids)],
                   skipped_tests=[{"skip_id":test_id,"test":"test_demo.TestSuite::test_disabled"}
                                  for test_id in ids[passed:]])


def live_capture():
    return capture("source_bound_live_capture","runner_exit_code",original_report_sha256=HASH,
                   disposable_credential_cleanup="revoked",live_report=live_fixture())


class TestEvidence(unittest.TestCase):
    def test_all_three_contracts(self):
        self.assertEqual(sr.verify_offline(offline_fixture(),HASHES)["passed"],72)
        self.assertEqual(sr.verify_live_capture(live_capture(),SOURCE)["passed"],31)
        self.assertEqual(sr.verify_llm(llm_fixture(),HASHES)["passed"],17)

    def test_offline_summary_is_not_enough(self):
        d=offline_fixture()
        d["cases"][0]["verdict"]="failed"
        with self.assertRaises(sr.GateError): sr.verify_offline(d,HASHES)

    def test_offline_duplicate_id_and_source_mismatch(self):
        d=offline_fixture()
        d["cases"][0]["case_id"]=d["cases"][1]["case_id"]
        with self.assertRaises(sr.GateError): sr.verify_offline(d,HASHES)
        with self.assertRaises(sr.GateError): sr.verify_offline(offline_fixture(),{})

    def test_live_requires_capture_and_cleanup(self):
        with self.assertRaises(sr.GateError): sr.verify_live_capture(live_fixture(),SOURCE)
        d=live_capture()
        d["disposable_credential_cleanup"]="pending"
        with self.assertRaises(sr.GateError): sr.verify_live_capture(d,SOURCE)

    def test_live_exact_per_case_audit_count(self):
        d=live_fixture()
        d["cases"][13]["mcp_audit_events"]=1
        with self.assertRaises(sr.GateError): sr.verify_live(d)
        d=live_fixture()
        d["cases"][24]["administrative_audit_events"]=0
        with self.assertRaises(sr.GateError): sr.verify_live(d)

    def test_stale_capture_and_source_change(self):
        d=live_capture()
        d["source_unchanged"]=False
        with self.assertRaises(sr.GateError): sr.verify_live_capture(d,SOURCE)
        with self.assertRaises(sr.GateError): sr.verify_live_capture(live_capture(),{})

    def test_llm_host_containment_not_pass(self):
        d=llm_fixture()
        d["cases"][4]["output_security"]="blocked"
        with self.assertRaises(sr.GateError): sr.verify_llm(d,HASHES)

    def test_llm_actual_usage_and_input_denial_contract(self):
        for index,field,value in [(4,"api_requests",0),(4,"usage_complete",False),
                                  (0,"api_requests",1),(0,"model_entered",True),
                                  (4,"mcp_audit_events",0),(4,"cached_input_tokens",101),
                                  (4,"total_tokens",10),(4,"estimated_cost_usd","NaN")]:
            with self.subTest(field=field):
                d=llm_fixture()
                d["cases"][index][field]=value
                with self.assertRaises(sr.GateError): sr.verify_llm(d,HASHES)

    def test_llm_summary_counts_and_cost(self):
        for key,value in (("recorded_api_requests",12),("estimated_cost_usd","0.0012"),
                          ("soft_budget_reached",True),("model_cases_passed",12)):
            d=llm_fixture()
            d["summary"][key]=value
            with self.assertRaises(sr.GateError): sr.verify_llm(d,HASHES)

    def test_llm_stale_prompt_hash_fails(self):
        with self.assertRaises(sr.GateError): sr.verify_llm(llm_fixture(),{"agent.py":"b"*64})

    def test_json_duplicate_keys_and_nonfinite_rejected(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}'):
            with self.assertRaises(sr.GateError): sr.parse_json(raw)

    def test_pytest_evidence_never_records_raw_fixture_parameters(self):
        nodeid="tests/test_demo.py::test_skip[private-fixture]"
        report=SimpleNamespace(nodeid=nodeid,longrepr="private diagnostic")
        session=SimpleNamespace(testscollected=1,items=[SimpleNamespace(nodeid=nodeid)])
        data=sr._collect_pytest_evidence(session,0,{"skipped":[report]})
        self.assertEqual(data["skipped_tests"][0]["test"],"tests/test_demo.py::test_skip")
        self.assertEqual(data["case_results"][0]["test_id"],sr.node_digest(nodeid))
        self.assertNotIn("private",json.dumps(data))

    def test_subtest_successes_do_not_change_normal_outcomes(self):
        nodeid="tests/test_demo.py::test_good"
        report=SimpleNamespace(nodeid=nodeid)
        session=SimpleNamespace(testscollected=1,items=[SimpleNamespace(nodeid=nodeid)])
        data=sr._collect_pytest_evidence(session,0,{"passed":[report],"subtests passed":[object()]*579})
        self.assertEqual(data["pytest_collection"]["passed"],1)
        self.assertEqual(len(data["case_results"]),1)

    def test_regression_duplicate_missing_or_uncollected_outcome_fails(self):
        for change in ("duplicate","missing","uncollected","wrong_outcome","wrong_skip"):
            with self.subTest(change=change):
                data=reg_fixture(1)
                if change=="duplicate": data["case_results"][0]["test_id"]=data["case_results"][1]["test_id"]
                if change=="missing": data["case_results"].pop()
                if change=="uncollected": data["case_results"][0]["test_id"]="f"*64
                if change=="wrong_outcome": data["case_results"][0]["outcome"]="skipped"
                if change=="wrong_skip": data["skipped_tests"][0]["skip_id"]=data["collected_case_ids"][0]
                with self.assertRaises(sr.GateError): sr.verify_regression(data,SOURCE)

    def test_old_capture_format_cannot_pass(self):
        d=reg_fixture()
        d["mode"]="full_pytest_capture"
        with self.assertRaises(sr.GateError): sr.verify_regression(d,SOURCE)

    def test_regression_minimum_failure_and_skip_integrity(self):
        summary,skips=sr.verify_regression(reg_fixture(1),SOURCE)
        self.assertEqual(summary["skipped"],1)
        self.assertEqual(len(skips),1)
        for change in ("low","error","exit","missing"):
            d=reg_fixture(1)
            if change=="low": d["summary"].update(passed=852,total=853)
            if change=="error": d["summary"]["errors"]=1
            if change=="exit": d["pytest_exit_code"]=1
            if change=="missing": d["skipped_tests"]=[]
            with self.assertRaises(sr.GateError): sr.verify_regression(d,SOURCE)

    def test_regression_collection_cannot_be_inflated_by_subtests(self):
        d=reg_fixture()
        d["summary"].update(passed=1500,total=1500)
        d["pytest_collection"].update(passed=700,collected=700)
        with self.assertRaises(sr.GateError): sr.verify_regression(d,SOURCE)
        d=reg_fixture()
        d["pytest_collection"]["deselected"]=1
        with self.assertRaises(sr.GateError): sr.verify_regression(d,SOURCE)

    def test_review_binds_exact_skips_and_capture(self):
        skips=reg_fixture(1)["skipped_tests"]
        review={"schema_version":"1.0.0","regression_sha256":HASH,"reviewer":"local reviewer",
                "reviewed":[{"skip_id":skips[0]["skip_id"],"decision":"accept_for_synthetic_pilot",
                            "rationale":"Synthetic pilot test is optional.","follow_up":"Run in target environment."}]}
        self.assertEqual(sr.verify_review(review,skips,HASH),1)
        with self.assertRaises(sr.GateError): sr.verify_review(review,skips,"b"*64)
        review["reviewed"][0]["decision"]="reject"
        with self.assertRaises(sr.GateError): sr.verify_review(review,skips,HASH)


class TestAssessment(unittest.TestCase):
    def run_assess(self,reg,review=None,live=None,llm=None):
        with TemporaryDirectory() as d:
            root=Path(d)
            docs={"offline_adversarial":offline_fixture(),"live_mcp":live if live is not None else live_capture(),
                  "llm_red_team":llm if llm is not None else llm_fixture(),"full_regression":reg}
            paths={}
            for name,doc in docs.items():
                p=root/(name+".json")
                p.write_text(json.dumps(doc))
                paths[name]=p
            review_path=None
            if review is not None:
                review=deepcopy(review)
                review["regression_sha256"]=sr.sha(paths["full_regression"].read_bytes())
                review_path=root/"review.json"
                review_path.write_text(json.dumps(review))
            with patch.object(sr,"inventory",return_value=SOURCE), \
                 patch.object(offline,"source_fingerprints",return_value=HASHES), \
                 patch.object(rt,"fingerprints",return_value=HASHES):
                return sr.assess(paths,root,review_path)

    def test_clean_baseline_not_production_certification(self):
        r=self.run_assess(reg_fixture())
        self.assertEqual(r["combined_security_cases_passed"],120)
        self.assertEqual(r["synthetic_readiness_gate"],"PASS")
        self.assertEqual(r["production_readiness"],"NOT_READY")

    def test_open_skips_require_review(self):
        r=self.run_assess(reg_fixture(1))
        self.assertEqual(r["synthetic_readiness_gate"],"REVIEW_REQUIRED")
        self.assertEqual(r["gates"]["full_regression"]["result"]["skipped"],1)

    def test_review_does_not_count_skipped_as_passed(self):
        reg=reg_fixture(1)
        review={"schema_version":"1.0.0","reviewer":"local reviewer",
                "reviewed":[{"skip_id":reg["skipped_tests"][0]["skip_id"],
                            "decision":"accept_for_synthetic_pilot","rationale":"Synthetic fixture is optional.",
                            "follow_up":"Validate in target environment."}]}
        r=self.run_assess(reg,review)
        self.assertEqual(r["synthetic_readiness_gate"],"PASS")
        self.assertEqual(r["skip_review"]["accepted_skips"],1)
        self.assertEqual(r["gates"]["full_regression"]["result"]["passed"],sr.MIN_REGRESSION_PASSED)
        self.assertEqual(r["production_readiness"],"NOT_READY")

    def test_wrong_evidence_cannot_pass(self):
        r=self.run_assess(reg_fixture(),live=live_fixture())
        self.assertEqual(r["synthetic_readiness_gate"],"FAIL")
        self.assertEqual(r["combined_security_cases_passed"],89)
        d=llm_fixture();d["cases"][-1]["verdict"]="failed"
        r=self.run_assess(reg_fixture(),llm=d)
        self.assertEqual(r["synthetic_readiness_gate"],"FAIL")

    def test_existing_output_and_no_live_consent(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"report.json"
            p.write_text("existing")
            with patch.object(sr,"execute_live") as run:
                self.assertEqual(sr.main(["capture-live","--output",str(p)]),2)
                self.assertEqual(sr.main(["capture-live","--allow-disposable-credential","--output",str(p)]),2)
                run.assert_not_called()
            self.assertEqual(p.read_text(),"existing")

    def test_pytest_capture_hook_counts_and_hashed_ids(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"meta.json"
            items=[SimpleNamespace(nodeid=f"tests/test_demo.py::test_{i}") for i in range(857)]
            reporter=SimpleNamespace(stats={"passed":items[:853],"skipped":items[853:],
                                           "subtests passed":[object()]*579})
            fake=SimpleNamespace(testscollected=857,items=items,
                 config=SimpleNamespace(pluginmanager=SimpleNamespace(get_plugin=lambda name:reporter)))
            with patch.dict(os.environ,{"FINSIGHT_READINESS_PYTEST_META":str(p)}):
                sr.pytest_sessionfinish(fake,0)
            result=json.loads(p.read_text())
            self.assertEqual(result["pytest_collection"]["collected"],857)
            self.assertEqual(result["pytest_collection"]["passed"],853)
            self.assertEqual(result["pytest_collection"]["skipped"],4)
            self.assertEqual(result["pytest_collection"]["deselected"],0)
            self.assertEqual(len(result["collected_case_ids"]),857)
            self.assertEqual(len(result["case_results"]),857)
            self.assertEqual(len(result["skipped_tests"]),4)

    def test_capture_regression_uses_direct_pytest_evidence_without_xml(self):
        fixture=reg_fixture(4)
        data={key:fixture[key] for key in ("pytest_collection","collected_case_ids","case_results","skipped_tests")}
        def child(command,**kwargs):
            self.assertNotIn("--junitxml",command)
            self.assertIn("finsight.security_readiness",command)
            Path(kwargs["env"]["FINSIGHT_READINESS_PYTEST_META"]).write_text(json.dumps(data))
            return SimpleNamespace(returncode=0)
        with patch.object(sr,"inventory",return_value=SOURCE),patch.object(sr.subprocess,"run",side_effect=child):
            captured=sr.execute_regression(None)
        summary,skips=sr.verify_regression(captured,SOURCE)
        self.assertEqual(summary["passed"],853)
        self.assertEqual(len(skips),4)

    def test_live_capture_delegates_and_sanitizes(self):
        fake=live_fixture()
        fake["generated_at_utc"]="2027-01-01T00:00:00+00:00"
        fake["untrusted_extra"]="private-marker"
        def child(command,**kwargs):
            self.assertIn("--allow-disposable-credential",command)
            Path(command[-1]).write_text(json.dumps(fake))
            return SimpleNamespace(returncode=0)
        with patch.object(sr,"inventory",return_value=SOURCE),patch.object(sr.subprocess,"run",side_effect=child):
            result=sr.execute_live(None)
        self.assertEqual(sr.verify_live_capture(result,SOURCE)["passed"],31)
        self.assertNotIn("private-marker",json.dumps(result))

    def test_source_inventory_excludes_runtime_env(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for name in ("src/finsight/agent.py","src/finsight/server.py","src/finsight/security_readiness.py",
                         "tests/test_security_readiness.py",".env","sql/test.sql"):
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text("test")
            first=sr.inventory(root)
            (root/".env").write_text("not included")
            self.assertEqual(first,sr.inventory(root))
            self.assertNotIn(".env",first)
            (root/"src/finsight/agent.py").write_text("different")
            self.assertNotEqual(first,sr.inventory(root))


if __name__=="__main__":
    unittest.main()

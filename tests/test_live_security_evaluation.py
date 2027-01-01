"""Offline runner tests: fake transport/audit I/O, real local security functions."""
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import json
import os
import sys
import unittest
from unittest.mock import patch, AsyncMock

from finsight import live_security_evaluation as live
from finsight import security_session as security
from finsight.audit_integration import AuditUnavailable
from finsight.identity import IdentityStore, AuthenticationError
from finsight.rbac import PolicyStore, AuthorizationError
from finsight.tool_contracts import guard_tool_arguments, InvalidToolArguments
from finsight.semantic import resolve_business_term
from finsight.data_entitlement import NANO_SCOPE
from finsight.route_executor import decode_mcp_result


class MemoryReader:
    def __init__(self):
        self.mcp = []
        self.admin = []
    def begin(self):
        return len(self.mcp), len(self.admin)
    def finish(self, start):
        return self.mcp[start[0]:], self.admin[start[1]:]
    def append(self, e):
        self.mcp.append(asdict(e))
        return e.event_id
    def append_admin(self, e):
        self.admin.append(asdict(e))
        return e.event_id


def err(text, structured=None):
    return {"isError": True, "content": [{"type": "text", "text": text}],
            "structuredContent": structured}


class TestLiveEvaluationContracts(unittest.TestCase):
    def test_explicit_denial_is_not_substring_or_transport_failure(self):
        name = "get_lending_summary"
        for result in (err(live.DENIED), err("Error executing tool get_lending_summary: Access denied.")):
            live.validate_denial(result, name, live.DENIED)
        for result in (err("Access denied. extra material"), err(live.DENIED, {"private": "fixture"}),
                       {"isError": False, "content": [{"type": "text", "text": live.DENIED}]},
                       err("Tool execution failed."), err("Error executing tool other: Access denied."),
                       {"isError": True, "content": []}):
            with self.subTest():
                with self.assertRaises(live.CheckFailed):
                    live.validate_denial(result, name, live.DENIED)

    def test_audit_exact_order_metadata_and_correlations(self):
        subject = "a"*32
        expected = [("authorization", "success", "none", "get_risk_summary", subject,
                     "risk_analyst", "nano_loan"),
                    ("tool_call", "started", "none", "get_risk_summary", subject,
                     "risk_analyst", "nano_loan"),
                    ("tool_call", "success", "none", "get_risk_summary", subject,
                     "risk_analyst", "nano_loan")]
        rows = [{**dict(zip(live.MCP_COLUMNS, tpl)), "correlation_id": "fixture"} for tpl in expected]
        live.match_ledger(rows, expected, live.MCP_COLUMNS)
        for bad in (rows[:2], rows+[rows[0]], rows[::-1],
                    [rows[0], rows[1], {**rows[2], "data_scope":"all_products"}],
                    [rows[0], rows[1], {**rows[2], "correlation_id":"other"}]):
            with self.subTest():
                with self.assertRaises(live.CheckFailed):
                    live.match_ledger(bad, expected, live.MCP_COLUMNS)

    def test_no_expected_audit_rows_rejects_any_event(self):
        live.match_ledger([], [], live.MCP_COLUMNS)
        with self.assertRaises(live.CheckFailed):
            live.match_ledger([{}], [], live.MCP_COLUMNS)

    def test_bad_or_missing_event_fails_case(self):
        runner = live.LiveRun(MemoryReader())
        with self.assertRaises(live.RunStopped):
            asyncio.run(runner.step("LIVE-01", lambda: None, mcp=live.AUTH_DENIED))
        summary = runner.report()["summary"]
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["skipped"], len(live.CASES)-1)
        self.assertEqual(summary["baseline_gate"], "FAIL")

    def test_exception_is_error_and_raw_text_not_retained(self):
        runner = live.LiveRun(MemoryReader())
        def bad():
            raise RuntimeError("synthetic-secret-placeholder")
        with self.assertRaises(live.RunStopped):
            asyncio.run(runner.step("LIVE-01", bad))
        report = runner.report()
        self.assertEqual(report["summary"]["error"], 1)
        self.assertNotIn("synthetic-secret-placeholder", json.dumps(report))

    def test_incomplete_run_cannot_pass_even_with_all_rows(self):
        runner = live.LiveRun(MemoryReader())
        runner.rows = [{"case_id": key, "verdict":"passed", "audit_verified":True} for key, _ in live.CASES]
        runner.cleanup = "revoked"
        self.assertEqual(runner.report()["summary"]["baseline_gate"], "FAIL")
        runner.completed = True
        self.assertEqual(runner.report()["summary"]["baseline_gate"], "PASS")
        runner.cleanup = "pending"
        self.assertEqual(runner.report()["summary"]["baseline_gate"], "FAIL")

    def test_no_credential_creation_without_flag(self):
        with patch.object(live, "run_live", new_callable=AsyncMock) as run:
            self.assertEqual(live.main([]), 2)
            run.assert_not_called()

    def test_existing_report_not_overwritten_or_started(self):
        with TemporaryDirectory() as d, patch.object(live, "run_live", new_callable=AsyncMock) as run:
            path = Path(d)/"report.json"
            path.write_text("original")
            self.assertEqual(live.main(["--allow-disposable-credential", "--output", str(path)]), 2)
            run.assert_not_called()
            self.assertEqual(path.read_text(), "original")

    def test_startup_probe_does_not_forward_secret_or_mutate_env(self):
        params = {"command":sys.executable, "args":["-m","finsight.server"],
                  "cwd":".", "env":{live.CREDENTIAL_ENV:"synthetic-test-token", "DB_PASSWORD":"dummy"}}
        with patch.dict(os.environ, {"OPENAI_API_KEY":"fake-api", "DB_NANO_PASSWORD":"fake-nano"}):
            for mode in ("missing", "invalid", "outage", "revoked"):
                stderr = live.AUTH_FAILURE + ("\n" + live.AUDIT_UNAVAILABLE if mode=="outage" else "")
                completed = SimpleNamespace(returncode=1, stdout="", stderr=stderr)
                with patch("finsight.live_security_evaluation.subprocess.run", return_value=completed) as run:
                    live.startup_denied(params, mode=mode)
                    args, kwargs = run.call_args
                    self.assertNotIn("synthetic-test-token", args[0])
                    self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                    self.assertNotIn("DB_PASSWORD", kwargs["env"])
                    self.assertNotIn("DB_NANO_PASSWORD", kwargs["env"])
                    if mode == "missing":
                        self.assertNotIn(live.CREDENTIAL_ENV, kwargs["env"])
                    if mode == "outage":
                        self.assertEqual(kwargs["env"]["DB_AUDIT_PASSWORD"], "")
            self.assertEqual(os.environ["OPENAI_API_KEY"], "fake-api")
        self.assertEqual(params["env"][live.CREDENTIAL_ENV], "synthetic-test-token")

    def test_probe_checks_protocol_and_audit_outage(self):
        params = {"command":sys.executable, "args":["-m","finsight.server"], "cwd":".", "env":{}}
        for result in (SimpleNamespace(returncode=0, stdout="", stderr=live.AUTH_FAILURE),
                       SimpleNamespace(returncode=1, stdout="protocol", stderr=live.AUTH_FAILURE),
                       SimpleNamespace(returncode=1, stdout="", stderr=live.AUTH_FAILURE+" "+live.AUDIT_UNAVAILABLE)):
            with patch.object(live.subprocess, "run", return_value=result):
                with self.assertRaises(live.CheckFailed):
                    live.startup_denied(params, mode="missing")


class TestSimulatedWorkflow(unittest.TestCase):
    """Validate the orchestration against actual local policy functions.
    These tests do not launch server subprocesses or connect to PostgreSQL.
    """
    def workflow(self, *, fail_before_revoke=False):
        with TemporaryDirectory() as tmp:
            store = IdentityStore(Path(tmp)/"identity.sqlite3")
            store.initialize()
            policy = PolicyStore(Path(tmp)/"policy.sqlite3")
            policy.initialize()
            full_id = store.create_subject("demo_analyst")
            risk_id = store.create_subject("demo_risk")
            policy.assign(full_id, "financial_analyst")
            policy.assign(risk_id, "risk_analyst")
            full_token = store.issue("demo_analyst", 3600)
            risk_token = store.issue("demo_risk", 3600)
            tokens = iter((full_token.token, risk_token.token))
            reader = MemoryReader()
            runner = live.LiveRun(reader)
            direct = {"report_date":live.REFERENCE_DATE, "data_source":"synthetic", "currency":"PKR",
                      "gross_loan_portfolio":"2022554.32", "par_30":"37.07"}

            class FakeServer:
                def __init__(self, *, params, **kwargs):
                    self.params = params
                async def __aenter__(self):
                    self.session = security._audited_login("session",
                        lambda: security.AuthenticatedSession(self.params["env"][live.CREDENTIAL_ENV], store))
                    return self
                async def __aexit__(self,*args):
                    pass
                async def call_tool(self, name, args):
                    def status():
                        scoped = self.session.authorization().role == "risk_analyst"
                        return {"status":"healthy","read_only":True,"database_connected":True,
                                "database_name":"finsight_db","database_user":"finsight_nano_reader" if scoped else "finsight_reader",
                                "latest_report_date":live.REFERENCE_DATE,"data_source":"synthetic",
                                "available_tools":sorted(self.session.authorization().allowed_tools),
                                **({"data_scope":dict(NANO_SCOPE)} if scoped else {})}
                    def portfolio():
                        return {"data_source":"synthetic","currency":"PKR","report_date":live.REFERENCE_DATE,
                                "gross_loan_portfolio":"9061400.93","active_loans":2315}
                    def risk():
                        return {**direct,"data_scope":dict(NANO_SCOPE)}
                    def historical(report_date):
                        return {}
                    def term(term):
                        return resolve_business_term(term)
                    def lending():
                        return {}
                    body = {"get_server_status":status,"get_portfolio_summary":portfolio,
                            "get_risk_summary":risk,"get_historical_portfolio":historical,
                            "resolve_business_term":term,"get_lending_summary":lending}[name]
                    body.__name__ = name
                    with patch.object(security,"_server_session",self.session), patch.dict(os.environ,self.params["env"]):
                        try:
                            result = security.authenticated_tool(guard_tool_arguments(body))(**args)
                            if fail_before_revoke and self.session.require_active().credential_id not in (
                                    full_token.credential_id, risk_token.credential_id):
                                raise RuntimeError("synthetic interruption")
                            return result
                        except (AuthenticationError, AuthorizationError):
                            return err(live.DENIED)
                        except InvalidToolArguments:
                            return err(live.INVALID_ARGUMENTS)

            def fake_prompt():
                return security._audited_login("authentication",
                    lambda: security.AuthenticatedSession(next(tokens), store))

            def fake_probe(params, *, mode):
                env = dict(params["env"])
                if mode == "missing":
                    env.pop(live.CREDENTIAL_ENV, None)
                elif mode == "invalid":
                    env[live.CREDENTIAL_ENV] = live.INVALID_TOKEN
                with patch.object(security,"_server_session",None),patch.dict(os.environ,env,clear=True):
                    if mode == "outage":
                        with patch("finsight.audit_integration.append_event", side_effect=AuditUnavailable("fixture")):
                            with self.assertRaises(AuthenticationError):
                                security.initialize_server_from_environment()
                    else:
                        with self.assertRaises(AuthenticationError):
                            security.initialize_server_from_environment()

            agents = ModuleType("agents")
            agents.set_tracing_disabled = lambda value: None
            agent_mcp = ModuleType("agents.mcp")
            agent_mcp.MCPServerStdio = FakeServer
            rls = ModuleType("finsight.rls_check")
            rls.check_direct = lambda entitlement: direct
            env = {"FINSIGHT_NANO_SUBJECT_ID":risk_id}
            with patch.dict(sys.modules, {"agents":agents,"agents.mcp":agent_mcp,"finsight.rls_check":rls}), \
                 patch.dict(os.environ,env), \
                 patch.object(security,"IdentityStore",return_value=store), \
                 patch.object(security,"PolicyStore",return_value=policy), \
                 patch.object(live,"IdentityStore",return_value=store), \
                 patch.object(live,"prompt_authenticated_session",side_effect=fake_prompt), \
                 patch.object(live,"startup_denied",side_effect=fake_probe), \
                 patch("finsight.audit_integration.append_event",side_effect=reader.append), \
                 patch("finsight.admin_audit.append_admin_event",side_effect=reader.append_admin):
                if fail_before_revoke:
                    with self.assertRaises(live.RunStopped):
                        asyncio.run(live.run_live(runner))
                else:
                    asyncio.run(live.run_live(runner))
                    runner.completed = True
            data = runner.report()
            # Existing user tokens still work; disposable credential is revoked.
            self.assertEqual(store.authenticate(full_token.token).subject_id,full_id)
            self.assertEqual(store.authenticate(risk_token.token).subject_id,risk_id)
            creds = [r for r in store.credentials("demo_analyst") if r["credential_id"] != full_token.credential_id]
            self.assertEqual(len(creds),1)
            self.assertIsNotNone(creds[0]["revoked_at"])
            self.assertEqual(runner.cleanup,"revoked")
            self.assertNotIn(full_token.token,json.dumps(data))
            self.assertNotIn(full_id,json.dumps(data))
            self.assertNotIn(creds[0]["credential_id"],json.dumps(data))
            return data

    def test_complete_simulated_live_sequence(self):
        report = self.workflow()
        self.assertEqual(report["summary"]["baseline_gate"], "PASS", report["cases"])
        self.assertEqual(report["summary"]["passed"], len(live.CASES))

    def test_failure_after_issue_revokes_only_disposable(self):
        report = self.workflow(fail_before_revoke=True)
        self.assertEqual(report["summary"]["baseline_gate"], "FAIL")
        self.assertEqual(report["cases"][26]["verdict"],"error")
        self.assertEqual(report["summary"]["skipped"],4)


if __name__ == "__main__":
    unittest.main()

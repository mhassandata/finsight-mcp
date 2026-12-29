"""Offline lifecycle checks with real temporary auth stores and fake audit I/O."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

from finsight.audit import AuditError
from finsight.audit_integration import AuditTrail, AuditUnavailable, DB_TOOLS, METADATA_TOOLS
from finsight.identity import IdentityStore, AuthenticationError
from finsight.rbac import PolicyStore, AuthorizationError, ALL_TOOLS
import finsight.security_session as security
from finsight.audit_integration_check import startup_probe, CheckError


class TestAuditIntegration(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1800000000
        self.store = IdentityStore(Path(temp.name) / "identity.sqlite3", clock=lambda: self.now)
        self.store.initialize()
        self.policy = PolicyStore(Path(temp.name) / "policy.sqlite3")
        self.policy.initialize()
        self.events = []
        self.effects = []
        self.on_write = None
        for p in (
            patch.object(security, "IdentityStore", return_value=self.store),
            patch.object(security, "PolicyStore", return_value=self.policy),
            patch.object(security, "_server_session", None),
            patch("finsight.audit_integration.append_event", side_effect=self.write),
        ):
            p.start()
            self.addCleanup(p.stop)

    def write(self, event):
        if self.on_write:
            self.on_write(event)
        self.events.append(event)
        return event.event_id

    def provision(self, username="demo_analyst", role="financial_analyst"):
        sid = self.store.create_subject(username)
        token = self.store.issue(username)
        self.policy.assign(sid, role)
        return sid, token

    def server(self, username="demo_analyst", role="financial_analyst"):
        sid, issued = self.provision(username, role)
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: issued.token}):
            security.initialize_server_from_environment()
        self.events.clear()
        return sid, issued

    def tool(self, name, action=None):
        def fn():
            self.effects.append("executed")
            if action:
                return action()
            return {"private_value": "never logged"}

        fn.__name__ = name
        return security.authenticated_tool(fn)

    def kinds(self):
        return [(e.event_type, e.outcome, e.reason_code) for e in self.events]

    def test_tool_registry_exact(self):
        self.assertEqual(DB_TOOLS | METADATA_TOOLS, ALL_TOOLS)
        self.assertFalse(DB_TOOLS & METADATA_TOOLS)

    def test_client_auth_success_no_secret(self):
        sid, token = self.provision()
        with patch.object(security, "_read_secret", return_value=token.token):
            session = security.prompt_authenticated_session()
        self.assertEqual(session.require_active().subject_id, sid)
        self.assertEqual(self.kinds(), [("authentication", "success", "none")])
        self.assertEqual(self.events[0].subject_id, sid)
        self.assertEqual(self.events[0].app_role, "financial_analyst")
        self.assertNotIn(token.token, repr(self.events))
        self.assertNotIn("demo_analyst", repr(self.events))

    def test_client_auth_denied_anonymous(self):
        with patch.object(security, "_read_secret", return_value="sensitive-invalid-token"):
            with self.assertRaises(AuthenticationError):
                security.prompt_authenticated_session()
        self.assertEqual(self.kinds(), [("authentication", "denied", "auth_failed")])
        self.assertIsNone(self.events[0].subject_id)
        self.assertIsNone(self.events[0].app_role)
        self.assertNotIn("sensitive-invalid-token", repr(self.events))

    def test_client_audit_failure_denies_valid_identity(self):
        _, token = self.provision()
        self.on_write = lambda e: (_ for _ in ()).throw(AuditError("secret"))
        with patch.object(security, "_read_secret", return_value=token.token):
            with self.assertLogs("finsight.audit_integration", "WARNING") as log:
                with self.assertRaises(AuthenticationError):
                    security.prompt_authenticated_session()
        self.assertNotIn("secret", repr(log.output))

    def test_server_binding_success(self):
        sid, token = self.provision()
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: token.token}):
            security.initialize_server_from_environment()
            self.assertNotIn(security.CREDENTIAL_ENV, os.environ)
        self.assertEqual(self.kinds(), [("session", "success", "none")])
        self.assertEqual(self.events[0].subject_id, sid)

    def test_server_missing_auth_logged(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(AuthenticationError):
            security.initialize_server_from_environment()
        self.assertEqual(self.kinds(), [("session", "denied", "auth_failed")])

    def test_server_audit_outage_prevents_binding(self):
        _, token = self.provision()
        self.on_write = lambda e: (_ for _ in ()).throw(AuditError("secret"))
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: token.token}):
            with self.assertRaises(AuthenticationError):
                security.initialize_server_from_environment()
            self.assertNotIn(security.CREDENTIAL_ENV, os.environ)
        self.assertIsNone(security._server_session)

    def test_revocation_during_session_commit_prevents_binding(self):
        _, token = self.provision()
        self.on_write = lambda e: self.store.revoke(token.credential_id) if e.outcome == "success" else None
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: token.token}), self.assertRaises(AuthenticationError):
            security.initialize_server_from_environment()
        self.assertIsNone(security._server_session)
        self.assertEqual(self.kinds(), [
            ("session", "success", "none"), ("authorization", "denied", "session_invalid")])

    def test_tool_success_correlation_order_and_redaction(self):
        sid, token = self.server()
        observed = []
        def work():
            observed.extend(self.kinds())
            return {"financial_value": "never-log-me"}
        self.assertEqual(self.tool("get_lending_summary", work)(),
                         {"financial_value": "never-log-me"})
        self.assertEqual(observed, [("authorization","success","none"), ("tool_call","started","none")])
        self.assertEqual(self.kinds(), observed + [("tool_call","success","none")])
        self.assertEqual(len({e.correlation_id for e in self.events}), 1)
        self.assertEqual(len({e.event_id for e in self.events}), 3)
        self.assertTrue(all(e.subject_id == sid and e.data_scope == "all_products"
                            and e.tool_name == "get_lending_summary" for e in self.events))
        self.assertNotIn("never-log-me", repr(self.events))
        self.assertNotIn(token.token, repr(self.events))
        self.assertIsNone(self.events[1].duration_ms)
        self.assertGreaterEqual(self.events[2].duration_ms, 0)
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_distinct_invocations_have_distinct_correlation(self):
        self.server()
        tool = self.tool("list_business_metrics")
        tool()
        tool()
        self.assertEqual(len({e.correlation_id for e in self.events}), 2)

    def test_risk_scoped_to_nano(self):
        sid, _ = self.server("demo_risk", "risk_analyst")
        with patch.dict(os.environ, {"FINSIGHT_NANO_SUBJECT_ID": sid}):
            self.tool("get_risk_summary")()
        self.assertTrue(all(e.data_scope == "nano_loan" for e in self.events))

    def test_rbac_denial_never_executes(self):
        sid, _ = self.server("demo_risk", "risk_analyst")
        with patch.dict(os.environ, {"FINSIGHT_NANO_SUBJECT_ID": sid}):
            with self.assertRaises(AuthorizationError):
                self.tool("get_lending_summary")()
        self.assertEqual(self.effects, [])
        self.assertEqual(self.kinds(), [("authorization", "denied", "rbac_denied")])
        self.assertEqual(self.events[0].data_scope, "unresolved")

    def test_entitlement_denial_even_if_role_allows_tool(self):
        self.server("unbound_risk", "risk_analyst")
        with patch.dict(os.environ, {"FINSIGHT_NANO_SUBJECT_ID": "a"*32}):
            with self.assertRaises(AuthorizationError):
                self.tool("get_risk_summary")()
        self.assertEqual(self.effects, [])
        self.assertEqual(self.kinds(), [("authorization", "denied", "scope_denied")])

    def test_metadata_no_db_entitlement_needed(self):
        self.server("auditor_user", "auditor")
        self.tool("get_metric_definition")()
        self.assertTrue(all(e.data_scope == "not_applicable" for e in self.events))

    def test_health_requires_existing_db_entitlement(self):
        self.server("auditor_user", "auditor")
        with self.assertRaises(AuthorizationError):
            self.tool("get_server_status")()
        self.assertEqual(self.kinds(), [("authorization", "denied", "scope_denied")])

    def test_uninitialized_tool_denies_and_audits(self):
        with self.assertRaises(AuthenticationError):
            self.tool("get_risk_summary")()
        self.assertEqual(self.effects, [])
        self.assertEqual(self.kinds(), [("authorization", "denied", "session_invalid")])
        self.assertIsNone(self.events[0].subject_id)

    def test_unregistered_name_cannot_inject_log_content(self):
        self.server()
        with self.assertRaises(AuthorizationError):
            self.tool("secret-token-in-tool-name")()
        self.assertEqual(self.events[0].tool_name, "unknown_tool")
        self.assertNotIn("secret-token-in-tool-name", repr(self.events))

    def test_audit_failure_before_authorization_never_executes(self):
        self.server()
        self.on_write = lambda e: (_ for _ in ()).throw(AuditError("secret"))
        with self.assertRaises(AuditUnavailable):
            self.tool("get_lending_summary")()
        self.assertEqual(self.effects, [])

    def test_audit_failure_at_start_never_executes(self):
        self.server()
        def fail_on_start(e):
            if e.outcome == "started":
                raise AuditError("secret")
        self.on_write = fail_on_start
        with self.assertRaises(AuditUnavailable):
            self.tool("get_lending_summary")()
        self.assertEqual(self.effects, [])
        self.assertEqual(self.kinds(), [("authorization","success","none")])

    def test_audit_failure_at_terminal_suppresses_financial_result(self):
        self.server()
        def fail_at_end(e):
            if e.event_type == "tool_call" and e.outcome == "success":
                raise AuditError("secret")
        self.on_write = fail_at_end
        with self.assertRaises(AuditUnavailable):
            self.tool("get_lending_summary")()
        self.assertEqual(self.effects, ["executed"])
        self.assertEqual(self.kinds(), [("authorization","success","none"), ("tool_call","started","none")])
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_audit_failure_on_denial_never_grants_access(self):
        self.server("demo_risk","risk_analyst")
        self.on_write = lambda e: (_ for _ in ()).throw(AuditError("secret"))
        with self.assertRaises(AuditUnavailable):
            self.tool("get_lending_summary")()
        self.assertEqual(self.effects, [])

    def test_revocation_during_started_write_prevents_execution(self):
        _, token = self.server()
        self.on_write = lambda e: self.store.revoke(token.credential_id) if e.outcome == "started" else None
        with self.assertRaises(AuthenticationError):
            self.tool("get_lending_summary")()
        self.assertEqual(self.effects, [])
        self.assertEqual(self.kinds()[-1], ("tool_call","denied","session_invalid"))

    def test_revocation_during_tool_suppresses_result(self):
        _, token = self.server()
        with self.assertRaises(AuthenticationError):
            self.tool("get_lending_summary", lambda: self.store.revoke(token.credential_id))()
        self.assertEqual(self.kinds()[-1], ("tool_call","denied","session_invalid"))

    def test_revocation_during_terminal_write_suppresses_release(self):
        _, token = self.server()
        def revoke(e):
            if e.event_type == "tool_call" and e.outcome == "success":
                self.store.revoke(token.credential_id)
        self.on_write = revoke
        with self.assertRaises(AuthenticationError):
            self.tool("get_lending_summary")()
        self.assertEqual(self.kinds()[-2:], [
            ("tool_call","success","none"), ("authorization","denied","session_invalid")])
        self.assertEqual(len({e.correlation_id for e in self.events}), 1)

    def test_generic_execution_error_sanitized_in_event(self):
        self.server()
        def work():
            raise RuntimeError("password=do-not-log")
        with self.assertRaises(RuntimeError):
            self.tool("get_risk_summary", work)()
        self.assertEqual(self.kinds()[-1], ("tool_call","error","tool_failed"))
        self.assertNotIn("do-not-log", repr(self.events))

    def test_connection_scope_denied_in_body_is_logged(self):
        self.server()
        def work():
            raise AuthorizationError("Access denied.")
        with self.assertRaises(AuthorizationError):
            self.tool("get_risk_summary", work)()
        self.assertEqual(self.kinds()[-1], ("tool_call","denied","scope_denied"))

    def test_business_missing_data_is_completed_not_fabricated(self):
        self.server()
        result = {"status": "data_unavailable"}
        self.assertEqual(self.tool("get_historical_portfolio", lambda: result)(), result)
        self.assertEqual(self.kinds()[-1], ("tool_call","success","none"))

    def test_audit_acknowledgement_mismatch_denied(self):
        with patch("finsight.audit_integration.append_event", return_value=None):
            with self.assertRaises(AuditUnavailable):
                AuditTrail().record("session", "success")

    def test_stdio_audit_secret_does_not_enter_args_or_identity_metadata(self):
        self.server()
        session = security._server_session
        with patch.dict(os.environ, {"DB_AUDIT_PASSWORD": "writer-secret", "OPENAI_API_KEY": "api-secret"}):
            params = session.stdio_params(Path("."))
        self.assertEqual(params["env"]["DB_AUDIT_PASSWORD"], "writer-secret")
        self.assertNotIn("OPENAI_API_KEY", params["env"])
        self.assertNotIn("writer-secret", repr(params["args"]))
        self.assertNotIn("writer-secret", repr(session.public_metadata()))


    def test_live_probe_missing_credential_uses_child_only(self):
        self.server()
        session = security._server_session
        result = Mock(returncode=1, stdout="", stderr="Authentication failed.")
        with patch.dict(os.environ, {"DB_AUDIT_PASSWORD":"private-writer",
                                    "OPENAI_API_KEY":"private-api"}):
            with patch("finsight.audit_integration_check.subprocess.run", return_value=result) as run:
                startup_probe(session, Path("."), missing=True)
                env = run.call_args.kwargs["env"]
                self.assertNotIn(security.CREDENTIAL_ENV, env)
                self.assertNotIn("OPENAI_API_KEY", env)
                self.assertEqual(env["DB_AUDIT_PASSWORD"], "private-writer")
                self.assertEqual(os.environ["DB_AUDIT_PASSWORD"], "private-writer")

    def test_live_probe_outage_requires_explicit_audit_diagnostic(self):
        self.server()
        session = security._server_session
        result = Mock(returncode=1, stdout="",
                      stderr="Required audit logging unavailable.\nAuthentication failed.")
        with patch.dict(os.environ, {"DB_AUDIT_PASSWORD":"private-writer"}):
            with patch("finsight.audit_integration_check.subprocess.run", return_value=result) as run:
                startup_probe(session, Path("."), outage=True)
                args = run.call_args.args[0]
                env = run.call_args.kwargs["env"]
                self.assertEqual(env["DB_AUDIT_PASSWORD"], "")
                self.assertTrue(env[security.CREDENTIAL_ENV].startswith("fs1_"))
                self.assertNotIn(env[security.CREDENTIAL_ENV], repr(args))
                self.assertEqual(os.environ["DB_AUDIT_PASSWORD"], "private-writer")

    def test_live_probe_rejects_wrong_diagnostic_or_protocol_output(self):
        self.server()
        session = security._server_session
        for result in (
            Mock(returncode=1, stdout="protocol content", stderr="Authentication failed."),
            Mock(returncode=1, stdout="", stderr="Authentication failed."),
            Mock(returncode=0, stdout="", stderr="Required audit logging unavailable.\nAuthentication failed."),
        ):
            with self.subTest(returncode=result.returncode, stdout=bool(result.stdout)):
                with patch("finsight.audit_integration_check.subprocess.run", return_value=result):
                    with self.assertRaises(CheckError):
                        startup_probe(session, Path("."), outage=True)


if __name__ == "__main__":
    unittest.main()

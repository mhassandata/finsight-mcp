"""Identity enforcement tests; only temporary credential stores and fake tools."""
import ast
from contextlib import redirect_stderr
import inspect
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from finsight.identity import AuthenticationError, IdentityStore
import finsight.security_session as security
from finsight.rbac import PolicyStore

class TestSecuritySession(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1800000000
        self.store = IdentityStore(Path(tmp.name)/"security.sqlite3", clock=lambda: self.now)
        self.store.initialize()
        self.subject = self.store.create_subject("demo_analyst")
        self.issued = self.store.issue("demo_analyst", 3600)
        self.policy = PolicyStore(Path(tmp.name)/"authorization.sqlite3")
        self.policy.initialize()
        self.policy.assign(self.subject, "financial_analyst")
        policy_patch = patch.object(security, "PolicyStore", return_value=self.policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)
        p = patch.object(security, "_server_session", None)
        p.start()
        self.addCleanup(p.stop)
        # Unit tests use temporary stores and the real audit event contract,
        # but no shared PostgreSQL writer. Live persistence has its own check.
        audit_patch = patch("finsight.audit_integration.append_event",
                            side_effect=lambda event: event.event_id)
        audit_patch.start()
        self.addCleanup(audit_patch.stop)

    def session(self):
        return security.AuthenticatedSession(self.issued.token, self.store)

    def initialize(self):
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: self.issued.token}), \
             patch.object(security, "IdentityStore", return_value=self.store):
            security.initialize_server_from_environment()
            self.assertNotIn(security.CREDENTIAL_ENV, os.environ)

    def test_active_session_pins_subject(self):
        p = self.session().require_active()
        self.assertEqual(p.subject_id, self.subject)
        self.assertEqual(p.username, "demo_analyst")

    def test_invalid_token_denied_at_construction(self):
        with self.assertRaises(AuthenticationError):
            security.AuthenticatedSession("invalid", self.store)

    def test_expiry_after_start_is_terminal(self):
        s = self.session()
        self.now += 3600
        with self.assertRaises(AuthenticationError):
            s.require_active()
        self.now -= 3600
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_revocation_after_start(self):
        s = self.session()
        self.store.revoke(self.issued.credential_id)
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_disable_after_start(self):
        s = self.session()
        self.store.disable_subject("demo_analyst")
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_missing_store_after_start(self):
        s = self.session()
        self.store.path.unlink()
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_stdio_token_only_in_child_environment_not_argv(self):
        s = self.session()
        with patch.dict(os.environ, {"OPENAI_API_KEY":"dummy-should-not-propagate"}):
            params = s.stdio_params(Path("."))
        self.assertEqual(params["env"][security.CREDENTIAL_ENV], self.issued.token)
        self.assertEqual(params["args"], ["-m","finsight.server"])
        self.assertNotIn("OPENAI_API_KEY", params["env"])
        self.assertNotIn(self.issued.token, " ".join(params["args"]))
        self.assertNotIn(self.issued.token, repr(s))

    def test_no_bearer_in_client_prompt_metadata(self):
        with patch.object(security, "_read_secret", return_value=self.issued.token), \
             patch.object(security, "IdentityStore", return_value=self.store):
            p = security.prompt_authenticated_session().require_active()
        self.assertNotIn(self.issued.token, repr(p.public_metadata()))

    def test_environment_consumed_and_server_pinned(self):
        self.initialize()
        self.assertEqual(security.require_server_principal().subject_id, self.subject)

    def test_server_missing_credential(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(AuthenticationError):
                security.initialize_server_from_environment()
        with self.assertRaises(AuthenticationError):
            security.require_server_principal()

    def test_server_invalid_credential_consumed(self):
        with patch.dict(os.environ, {security.CREDENTIAL_ENV:"bad"}):
            with self.assertRaises(AuthenticationError):
                security.initialize_server_from_environment()
            self.assertNotIn(security.CREDENTIAL_ENV, os.environ)

    def test_no_rebind_existing_server(self):
        self.initialize()
        other = self.store.create_subject("other_user")
        token = self.store.issue("other_user")
        with patch.dict(os.environ, {security.CREDENTIAL_ENV:token.token}):
            with self.assertRaises(AuthenticationError):
                security.initialize_server_from_environment()
        self.assertNotEqual(security.require_server_principal().subject_id, other)

    def test_uninitialized_tool_never_executes(self):
        effects = []
        @security.authenticated_tool
        def get_lending_summary():
            effects.append("executed")
        with self.assertRaises(AuthenticationError):
            get_lending_summary()
        self.assertEqual(effects, [])

    def test_tool_identity_in_context_and_no_leak(self):
        self.initialize()
        @security.authenticated_tool
        def get_lending_summary(metric: str) -> dict:
            """Demo doc."""
            return {"subject":security.current_principal().subject_id,"metric":metric}
        self.assertEqual(get_lending_summary("glp"), {"subject":self.subject,"metric":"glp"})
        self.assertEqual(str(inspect.signature(get_lending_summary)), "(metric: str) -> dict")
        self.assertEqual(get_lending_summary.__doc__, "Demo doc.")
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_context_cleared_on_tool_exception(self):
        self.initialize()
        @security.authenticated_tool
        def get_lending_summary():
            self.assertEqual(security.current_principal().subject_id, self.subject)
            raise ValueError("test")
        with self.assertRaises(ValueError):
            get_lending_summary()
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_tool_revoked_before_execution(self):
        self.initialize()
        self.store.revoke(self.issued.credential_id)
        effects = []
        @security.authenticated_tool
        def get_lending_summary():
            effects.append("executed")
        with self.assertRaises(AuthenticationError):
            get_lending_summary()
        self.assertEqual(effects, [])

    def test_result_discarded_if_revoked_during_tool(self):
        self.initialize()
        @security.authenticated_tool
        def get_lending_summary():
            self.store.revoke(self.issued.credential_id)
            return {"private":"not returned"}
        with self.assertRaises(AuthenticationError):
            get_lending_summary()
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_result_discarded_if_expired_during_tool(self):
        self.initialize()
        @security.authenticated_tool
        def get_lending_summary():
            self.now += 3600
            return {"private":"not returned"}
        with self.assertRaises(AuthenticationError):
            get_lending_summary()

    def test_cannot_pass_identity_as_tool_argument(self):
        self.initialize()
        @security.authenticated_tool
        def get_lending_summary(term):
            return security.current_principal().username
        self.assertEqual(get_lending_summary("pretend admin"), "demo_analyst")
        with self.assertRaises(TypeError):
            get_lending_summary("glp", username="admin")

    def test_all_registered_mcp_tools_have_guard(self):
        source = Path(security.__file__).with_name("server.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        names = set()
        for function in (node for node in tree.body if isinstance(node, ast.FunctionDef)):
            decorators = function.decorator_list
            if any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                   and isinstance(d.func.value, ast.Name) and d.func.value.id=="mcp"
                   and d.func.attr=="tool" for d in decorators):
                self.assertIsInstance(decorators[-1], ast.Name)
                self.assertEqual(decorators[-1].id, "authenticated_tool")
                self.assertNotIn("identity", [a.arg for a in function.args.args])
                names.add(function.name)
        self.assertEqual(names, {"get_server_status","get_lending_summary","get_portfolio_summary",
            "get_risk_summary","list_business_metrics","get_metric_definition",
            "resolve_business_term","get_data_coverage","resolve_reporting_period",
            "get_period_financial_summary","get_historical_portfolio","get_monthly_trends"})

    def test_real_server_entrypoint_denies_unauthenticated_before_sdk_import(self):
        env = dict(os.environ)
        env.pop(security.CREDENTIAL_ENV, None)
        env["DB_AUDIT_PASSWORD"] = ""  # offline, prove failure still denies startup
        # Use actual installed module, not synthetic financial calls.
        p = subprocess.run([sys.executable,"-m","finsight.server"], env=env,
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")
        self.assertEqual(p.stderr.strip().splitlines()[-1],"Authentication failed.")
        self.assertIn("Required audit logging unavailable.", p.stderr)

    def test_real_server_entrypoint_denies_invalid_credential(self):
        env = dict(os.environ)
        env[security.CREDENTIAL_ENV] = "invalid-test-credential"
        env["DB_AUDIT_PASSWORD"] = ""
        p = subprocess.run([sys.executable,"-m","finsight.server"], env=env,
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")
        self.assertEqual(p.stderr.strip().splitlines()[-1],"Authentication failed.")
        self.assertIn("Required audit logging unavailable.", p.stderr)
        self.assertNotIn("invalid-test-credential", p.stderr)

    def test_revoked_session_cannot_spawn_subprocess(self):
        s = self.session()
        self.store.revoke(self.issued.credential_id)
        with self.assertRaises(AuthenticationError):
            s.stdio_params(Path("."))


if __name__ == "__main__":
    unittest.main()

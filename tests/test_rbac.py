from dataclasses import FrozenInstanceError
import asyncio
import contextlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sqlite3
import unittest
from unittest.mock import patch

from finsight.identity import AuthenticationError, IdentityStore
from finsight.rbac import (
    ALL_TOOLS, COMMON, ROLE_TOOLS, AuthorizationError, PolicyStore,
    PolicyStoreError, main,
)
import finsight.security_session as security

class TestRBAC(unittest.TestCase):
    def setUp(self):
        # CLI mutations now require an audited write; tests use real temporary
        # SQLite stores with fake PostgreSQL persistence.
        audit_patch = patch("finsight.admin_audit.append_admin_event", side_effect=lambda event: event.event_id)
        audit_patch.start()
        self.addCleanup(audit_patch.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.identity = IdentityStore(root/"identity.sqlite3")
        self.identity.initialize()
        self.sid = self.identity.create_subject("demo_analyst")
        self.issued = self.identity.issue("demo_analyst")
        self.policy = PolicyStore(root/"authorization.sqlite3")
        self.policy.initialize()
        for p in (patch.object(security,"PolicyStore",return_value=self.policy),
                  patch.object(security,"_server_session",None),
                  patch("finsight.audit_integration.append_event",
                        side_effect=lambda event: event.event_id)):
            p.start()
            self.addCleanup(p.stop)

    def session(self, role=None):
        if role is not None:
            self.policy.assign(self.sid, role)
        return security.AuthenticatedSession(self.issued.token,self.identity)

    def server(self,role):
        session=self.session(role)
        security._server_session=session
        return session

    def test_new_subject_default_denied(self):
        with self.assertRaises(AuthorizationError):
            self.policy.lookup(self.sid)
        with self.assertRaises(AuthenticationError):
            self.session()

    def test_role_matrix_exact_counts(self):
        self.assertEqual(len(ALL_TOOLS),12)
        self.assertEqual({k:len(v) for k,v in ROLE_TOOLS.items()},
            {"financial_analyst":12,"lending_analyst":7,"portfolio_analyst":6,"risk_analyst":6,"auditor":5})
        self.assertTrue(all(v<=ALL_TOOLS for v in ROLE_TOOLS.values()))

    def test_financial_analyst_all_known_tools_only(self):
        session=self.session("financial_analyst")
        for tool in ALL_TOOLS:
            self.assertEqual(session.require_access(tool).subject_id,self.sid)
        with self.assertRaises(AuthorizationError):
            session.require_access("execute_sql")

    def test_every_restricted_role_has_explicit_allowlist(self):
        for role,allowed in ROLE_TOOLS.items():
            with self.subTest(role=role):
                session=self.session(role)
                for tool in ALL_TOOLS:
                    if tool in allowed:
                        session.require_access(tool)
                    else:
                        with self.assertRaises(AuthorizationError):
                            session.require_access(tool)

    def test_bundled_historical_and_trends_denied_for_restricted_roles(self):
        for role in ROLE_TOOLS.keys()-{"financial_analyst"}:
            a=self.policy.assign(self.sid,role)
            for tool in ("get_historical_portfolio","get_monthly_trends","get_data_coverage"):
                with self.assertRaises(AuthorizationError):
                    a.require_tool(tool)

    def test_role_bound_by_subject_not_username_or_token_text(self):
        self.policy.assign(self.sid,"risk_analyst")
        other=self.identity.create_subject("other_analyst")
        token=self.identity.issue("other_analyst")
        self.policy.assign(other,"financial_analyst")
        with self.assertRaises(AuthorizationError):
            self.session().require_access("get_lending_summary")
        security.AuthenticatedSession(token.token,self.identity).require_access("get_lending_summary")

    def test_role_assignment_immutable(self):
        a=self.policy.assign(self.sid,"risk_analyst")
        with self.assertRaises(FrozenInstanceError):
            a.role="financial_analyst"

    def test_unknown_role_rejected(self):
        for role in ("admin","",None,"financial_analyst' OR 1=1"):
            with self.assertRaises(PolicyStoreError):
                self.policy.assign(self.sid,role)

    def test_role_change_invalidates_session_even_same_role(self):
        for replacement in ("risk_analyst","financial_analyst"):
            s=self.session("financial_analyst")
            self.policy.assign(self.sid,replacement)
            with self.assertRaises(AuthenticationError):
                s.require_active()

    def test_role_removal_invalidates_session_permanently(self):
        s=self.session("risk_analyst")
        self.assertTrue(self.policy.unassign(self.sid))
        with self.assertRaises(AuthenticationError):
            s.require_active()
        self.policy.assign(self.sid,"risk_analyst")
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_policy_outage_invalidates_session(self):
        s=self.session("financial_analyst")
        self.policy.path.unlink()
        with self.assertRaises(AuthenticationError):
            s.require_active()

    def test_malformed_assignment_denied(self):
        self.policy.assign(self.sid,"risk_analyst")
        with contextlib.closing(sqlite3.connect(self.policy.path)) as c,c:
            c.execute("UPDATE role_assignments SET role='superuser' WHERE subject_id=?",(self.sid,))
        with self.assertRaises(AuthorizationError):
            self.policy.lookup(self.sid)

    def test_policy_initialize_does_not_overwrite(self):
        self.policy.assign(self.sid,"risk_analyst")
        with self.assertRaises(PolicyStoreError):
            self.policy.initialize()
        self.assertEqual(self.policy.lookup(self.sid).role,"risk_analyst")

    def test_missing_store_lookup_does_not_create(self):
        missing=PolicyStore(self.policy.path.with_name("missing.sqlite3"))
        with self.assertRaises(AuthorizationError):
            missing.lookup(self.sid)
        self.assertFalse(missing.path.exists())

    def test_server_authorizes_before_query(self):
        self.server("risk_analyst")
        called=[]
        @security.authenticated_tool
        def get_lending_summary():
            called.append("query")
        with self.assertRaisesRegex(AuthorizationError,"Access denied"):
            get_lending_summary()
        self.assertEqual(called,[])
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_server_permits_risk_tool_and_context(self):
        # DB tools now also preflight the existing Nano entitlement.
        sid = self.identity.create_subject("demo_risk")
        issued = self.identity.issue("demo_risk")
        self.policy.assign(sid, "risk_analyst")
        security._server_session = security.AuthenticatedSession(issued.token, self.identity)
        @security.authenticated_tool
        def get_risk_summary():
            return security.current_principal().subject_id
        with patch.dict(os.environ, {"FINSIGHT_NANO_SUBJECT_ID": sid}):
            self.assertEqual(get_risk_summary(), sid)
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_server_discards_result_if_role_changed_during_call(self):
        self.server("financial_analyst")
        @security.authenticated_tool
        def get_historical_portfolio():
            self.policy.assign(self.sid,"risk_analyst")
            return {"should_not_escape":42}
        with self.assertRaises(AuthenticationError):
            get_historical_portfolio()

    def test_client_discovery_is_filtered(self):
        session=self.session("risk_analyst")
        class Fake:
            async def list_tools(self,*args,**kwargs):
                return [SimpleNamespace(name=n) for n in ALL_TOOLS|{"evil"}]
        impl=security.authorized_server_class(Fake,session)()
        actual={tool.name for tool in asyncio.run(impl.list_tools())}
        self.assertEqual(actual,ROLE_TOOLS["risk_analyst"])

    def test_role_change_during_client_discovery_denied(self):
        session=self.session("financial_analyst")
        policy=self.policy
        sid=self.sid
        class Fake:
            async def list_tools(self):
                policy.assign(sid,"risk_analyst")
                return [SimpleNamespace(name="get_lending_summary")]
        with self.assertRaises(AuthenticationError):
            asyncio.run(security.authorized_server_class(Fake,session)().list_tools())

    def test_local_whoami_contains_role_notcredential(self):
        result=self.session("auditor").public_metadata()
        self.assertEqual(result["role"],"auditor")
        self.assertEqual(set(result["authorized_tools"]),COMMON)
        self.assertNotIn(self.issued.token,repr(result))

    def test_cli_assign_registered_subject(self):
        with patch("finsight.rbac.IdentityStore",return_value=self.identity), \
             patch("finsight.rbac.PolicyStore",return_value=self.policy), contextlib.redirect_stdout(io.StringIO()):
            result=main(["assign","--username","demo_analyst","--role","risk_analyst"])
        self.assertEqual(result,0)
        self.assertEqual(self.policy.lookup(self.sid).role,"risk_analyst")

    def test_cli_reject_disabled_subject(self):
        self.identity.disable_subject("demo_analyst")
        with patch("finsight.rbac.IdentityStore",return_value=self.identity), \
             patch("finsight.rbac.PolicyStore",return_value=self.policy), contextlib.redirect_stderr(io.StringIO()):
            result=main(["assign","--username","demo_analyst","--role","risk_analyst"])
        self.assertEqual(result,1)

    def test_store_failure_not_create_or_default_grant(self):
        a=self.policy
        a.path.unlink()
        with self.assertRaises(AuthenticationError):
            self.session()
        self.assertFalse(a.path.exists())

    def test_policy_lookups_do_not_mutate_store(self):
        assignment=self.policy.assign(self.sid,"risk_analyst")
        before=self.policy.path.read_bytes()
        self.assertEqual(self.policy.lookup(self.sid),assignment)
        self.assertEqual(self.policy.path.read_bytes(),before)

if __name__=="__main__":
    unittest.main()

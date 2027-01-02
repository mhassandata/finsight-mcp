"""Phase 11.3: dashboard role/lifecycle gates with controlled local clocks.

The integration class uses real temporary SQLite identity and policy stores,
real ApplicationSession and the authenticated login path; only MCP transport,
audit persistence and model entry are replaced. No live DB or paid API.
"""
from contextlib import asynccontextmanager
from dataclasses import asdict
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from finsight import application_service as service
from finsight import security_session as security
from finsight.dashboard_policy import policy_for
from finsight.dashboard_state import (
    DashboardController, ACTION_DENIED, IDLE_ENDED, IDLE_TIMEOUT_SECONDS,
    LIFETIME_ENDED, MAX_SESSION_SECONDS, LOGIN_COOLDOWN, LOGIN_FAILED,
    LOGIN_FAILURE_LIMIT, LOGIN_COOLDOWN_SECONDS, LOGIN_FAILURE_WINDOW_SECONDS,
    SESSION_ENDED,
)
from finsight.identity import IdentityStore
from finsight.rbac import PolicyStore
from test_application_service import FakeTransport, QUESTION, INSTRUCTIONS
from test_dashboard_state import FakeApplication


class TestDashboardPolicy(TestCase):
    def test_only_verified_role_scope_pairs_are_accepted(self):
        for role, scope in (("financial_analyst", "nano_loan"),
                            ("risk_analyst", "all_products"),
                            ("auditor", "all_products"),
                            (None, "nano_loan"),
                            ("risk_analyst", {"product": 1})):
            with self.subTest(role=role, scope=scope):
                with self.assertRaises(ValueError):
                    policy_for(role, scope)

    def test_each_role_has_only_its_own_workspace_and_example_ids(self):
        full = policy_for("financial_analyst", "all_products")
        nano = policy_for("risk_analyst", "nano_loan")
        self.assertTrue(full.allows_page("Portfolio conversation"))
        self.assertTrue(nano.allows_page("Nano risk conversation"))
        self.assertFalse(full.allows_page("Nano risk conversation"))
        self.assertFalse(nano.allows_page("Portfolio conversation"))
        self.assertTrue(full.allows_page("Session overview"))
        self.assertTrue(nano.allows_page("Session overview"))
        self.assertFalse({e.example_id for e in full.examples} &
                         {e.example_id for e in nano.examples})
        self.assertIsNone(nano.resolve_example("full_historical_glp", context_state="verified"))
        self.assertIsNone(full.resolve_example("nano_par30", context_state="verified"))

    def test_followup_requires_verified_context_and_id_is_exact(self):
        full = policy_for("financial_analyst", "all_products")
        for state in ("empty", "unavailable", "clarification_pending", "unverified", "error"):
            self.assertIsNone(full.resolve_example("full_par30_followup", context_state=state))
        self.assertIsNotNone(full.resolve_example("full_par30_followup", context_state="verified"))
        self.assertIsNone(full.resolve_example("What is our latest available GLP?", context_state="verified"))
        self.assertIsNone(full.resolve_example({"id": "full_latest_glp"}, context_state="verified"))

    def test_policy_is_immutable(self):
        policy = policy_for("financial_analyst", "all_products")
        with self.assertRaises((AttributeError, TypeError)):
            policy.scope = "nano_loan"
        with self.assertRaises((AttributeError, TypeError)):
            policy.examples[0].question = "other"


class TestDashboardLifecycle(TestCase):
    def setUp(self):
        self.now = 1000.0
        self.c = DashboardController(clock=lambda: self.now)
        self.app = FakeApplication()

    def connect(self):
        with patch("finsight.dashboard_state.login", return_value=self.app) as login:
            self.assertTrue(self.c.sign_in("synthetic credential"))
        login.assert_called_once_with("synthetic credential", allow_paid=False)

    def test_heartbeat_and_render_are_not_activity(self):
        self.connect()
        self.assertTrue(self.c.submit("GLP"))
        for _ in range(3):
            self.now += 200
            self.assertIsNotNone(self.c.snapshot())
        self.now += 300
        self.assertIsNone(self.c.snapshot())
        self.assertTrue(self.app.closed)
        self.assertEqual(self.c.notice, IDLE_ENDED)
        self.assertEqual(self.app.health_calls, 1)
        self.assertEqual(self.app.submit_calls, ["GLP"])

    def test_expired_idle_submit_never_calls_service(self):
        self.connect()
        self.now += IDLE_TIMEOUT_SECONDS
        self.assertFalse(self.c.submit("GLP"))
        self.assertEqual(self.app.submit_calls, [])
        self.assertTrue(self.app.closed)
        self.assertEqual(self.c.notice, IDLE_ENDED)

    def test_idle_expiry_precedes_refresh_and_reset(self):
        for action in ("refresh_health", "clear_conversation"):
            with self.subTest(action=action):
                self.c = DashboardController(clock=lambda: self.now)
                self.app = FakeApplication()
                self.connect()
                self.now += IDLE_TIMEOUT_SECONDS
                self.assertFalse(getattr(self.c, action)())
                self.assertEqual(self.app.health_calls, 1)
                self.assertEqual(self.app.reset_calls, 0)
                self.assertIsNone(self.c.snapshot())

    def test_accepted_navigation_extends_idle_not_health(self):
        self.connect()
        self.now += IDLE_TIMEOUT_SECONDS - 1
        self.assertTrue(self.c.select_workspace("Session overview"))
        self.now += IDLE_TIMEOUT_SECONDS - 1
        self.assertIsNotNone(self.c.snapshot())
        self.assertEqual(self.app.health_calls, 1)
        self.now += 1
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, IDLE_ENDED)

    def test_denied_navigation_does_not_extend_idle(self):
        self.connect()
        self.now += IDLE_TIMEOUT_SECONDS - 1
        self.assertFalse(self.c.select_workspace("Nano risk conversation"))
        self.assertEqual(self.c.notice, ACTION_DENIED)
        self.now += 1
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, IDLE_ENDED)

    def test_absolute_timeout_beats_continued_activity(self):
        self.connect()
        # Advance up to the hard cap while performing valid user actions.
        started = self.now
        while self.now < started + MAX_SESSION_SECONDS - 1:
            self.now = min(self.now + 600, started + MAX_SESSION_SECONDS - 1)
            self.assertTrue(self.c.select_workspace("Session overview"))
        self.now += 1
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, LIFETIME_ENDED)

    def test_expiry_during_long_turn_discards_response(self):
        self.connect()
        original = self.app.submit
        async def long_turn(text):
            result = await original(text)
            self.now += IDLE_TIMEOUT_SECONDS
            return result
        self.app.submit = long_turn
        self.assertFalse(self.c.submit("GLP"))
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, IDLE_ENDED)
        self.assertTrue(self.app.closed)

    def test_nonmonotonic_clock_closes_and_no_release(self):
        self.connect()
        self.now -= 1
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, SESSION_ENDED)

    def test_example_cross_role_is_denied_without_turn(self):
        self.app = FakeApplication("risk_analyst")
        self.connect()
        self.assertFalse(self.c.submit_example("full_historical_glp"))
        self.assertFalse(self.c.submit_example("What is our GLP?"))
        self.assertEqual(self.app.submit_calls, [])
        self.assertEqual(self.c.notice, ACTION_DENIED)
        self.assertTrue(self.c.submit_example("nano_glp"))
        self.assertEqual(self.app.submit_calls, ["What is our GLP?"])

    def test_example_requires_current_verified_context(self):
        self.connect()
        self.assertFalse(self.c.submit_example("full_par30_followup"))
        self.assertEqual(self.app.submit_calls, [])
        self.assertTrue(self.c.submit_example("full_historical_glp"))
        self.assertTrue(self.c.submit_example("full_par30_followup"))
        self.assertEqual(self.app.submit_calls, ["What was our GLP in October 2026?", "And what about PAR30?"])

    def test_stale_widget_after_signout_never_executes(self):
        self.connect()
        self.assertTrue(self.c.sign_out())
        self.assertFalse(self.c.submit_example("full_latest_glp"))
        self.assertFalse(self.c.submit("GLP"))
        self.assertFalse(self.c.select_workspace("Session overview"))
        self.assertEqual(self.app.submit_calls, [])
        self.assertIsNone(self.c.snapshot())

    def test_login_cooldown_rejects_sixth_without_authentication(self):
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("private error")) as login:
            for _ in range(LOGIN_FAILURE_LIMIT):
                self.assertFalse(self.c.sign_in("not valid"))
            self.assertEqual(self.c.notice, LOGIN_COOLDOWN)
            self.assertFalse(self.c.sign_in("still not valid"))
            self.assertEqual(login.call_count, LOGIN_FAILURE_LIMIT)
        self.now += LOGIN_COOLDOWN_SECONDS
        self.connect()
        self.assertEqual(self.c.notice, "")

    def test_login_failures_age_out(self):
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("private error")) as login:
            for _ in range(LOGIN_FAILURE_LIMIT - 1):
                self.assertFalse(self.c.sign_in("bad"))
            self.now += LOGIN_FAILURE_WINDOW_SECONDS
            self.assertFalse(self.c.sign_in("bad"))
            self.assertEqual(self.c.notice, LOGIN_FAILED)
            self.assertEqual(login.call_count, LOGIN_FAILURE_LIMIT)
        self.connect()

    def test_success_clears_prior_failure_counter(self):
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("private error")):
            for _ in range(LOGIN_FAILURE_LIMIT - 1):
                self.c.sign_in("bad")
        self.connect()
        self.c.sign_out()
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("private error")):
            self.assertFalse(self.c.sign_in("bad"))
        self.assertEqual(self.c.notice, LOGIN_FAILED)

    def test_cooldown_is_isolated_and_not_an_account_lockout(self):
        other = DashboardController(clock=lambda: self.now)
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("private error")):
            for _ in range(LOGIN_FAILURE_LIMIT):
                self.c.sign_in("bad")
        with patch("finsight.dashboard_state.login", return_value=self.app) as login:
            self.assertTrue(other.sign_in("valid"))
            self.assertFalse(self.c.sign_in("valid"))
        login.assert_called_once_with("valid", allow_paid=False)


class TestRealAuthenticatedDashboard(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wall = 1800000000
        self.store = IdentityStore(Path(tmp.name) / "identity.sqlite3", clock=lambda: self.wall)
        self.store.initialize()
        self.policy = PolicyStore(Path(tmp.name) / "policy.sqlite3")
        self.policy.initialize()
        self.full_subject = self.store.create_subject("demo_analyst")
        self.risk_subject = self.store.create_subject("demo_risk")
        self.policy.assign(self.full_subject, "financial_analyst")
        self.policy.assign(self.risk_subject, "risk_analyst")
        self.full = self.store.issue("demo_analyst", 3600)
        self.risk = self.store.issue("demo_risk", 3600)
        self.backend = FakeTransport()
        self.events = []
        def record(event):
            self.events.append(event)
            return event.event_id

        @asynccontextmanager
        async def open_transport(session, scoped, counter):
            # The application still checks the real AuthenticatedSession and
            # entitlement on every call. Only transport financial payloads
            # are fixture data; no real server or PostgreSQL connection.
            role = session.authorization().role
            async with self.backend.open(SimpleNamespace(role=role), scoped, counter) as transport:
                yield transport

        for p in (
            patch.dict(os.environ, {"FINSIGHT_NANO_SUBJECT_ID": self.risk_subject,
                                    "FINSIGHT_MEMORY_TURNS": "6"}, clear=True),
            patch.object(service, "load_dotenv", return_value=False),
            patch.object(service, "AuthenticatedSession",
                         side_effect=lambda token: security.AuthenticatedSession(token, self.store)),
            patch.object(security, "PolicyStore", return_value=self.policy),
            patch.object(service, "_open_server", open_transport),
            patch.object(service, "_instructions", return_value=INSTRUCTIONS),
            patch("finsight.audit_integration.append_event", side_effect=record),
            patch.object(service, "_run_model", new_callable=AsyncMock),
        ):
            obj = p.start()
            self.addCleanup(p.stop)
            if isinstance(obj, AsyncMock):
                self.model = obj
                obj.side_effect = AssertionError("Paid path must never be used")
        self.addCleanup(self.model.assert_not_awaited)

    def start(self, token):
        controller = DashboardController()
        self.assertTrue(controller.sign_in(token))
        self.addCleanup(controller.sign_out)
        return controller

    def test_actual_identity_rbac_and_scoped_results_isolated(self):
        a, b = self.start(self.full.token), self.start(self.risk.token)
        self.assertTrue(a.submit_example("full_historical_glp"))
        self.assertTrue(a.submit_example("full_par30_followup"))
        self.assertFalse(b.submit_example("full_historical_glp"))
        self.assertTrue(b.submit_example("nano_glp"))
        av, bv = a.snapshot(), b.snapshot()
        self.assertIn("8,300,321.74", av.responses[0].answer)
        self.assertIn("7.97%", av.responses[1].answer)
        self.assertIn("2,022,554.32", bv.responses[0].answer)
        self.assertNotIn("8,300,321.74", repr(bv))
        self.assertEqual(bv.session.memory_turns, 0)
        self.assertGreater(av.session.memory_turns, 0)
        self.assertEqual((av.session.usage.api_requests, bv.session.usage.api_requests), (0, 0))
        blob = json.dumps(asdict(av)) + json.dumps(asdict(bv))
        for secret in (self.full.token, self.risk.token, self.full.credential_id, self.risk.credential_id):
            self.assertNotIn(secret, blob)
        self.assertFalse(any(role == "risk_analyst" and name != "get_server_status" and name != "get_risk_summary"
                             for role, name, _ in self.backend.calls))

    def test_real_expired_credential_before_next_render(self):
        issued = self.store.issue("demo_analyst", 30)
        c = self.start(issued.token)
        self.assertTrue(c.submit(QUESTION))
        opens = self.backend.opens
        self.wall += 30
        self.assertIsNone(c.snapshot())
        self.assertFalse(c.submit(QUESTION))
        self.assertEqual(self.backend.opens, opens)

    def test_real_revocation_isolated_to_credential(self):
        a, b = self.start(self.full.token), self.start(self.risk.token)
        self.assertTrue(a.submit(QUESTION))
        self.assertTrue(self.store.revoke(self.full.credential_id))
        self.assertIsNone(a.snapshot())
        self.assertTrue(b.submit_example("nano_par30"))
        self.assertEqual(b.snapshot().session.role, "risk_analyst")

    def test_same_role_reassignment_invalidates_pinned_revision(self):
        c = self.start(self.full.token)
        self.assertTrue(c.submit(QUESTION))
        self.policy.assign(self.full_subject, "financial_analyst")
        self.assertIsNone(c.snapshot())
        self.assertFalse(c.submit(QUESTION))

    def test_policy_removal_and_disabled_subject_fail_closed(self):
        full = self.start(self.full.token)
        nano = self.start(self.risk.token)
        self.policy.unassign(self.full_subject)
        self.store.disable_subject("demo_risk")
        self.assertIsNone(full.snapshot())
        self.assertIsNone(nano.snapshot())

    def test_revocation_during_tool_discards_financial_result(self):
        c = self.start(self.full.token)
        async def revoke_on_data(session, scoped, name, args):
            if name == "get_portfolio_summary":
                self.store.revoke(self.full.credential_id)
            return None
        self.backend.override = revoke_on_data
        self.assertFalse(c.submit(QUESTION))
        self.assertIsNone(c.snapshot())

    def test_invalid_and_unsupported_role_login_never_opens_transport(self):
        opens = self.backend.opens
        c = DashboardController()
        self.assertFalse(c.sign_in("invalid test credential"))
        auditor = self.store.create_subject("demo_auditor")
        self.policy.assign(auditor, "auditor")
        issued = self.store.issue("demo_auditor")
        self.assertFalse(c.sign_in(issued.token))
        self.assertEqual(self.backend.opens, opens)
        self.assertIsNone(c.snapshot())
        self.assertTrue(self.events)

    def test_audit_outage_fails_closed_before_dashboard_health(self):
        opens = self.backend.opens
        with patch("finsight.audit_integration.append_event", side_effect=RuntimeError("offline writer")):
            c = DashboardController()
            self.assertFalse(c.sign_in(self.full.token))
        self.assertIsNone(c.snapshot())
        self.assertEqual(self.backend.opens, opens)

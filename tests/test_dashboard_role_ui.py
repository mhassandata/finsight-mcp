"""Streamlit AppTest for role-specific UI and authentication lifecycle.

The runtime is real; the application-service double and clock are controlled.
Browser timer delivery and live database/MCP behavior require local smoke tests.
"""
from unittest import TestCase, skipIf
from unittest.mock import patch

from finsight.dashboard_state import DashboardController, IDLE_TIMEOUT_SECONDS
from test_dashboard_state import FakeApplication
from test_dashboard_ui import AppTest, ROOT, CREDENTIAL, CONTROLLER, button, text_values


@skipIf(AppTest is None, "Install requirements-dashboard.txt")
class TestDashboardRoleUI(TestCase):
    def setUp(self):
        self.now = 100.0

    def start(self):
        controller = DashboardController(clock=lambda: self.now)
        with patch("finsight.dashboard_state.DashboardController", return_value=controller):
            at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=15).run()
        self.assertFalse(at.exception)
        self.assertIs(at.session_state[CONTROLLER], controller)
        return at

    def login(self, at, credential="synthetic-test-credential"):
        at.text_input(key=CREDENTIAL).set_value(credential)
        button(at, "Sign in").click().run()
        self.assertFalse(at.exception)
        return at

    def test_full_analyst_workspace_and_context_example(self):
        app = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=app):
            at = self.login(self.start())
            self.assertEqual(at.radio[0].options, ["Portfolio conversation", "Financial KPIs", "Session overview"])
            self.assertTrue(button(at, "PAR30 follow-up").disabled)
            button(at, "Historical portfolio").click().run()
            self.assertFalse(at.exception)
            self.assertFalse(button(at, "PAR30 follow-up").disabled)
            button(at, "PAR30 follow-up").click().run()
            self.assertFalse(at.exception)
            button(at, "Clear conversation").click().run()
            self.assertTrue(button(at, "PAR30 follow-up").disabled)
        self.assertEqual(app.submit_calls, ["What was our GLP in October 2026?", "And what about PAR30?"])

    def test_nano_workspace_only_shows_nano_examples(self):
        app = FakeApplication("risk_analyst")
        with patch("finsight.dashboard_state.login", return_value=app):
            at = self.login(self.start())
            self.assertEqual(at.radio[0].options, ["Nano risk conversation", "Nano risk KPIs", "Session overview"])
            labels = {b.label for b in at.button}
            self.assertTrue({"Gross loan portfolio", "Portfolio at risk", "Delinquency rate", "Active loans"} <= labels)
            self.assertFalse({"Historical portfolio", "PAR30 follow-up", "Monthly collections", "Risk comparison"} & labels)
            button(at, "Portfolio at risk").click().run()
            self.assertFalse(at.exception)
        self.assertEqual(app.submit_calls, ["What is our PAR30?"])

    def test_idle_rerun_clears_rendered_answer(self):
        app = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=app):
            at = self.login(self.start())
            button(at, "Latest portfolio").click().run()
            self.assertIn(app.next_answer, text_values(at))
            self.now += IDLE_TIMEOUT_SECONDS
            at.run()
        self.assertFalse(at.exception)
        self.assertFalse(at.chat_message)
        self.assertFalse(at.metric)
        self.assertEqual(len(at.text_input), 1)
        self.assertTrue(app.closed)
        self.assertIn("inactivity", at.info[0].value.lower())
        self.assertEqual(len(app.submit_calls), 1)

    def test_navigation_counts_as_activity(self):
        app = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=app):
            at = self.login(self.start())
            self.now += IDLE_TIMEOUT_SECONDS - 10
            at.radio[0].set_value("Session overview").run()
            self.now += 20
            at.run()
        self.assertFalse(at.exception)
        self.assertIn("Processed questions", [m.label for m in at.metric])
        self.assertFalse(app.closed)
        self.assertEqual(app.health_calls, 1)

    def test_login_cooldown_never_reuses_password(self):
        app = FakeApplication()
        with patch("finsight.dashboard_state.login", side_effect=[RuntimeError("private")] * 5 + [app]) as login:
            at = self.start()
            for _ in range(6):
                self.login(at, "invalid-test-credential")
                self.assertEqual(at.text_input(key=CREDENTIAL).value, "")
                self.assertFalse(at.metric)
            self.assertEqual(login.call_count, 5)
            self.now += 61
            self.login(at)
            self.assertEqual(login.call_count, 6)
        self.assertFalse(at.exception)
        self.assertTrue(at.metric)
        self.assertFalse(at.text_input)

    def test_role_change_after_signout_cannot_reuse_previous_answers(self):
        full = FakeApplication()
        nano = FakeApplication("risk_analyst")
        with patch("finsight.dashboard_state.login", side_effect=[full, nano]):
            at = self.login(self.start())
            button(at, "Latest portfolio").click().run()
            self.assertIn(full.next_answer, text_values(at))
            button(at, "Sign out").click().run()
            self.login(at, "another-test-credential")
        self.assertFalse(at.exception)
        self.assertTrue(full.closed)
        self.assertFalse(at.chat_message)
        self.assertNotIn(full.next_answer, text_values(at))
        self.assertEqual(at.radio[0].value, "Nano risk conversation")
        self.assertFalse(nano.submit_calls)

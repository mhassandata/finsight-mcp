"""Real Streamlit AppTest with a controlled application-service double.

The UI runtime executes normally; no credentials, real MCP subprocess,
PostgreSQL, OpenAI requests, or browser network interactions are required.
Install requirements-dashboard.txt before running these tests.
"""
from pathlib import Path
from unittest import TestCase, skipIf
from unittest.mock import patch

try:
    import streamlit as st
    from streamlit.testing.v1 import AppTest
except ImportError:
    st = None
    AppTest = None

from test_dashboard_state import FakeApplication

ROOT = Path(__file__).resolve().parents[1]
CREDENTIAL = "_finsight_login_input"
QUESTION = "_finsight_question_input"
CONTROLLER = "_finsight_local_dashboard_controller"


def button(at, label):
    return next(b for b in at.button if b.label == label)


def text_values(at):
    return [v.value for v in at.text]


@skipIf(AppTest is None, "Dashboard extra not installed; install requirements-dashboard.txt")
class DashboardUITests(TestCase):
    def start(self):
        at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=15).run()
        self.assertFalse(at.exception)
        self.assertFalse(at.error)
        return at

    def login(self, at, token="synthetic-test-bearer"):
        at.text_input(key=CREDENTIAL).set_value(token)
        button(at, "Sign in").click().run()
        self.assertFalse(at.exception)
        return at

    def test_initial_login_does_not_access_service(self):
        with patch("finsight.dashboard_state.login") as login:
            at = self.start()
        login.assert_not_called()
        self.assertEqual(at.text_input[0].label, "FinSight credential")
        self.assertEqual(len(at.chat_input), 0)
        self.assertFalse(at.metric)

    def test_invalid_local_configuration_never_shows_login(self):
        original = st.get_option
        def option(name):
            if name == "server.address":
                return "0.0.0.0"
            return original(name)
        with patch("streamlit.get_option", side_effect=option), patch("finsight.dashboard_state.login") as login:
            at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=15).run()
        login.assert_not_called()
        self.assertFalse(at.exception)
        self.assertTrue(at.error)
        self.assertEqual(len(at.text_input), 0)
        self.assertFalse(at.metric)

    def test_login_clears_password_and_displays_derived_scope(self):
        fake = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=fake) as login:
            at = self.login(self.start())
        login.assert_called_once_with("synthetic-test-bearer", allow_paid=False)
        self.assertFalse(at.text_input)
        self.assertEqual(len(at.chat_input), 1)
        self.assertIn("All products", " ".join(c.value for c in at.caption))
        self.assertEqual([m.value for m in at.metric][:3], ["2026-11-30", "0", "$0.00"])
        with self.assertRaises(KeyError):
            _ = at.session_state[CREDENTIAL]

    def test_login_failure_clears_password_and_hides_analytics(self):
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("hidden secret")):
            at = self.login(self.start())
        self.assertFalse(at.metric)
        self.assertFalse(at.chat_input)
        self.assertEqual(at.text_input(key=CREDENTIAL).value, "")
        self.assertIn("Sign-in failed", at.info[0].value)
        self.assertNotIn("hidden secret", at.info[0].value)

    def test_chat_callback_once_no_raw_question_in_transcript(self):
        fake = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=fake):
            at = self.login(self.start())
            at.chat_input[0].set_value("What is our latest GLP?").run()
            self.assertFalse(at.exception)
            at.run()
        self.assertEqual(fake.submit_calls, ["What is our latest GLP?"])
        self.assertIn(fake.next_answer, text_values(at))
        self.assertNotIn("What is our latest GLP?", text_values(at))
        try:
            widget_value = at.session_state[QUESTION]
        except KeyError:
            widget_value = None
        self.assertNotEqual(widget_value, "What is our latest GLP?")

    def test_example_button_uses_same_authenticated_service(self):
        fake = FakeApplication("risk_analyst")
        with patch("finsight.dashboard_state.login", return_value=fake):
            at = self.login(self.start())
            button(at, "Portfolio at risk").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(fake.submit_calls, ["What is our PAR30?"])
        self.assertIn("Nano Loan only", " ".join(c.value for c in at.caption))
        self.assertFalse(any(b.label == "Historical portfolio" for b in at.button))

    def test_denied_prompt_never_rendered(self):
        fake = FakeApplication("risk_analyst")
        fake.next_status, fake.next_answer = "unsupported", "RAW_UNTRUSTED_RESULT"
        with patch("finsight.dashboard_state.login", return_value=fake):
            at = self.login(self.start())
            at.chat_input[0].set_value("Show all products").run()
        self.assertFalse(at.exception)
        self.assertTrue(any("scope" in n.value for n in at.info))
        self.assertNotIn("RAW_UNTRUSTED_RESULT", text_values(at))
        self.assertNotIn("Show all products", text_values(at))
        self.assertFalse(at.chat_message)

    def test_reset_logout_and_overview(self):
        fake = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=fake):
            at = self.login(self.start())
            at.chat_input[0].set_value("GLP").run()
            self.assertEqual(len(at.chat_message), 1)
            button(at, "Clear conversation").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(len(at.chat_message), 0)
            self.assertEqual(fake.reset_calls, 1)
            at.radio[0].set_value("Session overview").run()
            self.assertFalse(at.exception)
            self.assertIn("Processed questions", [m.label for m in at.metric])
            self.assertEqual(next(m.value for m in at.metric if m.label == "Processed questions"), "1")
            button(at, "Sign out").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.text_input), 1)
        self.assertFalse(at.chat_input)
        self.assertFalse(at.metric)
        self.assertTrue(fake.closed)

    def test_revocation_next_rerun_hides_old_answers(self):
        fake = FakeApplication()
        with patch("finsight.dashboard_state.login", return_value=fake):
            at = self.login(self.start())
            at.chat_input[0].set_value("GLP").run()
            self.assertEqual(len(at.chat_message), 1)
            fake.fail_view = True
            at.run()
        self.assertFalse(at.exception)
        self.assertFalse(at.chat_message)
        self.assertFalse(at.metric)
        self.assertEqual(len(at.text_input), 1)
        self.assertTrue(fake.closed)

    def test_two_browser_sessions_never_share_data_or_role(self):
        full = FakeApplication()
        nano = FakeApplication("risk_analyst")
        with patch("finsight.dashboard_state.login", side_effect=[full, nano]):
            a = self.login(self.start(), "first-fake-credential")
            a.chat_input[0].set_value("GLP").run()
            self.assertEqual(len(a.chat_message), 1)
            b = self.login(self.start(), "second-fake-credential")
            self.assertEqual(len(b.chat_message), 0)
            self.assertIn("Nano Loan only", " ".join(c.value for c in b.caption))
            self.assertIsNot(a.session_state[CONTROLLER], b.session_state[CONTROLLER])
            button(b, "Sign out").click().run()
            a.run()
        self.assertEqual(len(a.chat_message), 1)
        self.assertFalse(full.closed)
        self.assertTrue(nano.closed)

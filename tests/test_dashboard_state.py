"""Dashboard adapter tests: no PostgreSQL, MCP subprocess, or OpenAI."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from finsight.application_service import HealthView, SessionView, TurnView, UsageView
from finsight.dashboard_state import (
    DashboardController, MAX_DISPLAY_TURNS, LOGIN_FAILED, SESSION_ENDED,
)


def make_view(role="financial_analyst", **kwargs):
    scope = "nano_loan" if role == "risk_analyst" else "all_products"
    usage = UsageView(0, 0, 0, 0, 0, 0, "0", "0.25", "0.25", False)
    view = SessionView(role, scope, "synthetic", False, "empty", 0, usage)
    return replace(view, **kwargs)


class FakeApplication:
    def __init__(self, role="financial_analyst"):
        self.current = make_view(role)
        self.closed = False
        self.health_calls = 0
        self.view_calls = 0
        self.submit_calls = []
        self.reset_calls = 0
        self.date = "2026-11-30"
        self.health_status = "healthy"
        self.next_status = "answered"
        self.next_answer = "Gross Loan Portfolio: PKR 9,061,400.93 (as of 2026-11-30). Data source: synthetic."
        self.next_path = "deterministic"
        self.turn_tokens = 0
        self.turn_cost = "0"
        self.turn_requests = 0
        self.fail_view = self.fail_health = self.fail_submit = False
        self.fail_reset = False
        self.mutate_reset_usage = False
        self.revoke_during_submit = False

    def view(self):
        self.view_calls += 1
        if self.closed or self.fail_view:
            raise RuntimeError("private diagnostic")
        return self.current

    async def health(self):
        self.health_calls += 1
        if self.fail_health:
            raise RuntimeError("private diagnostic")
        return HealthView(self.health_status, self.date, self.view())

    async def submit(self, text):
        self.submit_calls.append(text)
        if self.fail_submit:
            raise RuntimeError("private diagnostic")
        if self.next_status in ("answered", "unavailable", "clarification"):
            usage = replace(self.current.usage, questions=self.current.usage.questions + 1)
            if self.current.role == "financial_analyst":
                self.current = replace(self.current, usage=usage,
                                       context_state="verified", memory_turns=1)
            else:
                self.current = replace(self.current, usage=usage)
        elif self.next_status in ("error", "paid_disabled", "output_blocked"):
            self.current = replace(self.current, context_state="empty", memory_turns=0)
        result = TurnView(self.next_status, self.next_answer, self.next_path, 3,
                          self.turn_requests, self.turn_tokens, self.turn_cost, 0.25, self.current)
        if self.revoke_during_submit:
            self.fail_view = True
        return result

    def reset(self):
        self.reset_calls += 1
        if self.fail_reset:
            raise RuntimeError("private diagnostic")
        usage = self.current.usage
        if self.mutate_reset_usage:
            usage = replace(usage, questions=0)
        self.current = replace(self.current, usage=usage, memory_turns=0, context_state="empty")
        return self.current

    def close(self):
        self.closed = True


class DashboardStateTests(TestCase):
    def setUp(self):
        self.app = FakeApplication()
        self.c = DashboardController()

    def connect(self):
        with patch("finsight.dashboard_state.login", return_value=self.app) as login:
            self.assertTrue(self.c.sign_in("test credential"))
        login.assert_called_once_with("test credential", allow_paid=False)
        return self.c.snapshot()

    def test_login_requires_live_health_and_fixed_zero_paid_flag(self):
        v = self.connect()
        self.assertEqual(self.app.health_calls, 1)
        self.assertEqual(v.latest_snapshot_date, "2026-11-30")
        self.assertEqual(v.session.role, "financial_analyst")
        self.assertEqual(v.session.data_scope, "all_products")
        self.assertFalse(v.session.paid_enabled)
        self.assertNotIn("test credential", repr(v))

    def test_login_failure_is_fixed_and_no_session(self):
        with patch("finsight.dashboard_state.login", side_effect=RuntimeError("secret text")):
            self.assertFalse(self.c.sign_in("test credential"))
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, LOGIN_FAILED)

    def test_health_failure_closes_after_login(self):
        self.app.fail_health = True
        with patch("finsight.dashboard_state.login", return_value=self.app):
            self.assertFalse(self.c.sign_in("test credential"))
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.c.snapshot())

    def test_wrong_role_scope_not_released(self):
        self.app.current = replace(self.app.current, data_scope="nano_loan")
        with patch("finsight.dashboard_state.login", return_value=self.app):
            self.assertFalse(self.c.sign_in("test credential"))
        self.assertTrue(self.app.closed)

    def test_paid_enabled_not_released(self):
        self.app.current = replace(self.app.current, paid_enabled=True)
        with patch("finsight.dashboard_state.login", return_value=self.app):
            self.assertFalse(self.c.sign_in("test credential"))
        self.assertTrue(self.app.closed)

    def test_invalid_health_dates_and_status_rejected(self):
        for status, report in (("degraded", "2026-11-30"), ("healthy", "today"),
                               ("healthy", "2026-1130")):
            with self.subTest(status=status, report=report):
                app = FakeApplication()
                app.health_status, app.date = status, report
                with patch("finsight.dashboard_state.login", return_value=app):
                    self.assertFalse(self.c.sign_in("test credential"))
                self.assertTrue(app.closed)

    def test_snapshot_revalidates_without_extra_health_or_submit(self):
        self.connect()
        before = self.app.view_calls
        for _ in range(3):
            self.assertIsNotNone(self.c.snapshot())
        self.assertGreater(self.app.view_calls, before)
        self.assertEqual(self.app.health_calls, 1)
        self.assertEqual(self.app.submit_calls, [])

    def test_submit_once_retains_only_validated_answer_and_metadata(self):
        self.connect()
        raw = "original submitted text"
        self.assertTrue(self.c.submit(raw))
        self.assertEqual(self.app.submit_calls, [raw])
        v = self.c.snapshot()
        self.assertEqual(v.responses[0].answer, self.app.next_answer)
        self.assertNotIn(raw, repr(v))
        self.assertEqual(v.responses[0].mcp_attempts, 3)
        self.assertEqual(v.session.usage.questions, 1)

    def test_denial_ignores_raw_input_and_result_text(self):
        self.connect()
        self.app.next_status = "input_blocked"
        self.app.next_answer = "sensitive rejected text"
        self.assertFalse(self.c.submit("sensitive original text"))
        v = self.c.snapshot()
        self.assertEqual(v.responses, ())
        self.assertNotIn("sensitive", repr(v))
        self.assertIn("blocked", v.notice)

    def test_scoped_restricted_request_not_retained(self):
        self.app = FakeApplication("risk_analyst")
        v = self.connect()
        self.assertEqual(v.session.data_scope, "nano_loan")
        self.assertEqual(v.session.memory_turns, 0)
        self.app.next_status = "unsupported"
        self.app.next_answer = "untrusted result"
        self.assertFalse(self.c.submit("Show all products"))
        v = self.c.snapshot()
        self.assertEqual(v.responses, ())
        self.assertNotIn("untrusted result", repr(v))
        self.assertIn("scope", v.notice)

    def test_output_block_clears_prior_display(self):
        self.connect()
        self.assertTrue(self.c.submit("GLP"))
        self.app.next_status = "output_blocked"
        self.app.next_answer = "must not be displayed"
        self.assertFalse(self.c.submit("other"))
        self.assertEqual(self.c.snapshot().responses, ())
        self.assertNotIn("must not", self.c.notice)

    def test_paid_disabled_clears_prior_context_and_display(self):
        self.connect()
        self.assertTrue(self.c.submit("GLP"))
        self.app.next_status = "paid_disabled"
        self.assertFalse(self.c.submit("other"))
        v = self.c.snapshot()
        self.assertEqual(v.responses, ())
        self.assertEqual(v.session.memory_turns, 0)
        self.assertIn("Paid execution is disabled", v.notice)

    def test_unavailable_and_clarification_are_validated_responses(self):
        self.connect()
        for status in ("unavailable", "clarification"):
            self.app.next_status = status
            self.assertTrue(self.c.submit("question"))
        self.assertEqual([s.status for s in self.c.snapshot().responses],
                         ["unavailable", "clarification"])

    def test_illegal_paid_usage_closes_session(self):
        self.connect()
        self.app.turn_requests = 1
        self.assertFalse(self.c.submit("question"))
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.c.snapshot())

    def test_unexpected_llm_path_closes_session(self):
        self.connect()
        self.app.next_path = "llm_fallback"
        self.assertFalse(self.c.submit("question"))
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.c.snapshot())

    def test_role_change_closes_session(self):
        self.connect()
        self.c.submit("GLP")
        self.app.current = make_view("risk_analyst")
        self.assertIsNone(self.c.snapshot())
        self.assertTrue(self.app.closed)
        self.assertEqual(self.c.notice, SESSION_ENDED)

    def test_revocation_before_render_drops_history(self):
        self.connect()
        self.c.submit("GLP")
        self.app.fail_view = True
        self.assertIsNone(self.c.snapshot())
        self.assertTrue(self.app.closed)

    def test_revocation_during_turn_prevents_release(self):
        self.connect()
        self.app.revoke_during_submit = True
        self.assertFalse(self.c.submit("GLP"))
        self.assertIsNone(self.c.snapshot())
        self.assertTrue(self.app.closed)

    def test_submit_exception_is_fixed_and_closes(self):
        self.connect()
        self.app.fail_submit = True
        self.assertFalse(self.c.submit("secret"))
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(self.c.notice, SESSION_ENDED)

    def test_reset_clears_display_without_usage_reset(self):
        self.connect()
        self.c.submit("GLP")
        before = self.c.snapshot().session.usage
        self.assertTrue(self.c.clear_conversation())
        after = self.c.snapshot()
        self.assertEqual(after.responses, ())
        self.assertEqual(after.session.usage, before)
        self.assertEqual(after.session.memory_turns, 0)

    def test_broken_service_reset_fails_closed(self):
        self.connect()
        self.c.submit("GLP")
        self.app.mutate_reset_usage = True
        self.assertFalse(self.c.clear_conversation())
        self.assertIsNone(self.c.snapshot())

    def test_refresh_health_only_on_request(self):
        v = self.connect()
        self.app.date = "2026-10-31"
        self.assertTrue(self.c.refresh_health())
        self.assertEqual(self.c.snapshot().latest_snapshot_date, "2026-10-31")
        self.assertEqual(self.app.health_calls, 2)
        self.assertNotEqual(v.latest_snapshot_date, self.c.snapshot().latest_snapshot_date)

    def test_refresh_failure_invalidates_old_answers(self):
        self.connect()
        self.c.submit("GLP")
        self.app.fail_health = True
        self.assertFalse(self.c.refresh_health())
        self.assertIsNone(self.c.snapshot())

    def test_signout_is_terminal_and_other_session_unaffected(self):
        self.connect()
        self.c.submit("GLP")
        second, app2 = DashboardController(), FakeApplication("risk_analyst")
        with patch("finsight.dashboard_state.login", return_value=app2):
            self.assertTrue(second.sign_in("second credential"))
        self.assertEqual(second.snapshot().responses, ())
        self.assertTrue(self.c.sign_out())
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.c.snapshot())
        self.assertEqual(second.snapshot().session.role, "risk_analyst")
        self.assertFalse(app2.closed)

    def test_cannot_rebind_without_signout(self):
        self.connect()
        with patch("finsight.dashboard_state.login") as login:
            self.assertFalse(self.c.sign_in("different"))
        login.assert_not_called()
        self.assertEqual(self.c.snapshot().session.role, "financial_analyst")

    def test_transcript_is_bounded(self):
        self.connect()
        for i in range(MAX_DISPLAY_TURNS + 3):
            self.app.next_answer = f"Result {i}"
            self.assertTrue(self.c.submit("question"))
        v = self.c.snapshot()
        self.assertEqual(len(v.responses), MAX_DISPLAY_TURNS)
        self.assertEqual(v.responses[0].answer, "Result 3")

    def test_busy_operation_does_not_expose_view_or_execute(self):
        self.connect()
        self.assertTrue(self.c._lock.acquire(blocking=False))
        try:
            self.assertIsNone(self.c.snapshot())
            self.assertFalse(self.c.submit("GLP"))
            self.assertFalse(self.c.sign_out())
        finally:
            self.c._lock.release()
        self.assertEqual(self.app.submit_calls, [])
        self.assertFalse(self.app.closed)

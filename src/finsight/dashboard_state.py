"""Private, per-browser controller for the local synthetic Streamlit pilot.

This is a presentation adapter, not a new financial calculation or permission
system. ApplicationSession is the only path to data. The dashboard never
enables paid execution, accepts a role/scope override, or persists a credential.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from threading import Lock
from time import monotonic
from math import isfinite

from finsight.application_service import (
    ApplicationSession, SessionView, AnalyticsResult, login,
)

from finsight.dashboard_policy import policy_for
from finsight.analytics_view import selection, month_end, AnalyticsView

MAX_DISPLAY_TURNS = 12
# Trusted local policy constants, never values taken from browser widgets.
IDLE_TIMEOUT_SECONDS = 15 * 60
MAX_SESSION_SECONDS = 8 * 60 * 60
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW_SECONDS = 60
LOGIN_COOLDOWN_SECONDS = 60
IDLE_ENDED = "Signed out after 15 minutes of inactivity. Sign in again."
LIFETIME_ENDED = "Dashboard session time limit reached. Sign in again."
LOGIN_COOLDOWN = "Too many unsuccessful sign-in attempts in this browser session. Wait 60 seconds and try again."
ACTION_DENIED = "This dashboard action is not available for your current role or context."

LOGIN_FAILED = "Sign-in failed. Check your FinSight credential and local configuration."
SESSION_ENDED = "Session ended or could not be verified. Sign in again."
REQUEST_BUSY = "A session operation is already running. Please wait."
SIGNED_OUT = "Signed out. Local conversation and usage display cleared."
RESET_DONE = "Conversation cleared. Session usage was preserved."
HEALTH_DONE = "MCP health and data scope verified."
_NOTICES = {
    "input_blocked": "Request blocked by FinSight input security policy.",
    "output_blocked": "Response blocked by FinSight output security policy. No result released.",
    "unsupported": "This question is not supported for your current dashboard scope.",
    "paid_disabled": "This question requires LLM fallback. Paid execution is disabled.",
    "budget_reached": "Session budget reached. No further request was made.",
    "error": "Request could not be completed safely. No financial result was returned.",
}
_CLEAR_ON = {"output_blocked", "paid_disabled", "error"}
_ACCEPTED = {"answered", "unavailable", "clarification"}
_CONTEXT_STATES = {"empty", "verified", "unverified", "unavailable",
                   "clarification_pending", "error"}


@dataclass(frozen=True, slots=True)
class DisplayTurn:
    status: str
    answer: str
    mcp_attempts: int
    elapsed_seconds: float


@dataclass(frozen=True, slots=True)
class DashboardView:
    session: SessionView
    latest_snapshot_date: str
    health_verified_at_utc: str
    responses: tuple[DisplayTurn, ...]
    notice: str
    analytics: AnalyticsResult | None = None


def _require_zero_usage(view):
    policy_for(view.role, view.data_scope)
    if (view.data_source != "synthetic"
            or view.paid_enabled is not False
            or view.context_state not in _CONTEXT_STATES
            or type(view.memory_turns) is not int or view.memory_turns < 0
            or (view.role == "risk_analyst" and
                (view.memory_turns != 0 or view.context_state != "empty"))):
        raise ValueError("Invalid dashboard session view.")
    usage = view.usage
    if (type(usage.questions) is not int or usage.questions < 0
            or any(type(value) is not int or value != 0 for value in (
                usage.api_requests, usage.input_tokens, usage.cached_input_tokens,
                usage.output_tokens, usage.total_tokens))
            or Decimal(usage.estimated_cost_usd) != 0):
        raise ValueError("Unexpected usage in deterministic dashboard.")


class _LocalTimeout(Exception):
    """Fixed host-owned reason, never an underlying authentication error."""


class DashboardController:
    """Create exactly one instance per Streamlit browser session.

    Never cache or serialize an instance. The UI receives only immutable
    presentation views; raw prompts, credentials, exceptions, and tool
    results are not stored in this adapter's display history.
    """
    __slots__ = ("_app", "_role", "_scope", "_date", "_checked",
                 "_responses", "_notice", "_lock", "_clock", "_started",
                 "_last_activity", "_failed_logins", "_blocked_until", "_analytics")

    def __init__(self, *, clock=None):
        # Injection is for trusted offline tests, not the browser.
        self._clock = monotonic if clock is None else clock
        self._started = self._last_activity = None
        self._failed_logins = deque(maxlen=LOGIN_FAILURE_LIMIT)
        self._blocked_until = None
        self._app: ApplicationSession | None = None
        self._role = self._scope = self._date = self._checked = ""
        self._responses = deque(maxlen=MAX_DISPLAY_TURNS)
        self._analytics = None
        self._notice = ""
        self._lock = Lock()

    @property
    def notice(self):
        return self._notice

    def _drop(self, notice):
        app, self._app = self._app, None
        self._role = self._scope = self._date = self._checked = ""
        self._responses.clear()
        self._analytics = None
        self._started = self._last_activity = None
        self._notice = notice
        if app is not None:
            try:
                app.close()
            except Exception:
                # Never return a trace or restore a failed session.
                pass

    def _now(self):
        now = self._clock()
        if type(now) not in {int, float} or not isfinite(now):
            raise ValueError("Invalid dashboard clock.")
        return now

    def _deadline(self):
        if self._started is None or self._last_activity is None:
            raise ValueError("No dashboard lifetime.")
        now = self._now()
        if now < self._started or now < self._last_activity:
            raise ValueError("Dashboard clock moved backwards.")
        if now - self._started >= MAX_SESSION_SECONDS:
            raise _LocalTimeout(LIFETIME_ENDED)
        if now - self._last_activity >= IDLE_TIMEOUT_SECONDS:
            raise _LocalTimeout(IDLE_ENDED)
        return now

    def _failure(self, error, default=SESSION_ENDED):
        # Fixed local timeout text only; no raw exceptions from other layers.
        message = default
        # Check the two fixed timeout messages explicitly.
        if type(error) is _LocalTimeout and error.args in ((IDLE_ENDED,), (LIFETIME_ENDED,)):
            message = error.args[0]
        self._drop(message)

    def _verify(self, view=None):
        if self._app is None:
            raise ValueError("No dashboard session.")
        self._deadline()
        if view is None:
            view = self._app.view()
        _require_zero_usage(view)
        if (view.role, view.data_scope) != (self._role, self._scope):
            raise ValueError("Session scope changed.")
        self._deadline()
        return view

    def _touch(self):
        # Only an explicit authenticated user action extends inactivity.
        # A heartbeat or render never invokes this method.
        self._last_activity = self._deadline()

    def _record_failed_login(self):
        now = self._now()
        while self._failed_logins and now - self._failed_logins[0] >= LOGIN_FAILURE_WINDOW_SECONDS:
            self._failed_logins.popleft()
        self._failed_logins.append(now)
        if len(self._failed_logins) >= LOGIN_FAILURE_LIMIT:
            self._blocked_until = now + LOGIN_COOLDOWN_SECONDS
            self._failed_logins.clear()
            self._notice = LOGIN_COOLDOWN

    def _health(self):
        health = asyncio.run(self._app.health())
        self._verify(health.session)
        report_date = health.latest_snapshot_date
        if (health.status != "healthy" or type(report_date) is not str
                or date.fromisoformat(report_date).isoformat() != report_date):
            raise ValueError("Invalid MCP health.")
        self._verify()
        self._date = report_date
        self._checked = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def sign_in(self, credential):
        """Authenticate and verify actual MCP health before any display."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is not None:
                # Explicit logout is required before another login.
                self._notice = "Sign out before starting a new session."
                return False
            now = self._now()
            if self._blocked_until is not None and now < self._blocked_until:
                self._notice = LOGIN_COOLDOWN
                return False
            self._drop("")
            # The original credential is forwarded once; do not trim, log,
            # copy to a public field or retain it in a separate variable.
            self._app = login(credential, allow_paid=False)
            initial = self._app.view()
            _require_zero_usage(initial)
            self._role, self._scope = initial.role, initial.data_scope
            self._started = self._last_activity = self._now()
            self._health()
            self._touch()
            self._failed_logins.clear()
            self._blocked_until = None
            self._notice = ""
            return True
        except Exception as error:
            self._failure(error, LOGIN_FAILED)
            try:
                self._record_failed_login()
            except Exception:
                self._drop(LOGIN_FAILED)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def snapshot(self):
        """Reverify identity/entitlement before every render; no MCP or LLM."""
        if not self._lock.acquire(blocking=False):
            # Do not expose an unverified view while an operation is active.
            return None
        try:
            if self._app is None:
                return None
            view = self._verify()
            return DashboardView(view, self._date, self._checked,
                                 tuple(self._responses), self._notice, self._analytics)
        except Exception as error:
            self._failure(error)
            return None
        finally:
            self._lock.release()

    def _submit_locked(self, question):
        self._verify()
        self._touch()
        observed = asyncio.run(self._app.submit(question))
        self._verify(observed.session)
        self._verify()
        if (type(observed.api_requests) is not int or observed.api_requests != 0
                or type(observed.total_tokens) is not int or observed.total_tokens != 0
                or Decimal(observed.estimated_cost_usd) != 0):
            raise ValueError("Unexpected paid operation.")
        self._touch()
        if observed.status in _NOTICES:
            if observed.status in _CLEAR_ON:
                self._responses.clear()
            self._notice = _NOTICES[observed.status]
            return False
        if (observed.status not in _ACCEPTED
                or observed.execution_path != "deterministic"
                or type(observed.answer) is not str or not observed.answer.strip()
                or type(observed.mcp_attempts) is not int or observed.mcp_attempts < 0
                or type(observed.elapsed_seconds) not in {int, float}
                or not 0 <= observed.elapsed_seconds < float("inf")):
            raise ValueError("Invalid application result.")
        self._responses.append(DisplayTurn(observed.status, observed.answer,
                                           observed.mcp_attempts, observed.elapsed_seconds))
        self._notice = ""
        return True

    def submit(self, question):
        """Dispatch one original question once; release only known results."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is None:
                # Preserve a local sign-out reason across stale widget events.
                if not self._notice:
                    self._notice = SESSION_ENDED
                return False
            return self._submit_locked(question)
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def submit_example(self, example_id):
        """Resolve a role-scoped ID on the host; never trust browser question text."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is None:
                if not self._notice:
                    self._notice = SESSION_ENDED
                return False
            view = self._verify()
            policy = policy_for(view.role, view.data_scope)
            example = policy.resolve_example(example_id, context_state=view.context_state)
            if example is None:
                self._notice = ACTION_DENIED
                return False
            return self._submit_locked(example.question)
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def select_workspace(self, page):
        """A browser navigation event can only select its current role's page."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is None:
                if not self._notice:
                    self._notice = SESSION_ENDED
                return False
            view = self._verify()
            if not policy_for(view.role, view.data_scope).allows_page(page):
                self._notice = ACTION_DENIED
                return False
            self._touch()
            return True
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def load_analytics(self, start_month=None, end_month=None):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is None:
                return False
            self._analytics = None
            before = self._verify()
            try:
                dates = selection(before.data_scope, start_month, end_month)
            except ValueError:
                self._notice = ACTION_DENIED
                return False
            self._touch()
            result = asyncio.run(self._app.analytics(start_month, end_month))
            if type(result) is not AnalyticsResult or type(result.data) is not AnalyticsView:
                raise ValueError("Unexpected analytics view.")
            after = self._verify(result.session)
            if (self._verify() != after or after != before
                    or result.data.data_scope != before.data_scope
                    or (result.data.start_month, result.data.end_month) != (dates or (None, None))
                    or (dates is not None and result.data.report_date != month_end(dates[1]))
                    or result.data.status not in ("success", "unavailable")
                    or (result.data.status == "unavailable" and
                        (result.data.kpis or result.data.monthly or result.data.buckets))
                    or type(result.mcp_attempts) is not int or not 1 <= result.mcp_attempts <= 3
                    or type(result.elapsed_seconds) not in (int, float)
                    or not 0 <= result.elapsed_seconds < float("inf")):
                raise ValueError("Unexpected analytics state.")
            self._touch()
            self._analytics = result
            self._notice = ""
            return result.data.status == "success"
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def clear_conversation(self):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            before = self._verify()
            self._touch()
            after = self._verify(self._app.reset())
            if self._verify() != after:
                raise ValueError("Unexpected application reset state.")
            if (after.memory_turns != 0 or after.context_state != "empty"
                    or before.usage != after.usage):
                raise ValueError("Unexpected application reset.")
            self._touch()
            self._responses.clear()
            self._analytics = None
            self._notice = RESET_DONE
            return True
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def refresh_health(self):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._verify()
            self._touch()
            self._health()
            self._touch()
            self._analytics = None
            self._notice = HEALTH_DONE
            return True
        except Exception as error:
            self._failure(error)
            return False
        except BaseException:
            self._drop(SESSION_ENDED)
            raise
        finally:
            self._lock.release()

    def sign_out(self):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._drop(SIGNED_OUT)
            return True
        finally:
            self._lock.release()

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

from finsight.application_service import (
    ApplicationSession, SessionView, login,
)

MAX_DISPLAY_TURNS = 12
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
_ROLE_SCOPE = {
    "financial_analyst": "all_products",
    "risk_analyst": "nano_loan",
}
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


def _require_zero_usage(view):
    if (view.role not in _ROLE_SCOPE
            or view.data_scope != _ROLE_SCOPE[view.role]
            or view.data_source != "synthetic"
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


class DashboardController:
    """Create exactly one instance per Streamlit browser session.

    Never cache or serialize an instance. The UI receives only immutable
    presentation views; raw prompts, credentials, exceptions, and tool
    results are not stored in this adapter's display history.
    """
    __slots__ = ("_app", "_role", "_scope", "_date", "_checked",
                 "_responses", "_notice", "_lock")

    def __init__(self):
        self._app: ApplicationSession | None = None
        self._role = self._scope = self._date = self._checked = ""
        self._responses = deque(maxlen=MAX_DISPLAY_TURNS)
        self._notice = ""
        self._lock = Lock()

    @property
    def notice(self):
        return self._notice

    def _drop(self, notice):
        app, self._app = self._app, None
        self._role = self._scope = self._date = self._checked = ""
        self._responses.clear()
        self._notice = notice
        if app is not None:
            try:
                app.close()
            except Exception:
                # Never return a trace or restore a failed session.
                pass

    def _verify(self, view=None):
        if self._app is None:
            raise ValueError("No dashboard session.")
        if view is None:
            view = self._app.view()
        _require_zero_usage(view)
        if (view.role, view.data_scope) != (self._role, self._scope):
            raise ValueError("Session scope changed.")
        return view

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
            self._drop("")
            # The original credential is forwarded once; do not trim, log,
            # copy to a public field or retain it in a separate variable.
            self._app = login(credential, allow_paid=False)
            initial = self._app.view()
            _require_zero_usage(initial)
            self._role, self._scope = initial.role, initial.data_scope
            self._health()
            self._notice = ""
            return True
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
                                 tuple(self._responses), self._notice)
        except Exception:
            self._drop(SESSION_ENDED)
            return None
        finally:
            self._lock.release()

    def submit(self, question):
        """Dispatch one original question once; release only known results."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._app is None:
                self._notice = SESSION_ENDED
                return False
            self._verify()
            observed = asyncio.run(self._app.submit(question))
            self._verify(observed.session)
            self._verify()
            if (type(observed.api_requests) is not int or observed.api_requests != 0
                    or type(observed.total_tokens) is not int or observed.total_tokens != 0
                    or Decimal(observed.estimated_cost_usd) != 0):
                raise ValueError("Unexpected paid operation.")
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
        except Exception:
            self._drop(SESSION_ENDED)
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
            after = self._verify(self._app.reset())
            if (after.memory_turns != 0 or after.context_state != "empty"
                    or before.usage != after.usage):
                raise ValueError("Unexpected application reset.")
            self._responses.clear()
            self._notice = RESET_DONE
            return True
        except Exception:
            self._drop(SESSION_ENDED)
            return False
        finally:
            self._lock.release()

    def refresh_health(self):
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._verify()
            self._health()
            self._notice = HEALTH_DONE
            return True
        except Exception:
            self._drop(SESSION_ENDED)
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

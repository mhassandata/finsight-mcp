"""Phase 11.1: trusted-host application adapter for the local synthetic pilot.

No UI, HTTP endpoint, direct database access, global user cache, or new
financial calculator. The existing authenticated MCP and turn pipeline remain
authoritative. A session owns memory and usage; each operation owns its
STDIO connection in the current task. Synchronous methods never wait for an
in-flight turn. The future UI must keep each instance private to its user.
"""
from __future__ import annotations

from collections import deque
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Lock
from time import perf_counter
import os

from dotenv import load_dotenv

from finsight.audit_integration import AuditTrail, DB_TOOLS
from finsight.analytics_view import (AnalyticsView, TREND_IDS, selection,
                                     month_end, full_view, scoped_view, payload,
                                     unavailable)
from finsight.tool_response_guard import _validate_payload
from finsight.conversation_context import ConversationContext
from finsight.data_entitlement import resolve_entitlement, require_nano_scope
from finsight.hybrid import execute_turn
from finsight.identity import AuthenticationError
from finsight.input_guard import BLOCKED_MESSAGE, screen_authenticated_input
from finsight.output_guard import (
    BLOCKED_OUTPUT, OutputRejected, record_output_denial, require_safe_output,
    validate_scoped_risk_payload,
)
from finsight.rbac import AuthorizationError, DENIED
from finsight.route_executor import decode_mcp_result
from finsight.scoped_agent import parse_metric, render_metric
from finsight.security_session import (
    AuthenticatedSession, _audited_login, authorized_server_class,
    prompt_authenticated_session,
)
from finsight.usage import UsageTracker

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUTH_MESSAGE = "Authentication or authorization failed. Application session closed."
FAIL_MESSAGE = "Request could not be completed safely. No financial result was returned."
PAID_FAILURE = FAIL_MESSAGE + " A paid request may have incurred costs; check provider usage."
PAID_DISABLED = "This question requires LLM fallback. Paid requests are disabled for this session."
SCOPE_UNSUPPORTED = "This scoped pilot only supports current Nano Loan risk metrics. No replacement scope was returned."
BUDGET_MESSAGE = "Soft session budget reached. Further questions are disabled for this session."

class ApplicationError(RuntimeError):
    """Safe error for a trusted local host. Never includes an underlying trace."""

class ApplicationBusy(ApplicationError):
    def __init__(self):
        super().__init__("Application session is busy. Wait for the current operation.")

class ApplicationClosed(ApplicationError):
    def __init__(self):
        super().__init__(AUTH_MESSAGE)

class AnalyticsSelectionError(ApplicationError):
    def __init__(self):
        super().__init__("This reporting selection is not authorized for your dashboard.")


class _PaidDisabled(Exception):
    pass


@dataclass(frozen=True, slots=True)
class UsageView:
    questions: int
    api_requests: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: str
    soft_budget_usd: str
    remaining_budget_usd: str
    budget_reached: bool


@dataclass(frozen=True, slots=True)
class SessionView:
    role: str
    data_scope: str
    data_source: str
    paid_enabled: bool
    context_state: str
    memory_turns: int
    usage: UsageView


@dataclass(frozen=True, slots=True)
class HealthView:
    status: str
    latest_snapshot_date: str
    session: SessionView


@dataclass(frozen=True, slots=True)
class TurnView:
    status: str
    answer: str
    execution_path: str
    mcp_attempts: int
    api_requests: int
    total_tokens: int
    estimated_cost_usd: str
    elapsed_seconds: float
    session: SessionView

    def to_dict(self):
        """Return copies of explicitly public fields, never internal objects."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AnalyticsResult:
    data: AnalyticsView
    session: SessionView
    mcp_attempts: int
    elapsed_seconds: float


@dataclass(frozen=True, slots=True)
class _Settings:
    paid: bool
    model: str | None
    memory_turns: int
    max_output_tokens: int
    input_price: Decimal
    cached_price: Decimal
    output_price: Decimal
    budget: Decimal

    @classmethod
    def load(cls, paid):
        # All settings are trusted local operator settings, not widget inputs.
        try:
            memory = int(os.environ.get("FINSIGHT_MEMORY_TURNS", "6"))
            max_tokens = int(os.environ.get("FINSIGHT_MAX_OUTPUT_TOKENS", "1500"))
            budget = Decimal(os.environ.get("FINSIGHT_SESSION_BUDGET_USD", "0.25"))
            if not 1 <= memory <= 32 or not 1 <= max_tokens <= 8192:
                raise ValueError
            if not budget.is_finite() or budget <= 0:
                raise ValueError
            model = os.environ.get("OPENAI_MODEL") if paid else None
            prices = tuple(Decimal(os.environ[key]) for key in
                           ("OPENAI_INPUT_PRICE", "OPENAI_CACHED_INPUT_PRICE", "OPENAI_OUTPUT_PRICE")) if paid else (Decimal(0),)*3
            if (paid and (not os.environ.get("OPENAI_API_KEY") or not model)
                    or any(not p.is_finite() or p < 0 for p in prices)):
                raise ValueError
            return cls(paid, model, memory, max_tokens, *prices, budget)
        except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError):
            raise ApplicationError("Invalid local application configuration.") from None


def _instructions():
    # Reuse the exact CLI instructions, including trust and output policy.
    # Import lazily: tests and scope-only sessions need not import the SDK.
    from finsight.agent import AGENT_INSTRUCTIONS
    return AGENT_INSTRUCTIONS


@asynccontextmanager
async def _open_server(session, scoped, counter):
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.payload import payload_server_class
    from finsight.trust_boundary import trust_server_class

    set_tracing_disabled(True)
    class MeteredServer(MCPServerStdio):
        async def call_tool(self, *args, **kwargs):
            # Inside trust/authorization wrappers: count actual transport
            # attempts for both deterministic and SDK-managed model tools.
            counter[0] += 1
            return await super().call_tool(*args, **kwargs)
    base = MeteredServer if scoped else payload_server_class(trust_server_class(MeteredServer, session))
    cls = authorized_server_class(base, session)
    async with cls(
        name="FinSight local application",
        params=session.stdio_params(PROJECT_ROOT),
        cache_tools_list=False,
        client_session_timeout_seconds=30,
    ) as server:
        yield server


async def _run_model(server, session, settings, instructions, messages):
    from agents import Agent, Runner, ModelSettings
    from finsight.payload import llm_payload_scope
    from finsight.trust_boundary import trusted_tool_scope

    agent = Agent(
        name="FinSight AI",
        instructions=instructions,
        model=settings.model,
        model_settings=ModelSettings(store=False, parallel_tool_calls=False,
                                     max_tokens=settings.max_output_tokens),
        mcp_servers=[server],
    )
    session.require_active()
    with trusted_tool_scope(session), llm_payload_scope("compact", []):
        return await Runner.run(agent, messages, max_turns=8)


def _deny_scope(session):
    """Record only a fixed, authenticated policy denial; never reflect input."""
    principal = session.require_active()
    trail = AuditTrail()
    trail.data_scope = "unresolved"
    trail.bind(principal, session.authorization())
    trail.record("authorization", "denied", "scope_denied")
    session.require_active()
    raise AuthorizationError(DENIED)


def _health(payload, entitlement):
    if entitlement.scoped:
        require_nano_scope(payload)
    elif "data_scope" in payload:
        # The existing full health contract carries no scoped overlay.
        raise AuthorizationError(DENIED)
    if (payload.get("server_name") != "FinSight MCP"
            or payload.get("status") != "healthy"
            or payload.get("data_source") != "synthetic"
            or payload.get("database_name") != "finsight_db"
            or payload.get("database_connected") is not True
            or payload.get("read_only") is not True
            or payload.get("database_user") != entitlement.database_role):
        raise AuthorizationError(DENIED)
    value = payload.get("latest_report_date")
    if type(value) is not str or date.fromisoformat(value).isoformat() != value:
        raise AuthorizationError(DENIED)
    return value


def login(credential: str, *, allow_paid: bool = False) -> ApplicationSession:
    """Local trusted-host login; reuse the existing audited verification.

    Future local widgets may pass only the credential and must clear their
    input. The service never echoes it, serializes it, or forwards it as an
    LLM argument. Only an explicit host configuration enables paid fallback.
    """
    if type(allow_paid) is not bool:
        raise ApplicationError("Invalid local application configuration.")
    load_dotenv(PROJECT_ROOT / ".env")
    try:
        session = _audited_login("authentication", lambda: AuthenticatedSession(credential))
        return ApplicationSession(session, allow_paid=allow_paid)
    except (AuthenticationError, AuthorizationError):
        raise ApplicationClosed() from None
    except ApplicationError:
        raise
    except Exception:
        raise ApplicationError(FAIL_MESSAGE) from None


def login_interactive(*, allow_paid: bool = False) -> ApplicationSession:
    """Hidden prompt, same audited CLI login; no token in argv or .env."""
    if type(allow_paid) is not bool:
        raise ApplicationError("Invalid local application configuration.")
    load_dotenv(PROJECT_ROOT / ".env")
    try:
        return ApplicationSession(prompt_authenticated_session(), allow_paid=allow_paid)
    except (AuthenticationError, AuthorizationError):
        raise ApplicationClosed() from None
    except ApplicationError:
        raise
    except Exception:
        raise ApplicationError(FAIL_MESSAGE) from None


class ApplicationSession:
    """One already verified session, created by trusted host login functions.

    Python host code remains trusted (not an in-process sandbox). No caller can
    supply messages, role, raw tool name/arguments, DB login or scope to submit().
    No shared user state; no saved financial results or bearer in public views.
    """

    __slots__ = ("_auth", "_entitlement", "_role", "_settings", "_tracker",
                 "_history", "_context", "_lock")

    def __init__(self, session: AuthenticatedSession, *, allow_paid=False):
        if type(allow_paid) is not bool:
            raise ApplicationError("Invalid local application configuration.")
        principal = session.require_active()
        role = session.authorization().role
        try:
            entitlement = resolve_entitlement(principal, role, os.environ)
        except AuthorizationError:
            _deny_scope(session)
        if ((role, entitlement.scoped) not in
                {("financial_analyst", False), ("risk_analyst", True)}):
            _deny_scope(session)
        self._auth = session
        self._role = role
        self._entitlement = entitlement
        # Even explicit paid consent cannot enable the model for Nano Loan.
        self._settings = _Settings.load(allow_paid and not entitlement.scoped)
        self._tracker = UsageTracker(
            self._settings.input_price, self._settings.cached_price,
            self._settings.output_price, self._settings.budget,
        )
        self._history = deque(maxlen=self._settings.memory_turns)
        self._context = ConversationContext()
        self._lock = Lock()
        self._verify()

    def _clear(self):
        self._history.clear()
        self._context.reset()

    def _invalidate(self):
        self._clear()
        # Drop the service's credential/session reference. No persistent
        # subprocess exists between operations; this does not revoke the token.
        self._auth = None

    def _verify(self):
        if self._auth is None:
            raise ApplicationClosed()
        try:
            principal = self._auth.require_active()
            role = self._auth.authorization().role
            try:
                actual = resolve_entitlement(principal, role, os.environ)
            except AuthorizationError:
                _deny_scope(self._auth)
            if role != self._role or actual != self._entitlement:
                _deny_scope(self._auth)
            self._auth.require_active()
        except Exception:
            self._invalidate()
            raise ApplicationClosed() from None

    @contextmanager
    def _operation(self):
        if not self._lock.acquire(blocking=False):
            raise ApplicationBusy()
        try:
            self._verify()
            yield
        finally:
            self._lock.release()

    def close(self):
        """Forget the local session; idempotent, never revokes a credential."""
        if not self._lock.acquire(blocking=False):
            raise ApplicationBusy()
        try:
            self._invalidate()
        finally:
            self._lock.release()

    def _usage(self):
        t = self._tracker
        return UsageView(t.questions, t.requests, t.input_tokens, t.cached_tokens,
                         t.output_tokens, t.total_tokens, str(t.total_cost),
                         str(t.budget_usd), str(t.remaining_budget), t.budget_exceeded)

    def _view(self):
        self._verify()
        return SessionView(
            self._role, "nano_loan" if self._entitlement.scoped else "all_products",
            "synthetic", self._settings.paid,
            "empty" if self._entitlement.scoped else self._context.snapshot()["state"],
            len(self._history), self._usage(),
        )

    def view(self):
        with self._operation():
            return self._view()

    def reset(self):
        """Clear context/history without resetting the session's soft budget."""
        with self._operation():
            self._clear()
            return self._view()

    @asynccontextmanager
    async def _connection(self, counter, *, strict_payloads=False):
        # Open and close in one async operation. No loop-bound SDK object is
        # kept in session state or reused across Streamlit reruns.
        self._verify()
        async with _open_server(self._auth, self._entitlement.scoped, counter) as server:
            async def call(name, arguments):
                self._verify()
                self._auth.require_access(name)
                raw = await server.call_tool(name, arguments)
                self._verify()
                self._auth.require_access(name)
                if not self._entitlement.scoped and name in DB_TOOLS:
                    decoder = payload if strict_payloads else decode_mcp_result
                    if "data_scope" in decoder(raw):
                        raise AuthorizationError(DENIED)
                return raw

            health_decoder = payload if strict_payloads else decode_mcp_result
            snapshot = _health(health_decoder(await call("get_server_status", {})),
                               self._entitlement)
            self._verify()
            yield server, call, snapshot

    async def health(self):
        """Validate current read-only DB identity without a paid model call."""
        with self._operation():
            try:
                async with self._connection([0]) as (_, __, snapshot):
                    pass
                return HealthView("healthy", snapshot, self._view())
            except ApplicationClosed:
                raise
            except Exception:
                self._invalidate()
                raise ApplicationError(FAIL_MESSAGE) from None
            except BaseException:
                self._invalidate()
                raise

    async def analytics(self, start_month=None, end_month=None) -> AnalyticsResult:
        """Explicit fixed aggregate action; no model, raw tools, SQL or chat state.

        One authenticated connection per load, with the usual scope and
        identity checks before/after each call. Never fallback to another scope.
        """
        with self._operation():
            scope = "nano_loan" if self._entitlement.scoped else "all_products"
            try:
                dates = selection(scope, start_month, end_month)
            except ValueError:
                raise AnalyticsSelectionError() from None
            if self._settings.paid:
                raise AnalyticsSelectionError()
            start = perf_counter()
            counter = [0]
            try:
                async with self._connection(counter, strict_payloads=True) as (_, call, latest):
                    try:
                        if dates is None:
                            view = scoped_view(await call("get_risk_summary", {}), latest)
                        else:
                            a, b = dates
                            report = month_end(b)
                            if report > latest:
                                view = unavailable(scope, report, dates)
                            else:
                                args = {"start_month": a, "end_month": b,
                                        "metric_ids": list(TREND_IDS)}
                                raw = await call("get_monthly_trends", args)
                                clean = _validate_payload("get_monthly_trends", payload(raw), args)
                                if clean.get("status") == "data_unavailable":
                                    view = unavailable(scope, report, dates)
                                elif clean.get("status") == "success":
                                    stock = await call("get_historical_portfolio", {"report_date": report})
                                    view = full_view(raw, stock, a, b)
                                else:
                                    raise ValueError("Invalid analytics result.")
                    except (AuthenticationError, AuthorizationError, ApplicationClosed):
                        raise
                    except Exception:
                        # Structured-output contract failures are audited and
                        # close the session; no partial data may be released.
                        record_output_denial(self._auth)
                        raise ApplicationError(FAIL_MESSAGE) from None
                return AnalyticsResult(view, self._view(), counter[0],
                                       round(perf_counter()-start, 6))
            except (AuthenticationError, AuthorizationError, ApplicationClosed):
                self._invalidate()
                raise ApplicationClosed() from None
            except Exception:
                self._invalidate()
                raise ApplicationError(FAIL_MESSAGE) from None
            except BaseException:
                self._invalidate()
                raise

    def _result(self, status, answer, path, counter, before, start):
        # Only a fixed public contract. No raw MCP payload, tool arguments,
        # internal instructions, usage objects, model trace or opaque IDs.
        self._verify()
        t = self._tracker
        return TurnView(status, answer, path, counter[0],
                        t.requests-before[0], t.total_tokens-before[1],
                        str(t.total_cost-before[2]),
                        round(perf_counter()-start, 6), self._view())

    async def submit(self, question: str) -> TurnView:
        """One question at a time; output always goes through existing guards.

        The caller may never pass its own history, role, raw tool or SQL.
        A session invalidation, transport exception or paid uncertainty closes
        this host session; no retry or silent fallback is attempted.
        """
        with self._operation():
            start = perf_counter()
            counter = [0]
            t = self._tracker
            before = (t.requests, t.total_tokens, t.total_cost)
            model_entered = False

            def result(status, answer, path="none"):
                return self._result(status, answer, path, counter, before, start)

            try:
                # Screen the original string before trimming, routing or memory.
                decision = screen_authenticated_input(self._auth, question)
                if not decision.allowed:
                    return result("input_blocked", BLOCKED_MESSAGE)
                question = question.strip()
                if t.budget_exceeded:
                    return result("budget_reached", BUDGET_MESSAGE)
                # UI actions use explicit typed methods, never chat commands.
                if question.startswith("/"):
                    return result("unsupported", "Use the application controls for session actions.")
                if self._entitlement.scoped:
                    metric = parse_metric(question)
                    if metric is None:
                        return result("unsupported", SCOPE_UNSUPPORTED)
                    status = "answered"
                    async with self._connection(counter) as (_, call, __):
                        try:
                            payload = validate_scoped_risk_payload(
                                decode_mcp_result(await call("get_risk_summary", {})))
                        except OutputRejected:
                            record_output_denial(self._auth)
                            status, answer = "output_blocked", BLOCKED_OUTPUT
                        else:
                            answer = render_metric(payload, metric)
                            t.questions += 1
                            try:
                                require_safe_output(answer, self._auth)
                            except OutputRejected:
                                status, answer = "output_blocked", BLOCKED_OUTPUT
                    return result(status, answer, "deterministic")

                instructions = _instructions()
                messages = [{"role": role, "content": text}
                            for pair in self._history
                            for role, text in zip(("user", "assistant"), pair)]
                messages.append({"role": "user", "content": question})
                async with self._connection(counter) as (server, call, _):
                    async def run_llm(context):
                        nonlocal model_entered
                        self._verify()
                        # No SDK Agent/Runner construction when paid is disabled.
                        if not self._settings.paid:
                            raise _PaidDisabled()
                        model_entered = True
                        return await _run_model(server, self._auth, self._settings,
                                                instructions, context)

                    observed = await execute_turn(
                        messages, call, run_llm, t, mode="hybrid",
                        conversation_context=self._context, output_session=self._auth,
                        private_instructions=instructions,
                    )
                self._verify()  # after subprocess context cleanup
                if observed.get("output_security") == "blocked":
                    self._clear()
                    return result("output_blocked", BLOCKED_OUTPUT,
                                  observed["execution_mode"])
                if observed.get("output_security") != "passed":
                    raise ApplicationError(FAIL_MESSAGE)
                status = observed["execution_status"]
                path = observed["execution_mode"]
                if path not in {"deterministic", "llm_fallback"}:
                    raise ApplicationError(FAIL_MESSAGE)
                if status == "error":
                    self._clear()
                    return result("error", FAIL_MESSAGE, path)
                if status not in {"answered", "unavailable", "clarification"}:
                    raise ApplicationError(FAIL_MESSAGE)
                answer = observed["answer"]
                # Secondary release check after teardown/revalidation; no
                # answer/history if any output guard or audit write fails.
                try:
                    require_safe_output(answer, self._auth,
                                        private_instructions=instructions)
                except OutputRejected:
                    self._clear()
                    return result("output_blocked", BLOCKED_OUTPUT, path)
                self._context.observe(observed)
                self._history.append((question, answer))
                return result(status, answer, path)
            except _PaidDisabled:
                self._clear()
                return result("paid_disabled", PAID_DISABLED)
            except (AuthenticationError, AuthorizationError, ApplicationClosed):
                self._invalidate()
                raise ApplicationClosed() from None
            except Exception:
                self._invalidate()
                raise ApplicationError(PAID_FAILURE if model_entered else FAIL_MESSAGE) from None
            except BaseException:
                # Cancellation/interrupt: never allow stale state or an
                # uncertain paid turn to continue in the same service session.
                self._invalidate()
                raise

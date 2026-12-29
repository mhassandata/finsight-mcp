"""Server/host-owned, correlated Phase 10.4.2 audit lifecycle.

No tool argument, prompt, answer, credential, raw exception, or SQL text is
accepted by the audit event format. A required write failure is a denial.
"""
from dataclasses import dataclass, field
import logging
from time import perf_counter
from uuid import UUID, uuid4

from finsight.audit import AuditEvent, TOOLS, append_event
from finsight.rbac import AuthorizationError, DENIED, ALL_TOOLS

logger = logging.getLogger(__name__)
AUDIT_UNAVAILABLE = "Required audit logging unavailable."

# These are the only registered tools that can execute analytics DB work.
# Health uses the database too. A new registered tool must be classified.
DB_TOOLS = frozenset({
    "get_server_status", "get_lending_summary", "get_portfolio_summary",
    "get_risk_summary", "get_data_coverage", "get_period_financial_summary",
    "get_historical_portfolio", "get_monthly_trends",
})
METADATA_TOOLS = frozenset({
    "list_business_metrics", "get_metric_definition", "resolve_business_term",
    "resolve_reporting_period",
})
if DB_TOOLS | METADATA_TOOLS != ALL_TOOLS or DB_TOOLS & METADATA_TOOLS:
    raise RuntimeError("Audit tool classification does not match the RBAC registry.")


class AuditUnavailable(AuthorizationError):
    """Uniform external denial when a required audit operation fails."""


@dataclass(slots=True)
class AuditTrail:
    """One host-generated correlation ID for one login or guarded tool call."""
    tool_name: str | None = None
    correlation_id: UUID = field(default_factory=uuid4, init=False)
    subject_id: str | None = field(default=None, init=False)
    app_role: str | None = field(default=None, init=False)
    data_scope: str = field(default="unresolved", init=False)
    _start: float = field(default_factory=perf_counter, init=False, repr=False)

    def __post_init__(self):
        if self.tool_name is not None:
            # Never persist arbitrary tool names, including injected text.
            if type(self.tool_name) is not str or self.tool_name not in TOOLS:
                self.tool_name = "unknown_tool"

    def bind(self, principal, assignment):
        if principal.subject_id != assignment.subject_id:
            raise AuthorizationError(DENIED)
        self.subject_id = principal.subject_id
        self.app_role = assignment.role

    def record(self, event_type, outcome, reason_code="none"):
        try:
            duration = (None if outcome == "started" else
                        min(86400000, max(0, int((perf_counter() - self._start) * 1000))))
            event = AuditEvent(
                event_type=event_type, outcome=outcome, reason_code=reason_code,
                correlation_id=self.correlation_id, subject_id=self.subject_id,
                app_role=self.app_role, data_scope=self.data_scope,
                tool_name=self.tool_name, duration_ms=duration,
            )
            if append_event(event) != event.event_id:
                raise RuntimeError("Audit write acknowledgement mismatch.")
        except Exception:
            # Fixed operator diagnostic, no exception or event contents, no
            # stdout (which is the MCP transport), never continue on failure.
            logger.warning(AUDIT_UNAVAILABLE)
            raise AuditUnavailable(DENIED) from None

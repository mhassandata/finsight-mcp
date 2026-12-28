"""Phase 10.4.1: safe, explicit audit event storage; no MCP hooks yet.

Only trusted host code constructs events. No raw requests, answers, SQL,
credentials, usernames, customer IDs, or generic payload dictionaries.
"""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from uuid import UUID, uuid4

EVENT_TYPES = frozenset({
    "foundation_check", "authentication", "authorization", "tool_call",
    "session", "policy_change",
})
OUTCOMES = frozenset({"started", "success", "denied", "error"})
REASONS = frozenset({
    "none", "auth_failed", "rbac_denied", "scope_denied",
    "session_invalid", "tool_failed", "configuration_error", "policy_failed",
})
ROLES = frozenset({
    "financial_analyst", "lending_analyst", "portfolio_analyst", "risk_analyst", "auditor",
})
SCOPES = frozenset({"unresolved", "not_applicable", "all_products", "nano_loan"})
TOOLS = frozenset({
    "get_server_status", "get_lending_summary", "get_portfolio_summary",
    "get_risk_summary", "list_business_metrics", "get_metric_definition",
    "resolve_business_term", "get_data_coverage", "resolve_reporting_period",
    "get_period_financial_summary", "get_historical_portfolio",
    "get_monthly_trends", "unknown_tool",
})
WRITER = "finsight_audit_writer"
COLUMNS = (
    "event_id", "correlation_id", "event_type", "outcome", "reason_code",
    "subject_id", "app_role", "data_scope", "tool_name", "duration_ms",
)
INSERT_SQL = (
    "INSERT INTO governance.audit_events (" + ", ".join(COLUMNS) + ") VALUES ("
    + ", ".join(["%s"] * len(COLUMNS)) + ")"
)


class AuditError(RuntimeError):
    """Safe generic message; never contains exception details or secrets."""


def _require(condition):
    if not condition:
        raise AuditError("Invalid audit event.")


def _in(value, choices):
    return type(value) is str and value in choices


@dataclass(frozen=True, slots=True)
class AuditEvent:
    event_type: str
    outcome: str
    correlation_id: UUID
    reason_code: str = "none"
    subject_id: str | None = None
    app_role: str | None = None
    data_scope: str = "unresolved"
    tool_name: str | None = None
    duration_ms: int | None = None
    event_id: UUID = field(default_factory=uuid4)

    def __post_init__(self):
        _require(_in(self.event_type, EVENT_TYPES) and _in(self.outcome, OUTCOMES)
                 and _in(self.reason_code, REASONS) and _in(self.data_scope, SCOPES))
        _require(type(self.event_id) is UUID and self.event_id.version == 4
                 and type(self.correlation_id) is UUID and self.correlation_id.version == 4)
        _require((self.outcome in {"started", "success"}) == (self.reason_code == "none"))
        _require(self.subject_id is None or
                 (type(self.subject_id) is str and bool(re.fullmatch(r"[0-9a-f]{32}", self.subject_id))))
        _require(self.app_role is None or
                 (_in(self.app_role, ROLES) and self.subject_id is not None))
        _require(self.data_scope not in {"all_products", "nano_loan"} or self.app_role is not None)
        _require(self.tool_name is None or _in(self.tool_name, TOOLS))
        _require(self.event_type != "tool_call" or self.tool_name is not None)
        _require(self.duration_ms is None or
                 (type(self.duration_ms) is int and 0 <= self.duration_ms <= 86400000))
        if self.event_type == "foundation_check":
            _require(self.outcome == "success" and self.subject_id is None and self.app_role is None
                     and self.data_scope == "not_applicable" and self.tool_name is None)

    def parameters(self):
        return tuple(getattr(self, name) for name in COLUMNS)


def _database_config(env):
    try:
        host = env.get("DB_HOST")
        port = int(env["DB_PORT"])
        password = env.get("DB_AUDIT_PASSWORD")
        if (host not in ("localhost", "127.0.0.1", "::1") or
                env.get("DB_NAME") != "finsight_db" or not 1 <= port <= 65535
                or not password):
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise AuditError("Audit database configuration invalid.") from None
    return dict(host=host, port=port, dbname="finsight_db", user=WRITER,
                password=password, connect_timeout=5,
                options="-c statement_timeout=5000 -c lock_timeout=2000")


# Fixed SQL, fully qualified; permission checks include column-level grants.
CHECK_SQL = """
SELECT current_user AS effective_user, session_user AS login_user,
       current_database() AS database_name,
       current_setting('transaction_read_only') = 'off' AS writable,
       r.rolcanlogin AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
           OR r.rolcreatedb OR r.rolreplication OR r.rolinherit)
          AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid) AS safe_role,
       pg_get_userbyid(c.relowner)='postgres' AND c.relkind='r'
          AND pg_get_userbyid(n.nspowner)='postgres' AS safe_owner,
       has_schema_privilege(current_user,n.oid,'USAGE')
          AND NOT has_schema_privilege(current_user,n.oid,'CREATE')
          AND NOT has_any_column_privilege(current_user,c.oid,'SELECT,UPDATE,REFERENCES')
          AND NOT has_table_privilege(current_user,c.oid,
                 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
          AND NOT has_column_privilege(current_user,c.oid,'recorded_at','INSERT')
          AND NOT EXISTS (
              SELECT 1 FROM unnest(%s::text[]) AS col(name)
              WHERE NOT has_column_privilege(current_user,c.oid,col.name,'INSERT')
          ) AS insert_only,
       NOT has_schema_privilege(current_user,'lending','USAGE,CREATE')
          AND NOT EXISTS (
              SELECT 1 FROM pg_class t JOIN pg_namespace s ON s.oid=t.relnamespace
              WHERE s.nspname='lending' AND t.relkind IN ('r','p','v','m','f')
                AND (has_table_privilege(current_user,t.oid,
                      'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                     OR has_any_column_privilege(current_user,t.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
          ) AS lending_isolated
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE r.rolname=current_user AND n.nspname='governance' AND c.relname='audit_events'
"""


def _verify_connection(conn):
    row = conn.execute(CHECK_SQL, (list(COLUMNS),)).fetchone()
    if (not row or (row.get("effective_user"), row.get("login_user"), row.get("database_name"))
            != (WRITER, WRITER, "finsight_db")
            or any(row.get(k) is not True for k in
                   ("writable", "safe_role", "safe_owner", "insert_only", "lending_isolated"))):
        raise AuditError("Audit database privilege verification failed.")


def connect_writer():
    """A new direct writer login, never the analytics or postgres credential."""
    try:
        import psycopg
        from psycopg.rows import dict_row
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        return psycopg.connect(**_database_config(os.environ), row_factory=dict_row)
    except AuditError:
        raise
    except Exception:
        raise AuditError("Audit database connection failed.") from None


def append_event(event: AuditEvent) -> UUID:
    """Commit a validated event; never return success before commit.
    
    No retries/fallback, and no stdout logging. An unavailable writer raises
    AuditError so the later MCP integration can fail closed.
    """
    if type(event) is not AuditEvent:
        raise AuditError("Invalid audit event.")
    try:
        with connect_writer() as conn:
            _verify_connection(conn)
            conn.execute(INSERT_SQL, event.parameters())
        return event.event_id
    except AuditError:
        raise
    except Exception:
        raise AuditError("Audit event write failed.") from None

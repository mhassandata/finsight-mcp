"""Audit trusted local identity/RBAC CLI mutations.

An external started event precedes mutation. A prepared event commits before
SQLite commits (while its transaction is open). Success follows local commit.
No distributed transaction: a final write failure is explicitly indeterminate.
"""
from dataclasses import dataclass, field
from time import perf_counter
from uuid import UUID, uuid4
import re

from finsight.audit import CHECK_SQL, ROLES, WRITER, connect_writer

ACTIONS = frozenset({
    "identity_init", "policy_init", "create_subject", "issue_credential",
    "revoke_credential", "disable_subject", "assign_role", "remove_role",
})
OUTCOMES = frozenset({"started", "prepared", "success", "denied", "error"})
REASONS = frozenset({"none", "operation_rejected", "local_change_failed"})
INIT = frozenset({"identity_init", "policy_init"})
CREDENTIAL_ACTIONS = frozenset({"issue_credential", "revoke_credential"})
ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
COLUMNS = (
    "event_id", "correlation_id", "operator_type", "action", "outcome",
    "reason_code", "target_subject_id", "target_credential_id",
    "previous_role", "new_role", "previous_assignment_id",
    "new_assignment_id", "duration_ms",
)
INSERT_SQL = ("INSERT INTO governance.admin_audit_events (" +
              ", ".join(COLUMNS) + ") VALUES (" +
              ", ".join(["%s"] * len(COLUMNS)) + ")")
ADMIN_CHECK_SQL = CHECK_SQL.replace("c.relname='audit_events'",
                                    "c.relname='admin_audit_events'")


class AdminAuditError(RuntimeError):
    """Sanitized operator diagnostic; no secret-bearing exception details."""


def require(test):
    if not test:
        raise AdminAuditError("Invalid administrative audit event.")


def is_id(value):
    return type(value) is str and ID.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class AdminEvent:
    action: str
    outcome: str
    correlation_id: UUID
    reason_code: str = "none"
    target_subject_id: str | None = None
    target_credential_id: str | None = None
    previous_role: str | None = None
    new_role: str | None = None
    previous_assignment_id: str | None = None
    new_assignment_id: str | None = None
    duration_ms: int | None = None
    event_id: UUID = field(default_factory=uuid4)
    operator_type: str = field(default="local_os_operator", init=False)

    def __post_init__(self):
        require(type(self.action) is str and self.action in ACTIONS)
        require(type(self.outcome) is str and self.outcome in OUTCOMES)
        require(type(self.reason_code) is str and self.reason_code in REASONS)
        require(type(self.event_id) is UUID and self.event_id.version == 4
                and type(self.correlation_id) is UUID and self.correlation_id.version == 4)
        expected_reason = {"denied": "operation_rejected", "error": "local_change_failed"}.get(self.outcome, "none")
        require(self.reason_code == expected_reason)
        ids = (self.target_subject_id, self.target_credential_id,
               self.previous_assignment_id, self.new_assignment_id)
        roles = (self.previous_role, self.new_role)
        require(all(v is None or is_id(v) for v in ids))
        require(all(v is None or (type(v) is str and v in ROLES) for v in roles))
        require(self.duration_ms is None or
                (type(self.duration_ms) is int and 0 <= self.duration_ms <= 86400000))
        require((self.previous_role is None) == (self.previous_assignment_id is None))
        require((self.new_role is None) == (self.new_assignment_id is None))
        if self.outcome in ("started", "denied") or self.action in INIT:
            require(all(v is None for v in (*ids, *roles)))
        if self.action not in CREDENTIAL_ACTIONS:
            require(self.target_credential_id is None)
        if self.target_subject_id is None:
            require(all(v is None for v in (*ids[1:], *roles)))
        if self.action not in ("assign_role", "remove_role"):
            require(all(v is None for v in (*ids[2:], *roles)))
        if self.action != "assign_role":
            require(self.new_role is None)
        if self.outcome in ("prepared", "success"):
            if self.action not in INIT:
                require(self.target_subject_id is not None)
            if self.action in CREDENTIAL_ACTIONS:
                require(self.target_credential_id is not None)
            if self.action == "assign_role":
                require(self.new_role is not None)
            if self.action == "remove_role":
                require(self.previous_role is not None)

    def parameters(self):
        return tuple(getattr(self, name) for name in COLUMNS)


def verify_admin_writer(conn):
    row = conn.execute(ADMIN_CHECK_SQL, (list(COLUMNS),)).fetchone()
    if (not row or (row.get("effective_user"), row.get("login_user"), row.get("database_name"))
            != (WRITER, WRITER, "finsight_db")
            or any(row.get(k) is not True for k in
                   ("writable", "safe_role", "safe_owner", "insert_only", "lending_isolated"))):
        raise AdminAuditError("Administrative audit privileges invalid.")


def append_admin_event(event):
    if type(event) is not AdminEvent:
        raise AdminAuditError("Invalid administrative audit event.")
    try:
        with connect_writer() as conn:
            verify_admin_writer(conn)
            conn.execute(INSERT_SQL, event.parameters())
        return event.event_id
    except Exception:
        raise AdminAuditError("Administrative audit write unavailable.") from None


class AdminTrail:
    def __init__(self, action):
        self.action = action
        self.correlation_id = uuid4()
        self._start = perf_counter()
        self._metadata = {}
        self.prepared = False

    def _record(self, outcome, reason="none", metadata=None):
        # No user-supplied string, raw arguments, username, SQL or bearer.
        elapsed = None if outcome == "started" else min(
            86400000, max(0, int((perf_counter() - self._start) * 1000)))
        event = AdminEvent(self.action, outcome, self.correlation_id, reason,
                           duration_ms=elapsed, **(metadata or {}))
        if append_admin_event(event) != event.event_id:
            raise AdminAuditError("Administrative audit write acknowledgement invalid.")

    def prepare(self, **metadata):
        if self.prepared:
            raise AdminAuditError("Duplicate administrative prepare.")
        self._record("prepared", metadata=metadata)
        self._metadata = dict(metadata)
        self.prepared = True


def run_admin(action, operation, *, rejected=()):
    """Execute an audited CLI mutation.

    operation(prepare) must call prepare inside the SQLite write transaction
    before commit; init calls prepare immediately before filesystem setup.
    All raw errors remain with trusted local code; audit stores fixed codes.
    """
    trail = AdminTrail(action)
    try:
        trail._record("started")
    except Exception:
        raise AdminAuditError("Administrative audit unavailable; no change attempted.") from None

    try:
        result = operation(trail.prepare)
        if not trail.prepared:
            # Internal contract violation, so do not report success.
            raise AdminAuditError("Administrative mutation missing prepared evidence.")
    except AdminAuditError:
        # A failed prepare propagates through SQLite's transaction manager,
        # rolling back DML. There may be a committed prepare if its ack was lost.
        raise AdminAuditError(
            "Administrative audit unavailable or incomplete; verify the local state before retrying."
        ) from None
    except Exception as error:
        try:
            if not trail.prepared and isinstance(error, rejected):
                trail._record("denied", "operation_rejected")
            else:
                trail._record("error", "local_change_failed", trail._metadata)
        except Exception:
            raise AdminAuditError(
                "Administrative operation failed and audit outcome is unavailable; inspect local state."
            ) from None
        raise

    # SQLite and PostgreSQL are separate stores. A terminal failure does not
    # undo a committed change and must not be reported as a successful action.
    try:
        trail._record("success", metadata=trail._metadata)
    except Exception:
        raise AdminAuditError(
            "Administrative change committed but final audit acknowledgement failed; "
            "inspect the local store and audit ledger before retrying."
        ) from None
    return result

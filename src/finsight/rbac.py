"""Deny-by-default, tool-level RBAC for the trusted local FinSight host.

Role administration is a local OS-operator CLI; never exposed as MCP tools.
Neither role nor subject can be chosen by an untrusted tool/request argument.
Mutating CLI commands use the administrative audit ledger.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import time
from types import MappingProxyType
import uuid

from finsight.identity import IdentityStore, IdentityStoreError

POLICY_VERSION = "1.0.0"
DEFAULT_POLICY_STORE = Path.home() / ".finsight-mcp" / "authorization.sqlite3"
DENIED = "Access denied."
COMMON = frozenset({
    "get_server_status", "list_business_metrics", "get_metric_definition",
    "resolve_business_term", "resolve_reporting_period",
})
ALL_TOOLS = COMMON | frozenset({
    "get_lending_summary", "get_period_financial_summary", "get_portfolio_summary",
    "get_risk_summary", "get_data_coverage", "get_historical_portfolio",
    "get_monthly_trends",
})
ROLE_TOOLS = MappingProxyType({
    "financial_analyst": ALL_TOOLS,
    "lending_analyst": COMMON | {"get_lending_summary", "get_period_financial_summary"},
    "portfolio_analyst": COMMON | {"get_portfolio_summary"},
    "risk_analyst": COMMON | {"get_risk_summary"},
    "auditor": COMMON,
})
_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_SCHEMA = """
CREATE TABLE role_assignments (
    subject_id TEXT PRIMARY KEY NOT NULL,
    role TEXT NOT NULL,
    assignment_id TEXT UNIQUE NOT NULL,
    assigned_at INTEGER NOT NULL
);
PRAGMA user_version = 1;
"""


class AuthorizationError(RuntimeError):
    """Uniform permission denial, independent of credential validity."""


class PolicyStoreError(RuntimeError):
    """Safe operator-facing administrative error."""


@dataclass(frozen=True, slots=True)
class RoleAssignment:
    subject_id: str
    role: str
    assignment_id: str
    policy_version: str = POLICY_VERSION

    @property
    def allowed_tools(self) -> frozenset[str]:
        # Unknown/removed roles never grant privileges.
        return ROLE_TOOLS.get(self.role, frozenset())

    def require_tool(self, name: str) -> None:
        if not isinstance(name, str) or name not in self.allowed_tools:
            raise AuthorizationError(DENIED)


def _valid_id(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value))


class PolicyStore:
    def __init__(self, path: Path = DEFAULT_POLICY_STORE):
        self.path = Path(path).expanduser().absolute()

    def _verify_path(self, *, parent_only=False):
        for p in ([self.path.parent] if parent_only else [self.path.parent, self.path]):
            if p.is_symlink():
                raise PolicyStoreError("Policy store path must not be a symbolic link.")
            st = p.stat()
            is_type = stat.S_ISDIR(st.st_mode) if p == self.path.parent else stat.S_ISREG(st.st_mode)
            if not is_type:
                raise PolicyStoreError("Invalid policy store path.")
            if os.name == "posix" and (st.st_uid != os.getuid() or st.st_mode & 0o077):
                raise PolicyStoreError("Policy store must be owner-only.")

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._verify_path(parent_only=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise PolicyStoreError("Policy store already exists; not replaced.") from None
        os.close(fd)
        try:
            with closing(sqlite3.connect(self.path)) as conn:
                conn.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")
        except sqlite3.Error:
            raise PolicyStoreError("Policy store initialization failed.") from None

    def _connect(self, readonly=False):
        self._verify_path()
        mode = "ro" if readonly else "rw"
        conn = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
        try:
            conn.row_factory = sqlite3.Row
            if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise PolicyStoreError("Unsupported policy store schema.")
            return conn
        except BaseException:
            conn.close()
            raise

    def assign(self, subject_id: str, role: str, *, _audit_prepare=None) -> RoleAssignment:
        """Trusted operator only. A new assignment ID invalidates old sessions."""
        if not _valid_id(subject_id) or not isinstance(role, str) or role not in ROLE_TOOLS:
            raise PolicyStoreError("Invalid subject or role.")
        assignment = RoleAssignment(subject_id, role, uuid.uuid4().hex)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT role, assignment_id FROM role_assignments WHERE subject_id=?",
                                    (subject_id,)).fetchone()
            if _audit_prepare is not None and previous is not None and (
                    previous["role"] not in ROLE_TOOLS or not _valid_id(previous["assignment_id"])):
                raise PolicyStoreError("Existing role assignment invalid.")
            conn.execute("""INSERT INTO role_assignments(subject_id, role, assignment_id, assigned_at)
                VALUES (?, ?, ?, ?) ON CONFLICT(subject_id) DO UPDATE SET
                role=excluded.role, assignment_id=excluded.assignment_id, assigned_at=excluded.assigned_at
                """, (subject_id, role, assignment.assignment_id, int(time.time())))
            if _audit_prepare is not None:
                _audit_prepare(target_subject_id=subject_id,
                               previous_role=previous["role"] if previous else None,
                               previous_assignment_id=previous["assignment_id"] if previous else None,
                               new_role=role, new_assignment_id=assignment.assignment_id)
        return assignment

    def unassign(self, subject_id: str, *, _audit_prepare=None) -> bool:
        if not _valid_id(subject_id):
            raise PolicyStoreError("Invalid subject ID.")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT role, assignment_id FROM role_assignments WHERE subject_id=?",
                                    (subject_id,)).fetchone()
            if previous is None:
                return False
            if _audit_prepare is not None and (
                    previous["role"] not in ROLE_TOOLS or not _valid_id(previous["assignment_id"])):
                raise PolicyStoreError("Existing role assignment invalid.")
            changed = conn.execute("DELETE FROM role_assignments WHERE subject_id=?", (subject_id,)).rowcount == 1
            if changed and _audit_prepare is not None:
                _audit_prepare(target_subject_id=subject_id, previous_role=previous["role"],
                               previous_assignment_id=previous["assignment_id"])
            return changed

    def lookup(self, subject_id: str) -> RoleAssignment:
        """Fresh policy decision input; no assignment/malformed store is denial."""
        if not _valid_id(subject_id):
            raise AuthorizationError(DENIED)
        try:
            with closing(self._connect(readonly=True)) as conn:
                row = conn.execute("SELECT * FROM role_assignments WHERE subject_id=?",
                                   (subject_id,)).fetchone()
            if row is None or row["role"] not in ROLE_TOOLS or not _valid_id(row["assignment_id"]):
                raise AuthorizationError(DENIED)
            return RoleAssignment(subject_id, row["role"], row["assignment_id"])
        except (OSError, sqlite3.Error, PolicyStoreError, TypeError, ValueError):
            raise AuthorizationError(DENIED) from None

    def list_assignments(self):
        with closing(self._connect(readonly=True)) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT subject_id, role, assignment_id, assigned_at FROM role_assignments ORDER BY subject_id")]


def _resolve_subject(username, *, active):
    for row in IdentityStore().subjects():
        if row["username"] == username and (not active or row["disabled_at"] is None):
            return row["subject_id"]
    raise PolicyStoreError("Subject not found or not eligible.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="FinSight local RBAC administration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("roles")
    sub.add_parser("list")
    for command in ("assign", "unassign"):
        p = sub.add_parser(command)
        p.add_argument("--username", required=True)
        if command == "assign":
            p.add_argument("--role", required=True, choices=tuple(ROLE_TOOLS))
    args = parser.parse_args(argv)
    store = PolicyStore()
    from finsight.admin_audit import AdminAuditError, run_admin

    def audited(action, operation):
        return run_admin(action, operation, rejected=(PolicyStoreError, IdentityStoreError))

    def initialize(prepare):
        prepare()
        store.initialize()

    def assign(prepare):
        return store.assign(_resolve_subject(args.username, active=True), args.role,
                            _audit_prepare=prepare)

    def unassign(prepare):
        if not store.unassign(_resolve_subject(args.username, active=False), _audit_prepare=prepare):
            raise PolicyStoreError("Role assignment not found.")

    try:
        if args.command == "init":
            audited("policy_init", initialize)
            print("Policy store initialized. No roles assigned by default.")
        elif args.command == "roles":
            print(json.dumps({role: sorted(tools) for role, tools in ROLE_TOOLS.items()}, indent=2))
        elif args.command == "list":
            print(json.dumps(store.list_assignments(), indent=2))
        elif args.command == "assign":
            a = audited("assign_role", assign)
            print("Role assigned:", a.role)
            print("Authorized MCP tools:", len(a.allowed_tools))
        elif args.command == "unassign":
            audited("remove_role", unassign)
            print("Role removed.")
        return 0
    except (PolicyStoreError, IdentityStoreError, AdminAuditError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("Local policy or identity store unavailable.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

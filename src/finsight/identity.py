"""Local identity and machine-generated bearer credential foundation.

This module is a verifier and enrollment utility, not MCP transport access
control. The local OS account owns the store; never accept its path from an
untrusted request. Verification and trusted store APIs remain independent of
PostgreSQL; mutating operator CLI commands require the dedicated audit writer.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import getpass
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import time
import uuid
import warnings
from typing import Callable

SCHEMA_VERSION = 1
DEFAULT_STORE = Path.home() / ".finsight-mcp" / "identity.sqlite3"
MAX_TTL_SECONDS = 7 * 24 * 60 * 60
USERNAME = re.compile(r"[a-z][a-z0-9_.-]{2,63}", re.ASCII)
CREDENTIAL_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
TOKEN = re.compile(r"fs1_([0-9a-f]{32})\.([A-Za-z0-9_-]{43})", re.ASCII)
AUTH_FAILURE = "Authentication failed."
_DUMMY_DIGEST = bytes(32)

_SCHEMA = """
CREATE TABLE subjects (
    subject_id TEXT PRIMARY KEY NOT NULL,
    username TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL,
    disabled_at INTEGER
);
CREATE TABLE credentials (
    credential_id TEXT PRIMARY KEY NOT NULL,
    subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
    token_digest BLOB NOT NULL CHECK(length(token_digest) = 32),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK(expires_at > created_at),
    revoked_at INTEGER
);
CREATE INDEX credential_subject_idx ON credentials(subject_id);
PRAGMA user_version = 1;
"""


class IdentityStoreError(RuntimeError):
    """Sanitized local operator error."""


class AuthenticationError(RuntimeError):
    """Uniform denial for all invalid credentials or unavailable stores."""


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    subject_id: str
    username: str
    credential_id: str
    authenticated_at: int
    expires_at: int

    def public_metadata(self) -> dict:
        """Safe local display; never places the presented secret in context."""
        return {
            "subject_id": self.subject_id,
            "username": self.username,
            "credential_id": self.credential_id,
            "authentication_method": "local_generated_bearer_v1",
            "authenticated_at_utc": _utc(self.authenticated_at),
            "expires_at_utc": _utc(self.expires_at),
        }


@dataclass(frozen=True, slots=True)
class IssuedCredential:
    credential_id: str
    expires_at: int
    # Exclude the bearer secret from repr/logging.
    token: str = field(repr=False, compare=False)


def _utc(value: int) -> str:
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _username(value: str) -> str:
    if not isinstance(value, str) or not USERNAME.fullmatch(value):
        raise IdentityStoreError("Use a lowercase username, 3–64 ASCII characters.")
    return value


def _digest(token: str) -> bytes:
    # This is NOT password hashing. Tokens contain 256 bits of CSPRNG entropy.
    return hashlib.sha256(token.encode("ascii")).digest()


class IdentityStore:
    def __init__(self, path: Path = DEFAULT_STORE, *,
                 clock: Callable[[], float] = time.time):
        self.path = Path(path).expanduser().absolute()
        self._clock = clock

    def _now(self) -> int:
        return int(self._clock())

    def _check_path(self, *, directory_only: bool = False) -> None:
        paths = [self.path.parent]
        if not directory_only:
            paths.append(self.path)
        for p in paths:
            if p.is_symlink():
                raise IdentityStoreError("Identity store must not be a symbolic link.")
            info = p.stat()
            if p == self.path.parent:
                if not stat.S_ISDIR(info.st_mode):
                    raise IdentityStoreError("Identity store directory is invalid.")
            elif not stat.S_ISREG(info.st_mode):
                raise IdentityStoreError("Identity store must be a regular file.")
            if os.name == "posix":
                if info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise IdentityStoreError("Identity store must be owner-only.")

    def initialize(self) -> None:
        """Explicit one-time initialization; never replace an existing DB."""
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check_path(directory_only=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise IdentityStoreError("Identity store already exists; not replaced.") from None
        os.close(fd)
        # If initialization fails, retain the incomplete DB rather than silently
        # replacing any identity records on a subsequent attempt.
        try:
            with closing(sqlite3.connect(self.path)) as conn:
                conn.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")
        except sqlite3.Error:
            raise IdentityStoreError("Identity store initialization failed.") from None

    def _connect(self, *, readonly: bool = False) -> sqlite3.Connection:
        self._check_path()
        access = "ro" if readonly else "rw"
        conn = sqlite3.connect(self.path.as_uri() + "?mode=" + access,
                               uri=True, timeout=5)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise IdentityStoreError("Unsupported identity store schema.")
            return conn
        except BaseException:
            conn.close()
            raise

    def create_subject(self, username: str, *, _audit_prepare=None) -> str:
        username = _username(username)
        subject_id = uuid.uuid4().hex
        try:
            with closing(self._connect()) as conn, conn:
                conn.execute(
                    "INSERT INTO subjects(subject_id, username, created_at) VALUES (?, ?, ?)",
                    (subject_id, username, self._now()),
                )
                if _audit_prepare is not None:
                    _audit_prepare(target_subject_id=subject_id)
        except sqlite3.IntegrityError:
            raise IdentityStoreError("Username already exists; not replaced.") from None
        return subject_id

    def issue(self, username: str, ttl_seconds: int = 8 * 3600, *, _audit_prepare=None) -> IssuedCredential:
        username = _username(username)
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= MAX_TTL_SECONDS:
            raise IdentityStoreError("Credential lifetime must be between 1 second and 7 days.")
        now = self._now()
        cid = uuid.uuid4().hex
        token = f"fs1_{cid}.{secrets.token_urlsafe(32)}"
        with closing(self._connect()) as conn, conn:
            # Serialize subject status check and credential insert.
            conn.execute("BEGIN IMMEDIATE")
            subject = conn.execute(
                "SELECT subject_id FROM subjects WHERE username = ? AND disabled_at IS NULL",
                (username,),
            ).fetchone()
            if subject is None:
                raise IdentityStoreError("Cannot issue credential for this subject.")
            conn.execute(
                """INSERT INTO credentials
                (credential_id, subject_id, token_digest, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)""",
                (cid, subject["subject_id"], _digest(token), now, now + ttl_seconds),
            )
            if _audit_prepare is not None:
                _audit_prepare(target_subject_id=subject["subject_id"], target_credential_id=cid)
        return IssuedCredential(cid, now + ttl_seconds, token)

    def authenticate(self, token: str) -> AuthenticatedPrincipal:
        """Verify every presented token from the trusted local identity store."""
        if not isinstance(token, str) or len(token) != 80:
            raise AuthenticationError(AUTH_FAILURE)
        match = TOKEN.fullmatch(token)
        if match is None:
            raise AuthenticationError(AUTH_FAILURE)
        cid = match.group(1)
        supplied_digest = _digest(token)
        try:
            with closing(self._connect(readonly=True)) as conn:
                row = conn.execute(
                    """SELECT c.credential_id, c.token_digest, c.created_at,
                    c.expires_at, c.revoked_at, s.subject_id, s.username, s.disabled_at
                    FROM credentials c JOIN subjects s USING(subject_id)
                    WHERE c.credential_id = ?""", (cid,),
                ).fetchone()
            stored_digest = row["token_digest"] if row is not None else None
            valid_stored_digest = isinstance(stored_digest, bytes) and len(stored_digest) == 32
            expected = stored_digest if valid_stored_digest else _DUMMY_DIGEST
            valid_digest = hmac.compare_digest(supplied_digest, expected)
            now = self._now()
            if (row is None or not valid_stored_digest or not valid_digest
                    or row["revoked_at"] is not None or row["disabled_at"] is not None
                    or not row["created_at"] <= now < row["expires_at"]):
                raise AuthenticationError(AUTH_FAILURE)
            return AuthenticatedPrincipal(
                row["subject_id"], row["username"], cid, now, row["expires_at"],
            )
        except (OSError, sqlite3.Error, IdentityStoreError, TypeError, ValueError, OverflowError):
            raise AuthenticationError(AUTH_FAILURE) from None

    def revoke(self, credential_id: str, *, _audit_prepare=None) -> bool:
        if not isinstance(credential_id, str) or not CREDENTIAL_ID.fullmatch(credential_id):
            raise IdentityStoreError("Invalid credential ID.")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                "UPDATE credentials SET revoked_at = ? WHERE credential_id = ? AND revoked_at IS NULL",
                (self._now(), credential_id),
            )
            changed = result.rowcount == 1
            if changed and _audit_prepare is not None:
                subject = conn.execute("SELECT subject_id FROM credentials WHERE credential_id=?",
                                       (credential_id,)).fetchone()
                _audit_prepare(target_subject_id=subject["subject_id"], target_credential_id=credential_id)
            return changed

    def disable_subject(self, username: str, *, _audit_prepare=None) -> bool:
        username = _username(username)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                "UPDATE subjects SET disabled_at = ? WHERE username = ? AND disabled_at IS NULL",
                (self._now(), username),
            )
            changed = result.rowcount == 1
            if changed and _audit_prepare is not None:
                subject = conn.execute("SELECT subject_id FROM subjects WHERE username=?",
                                       (username,)).fetchone()
                _audit_prepare(target_subject_id=subject["subject_id"])
            return changed

    def subjects(self) -> list[dict]:
        with closing(self._connect(readonly=True)) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT subject_id, username, created_at, disabled_at FROM subjects ORDER BY username"
            )]

    def credentials(self, username: str) -> list[dict]:
        username = _username(username)
        with closing(self._connect(readonly=True)) as conn:
            return [dict(row) for row in conn.execute(
                """SELECT c.credential_id, c.created_at, c.expires_at, c.revoked_at
                FROM credentials c JOIN subjects s USING(subject_id)
                WHERE s.username = ? ORDER BY c.created_at, c.credential_id""", (username,),
            )]


def _read_secret() -> str:
    # Refuse getpass fallbacks that would echo the token.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass("FinSight credential (hidden): ")


def main(argv: list[str] | None = None) -> int:
    import json
    parser = argparse.ArgumentParser(description="FinSight local identity administration and verification")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    for command in ("create-user", "issue-token", "disable-user", "list-tokens"):
        p = commands.add_parser(command)
        p.add_argument("--username", required=True)
        if command == "issue-token":
            p.add_argument("--ttl-hours", type=int, default=8, choices=range(1, 169), metavar="1-168")
    p = commands.add_parser("revoke-token")
    p.add_argument("--credential-id", required=True)
    commands.add_parser("list-users")
    commands.add_parser("verify")
    args = parser.parse_args(argv)
    store = IdentityStore()
    # Import at CLI entry, avoiding dependency/circular imports for the
    # read-only verifier and trusted in-process store APIs.
    from finsight.admin_audit import AdminAuditError, run_admin

    def audited(action, operation):
        return run_admin(action, operation, rejected=(IdentityStoreError,))

    def initialize(prepare):
        prepare()
        store.initialize()

    def issue(prepare):
        if not sys.stdout.isatty():
            raise IdentityStoreError("Issue credentials only in an interactive terminal.")
        return store.issue(args.username, args.ttl_hours * 3600, _audit_prepare=prepare)

    def revoke(prepare):
        if not store.revoke(args.credential_id, _audit_prepare=prepare):
            raise IdentityStoreError("Credential not found or already revoked.")

    def disable(prepare):
        if not store.disable_subject(args.username, _audit_prepare=prepare):
            raise IdentityStoreError("Subject not found or already disabled.")

    try:
        if args.command == "init":
            audited("identity_init", initialize)
            print("Identity store initialized in your local user profile.")
        elif args.command == "create-user":
            print("Subject created:", audited("create_subject", lambda prepare:
                  store.create_subject(args.username, _audit_prepare=prepare)))
        elif args.command == "issue-token":
            issued = audited("issue_credential", issue)
            print("Credential ID:", issued.credential_id)
            print("Expires (UTC):", _utc(issued.expires_at))
            print("Copy the generated credential to a secure credential manager. It is displayed once.")
            print(issued.token)
        elif args.command == "verify":
            principal = store.authenticate(_read_secret())
            print("Authentication successful.")
            print(json.dumps(principal.public_metadata(), indent=2))
        elif args.command == "revoke-token":
            audited("revoke_credential", revoke)
            print("Credential revoked.")
        elif args.command == "disable-user":
            audited("disable_subject", disable)
            print("Subject disabled.")
        elif args.command == "list-users":
            print(json.dumps(store.subjects(), indent=2))
        elif args.command == "list-tokens":
            print(json.dumps(store.credentials(args.username), indent=2))
        return 0
    except AuthenticationError:
        print(AUTH_FAILURE, file=sys.stderr)
        return 1
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        print("Credential input cancelled or secure terminal input unavailable.", file=sys.stderr)
        return 1
    except (IdentityStoreError, AdminAuditError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (sqlite3.Error, OSError):
        print("Identity store unavailable. Check local setup and permissions.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

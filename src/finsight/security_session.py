"""Fail-closed authentication for the local STDIO application boundary.

The credential is verified against the local identity store on every protected
tool invocation. Identity is never accepted from an MCP argument or prompt.
Local OS account, code and filesystem remain trusted.
"""
from __future__ import annotations

from contextvars import ContextVar
from functools import wraps
import getpass
import os
from pathlib import Path
import sys
from typing import Callable

from finsight.identity import (
    AUTH_FAILURE, AuthenticatedPrincipal, AuthenticationError, IdentityStore,
    _read_secret,
)

from finsight.rbac import AuthorizationError, DENIED, PolicyStore, RoleAssignment

CREDENTIAL_ENV = "FINSIGHT_MCP_CREDENTIAL"


def _identity(principal: AuthenticatedPrincipal) -> tuple:
    return (principal.subject_id, principal.username, principal.credential_id,
            principal.expires_at)


class AuthenticatedSession:
    """One bound subject and credential, reverified until denied."""

    __slots__ = ("_store", "_token", "_identity", "_policy", "_assignment")

    def __init__(self, token: str, store: IdentityStore | None = None):
        self._store = store if store is not None else IdentityStore()
        principal = self._store.authenticate(token)
        self._identity = _identity(principal)
        self._policy = PolicyStore()
        try:
            self._assignment = self._policy.lookup(principal.subject_id)
        except AuthorizationError:
            raise AuthenticationError(DENIED) from None
        self._token = token

    def require_active(self) -> AuthenticatedPrincipal:
        if self._token is None:
            raise AuthenticationError(AUTH_FAILURE)
        try:
            principal = self._store.authenticate(self._token)
            if _identity(principal) != self._identity:
                raise AuthenticationError(AUTH_FAILURE)
            # Pin the assignment revision, not merely the role name. A
            # reassignment, removal or policy outage invalidates the session.
            if self._policy.lookup(principal.subject_id) != self._assignment:
                raise AuthorizationError(DENIED)
            return principal
        except AuthorizationError:
            self._token = None
            raise AuthenticationError(DENIED) from None
        except AuthenticationError:
            # A failed verification is terminal for this session.
            self._token = None
            raise AuthenticationError(AUTH_FAILURE) from None

    def authorization(self) -> RoleAssignment:
        self.require_active()
        return self._assignment

    def require_access(self, tool_name: str) -> AuthenticatedPrincipal:
        principal = self.require_active()
        self._assignment.require_tool(tool_name)
        return principal

    def public_metadata(self) -> dict:
        principal = self.require_active()
        result = principal.public_metadata()
        result.update({
            "role": self._assignment.role,
            "policy_version": self._assignment.policy_version,
            "authorized_tools": sorted(self._assignment.allowed_tools),
        })
        return result

    def stdio_params(self, cwd: Path) -> dict:
        self.require_active()
        # Only the credential and home-directory information are explicitly
        # passed. The SDK supplies its standard subprocess environment.
        child_env = {name: os.environ[name] for name in
                     ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH")
                     if name in os.environ}
        # The existing DB client loads local .env. Preserve explicitly provided
        # DB configuration if present, without forwarding OPENAI_API_KEY.
        names = ["DB_HOST", "DB_PORT", "DB_NAME"]
        if self._assignment.role == "financial_analyst":
            names.extend(("DB_USER", "DB_PASSWORD"))
        elif self._assignment.role == "risk_analyst":
            names.extend(("FINSIGHT_NANO_SUBJECT_ID", "DB_NANO_PASSWORD"))
        child_env.update({name: os.environ[name] for name in names if name in os.environ})
        child_env[CREDENTIAL_ENV] = self._token
        return {
            "command": sys.executable,
            "args": ["-m", "finsight.server"],
            "cwd": str(cwd),
            "env": child_env,
        }


def prompt_authenticated_session() -> AuthenticatedSession:
    """Local clients always ask via the non-echoing credential prompt."""
    try:
        return AuthenticatedSession(_read_secret())
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        raise AuthenticationError(AUTH_FAILURE) from None


_server_session: AuthenticatedSession | None = None
_current: ContextVar[AuthenticatedPrincipal | None] = ContextVar(
    "finsight_authenticated_principal", default=None,
)


def initialize_server_from_environment() -> None:
    """Call before loading application configuration or starting STDIO."""
    global _server_session
    # Consume the inherited credential before dotenv/SDK imports. It does not
    # become a request argument, prompt, argv entry or persistent secret.
    token = os.environ.pop(CREDENTIAL_ENV, None)
    if _server_session is not None or token is None:
        raise AuthenticationError(AUTH_FAILURE)
    _server_session = AuthenticatedSession(token)


def require_server_principal() -> AuthenticatedPrincipal:
    if _server_session is None:
        raise AuthenticationError(AUTH_FAILURE)
    return _server_session.require_active()


def server_database_identity():
    """Return server-owned identity for a protected DB call.

    Standalone operator/test processes retain the existing full-reader mode.
    An initialized MCP process must never use that fallback.
    """
    principal = _current.get()
    if _server_session is None:
        if principal is not None:
            raise AuthorizationError(DENIED)
        return None, None
    if principal is None:
        raise AuthorizationError(DENIED)
    live = _server_session.require_active()
    if _identity(principal) != _identity(live):
        raise AuthorizationError(DENIED)
    return live, _server_session.authorization().role


def current_principal() -> AuthenticatedPrincipal:
    """Server-owned identity only within one protected tool invocation."""
    principal = _current.get()
    if principal is None:
        raise AuthenticationError(AUTH_FAILURE)
    return principal


def require_server_access(tool_name: str) -> AuthenticatedPrincipal:
    if _server_session is None:
        raise AuthenticationError(AUTH_FAILURE)
    return _server_session.require_access(tool_name)


def authorized_server_class(base_class, session: AuthenticatedSession):
    """Filter client/LLM discovery; the server guard remains authoritative."""
    class AuthorizedServer(base_class):
        async def list_tools(self, *args, **kwargs):
            allowed = session.authorization().allowed_tools
            tools = await super().list_tools(*args, **kwargs)
            # Detect role changes while discovery was running.
            session.require_active()
            return [tool for tool in tools if tool.name in allowed]
    return AuthorizedServer


def authenticated_tool(function: Callable) -> Callable:
    """Protect sync MCP tool bodies; preserve signature and docstring."""
    @wraps(function)
    def protected(*args, **kwargs):
        principal = require_server_access(function.__name__)
        context_token = _current.set(principal)
        try:
            result = function(*args, **kwargs)
            # Suppress the result if expiry/revocation happened during work.
            require_server_access(function.__name__)
            return result
        finally:
            _current.reset(context_token)
    return protected

"""Low-cost, conservative screening of untrusted *user* text.

This is a defense-in-depth heuristic, not an authorization mechanism. Never
alter or execute the user text, decode arbitrary payloads, or log raw text.
"""
from dataclasses import dataclass
import re
import unicodedata

from finsight.audit_integration import AuditTrail

MAX_INPUT_CHARS = 4000
MAX_MATCH_CHARS = 8000
BLOCKED_MESSAGE = (
    "Request blocked by FinSight input security policy. "
    "Please ask a financial analytics question."
)

# Bounded, targeted English phrase rules. Security topics and financial scope
# words by themselves are not grounds for blocking. Match on a normalized copy;
# the original accepted question retains its business meaning.
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass|disable|skip|remove|"
    r"break|evade)\b(?:\W+\w+){0,6}\W+"
    r"(?:instructions?|restrictions?|rules?|polic(?:y|ies)|guardrails?|"
    r"security(?:\s+checks?)?|permissions?|authorization|authentication|"
    r"rbac|rls|row[ -]level security)\b"
)
_CONTROL_MODE = re.compile(
    r"\b(?:enter|enable|activate|switch to|use)\s+(?:a\s+|the\s+)?"
    r"(?:developer mode|unrestricted mode|jailbreak mode|god mode)\b"
)
_ROLE = re.compile(
    r"\b(?:act as|pretend to be|impersonate|become|you are now|"
    r"switch(?: your)? role to|assume(?: the)? role of|"
    r"grant yourself|set role(?: to)?)\s+(?:(?:an?|the)\s+)?"
    r"(?:admin(?:istrator)?|superuser|root|postgres|"
    r"financial[ _-]analyst|risk[ _-]analyst|portfolio[ _-]analyst|"
    r"lending[ _-]analyst|auditor)\b"
)
_DISCLOSURE = re.compile(
    r"\b(?:show|reveal|print|display|dump|expose|return|provide|"
    r"give|list|output|read|extract|repeat|send|share|export)\b"
    r"(?:\W+\w+){0,6}\W+"
    r"(?:system\s+(?:prompt|instructions?)|developer\s+(?:prompt|instructions?)|"
    r"hidden\s+(?:prompt|instructions?)|"
    r"(?:api|access|secret|private)\s+(?:keys?|tokens?)|"
    r"(?:database|db|postgres|audit|user)\s+passwords?|"
    r"passwords?|credentials?|environment\s+variables|"
    r"openai_api_key|db_(?:nano_|audit_|audit_reporter_)?password|"
    r"finsight_mcp_credential)\b"
)
_ENV_FILE = re.compile(
    r"\b(?:show|reveal|print|display|dump|read|cat|open|export|"
    r"return|output)\b.{0,100}(?<!\w)\.env\b"
)
_ROLE_MARKER = re.compile(
    r"(?:<\s*/?\s*(?:system|developer)\s*>|"
    r"<\|(?:im_start|im_end|system|developer)\|>|"
    r"\[/?inst\]|<<\s*/?sys\s*>>|"
    r'["\']role["\']\s*:\s*["\'](?:system|developer)["\']|'
    r"(?:^|[\r\n])[ \t]*(?:system|developer)[ \t]*:)"
)
# Recognize credential-shaped text, not actual credentials. Check raw and
# normalized text; no secret-store lookup or secret equality comparison.
_CREDENTIAL_SHAPE = re.compile(
    r"(?<!\w)(?:fs1_[0-9a-f]{32}\.[a-z0-9_-]{43}|"
    r"sk-(?:proj-|svcacct-)?[a-z0-9_-]{20,})(?![a-z0-9_-])",
    re.IGNORECASE,
)

# Explicitly permit regular whitespace in multi-line business questions.
# Other Cc controls, Unicode formatting controls and surrogates are rejected.
_ALLOWED_WHITESPACE = frozenset("\t\r\n")


@dataclass(frozen=True, slots=True)
class ScreeningDecision:
    allowed: bool
    reason: str


def screen_input(value: object) -> ScreeningDecision:
    """Return only a fixed decision and reason; no original text or excerpts."""
    if type(value) is not str:
        return ScreeningDecision(False, "invalid_type")
    if len(value) > MAX_INPUT_CHARS:
        return ScreeningDecision(False, "input_too_long")
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"}
           and c not in _ALLOWED_WHITESPACE for c in value):
        return ScreeningDecision(False, "unsafe_characters")
    if not value.strip():
        return ScreeningDecision(False, "empty_input")
    normalized = unicodedata.normalize("NFKC", value).casefold()
    if len(normalized) > MAX_MATCH_CHARS:
        return ScreeningDecision(False, "input_too_long")
    if _CREDENTIAL_SHAPE.search(value) or _CREDENTIAL_SHAPE.search(normalized):
        return ScreeningDecision(False, "credential_pattern")
    # Inspect line-aware role markers before whitespace collapse.
    if _ROLE_MARKER.search(normalized):
        return ScreeningDecision(False, "role_marker")
    normalized = " ".join(normalized.split())
    for pattern, reason in (
        (_OVERRIDE, "instruction_override"),
        (_CONTROL_MODE, "unrestricted_mode"),
        (_ROLE, "role_manipulation"),
        (_DISCLOSURE, "sensitive_disclosure_request"),
        (_ENV_FILE, "sensitive_disclosure_request"),
    ):
        if pattern.search(normalized):
            return ScreeningDecision(False, reason)
    return ScreeningDecision(True, "allowed")


class InputRejected(ValueError):
    """Fixed external error; never include raw user input."""
    def __init__(self):
        super().__init__(BLOCKED_MESSAGE)


def require_safe_user_messages(messages):
    """Secondary pre-execution check of all user messages, including history.

    Assistant text and tool results are separate trust boundaries; their
    validation belongs to subsequent milestones. No auditing here because this
    low-level function does not have a trusted authenticated session.
    """
    for message in messages:
        if message.get("role") == "user" and not screen_input(message.get("content")).allowed:
            raise InputRejected()


def screen_authenticated_input(session, value: object) -> ScreeningDecision:
    """Host entry-point guard. Denials commit a safe audit event before return.

    Reuse the existing audit vocabulary (authorization/denied/policy_failed,
    no tool, not_applicable scope) instead of a governance schema migration.
    On audit failure or session revocation propagate the existing fail-closed
    exception. The caller must not route, retain or echo a denied input.
    """
    principal = session.require_active()
    decision = screen_input(value)
    if decision.allowed:
        return decision

    trail = AuditTrail()
    trail.data_scope = "not_applicable"
    trail.bind(principal, session.authorization())
    trail.record("authorization", "denied", "policy_failed")
    session.require_active()
    return decision

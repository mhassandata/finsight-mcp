"""Explicit identity -> PostgreSQL login binding for the Nano Loan pilot.

All configuration is trusted local operator configuration, never a tool
argument. A missing or mismatched restricted assignment cannot fall back
to the full reader. The local OS account remains trusted.
"""
from dataclasses import dataclass
import re
from typing import Mapping

from finsight.rbac import AuthorizationError, DENIED

FULL_DB = "finsight_reader"
NANO_DB = "finsight_nano_reader"
NANO_SCOPE = {
    "scope_type": "product", "product_ids": [1],
    "label": "Nano Loan only", "database_role": NANO_DB,
}


@dataclass(frozen=True, slots=True)
class DataEntitlement:
    database_role: str
    scoped: bool

    def metadata(self):
        if self.scoped:
            return {**NANO_SCOPE, "product_ids": [1]}
        return {"scope_type": "all_products", "label": "All products",
                "database_role": FULL_DB}


def resolve_entitlement(principal, role, env: Mapping[str, str]):
    """Resolve only a trusted authenticated principal or local operator mode."""
    if principal is None:
        if role is not None:
            raise AuthorizationError(DENIED)
        return DataEntitlement(FULL_DB, False)
    if role == "financial_analyst":
        return DataEntitlement(FULL_DB, False)
    binding = env.get("FINSIGHT_NANO_SUBJECT_ID", "")
    if (role == "risk_analyst" and re.fullmatch(r"[0-9a-f]{32}", binding)
            and principal.subject_id == binding and principal.username == "demo_risk"):
        return DataEntitlement(NANO_DB, True)
    raise AuthorizationError(DENIED)


def database_credentials(entitlement, env: Mapping[str, str]):
    if entitlement == DataEntitlement(FULL_DB, False):
        if env.get("DB_USER") != FULL_DB or not env.get("DB_PASSWORD"):
            raise AuthorizationError(DENIED)
        return FULL_DB, env["DB_PASSWORD"]
    if entitlement == DataEntitlement(NANO_DB, True) and env.get("DB_NANO_PASSWORD"):
        return NANO_DB, env["DB_NANO_PASSWORD"]
    raise AuthorizationError(DENIED)


def require_nano_scope(payload):
    """Validate server-authored scope before rendering any financial values."""
    if (not isinstance(payload, dict) or payload.get("data_scope") != NANO_SCOPE
            or payload.get("data_source") != "synthetic"):
        raise AuthorizationError(DENIED)
    return payload

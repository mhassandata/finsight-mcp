"""Immutable local dashboard presentation policy.

This policy only narrows UI actions. ApplicationSession and authenticated
MCP/RLS remain authoritative. No role, scope, question text, or raw tool
arguments are supplied by a browser to resolve a privileged example.
"""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class Example:
    example_id: str
    label: str
    question: str
    requires_verified_context: bool = False


@dataclass(frozen=True, slots=True)
class WorkspacePolicy:
    role: str
    scope: str
    role_label: str
    scope_label: str
    pages: tuple[str, ...]
    examples: tuple[Example, ...]

    def allows_page(self, page):
        return type(page) is str and page in self.pages

    def resolve_example(self, example_id, *, context_state):
        if type(example_id) is not str:
            return None
        for example in self.examples:
            if example.example_id == example_id:
                if example.requires_verified_context and context_state != "verified":
                    return None
                return example
        return None


_POLICIES = MappingProxyType({
    "financial_analyst": WorkspacePolicy(
        "financial_analyst", "all_products", "Financial Analyst", "All products",
        ("Portfolio conversation", "Financial KPIs", "Session overview"),
        (
            Example("full_latest_glp", "Latest portfolio", "What is our latest available GLP?"),
            Example("full_historical_glp", "Historical portfolio", "What was our GLP in October 2026?"),
            Example("full_par30_followup", "PAR30 follow-up", "And what about PAR30?", True),
            Example("full_monthly_collections", "Monthly collections", "What was our fee collection in November 2026?"),
            Example("full_risk_comparison", "Risk comparison", "Compare PAR30 between September and November 2026."),
        ),
    ),
    "risk_analyst": WorkspacePolicy(
        "risk_analyst", "nano_loan", "Risk Analyst", "Nano Loan only (product 1)",
        ("Nano risk conversation", "Nano risk KPIs", "Session overview"),
        (
            Example("nano_glp", "Gross loan portfolio", "What is our GLP?"),
            Example("nano_par30", "Portfolio at risk", "What is our PAR30?"),
            Example("nano_delinquency", "Delinquency rate", "What is our delinquency rate?"),
            Example("nano_active_loans", "Active loans", "Active loans"),
        ),
    ),
})


def policy_for(role, scope):
    """Resolve from an already authenticated session view; fail closed."""
    if type(role) is not str or type(scope) is not str:
        raise ValueError("Unrecognized dashboard role or scope.")
    policy = _POLICIES.get(role)
    if policy is None or policy.scope != scope:
        raise ValueError("Unrecognized dashboard role or scope.")
    return policy

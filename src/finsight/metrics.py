import json
from dataclasses import dataclass, asdict
from types import MappingProxyType


REGISTRY_VERSION = "1.1.0"

LOANS = "lending.fact_loans"
REPAYMENTS = "lending.fact_repayments"
SNAPSHOT = "lending.fact_loan_snapshot"

LENDING_TOOL = "get_lending_summary"
PORTFOLIO_TOOL = "get_portfolio_summary"
RISK_TOOL = "get_risk_summary"

LATEST = "Use the latest available snapshot reporting date."
AS_OF = "Include transactions through the reporting date."
OPEN_ONLY = "Include only loans with loan_status = 'open'."
ALL_STATUS = "Include all loan statuses."
ZERO_DENOMINATOR = "Return null when the denominator is zero."
ROUND_RATE = "Round percentage to two decimal places."


# Temporal business rules describe the target historical calculation.
# Existing mcp_tool mappings still refer to latest-date tools only.
@dataclass(frozen=True)
class TemporalPolicy:
    metric_type: str
    temporal_scope: str
    current_scope: str
    aggregation: str
    period_rule: str
    comparison_rule: str


FLOW = TemporalPolicy(
    metric_type="flow",
    temporal_scope="date_range",
    current_scope="cumulative_to_latest_snapshot",
    aggregation="sum_or_count_events",
    period_rule=(
        "Aggregate events from start_date through end_date, inclusive, "
        "using loan_datetime for issuance or repayment_datetime for collections. "
        "Require confirmed transaction coverage for the full requested period. "
        "Do not substitute a cumulative value for a period total."
    ),
    comparison_rule="Compare equivalent covered periods; use period totals.",
)

STOCK = TemporalPolicy(
    metric_type="stock",
    temporal_scope="as_of_date",
    current_scope="latest_snapshot",
    aggregation="snapshot_balance_or_count",
    period_rule=(
        "Use the exact requested snapshot date (period end for monthly reporting). "
        "Do not sum daily balances or counts across dates. "
        "If the requested snapshot is missing, report unavailable."
    ),
    comparison_rule="Compare closing positions at equivalent period ends.",
)

SNAPSHOT_RATIO = TemporalPolicy(
    metric_type="ratio",
    temporal_scope="as_of_date",
    current_scope="latest_snapshot",
    aggregation="ratio_of_snapshot_components",
    period_rule=(
        "Recalculate numerator and denominator at the same exact snapshot date. "
        "Do not sum or average daily percentages. "
        "Return null for a zero denominator; report missing snapshots as unavailable."
    ),
    comparison_rule="Report changes in percentage points; label relative growth separately.",
)

CUMULATIVE_RATIO = TemporalPolicy(
    metric_type="ratio",
    temporal_scope="cumulative_as_of_date",
    current_scope="cumulative_to_latest_snapshot",
    aggregation="ratio_of_cumulative_components",
    period_rule=(
        "Use cumulative collections and cumulative disbursements or applied fees "
        "through the same as-of date, with confirmed complete history from inception. "
        "Return null for a zero denominator. "
        "Do not treat period collections divided by period issuance as a recovery "
        "rate for loans issued in that period; cohort recovery is not supported."
    ),
    comparison_rule="Compare cumulative rates at period ends in percentage points.",
)

SNAPSHOT_AVERAGE = TemporalPolicy(
    metric_type="average",
    temporal_scope="as_of_date",
    current_scope="latest_snapshot",
    aggregation="average_of_snapshot_rows",
    period_rule=(
        "Calculate the average across eligible open loans at the exact snapshot date. "
        "Do not average daily averages or substitute another date. "
        "Return null if no eligible values exist."
    ),
    comparison_rule="Compare snapshot averages in the metric's original unit.",
)

DISTRIBUTION = TemporalPolicy(
    metric_type="distribution",
    temporal_scope="as_of_date",
    current_scope="latest_snapshot",
    aggregation="group_snapshot_rows",
    period_rule=(
        "Group eligible open loans into registered DPD buckets at one exact snapshot date. "
        "Do not combine daily snapshots. Report missing snapshots as unavailable."
    ),
    comparison_rule="Compare corresponding DPD buckets at each period end.",
)


@dataclass(frozen=True)
class BusinessMetric:
    metric_id: str
    display_name: str
    category: str
    definition: str
    formula: str
    unit: str
    synonyms: tuple[str, ...]
    calculation_rules: tuple[str, ...]
    source_tables: tuple[str, ...]
    mcp_tool: str
    response_key: str
    temporal: TemporalPolicy

    def to_dict(self) -> dict:
        return asdict(self)


_METRICS = [

    # ==========================================
    # LENDING ANALYTICS
    # ==========================================

    BusinessMetric(
        metric_id="total_loans",
        display_name="Total Loans",
        category="lending",
        definition="Total number of loans issued.",
        formula="COUNT(*)",
        unit="loans",
        synonyms=("loan count", "issued loans", "total loans"),
        calculation_rules=(LATEST, AS_OF),
        source_tables=(LOANS, SNAPSHOT),
        mcp_tool=LENDING_TOOL,
        response_key="total_loans",
        temporal=FLOW,
    ),

    BusinessMetric(
        metric_id="total_disbursement",
        display_name="Total Disbursement",
        category="lending",
        definition="Total principal amount disbursed to borrowers.",
        formula="SUM(disbursement_amount)",
        unit="PKR",
        synonyms=(
            "disbursement",
            "loan issuance amount",
            "total disbursed amount",
        ),
        calculation_rules=(LATEST, AS_OF),
        source_tables=(LOANS, SNAPSHOT),
        mcp_tool=LENDING_TOOL,
        response_key="total_disbursement",
        temporal=FLOW,
    ),

    BusinessMetric(
        metric_id="total_applied_fee",
        display_name="Total Applied Fee",
        category="lending",
        definition="Total fees applied to issued loans.",
        formula="SUM(applied_fee)",
        unit="PKR",
        synonyms=("applied fee", "loan charges", "total applied fee"),
        calculation_rules=(LATEST, AS_OF),
        source_tables=(LOANS, SNAPSHOT),
        mcp_tool=LENDING_TOOL,
        response_key="total_applied_fee",
        temporal=FLOW,
    ),

    BusinessMetric(
        metric_id="principal_collection",
        display_name="Principal Collection",
        category="lending",
        definition="Total loan principal collected from borrowers.",
        formula="SUM(principal_collection)",
        unit="PKR",
        synonyms=(
            "principal repayment",
            "principal recovered",
            "principal collection",
        ),
        calculation_rules=(LATEST, AS_OF),
        source_tables=(REPAYMENTS, SNAPSHOT),
        mcp_tool=LENDING_TOOL,
        response_key="principal_collection",
        temporal=FLOW,
    ),

    BusinessMetric(
        metric_id="fee_collection",
        display_name="Fee Collection",
        category="lending",
        definition="Total loan fees collected from borrowers.",
        formula="SUM(fee_collection)",
        unit="PKR",
        synonyms=("fee repayment", "fees recovered", "fee collection"),
        calculation_rules=(LATEST, AS_OF),
        source_tables=(REPAYMENTS, SNAPSHOT),
        mcp_tool=LENDING_TOOL,
        response_key="fee_collection",
        temporal=FLOW,
    ),

    BusinessMetric(
        metric_id="outstanding_principal",
        display_name="Outstanding Principal",
        category="lending",
        definition="Unpaid principal across all snapshot loan statuses.",
        formula="SUM(outstanding_principal)",
        unit="PKR",
        synonyms=("unpaid principal", "remaining principal"),
        calculation_rules=(LATEST, ALL_STATUS),
        source_tables=(SNAPSHOT,),
        mcp_tool=LENDING_TOOL,
        response_key="outstanding_principal",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="outstanding_fee",
        display_name="Outstanding Fee",
        category="lending",
        definition="Unpaid fees across all snapshot loan statuses.",
        formula="SUM(outstanding_fee)",
        unit="PKR",
        synonyms=("unpaid fees", "remaining fees"),
        calculation_rules=(LATEST, ALL_STATUS),
        source_tables=(SNAPSHOT,),
        mcp_tool=LENDING_TOOL,
        response_key="outstanding_fee",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="total_outstanding",
        display_name="Total Outstanding",
        category="lending",
        definition="Combined unpaid principal and fees across all snapshot statuses.",
        formula="SUM(outstanding_principal + outstanding_fee)",
        unit="PKR",
        synonyms=(
            "total outstanding balance",
            "outstanding amount",
            "total unpaid balance",
        ),
        calculation_rules=(LATEST, ALL_STATUS),
        source_tables=(SNAPSHOT,),
        mcp_tool=LENDING_TOOL,
        response_key="total_outstanding",
        temporal=STOCK,
    ),

    # ==========================================
    # PORTFOLIO ANALYTICS
    # ==========================================

    BusinessMetric(
        metric_id="active_loans",
        display_name="Active Loans",
        category="portfolio",
        definition="Number of loans with open status.",
        formula="COUNT(*) WHERE loan_status = 'open'",
        unit="loans",
        synonyms=("open loans", "active loan count", "ongoing loans"),
        calculation_rules=(LATEST, OPEN_ONLY),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="active_loans",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="closed_loans",
        display_name="Closed Loans",
        category="portfolio",
        definition="Number of loans classified as closed.",
        formula="COUNT(*) WHERE loan_status = 'closed'",
        unit="loans",
        synonyms=("closed loan count", "closed loans"),
        calculation_rules=(LATEST,),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="closed_loans",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="portfolio_total_loans",
        display_name="Portfolio Total Loans",
        category="portfolio",
        definition="Total number of loan records in the latest snapshot.",
        formula="COUNT(*)",
        unit="loans",
        synonyms=("snapshot loan count", "portfolio loan count"),
        calculation_rules=(LATEST, ALL_STATUS),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="total_loans",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="gross_loan_portfolio",
        display_name="Gross Loan Portfolio",
        category="portfolio",
        definition="Total outstanding principal of open loans.",
        formula="SUM(outstanding_principal)",
        unit="PKR",
        synonyms=("GLP", "gross portfolio", "gross loan portfolio"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            "Exclude outstanding fees.",
            "Return zero when no open loan balances exist.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="gross_loan_portfolio",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="portfolio_outstanding_fee",
        display_name="Active Portfolio Outstanding Fee",
        category="portfolio",
        definition="Total unpaid fees of open loans.",
        formula="SUM(outstanding_fee)",
        unit="PKR",
        synonyms=("active loan fees", "portfolio outstanding fee"),
        calculation_rules=(LATEST, OPEN_ONLY),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="outstanding_fee",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="portfolio_total_outstanding",
        display_name="Active Portfolio Total Outstanding",
        category="portfolio",
        definition="Combined outstanding principal and fees of open loans.",
        formula="SUM(outstanding_principal + outstanding_fee)",
        unit="PKR",
        synonyms=("active outstanding balance", "portfolio total outstanding"),
        calculation_rules=(LATEST, OPEN_ONLY),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="total_outstanding",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="avg_outstanding_balance",
        display_name="Average Outstanding Balance",
        category="portfolio",
        definition="Average unpaid principal and fees per open loan.",
        formula="AVG(outstanding_principal + outstanding_fee)",
        unit="PKR",
        synonyms=("average loan balance", "average outstanding"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            "Round to two decimal places.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="avg_outstanding_balance",
        temporal=SNAPSHOT_AVERAGE,
    ),

    BusinessMetric(
        metric_id="principal_recovery_rate",
        display_name="Principal Recovery Rate",
        category="portfolio",
        definition="Percentage of disbursed principal recovered.",
        formula="100 * principal_collection / total_disbursement",
        unit="percent",
        synonyms=(
            "principal recovery",
            "principal collection rate",
            "recovery rate",
            "collection rate",
        ),
        calculation_rules=(
            LATEST,
            AS_OF,
            ZERO_DENOMINATOR,
            ROUND_RATE,
            "Use cumulative collections and disbursements.",
        ),
        source_tables=(LOANS, REPAYMENTS, SNAPSHOT),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="principal_recovery_rate",
        temporal=CUMULATIVE_RATIO,
    ),

    BusinessMetric(
        metric_id="fee_recovery_rate",
        display_name="Fee Recovery Rate",
        category="portfolio",
        definition="Percentage of applied loan fees recovered.",
        formula="100 * fee_collection / total_applied_fee",
        unit="percent",
        synonyms=(
            "fee recovery",
            "fee collection rate",
            "recovery rate",
            "collection rate",
        ),
        calculation_rules=(
            LATEST,
            AS_OF,
            ZERO_DENOMINATOR,
            ROUND_RATE,
        ),
        source_tables=(LOANS, REPAYMENTS, SNAPSHOT),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="fee_recovery_rate",
        temporal=CUMULATIVE_RATIO,
    ),

    BusinessMetric(
        metric_id="loan_closure_rate",
        display_name="Loan Closure Rate",
        category="portfolio",
        definition="Percentage of snapshot loans classified as closed.",
        formula="100 * closed_loans / portfolio_total_loans",
        unit="percent",
        synonyms=("closure rate", "loan closure percentage"),
        calculation_rules=(
            LATEST,
            ALL_STATUS,
            ZERO_DENOMINATOR,
            ROUND_RATE,
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=PORTFOLIO_TOOL,
        response_key="loan_closure_rate",
        temporal=SNAPSHOT_RATIO,
    ),

    # ==========================================
    # RISK ANALYTICS
    # ==========================================

    BusinessMetric(
        metric_id="current_loans",
        display_name="Current Loans",
        category="risk",
        definition="Number of open loans with zero days past due.",
        formula="COUNT(*) WHERE days_past_due = 0",
        unit="loans",
        synonyms=("non-overdue loans", "0 DPD loans"),
        calculation_rules=(LATEST, OPEN_ONLY),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="current_loans",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="overdue_loans",
        display_name="Overdue Loans",
        category="risk",
        definition="Number of open loans with positive days past due.",
        formula="COUNT(*) WHERE days_past_due > 0",
        unit="loans",
        synonyms=("delinquent loans", "past due loans", "overdue loans"),
        calculation_rules=(LATEST, OPEN_ONLY),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="overdue_loans",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="delinquency_rate",
        display_name="Delinquency Rate",
        category="risk",
        definition="Percentage of open loans that are overdue.",
        formula="100 * overdue_loans / active_loans",
        unit="percent",
        synonyms=("overdue rate", "delinquency percentage"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            ZERO_DENOMINATOR,
            ROUND_RATE,
            "Calculate using loan counts, not balances.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="delinquency_rate",
        temporal=SNAPSHOT_RATIO,
    ),

    BusinessMetric(
        metric_id="avg_dpd",
        display_name="Average Days Past Due",
        category="risk",
        definition="Average days past due across all open loans.",
        formula="AVG(days_past_due)",
        unit="days",
        synonyms=("average DPD", "mean DPD", "average overdue days"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            "Include open loans with zero DPD.",
            "Round to two decimal places.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="avg_dpd",
        temporal=SNAPSHOT_AVERAGE,
    ),

    BusinessMetric(
        metric_id="risk_exposure",
        display_name="Risk Exposure",
        category="risk",
        definition="Outstanding principal associated with overdue open loans.",
        formula="SUM(outstanding_principal) WHERE days_past_due > 0",
        unit="PKR",
        synonyms=("overdue principal", "delinquent principal", "risk exposure"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            "Exclude outstanding fees.",
            "This is exposure, not expected credit loss.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="risk_exposure",
        temporal=STOCK,
    ),

    BusinessMetric(
        metric_id="par_30",
        display_name="Portfolio at Risk 30",
        category="risk",
        definition="Percentage of GLP associated with loans overdue beyond 30 days.",
        formula="100 * SUM(outstanding_principal WHERE DPD > 30) / GLP",
        unit="percent",
        synonyms=("PAR30", "PAR 30", "portfolio at risk 30"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            ZERO_DENOMINATOR,
            ROUND_RATE,
            "Strict threshold: DPD > 30.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="par_30",
        temporal=SNAPSHOT_RATIO,
    ),

    BusinessMetric(
        metric_id="par_60",
        display_name="Portfolio at Risk 60",
        category="risk",
        definition="Percentage of GLP associated with loans overdue beyond 60 days.",
        formula="100 * SUM(outstanding_principal WHERE DPD > 60) / GLP",
        unit="percent",
        synonyms=("PAR60", "PAR 60", "portfolio at risk 60"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            ZERO_DENOMINATOR,
            ROUND_RATE,
            "Strict threshold: DPD > 60.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="par_60",
        temporal=SNAPSHOT_RATIO,
    ),

    BusinessMetric(
        metric_id="par_90",
        display_name="Portfolio at Risk 90",
        category="risk",
        definition="Percentage of GLP associated with loans overdue beyond 90 days.",
        formula="100 * SUM(outstanding_principal WHERE DPD > 90) / GLP",
        unit="percent",
        synonyms=("PAR90", "PAR 90", "portfolio at risk 90"),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            ZERO_DENOMINATOR,
            ROUND_RATE,
            "Strict threshold: DPD > 90.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="par_90",
        temporal=SNAPSHOT_RATIO,
    ),

    BusinessMetric(
        metric_id="dpd_distribution",
        display_name="DPD Bucket Distribution",
        category="risk",
        definition="Distribution of open loans and balances by delinquency bucket.",
        formula="GROUP BY DPD bucket",
        unit="distribution",
        synonyms=(
            "DPD buckets",
            "aging analysis",
            "delinquency distribution",
            "loan aging",
        ),
        calculation_rules=(
            LATEST,
            OPEN_ONLY,
            "Buckets: 0, 1-30, 31-60, 61-90, 91+ days.",
            "Return loan counts, principal, fees and total outstanding.",
            "Assumes non-null, non-negative DPD values.",
            "Only populated buckets are returned.",
        ),
        source_tables=(SNAPSHOT,),
        mcp_tool=RISK_TOOL,
        response_key="dpd_distribution",
        temporal=DISTRIBUTION,
    ),
]


# ==========================================
# BUILD IMMUTABLE METRIC REGISTRY
# ==========================================

if len({m.metric_id for m in _METRICS}) != len(_METRICS):
    raise ValueError("Duplicate metric IDs detected.")


METRIC_REGISTRY = MappingProxyType({
    metric.metric_id: metric
    for metric in _METRICS
})


# ==========================================
# REGISTRY FUNCTIONS
# ==========================================

def list_business_metrics(
    category: str | None = None
) -> dict:
    """List all registered business metrics."""

    valid_categories = ("lending", "portfolio", "risk")

    if category is not None:
        category = category.strip().lower()

        if category not in valid_categories:
            return {
                "status": "invalid_category",
                "valid_categories": valid_categories,
            }

    metrics = [
        {
            "metric_id": metric.metric_id,
            "display_name": metric.display_name,
            "category": metric.category,
            "unit": metric.unit,
            "mcp_tool": metric.mcp_tool,
            "metric_type": metric.temporal.metric_type,
            "temporal_scope": metric.temporal.temporal_scope,
            "current_scope": metric.temporal.current_scope,
        }
        for metric in METRIC_REGISTRY.values()
        if category is None or metric.category == category
    ]

    return {
        "status": "success",
        "registry_version": REGISTRY_VERSION,
        "total_metrics": len(metrics),
        "category": category or "all",
        "metrics": metrics,
    }


def get_metric_definition(metric_id: str) -> dict:
    """Return the authoritative definition of a metric."""

    metric_id = metric_id.strip().lower()
    metric = METRIC_REGISTRY.get(metric_id)

    if metric is None:
        return {
            "status": "not_found",
            "metric_id": metric_id,
            "message": "Metric not found in the registry.",
        }

    return {
        "status": "success",
        "registry_version": REGISTRY_VERSION,
        **metric.to_dict(),
    }


if __name__ == "__main__":
    print(json.dumps(list_business_metrics(), indent=4))

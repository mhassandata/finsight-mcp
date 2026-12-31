import sys
from functools import wraps

from finsight.identity import AUTH_FAILURE, AuthenticationError
from finsight.security_session import (
    authenticated_tool as _authenticated_tool,
    initialize_server_from_environment,
)
from finsight.rbac import AuthorizationError, DENIED


# Authenticate before importing MCP or financial modules (which load .env).
# No protocol output is emitted for a denied startup.
if __name__ == "__main__":
    try:
        initialize_server_from_environment()
    except AuthenticationError:
        print(AUTH_FAILURE, file=sys.stderr)
        raise SystemExit(1)


from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from finsight.tool_contracts import (
    INVALID_ARGUMENTS, InvalidToolArguments, guard_tool_arguments,
)


# ==========================================
# MCP AUTHORIZATION ERROR ADAPTER
# ==========================================

def authenticated_tool(function):
    """Preserve security enforcement and expose safe MCP errors."""
    guarded = _authenticated_tool(guard_tool_arguments(function))

    @wraps(guarded)
    def exposed(*args, **kwargs):
        try:
            return guarded(*args, **kwargs)
        except (AuthenticationError, AuthorizationError):
            raise ToolError(DENIED) from None
        except InvalidToolArguments:
            raise ToolError(INVALID_ARGUMENTS) from None
        except Exception:
            # The guarded lifecycle records only a fixed failure code.
            # Never expose raw database/driver exceptions to the MCP host.
            raise ToolError("Tool execution failed.") from None

    return exposed


from finsight.status import status
from finsight.lending import lending_summary
from finsight.portfolio import portfolio_summary
from finsight.risk import risk_summary
from finsight.database import current_entitlement

from finsight.metrics import (
    list_business_metrics as discover_metrics,
    get_metric_definition as metric_definition,
)

from finsight.semantic import (
    resolve_business_term as resolve_term,
)
from datetime import date, datetime, timedelta, timezone

from finsight.temporal import (
    resolve_reporting_period as resolve_period,
    custom_reporting_period,
)

from finsight.historical import (
    get_data_coverage as historical_coverage,
    get_period_financial_summary as period_summary,
    get_historical_portfolio as historical_portfolio,
)

from finsight.trends import (
    get_monthly_trends as monthly_trends,
)

mcp = MCPServer("FinSight MCP")


# ==========================================
# SERVER HEALTH
# ==========================================

@mcp.tool()
@authenticated_tool
def get_server_status() -> dict:
    """
    Return live server health, database connectivity,
    read-only status, latest reporting date, and
    available MCP tools.
    """
    result = status()
    if current_entitlement().scoped:
        from finsight.rbac import ROLE_TOOLS
        result["available_tools"] = sorted(ROLE_TOOLS["risk_analyst"])
    return result


# ==========================================
# FINANCIAL ANALYTICS TOOLS
# ==========================================

@mcp.tool()
@authenticated_tool
def get_lending_summary() -> dict:
    """
    Return financial lending KPIs as of the latest
    available reporting date.

    Includes total loans, disbursements, applied fees,
    principal collections, fee collections, and
    outstanding balances.

    Currency: PKR. Data source: synthetic.
    """
    return lending_summary()


@mcp.tool()
@authenticated_tool
def get_portfolio_summary() -> dict:
    """
    Return lending portfolio performance metrics.

    Includes active loans, closed loans, gross loan
    portfolio, outstanding balances, average balance,
    principal recovery rate, fee recovery rate,
    and loan closure rate.

    Currency: PKR. Data source: synthetic.
    """
    return portfolio_summary()


@mcp.tool()
@authenticated_tool
def get_risk_summary() -> dict:
    """
    Return portfolio risk and delinquency metrics.

    Includes current loans, overdue loans, delinquency
    rate, average DPD, risk exposure, PAR30, PAR60,
    PAR90, and DPD bucket distribution.

    PAR thresholds use days past due greater than
    30, 60, and 90 respectively.

    Currency: PKR. Data source: synthetic.
    """
    result = risk_summary()
    entitlement = current_entitlement()
    if entitlement.scoped:
        result["data_scope"] = entitlement.metadata()
        result.setdefault("data_source", "synthetic")
    return result


# ==========================================
# SEMANTIC INTELLIGENCE TOOLS
# ==========================================

@mcp.tool()
@authenticated_tool
def list_business_metrics(
    category: str | None = None,
) -> dict:
    """
    Discover registered financial business metrics.

    Supported categories:
    - lending
    - portfolio
    - risk

    Omit category to discover all available metrics.

    Returns canonical metric IDs, display names,
    units, categories, and mapped analytics tools.

    Use this tool to discover supported KPIs before
    answering unfamiliar financial questions.
    """
    return discover_metrics(category)


@mcp.tool()
@authenticated_tool
def get_metric_definition(metric_id: str) -> dict:
    """
    Retrieve the authoritative business definition
    of a registered financial metric.

    Returns its formula, unit, synonyms, calculation
    rules, source tables, mapped analytics tool,
    and response key.

    Use the canonical metric ID from the business
    metric registry.

    This tool returns metadata, not financial values.
    """
    return metric_definition(metric_id)


@mcp.tool()
@authenticated_tool
def resolve_business_term(term: str) -> dict:
    """
    Resolve a financial business term to a
    standardized metric.

    Possible statuses:
    - resolved
    - ambiguous
    - not_found
    - invalid_input

    Extract the relevant business term from the
    user's question before calling this tool.

    If ambiguous, present the clarification question
    to the user instead of guessing a metric.

    If resolved, use the returned MCP tool and
    response key to retrieve the financial value.

    This tool resolves terminology; it does not
    execute financial analytics queries.
    """
    return resolve_term(term)


# ==========================================
# TEMPORAL INTELLIGENCE TOOLS
# ==========================================

@mcp.tool()
@authenticated_tool
def get_data_coverage() -> dict:
    """
    Discover available historical financial data.

    Returns observed transaction dates, validated
    reporting coverage, snapshot dates and record counts.

    Use this tool when checking whether a requested
    historical reporting period is supported.
    """
    return historical_coverage()


@mcp.tool()
@authenticated_tool
def resolve_reporting_period(
    period: str,
    reference_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    """
    Convert business reporting periods into exact dates.

    Supported periods:
    - today
    - yesterday
    - this month
    - last month
    - last 7 days
    - last 30 days
    - this quarter
    - last quarter
    - this year
    - last year
    - custom

    For custom periods, provide start_date and end_date
    in YYYY-MM-DD format.

    Relative periods use the current Pakistan calendar
    date unless reference_date is explicitly supplied.

    Date resolution does not guarantee data availability.
    """

    try:

        reference = (
            date.fromisoformat(reference_date)
            if reference_date is not None
            else datetime.now(
                timezone(timedelta(hours=5))
            ).date()
        )

        normalized = period.strip().lower()

        if normalized == "custom":

            if start_date is None or end_date is None:
                raise ValueError(
                    "Custom periods require start_date "
                    "and end_date."
                )

            result = custom_reporting_period(
                start_date,
                end_date,
            )

        else:

            if start_date is not None or end_date is not None:
                raise ValueError(
                    "Explicit dates require period='custom'."
                )

            result = resolve_period(
                normalized,
                reference,
            )

        return {
            "status": "success",
            "period": result.label,
            "reference_date": reference.isoformat(),
            "start_date": result.start_date.isoformat(),
            "end_date": result.end_date.isoformat(),
            "period_days": (
                result.end_date - result.start_date
            ).days + 1,
            "timezone": "Asia/Karachi",
            "coverage_validated": False,
        }

    except (ValueError, TypeError, AttributeError) as error:

        return {
            "status": "invalid_period",
            "message": str(error),
        }


@mcp.tool()
@authenticated_tool
def get_period_financial_summary(
    start_date: str,
    end_date: str,
) -> dict:
    """
    Return financial transaction totals for an inclusive
    reporting date range in YYYY-MM-DD format.

    Includes:
    - Total loans disbursed during the period
    - Total disbursement
    - Applied fees
    - Principal collections
    - Fee collections
    - Total collections

    Use this tool for monthly, weekly, quarterly,
    and custom-period transaction analytics.

    Do not use cumulative lending summaries as a
    substitute for period-specific financial totals.

    Currency: PKR. Data source: synthetic.
    """
    return period_summary(
        start_date,
        end_date,
    )


@mcp.tool()
@authenticated_tool
def get_historical_portfolio(
    report_date: str,
) -> dict:
    """
    Return financial portfolio and risk positions
    for an exact historical reporting date.

    Date format: YYYY-MM-DD.

    Includes:
    - Active and closed loans
    - Gross Loan Portfolio (GLP)
    - Outstanding principal and fees
    - Delinquency rate
    - Risk exposure
    - PAR30, PAR60 and PAR90
    - DPD distribution
    - Cumulative principal and fee recovery rates

    Use exact snapshot dates. Never substitute another
    reporting date if the requested snapshot is unavailable.

    Currency: PKR. Data source: synthetic.
    """
    return historical_portfolio(report_date)


@mcp.tool()
@authenticated_tool
def get_monthly_trends(
    start_month: str,
    end_month: str,
    metric_ids: list[str] | None = None,
) -> dict:
    """
    Return monthly financial trends and comparative
    business analytics.

    Month format: YYYY-MM.

    Provide canonical metric IDs from the Financial
    Business Metric Registry.

    Calculation rules:
    - Flow metrics: monthly transaction totals
    - Stock metrics: exact month-end balances
    - Recovery rates: cumulative through month-end
    - Risk ratios: month-end calculations
    - Financial growth: month-over-month percentage
    - Percentage-based KPIs: percentage point changes

    Supports registered scalar financial metrics.
    DPD distributions require get_historical_portfolio.

    Currency: PKR. Data source: synthetic.
    """
    return monthly_trends(
        start_month,
        end_month,
        metric_ids,
    )

if __name__ == "__main__":
    mcp.run(transport="stdio")

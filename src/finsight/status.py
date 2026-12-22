import json
import logging
from time import perf_counter

import psycopg

from finsight.database import get_connection, current_entitlement


logger = logging.getLogger(__name__)


def status() -> dict:
    """Return live server and database health information."""

    result = {
        "server_name": "FinSight MCP",
        "status": "degraded",
        "stage": "temporal_intelligence",
        "database_connected": False,
        "database_name": None,
        "database_user": None,
        "read_only": None,
        "health_check_latency_ms": None,
        "latest_report_date": None,
        "data_source": "synthetic",
        "available_tools": [
        "get_server_status",
        "get_lending_summary",
        "get_portfolio_summary",
        "get_risk_summary",
        "list_business_metrics",
        "get_metric_definition",
        "resolve_business_term",
        "get_data_coverage",
        "resolve_reporting_period",
        "get_period_financial_summary",
        "get_historical_portfolio",
        "get_monthly_trends",
        ],
    }

    entitlement = current_entitlement()
    if entitlement.scoped:
        result["data_scope"] = entitlement.metadata()

    start = perf_counter()

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:

                cursor.execute("""
                    SELECT
                        current_database() AS database_name,
                        current_user AS database_user,
                        current_setting(
                            'transaction_read_only'
                        ) = 'on' AS read_only
                """)

                health = cursor.fetchone()

                result.update({
                    "database_connected": True,
                    "database_name": health["database_name"],
                    "database_user": health["database_user"],
                    "read_only": health["read_only"],
                })

                cursor.execute("""
                    SELECT MAX(report_date) AS latest_report_date
                    FROM lending.fact_loan_snapshot
                """)

                snapshot = cursor.fetchone()
                report_date = snapshot["latest_report_date"]

                result["latest_report_date"] = (
                    str(report_date)
                    if report_date else None
                )

        if (
            result["read_only"]
            and result["database_user"] == entitlement.database_role
            and result["database_name"] == "finsight_db"
            and result["latest_report_date"]
        ):
            result["status"] = "healthy"

        else:
            result["message"] = (
                "Database connected but health checks failed."
            )

    except psycopg.Error:
        logger.warning("Database health check failed.")

        result["status"] = "degraded"
        result["message"] = "Database health check failed."

    finally:
        result["health_check_latency_ms"] = round(
            (perf_counter() - start) * 1000, 2
        )

    return result


if __name__ == "__main__":
    print(json.dumps(status(), indent=4))
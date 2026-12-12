from unittest.mock import patch

import psycopg

from finsight.status import status


def test_status():
    result = status()

    assert result["server_name"] == "FinSight MCP"
    assert result["status"] == "healthy"
    assert result["stage"] == "temporal_intelligence"
    assert result["database_connected"] is True
    assert result["database_name"] == "finsight_db"
    assert result["database_user"] == "finsight_reader"
    assert result["read_only"] is True
    assert result["latest_report_date"] == "2026-11-30"
    assert result["health_check_latency_ms"] >= 0

    expected_tools = {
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
}

    assert len(result["available_tools"]) == 12
    assert set(result["available_tools"]) == expected_tools


def test_database_unavailable():
    with patch(
        "finsight.status.get_connection",
        side_effect=psycopg.OperationalError(
            "Connection failed"
        )
    ):
        result = status()

        assert result["status"] == "degraded"
        assert result["database_connected"] is False
        assert result["message"] == (
            "Database health check failed."
        )
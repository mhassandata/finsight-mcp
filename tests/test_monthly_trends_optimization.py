"""Regression tests for read-only monthly trend connection reuse."""
from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import MagicMock, call, patch

from psycopg import IsolationLevel

from finsight import historical, trends
from finsight.metrics import METRIC_REGISTRY
from finsight.risk import DPD_QUERY


MONTHS = (
    (date(2026, 9, 1), date(2026, 9, 30)),
    (date(2026, 10, 1), date(2026, 10, 31)),
    (date(2026, 11, 1), date(2026, 11, 30)),
)
SCALAR_METRICS = [
    key for key, metric in METRIC_REGISTRY.items()
    if metric.unit != "distribution"
]


def monthly_flow(month):
    return {
        "total_loans": 100 + month,
        "total_disbursement": Decimal("1000.00") * month,
        "total_applied_fee": Decimal("100.00") * month,
        "principal_collection": Decimal("400.00") * month,
        "fee_collection": Decimal("40.00") * month,
        "total_collection": Decimal("440.00") * month,
    }


def portfolio_row(month):
    # Fixture values are intentionally distinct from observed financial data.
    return {
        "portfolio_total_loans": month * 100,
        "active_loans": month * 80,
        "closed_loans": month * 20,
        "current_loans": month * 60,
        "overdue_loans": month * 20,
        "outstanding_principal": Decimal("800.00") * month,
        "outstanding_fee": Decimal("80.00") * month,
        "total_outstanding": Decimal("880.00") * month,
        "gross_loan_portfolio": Decimal("800.00") * month,
        "portfolio_outstanding_fee": Decimal("80.00") * month,
        "portfolio_total_outstanding": Decimal("880.00") * month,
        "avg_outstanding_balance": Decimal("11.00"),
        "avg_dpd": Decimal("4.00"),
        "risk_exposure": Decimal("200.00") * month,
        "par30_principal": Decimal("100.00") * month,
        "par60_principal": Decimal("40.00") * month,
        "par90_principal": Decimal("20.00") * month,
        "loan_closure_rate": Decimal("20.00"),
        "delinquency_rate": Decimal("25.00"),
        "par_30": Decimal("12.50"),
        "par_60": Decimal("5.00"),
        "par_90": Decimal("2.50"),
        "principal_recovery_rate": Decimal("40.00"),
        "fee_recovery_rate": Decimal("40.00"),
    }


BUCKETS = [{
    "dpd_bucket": "0 DPD", "loan_count": 540,
    "outstanding_principal": Decimal("5400.00"),
    "outstanding_fee": Decimal("540.00"),
    "total_outstanding": Decimal("5940.00"),
}]


def mock_connection(*, read_only_required=True):
    conn = MagicMock()
    cursor = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.read_only = False
    conn.isolation_level = None

    def execute(query, params):
        if read_only_required:
            assert conn.read_only is True
            assert conn.isolation_level == IsolationLevel.REPEATABLE_READ
        if query == historical.PERIOD_FINANCIAL_QUERY:
            cursor.fetchone.return_value = monthly_flow(params[0].month)
        elif query == historical.HISTORICAL_PORTFOLIO_QUERY:
            cursor.fetchone.return_value = portfolio_row(params[0].month)
        elif query == DPD_QUERY:
            cursor.fetchall.return_value = BUCKETS
        else:
            raise AssertionError("Unexpected query")

    cursor.execute.side_effect = execute
    return conn, cursor


class TestMonthlyTrendsOptimization(unittest.TestCase):
    def test_three_months_use_one_connection_one_cursor_six_queries(self):
        conn, cursor = mock_connection()
        with patch("finsight.trends.get_connection", return_value=conn) as factory:
            result = trends.get_monthly_trends("2026-09", "2026-11")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["total_months"], 3)
        factory.assert_called_once_with()
        conn.cursor.assert_called_once_with()
        expected = []
        for start, end in MONTHS:
            expected += [
                call(historical.PERIOD_FINANCIAL_QUERY, (start, end, start, end)),
                call(historical.HISTORICAL_PORTFOLIO_QUERY, (end,)),
            ]
        self.assertEqual(cursor.execute.call_args_list, expected)
        cursor.fetchall.assert_not_called()
        conn.__exit__.assert_called_once_with(None, None, None)
        conn.cursor.return_value.__exit__.assert_called_once_with(None, None, None)

    def test_single_month_uses_two_queries_and_no_mom(self):
        conn, cursor = mock_connection()
        with patch("finsight.trends.get_connection", return_value=conn):
            result = trends.get_monthly_trends("2026-10", "2026-10", ["par_30"])
        self.assertEqual(cursor.execute.call_count, 2)
        self.assertEqual(result["monthly_results"][0]["metrics"], {"par_30": "12.50"})
        self.assertIsNone(result["monthly_results"][0]["mom_comparison"])

    def test_all_registered_scalar_metrics_match_source_rows(self):
        conn, _ = mock_connection()
        with patch("finsight.trends.get_connection", return_value=conn):
            result = trends.get_monthly_trends("2026-09", "2026-11", SCALAR_METRICS)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["currency"], "PKR")
        self.assertEqual(result["data_source"], "synthetic")
        self.assertEqual(result["calculation_scope"], "monthly_trends")
        self.assertEqual(result["metric_units"], {
            key: METRIC_REGISTRY[key].unit for key in SCALAR_METRICS
        })
        for (start, end), month in zip(MONTHS, result["monthly_results"], strict=True):
            expected_values = {**monthly_flow(start.month), **portfolio_row(start.month)}
            expected = {
                key: str(expected_values[key]) if isinstance(expected_values[key], Decimal)
                else expected_values[key] for key in SCALAR_METRICS
            }
            self.assertEqual(month["metrics"], expected)
            self.assertEqual(month["report_month"], start.strftime("%Y-%m"))
            self.assertEqual(month["start_date"], start.isoformat())
            self.assertEqual(month["end_date"], end.isoformat())
            self.assertEqual(month["report_date"], end.isoformat())

        october = result["monthly_results"][1]["mom_comparison"]
        self.assertEqual(october["total_disbursement"], {
            "absolute_change": "1000.00", "growth_pct": "11.11",
            "percentage_point_change": None,
        })
        self.assertEqual(october["par_30"], {
            "absolute_change": None, "growth_pct": None,
            "percentage_point_change": "0.00",
        })

    def test_missing_snapshot_still_rejected_for_flow_only(self):
        for missing in (None, {"portfolio_total_loans": 0}):
            with self.subTest(missing=missing):
                conn, cursor = mock_connection()
                original_execute = cursor.execute.side_effect

                def execute(query, params):
                    original_execute(query, params)
                    if (query == historical.HISTORICAL_PORTFOLIO_QUERY
                            and params == (MONTHS[1][1],)):
                        cursor.fetchone.return_value = missing

                cursor.execute.side_effect = execute
                with patch("finsight.trends.get_connection", return_value=conn):
                    result = trends.get_monthly_trends(
                        "2026-09", "2026-11", ["fee_collection"]
                    )

                self.assertEqual(result["status"], "data_unavailable")
                self.assertEqual(result["report_month"], "2026-10")
                self.assertEqual(result["details"]["report_date"], "2026-10-31")
                self.assertNotIn("monthly_results", result)
                self.assertEqual(cursor.execute.call_count, 4)
                conn.__exit__.assert_called_once_with(None, None, None)

    def test_invalid_requests_do_not_open_database(self):
        cases = [
            ("2026-11", "2026-09", None, "invalid_period"),
            ("2026-13", "2026-11", None, "invalid_period"),
            ("2026-08", "2026-11", None, "data_unavailable"),
            ("2026-09", "2026-12", None, "data_unavailable"),
            ("2026-09", "2026-11", [], "invalid_metrics"),
            ("2026-09", "2026-11", ["dpd_distribution"], "unsupported_metrics"),
            ("2026-09", "2026-11", ["revenue"], "unsupported_metrics"),
        ]
        with patch("finsight.trends.get_connection") as factory:
            for start, end, metrics, status in cases:
                with self.subTest(start=start, end=end, metrics=metrics):
                    self.assertEqual(
                        trends.get_monthly_trends(start, end, metrics)["status"], status
                    )
            factory.assert_not_called()

    def test_missing_registered_value_still_returns_contract_error(self):
        conn, cursor = mock_connection()
        original_execute = cursor.execute.side_effect

        def execute(query, params):
            original_execute(query, params)
            if query == historical.HISTORICAL_PORTFOLIO_QUERY:
                row = cursor.fetchone.return_value
                del row["par_30"]

        cursor.execute.side_effect = execute
        with patch("finsight.trends.get_connection", return_value=conn):
            result = trends.get_monthly_trends("2026-09", "2026-11", ["par_30"])
        self.assertEqual(result["status"], "contract_error")
        self.assertEqual(result["metric_id"], "par_30")
        self.assertEqual(cursor.execute.call_count, 2)
        conn.__exit__.assert_called_once_with(None, None, None)

    def test_query_failure_propagates_and_contexts_close(self):
        conn, cursor = mock_connection()
        cursor.execute.side_effect = RuntimeError("query failed")
        with patch("finsight.trends.get_connection", return_value=conn):
            with self.assertRaisesRegex(RuntimeError, "query failed"):
                trends.get_monthly_trends("2026-09", "2026-11")

        self.assertEqual(conn.__exit__.call_args.args[0], RuntimeError)
        self.assertEqual(conn.cursor.return_value.__exit__.call_args.args[0], RuntimeError)
        self.assertEqual(cursor.execute.call_count, 1)

    def test_standalone_historical_portfolio_still_includes_dpd(self):
        conn, cursor = mock_connection()
        with patch("finsight.historical.get_connection", return_value=conn):
            result = historical.get_historical_portfolio("2026-09-30")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["report_date"], "2026-09-30")
        self.assertEqual(result["gross_loan_portfolio"], "7200.00")
        self.assertEqual(result["dpd_distribution"][0]["outstanding_principal"], "5400.00")
        self.assertNotIn("par30_principal", result)
        self.assertEqual(cursor.execute.call_args_list, [
            call(historical.HISTORICAL_PORTFOLIO_QUERY, (MONTHS[0][1],)),
            call(DPD_QUERY, (MONTHS[0][1],)),
        ])

    def test_standalone_period_financial_contract_preserved(self):
        conn, cursor = mock_connection(read_only_required=False)
        with patch("finsight.historical.get_connection", return_value=conn):
            result = historical.get_period_financial_summary("2026-09-01", "2026-09-30")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["calculation_scope"], "date_range")
        self.assertEqual(result["period_days"], 30)
        self.assertEqual(result["total_loans"], 109)
        self.assertEqual(result["fee_collection"], "360.00")
        cursor.execute.assert_called_once_with(
            historical.PERIOD_FINANCIAL_QUERY, (MONTHS[0][0], MONTHS[0][1]) * 2
        )

    def test_public_invalid_requests_remain_database_free(self):
        with patch("finsight.historical.get_connection") as factory:
            self.assertEqual(historical.get_historical_portfolio("bad")["status"], "invalid_date")
            self.assertEqual(
                historical.get_period_financial_summary("bad", "2026-09-30")["status"],
                "invalid_period",
            )
            self.assertEqual(
                historical.get_period_financial_summary("2026-08-01", "2026-08-31")["status"],
                "data_unavailable",
            )
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()

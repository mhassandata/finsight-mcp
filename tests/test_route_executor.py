"""Offline contract tests; no PostgreSQL or paid API access required."""
import json
from types import SimpleNamespace
import unittest

from finsight.route_executor import execute_question, decode_mcp_result, RouteContractError
from finsight.semantic import resolve_business_term


def period_result(period="last month", start="2026-11-01", end="2026-11-30"):
    return {
        "status": "success", "period": period, "reference_date": "2026-12-12",
        "start_date": start, "end_date": end,
    }


def data(**fields):
    return {"currency": "PKR", "data_source": "synthetic", **fields}


def snapshot(report_date, **values):
    return data(status="success", calculation_scope="as_of_date",
                recovery_rate_scope="cumulative_as_of_date", report_date=report_date, **values)


def trend(metric_id="par_30", unit="percent", values=("1.93", "7.97", "18.26")):
    months = [("2026-09", "30"), ("2026-10", "31"), ("2026-11", "30")]
    return data(
        status="success", calculation_scope="monthly_trends",
        start_month="2026-09", end_month="2026-11", metric_units={metric_id: unit},
        monthly_results=[
            {"report_month": month, "start_date": month + "-01", "end_date": month + "-" + day,
             "report_date": month + "-" + day, "metrics": {metric_id: value}}
            for (month, day), value in zip(months, values)
        ],
    )


class FakeMCP:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append({"name": name, "arguments": dict(arguments)})
        if name == "resolve_business_term" and name not in self.responses:
            return resolve_business_term(arguments["term"])
        response = self.responses[name]
        if isinstance(response, Exception):
            raise response
        return response


class TestRouteExecutor(unittest.IsolatedAsyncioTestCase):
    async def run_route(self, question, responses=None, **kwargs):
        fake = FakeMCP(responses)
        result = await execute_question(question, fake.call_tool, **kwargs)
        self.assertEqual(result["tool_calls"], fake.calls)
        self.assertEqual(result["api_requests"], 0)
        self.assertEqual(result["total_tokens"], 0)
        self.assertEqual(len(result["mcp_profile"]), len(fake.calls))
        return result

    async def test_latest_glp(self):
        result = await self.run_route("What is our latest available GLP?", {
            "get_portfolio_summary": data(report_date="2026-11-30", gross_loan_portfolio="9061400.93")
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("PKR 9,061,400.93", result["answer"])
        self.assertIn("2026-11-30", result["answer"])
        self.assertIn("synthetic", result["answer"])
        self.assertEqual(result["tool_calls"][-1]["name"], "get_portfolio_summary")

    async def test_latest_cumulative_flow(self):
        result = await self.run_route("What is our latest cumulative fee collection?", {
            "get_lending_summary": data(report_date="2026-11-30", fee_collection="1698659.07")
        })
        self.assertIn("cumulative", result["answer"])
        self.assertIn("1,698,659.07", result["answer"])

    async def test_relative_flow_executes_actual_period_arguments(self):
        result = await self.run_route("What was our fee collection last month?", {
            "resolve_reporting_period": period_result(),
            "get_period_financial_summary": data(
                status="success", calculation_scope="date_range",
                start_date="2026-11-01", end_date="2026-11-30", fee_collection="576822.06")
        })
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["tool_calls"][-1], {
            "name": "get_period_financial_summary",
            "arguments": {"start_date": "2026-11-01", "end_date": "2026-11-30"},
        })
        self.assertIn("576,822.06", result["answer"])
        self.assertNotIn("cumulative", result["answer"])

    async def test_historical_month_end(self):
        result = await self.run_route("What was our PAR30 in October 2026?", {
            "get_historical_portfolio": snapshot("2026-10-31", par_30="7.97"),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("7.97%", result["answer"])
        self.assertIn("2026-10-31", result["answer"])

    async def test_missing_today_not_latest_or_zero(self):
        result = await self.run_route("What is our GLP today?", {
            "resolve_reporting_period": period_result("today", "2026-12-12", "2026-12-12"),
            "get_historical_portfolio": {"status": "data_unavailable", "report_date": "2026-12-12"},
        })
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("2026-12-12", result["answer"])
        self.assertNotIn("PKR 0", result["answer"])
        self.assertEqual([c["name"] for c in result["tool_calls"]], [
            "resolve_business_term", "resolve_reporting_period", "get_historical_portfolio",
        ])

    async def test_unavailable_wrong_date_is_contract_error(self):
        result = await self.run_route("What is our GLP today?", {
            "resolve_reporting_period": period_result("today", "2026-12-12", "2026-12-12"),
            "get_historical_portfolio": {"status": "data_unavailable", "report_date": "2026-12-11"},
        })
        self.assertEqual(result["status"], "error")

    async def test_unavailable_flow_coverage(self):
        result = await self.run_route("What was our fee collection last month?", {
            "resolve_reporting_period": period_result(),
            "get_period_financial_summary": {"status": "data_unavailable",
                "requested_period": {"start_date": "2026-11-01", "end_date": "2026-11-30"}},
        })
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("2026-11-01", result["answer"])
        self.assertIn("2026-11-30", result["answer"])

    async def test_ambiguous_only_semantic(self):
        result = await self.run_route("What is our latest recovery rate?")
        self.assertEqual(result["status"], "clarification")
        self.assertIn("Fee Recovery Rate", result["answer"])
        self.assertIn("Principal Recovery Rate", result["answer"])
        self.assertEqual(len(result["tool_calls"]), 1)

    async def test_unknown_context_and_distribution_no_execution(self):
        for q, kwargs in [
            ("What is our latest revenue?", {}),
            ("What is our GLP?", {}),
            ("What is our latest available GLP?", {"has_context": True}),
            ("What is our latest loan aging?", {}),
        ]:
            with self.subTest(q=q):
                result = await self.run_route(q, **kwargs)
                self.assertEqual(result["status"], "fallback")
                self.assertEqual(result["tool_calls"], [])

    async def test_registry_version_mismatch(self):
        semantic = resolve_business_term("GLP")
        semantic["registry_version"] = "0.0.0"
        result = await self.run_route("What is our latest GLP?", {"resolve_business_term": semantic})
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["tool_calls"]), 1)

    async def test_semantic_wrong_metric(self):
        result = await self.run_route("What is our latest GLP?", {
            "resolve_business_term": resolve_business_term("active loans"),
        })
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["tool_calls"]), 1)

    async def test_temporal_policy_mismatch_stops_execution(self):
        semantic = resolve_business_term("GLP")
        semantic["metric"]["temporal"]["temporal_scope"] = "date_range"
        result = await self.run_route("What is our latest GLP?", {"resolve_business_term": semantic})
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["tool_calls"]), 1)

    async def test_period_mismatch_no_analytics(self):
        result = await self.run_route("What was our fee collection last month?", {
            "resolve_reporting_period": period_result(start="2026-10-01", end="2026-10-31"),
        })
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["tool_calls"]), 2)

    async def test_wrong_historical_date_rejected(self):
        result = await self.run_route("What was our GLP in October 2026?", {
            "get_historical_portfolio": snapshot("2026-11-30", gross_loan_portfolio="9061400.93"),
        })
        self.assertEqual(result["status"], "error")
        self.assertNotIn("9,061,400", result["answer"])

    async def test_flow_scope_and_dates_rejected(self):
        for payload in [
            data(status="success", calculation_scope="date_range", start_date="2026-10-01",
                 end_date="2026-10-31", fee_collection="559566.93"),
            data(status="success", calculation_scope="cumulative", start_date="2026-11-01",
                 end_date="2026-11-30", fee_collection="1698659.07"),
        ]:
            result = await self.run_route("What was our fee collection last month?", {
                "resolve_reporting_period": period_result(), "get_period_financial_summary": payload,
            })
            self.assertEqual(result["status"], "error")

    async def test_missing_metric_or_currency_rejected(self):
        for payload in [data(report_date="2026-11-30"), {
            "currency": "USD", "data_source": "synthetic",
            "report_date": "2026-11-30", "gross_loan_portfolio": "123",
        }]:
            result = await self.run_route("What is our latest GLP?", {
                "get_portfolio_summary": payload,
            })
            self.assertEqual(result["status"], "error")

    async def test_month_comparison_percentage_points(self):
        result = await self.run_route("Compare PAR30 between September and November 2026", {
            "get_monthly_trends": trend(),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("1.93%", result["answer"])
        self.assertIn("18.26%", result["answer"])
        self.assertIn("16.33 percentage points", result["answer"])
        self.assertIn("not month-over-month", result["answer"])

    async def test_flow_comparison_endpoint_growth(self):
        result = await self.run_route("Compare fee collection between September and November 2026", {
            "get_monthly_trends": trend("fee_collection", "PKR", ("100", "150", "175")),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("PKR +75.00", result["answer"])
        self.assertIn("+75.00%", result["answer"])
        self.assertIn("monthly totals", result["answer"])

    async def test_zero_baseline_growth_undefined(self):
        result = await self.run_route("Compare fee collection between September and November 2026", {
            "get_monthly_trends": trend("fee_collection", "PKR", ("0", "100", "200")),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("growth is undefined", result["answer"])

    async def test_incomplete_trends_rejected(self):
        payload = trend()
        payload["monthly_results"].pop(1)
        result = await self.run_route("Compare PAR30 between September and November 2026", {
            "get_monthly_trends": payload,
        })
        self.assertEqual(result["status"], "error")

    async def test_null_remains_null(self):
        result = await self.run_route("What is our latest PAR90?", {
            "get_risk_summary": data(report_date="2026-11-30", par_90=None),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("null", result["answer"])
        self.assertNotIn("0.00%", result["answer"])

    async def test_transport_error_sanitized(self):
        result = await self.run_route("What is our latest GLP?", {
            "get_portfolio_summary": RuntimeError("private credential must not leak"),
        })
        self.assertEqual(result["status"], "error")
        self.assertNotIn("credential", result["answer"])
        self.assertEqual(result["mcp_profile"][-1]["status"], "transport_error")

    async def test_mcp_error_even_with_structured_payload(self):
        result = await self.run_route("What is our latest GLP?", {
            "get_portfolio_summary": {
                "isError": True, "structuredContent": data(
                    report_date="2026-11-30", gross_loan_portfolio="500"),
            },
        })
        self.assertEqual(result["status"], "error")

    async def test_structured_result_and_text_wrapper(self):
        semantic = resolve_business_term("GLP")
        result = await self.run_route("What is our latest GLP?", {
            "resolve_business_term": SimpleNamespace(
                isError=False, structuredContent={"result": semantic}),
            "get_portfolio_summary": SimpleNamespace(
                isError=False, structuredContent=None, content=[
                    SimpleNamespace(type="text", text=json.dumps(data(
                        report_date="2026-11-30", gross_loan_portfolio="123.45")))],
            ),
        })
        self.assertEqual(result["status"], "answered")
        self.assertIn("PKR 123.45", result["answer"])


class TestDecodeMCP(unittest.TestCase):
    def test_reject_non_json_and_multiple_blocks(self):
        for blocks in [
            [{"type": "text", "text": "not JSON"}],
            [{"type": "text", "text": "{}"}, {"type": "text", "text": "{}"}],
            [{"type": "image", "data": "unused"}],
        ]:
            with self.assertRaises((RouteContractError, ValueError)):
                decode_mcp_result({"content": blocks})

    def test_reject_non_object_payload(self):
        with self.assertRaises(RouteContractError):
            decode_mcp_result({"structuredContent": [1, 2]})

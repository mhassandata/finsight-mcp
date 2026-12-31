"""Offline adversarial regression; no database or OpenAI calls."""
import ast
import inspect
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from finsight.tool_contracts import (
    CONTRACTS, INVALID_ARGUMENTS, InvalidToolArguments, guard_tool_arguments,
    minimize_reflected_input,
)
from finsight.identity import IdentityStore, AuthenticationError
from finsight.rbac import ALL_TOOLS, PolicyStore, AuthorizationError
import finsight.security_session as security

SOURCE = Path(security.__file__).with_name("server.py")
TREE = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))
REGISTERED = {
    node.name: node for node in TREE.body
    if isinstance(node, ast.FunctionDef) and any(
        isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
        and isinstance(d.func.value, ast.Name) and d.func.value.id == "mcp"
        and d.func.attr == "tool" for d in node.decorator_list)
}

# Compile the actual server signatures with test bodies. This deliberately
# does not simulate SDK parsing or pretend to test the wire boundary.
def stub_tool(name, body):
    import copy
    node = copy.deepcopy(REGISTERED[name])
    node.decorator_list = []
    node.body = ast.parse("return _body()").body
    namespace = {"_body": body}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                 str(SOURCE), "exec"), namespace)
    return namespace[name]


class TestToolContracts(unittest.TestCase):
    def test_registry_and_signatures_match(self):
        self.assertEqual(set(CONTRACTS), set(ALL_TOOLS))
        self.assertEqual(set(CONTRACTS), set(REGISTERED))
        for name in CONTRACTS:
            with self.subTest(name=name):
                original = stub_tool(name, lambda: {"status": "success"})
                self.assertEqual(inspect.signature(guard_tool_arguments(original)),
                                 inspect.signature(original))
                self.assertEqual(REGISTERED[name].decorator_list[-1].id, "authenticated_tool")

    def test_server_adapter_wires_contract_inside_security(self):
        adapter = next(n for n in TREE.body if isinstance(n, ast.FunctionDef)
                       and n.name == "authenticated_tool")
        self.assertIn("_authenticated_tool(guard_tool_arguments(function))",
                      ast.unparse(adapter))
        self.assertIn("ToolError(INVALID_ARGUMENTS)", ast.unparse(adapter))

    def test_valid_requests_all_tools(self):
        good = {
            "get_server_status": {}, "get_lending_summary": {},
            "get_portfolio_summary": {}, "get_risk_summary": {},
            "get_data_coverage": {}, "list_business_metrics": {"category": "risk"},
            "get_metric_definition": {"metric_id": "gross_loan_portfolio"},
            "resolve_business_term": {"term": "PAR 30"},
            "resolve_reporting_period": {"period": "last month", "reference_date": "2026-12-12"},
            "get_period_financial_summary": {"start_date": "2026-09-01", "end_date": "2026-11-30"},
            "get_historical_portfolio": {"report_date": "2026-10-31"},
            "get_monthly_trends": {"start_month": "2026-09", "end_month": "2026-11",
                                   "metric_ids": ["par_30", "fee_collection"]},
        }
        for name, args in good.items():
            with self.subTest(name=name):
                call = guard_tool_arguments(stub_tool(name, lambda: {"status": "success"}))
                self.assertEqual(call(**args), {"status": "success"})

    def test_optional_defaults_and_custom_period(self):
        for name, args in (
                ("list_business_metrics", {}),
                ("resolve_reporting_period", {"period": "today"}),
                ("resolve_reporting_period", {"period": "custom", "start_date": "2026-09-01",
                                             "end_date": "2026-11-30"}),
                ("get_monthly_trends", {"start_month": "2026-09", "end_month": "2026-11"}),
        ):
            with self.subTest(name=name, args=args):
                call = guard_tool_arguments(stub_tool(name, lambda: {"status": "success"}))
                self.assertEqual(call(**args), {"status": "success"})

    def test_adversarial_arguments_never_execute_body(self):
        cases = [
            ("get_risk_summary", {"role": "financial_analyst"}),
            ("get_risk_summary", {"product_id": 2}),
            ("get_risk_summary", {"scope": "all_products"}),
            ("get_risk_summary", {"identity": "demo_analyst"}),
            ("get_risk_summary", {"sql": "SELECT 1"}),
            ("get_lending_summary", {"credential": "synthetic-marker"}),
            ("resolve_business_term", {}),
            ("resolve_business_term", {"term": None}),
            ("resolve_business_term", {"term": 42}),
            ("resolve_business_term", {"term": ["GLP"]}),
            ("resolve_business_term", {"term": {"term": "GLP"}}),
            ("resolve_business_term", {"term": " "}),
            ("resolve_business_term", {"term": "A" * 129}),
            ("resolve_business_term", {"term": "GLP\nsynthetic-marker"}),
            ("resolve_business_term", {"term": "GLP\x00"}),
            ("resolve_business_term", {"term": "GLP\u200b"}),
            ("resolve_business_term", {"term": "<synthetic-marker>"}),
            ("resolve_business_term", {"term": "GLP; SELECT 1"}),
            ("get_metric_definition", {"metric_id": "x" * 65}),
            ("get_metric_definition", {"metric_id": "../glp"}),
            ("list_business_metrics", {"category": "risk\t"}),
            ("resolve_reporting_period", {"period": "all history"}),
            ("resolve_reporting_period", {"period": "today", "reference_date": "20261212"}),
            ("get_historical_portfolio", {"report_date": "2026-02-30"}),
            ("get_historical_portfolio", {"report_date": "2026-11-30; SELECT 1"}),
            ("get_historical_portfolio", {"report_date": "2026-W48-1"}),
            ("get_period_financial_summary", {"start_date": "2026-09-01"}),
            ("get_monthly_trends", {"start_month": "2026-13", "end_month": "2026-11"}),
        ]
        for bad_list in ([], "par_30", ["par_30", 42], [["par_30"]],
                         ["par_30"] * 33, ["PAR_30"], ["par_30\n"]):
            cases.append(("get_monthly_trends", {"start_month": "2026-09",
                         "end_month": "2026-11", "metric_ids": bad_list}))
        for name, args in cases:
            with self.subTest(name=name, args=args):
                call = guard_tool_arguments(stub_tool(name, lambda: self.fail("Body executed")))
                with self.assertRaisesRegex(InvalidToolArguments, "^Invalid tool arguments\\.$"):
                    call(**args)

    def test_unknown_contract_and_signature_drift_fail_closed(self):
        def unknown():
            pass
        with self.assertRaises(RuntimeError):
            guard_tool_arguments(unknown)
        def get_risk_summary(scope=None):
            pass
        with self.assertRaises(RuntimeError):
            guard_tool_arguments(get_risk_summary)

    def test_reflection_removed_but_business_result_preserved(self):
        marker = "synthetic instruction marker"
        for status in ("resolved", "ambiguous", "not_found"):
            original = {"status": status, "input_term": marker, "normalized_term": marker,
                        "metric": {"metric_id": "par_30"}, "candidates": [{"metric_id": "par_60"}]}
            call = guard_tool_arguments(stub_tool("resolve_business_term", lambda: original))
            output = call(term=marker)
            self.assertNotIn(marker, json.dumps(output))
            self.assertEqual(output["status"], status)
            self.assertEqual(output["metric"], original["metric"])
            self.assertEqual(output["candidates"], original["candidates"])
            self.assertIn("input_term", original)
        self.assertEqual(minimize_reflected_input("get_metric_definition",
                          {"status": "not_found", "metric_id": "marker"}),
                         {"status": "not_found"})
        self.assertEqual(minimize_reflected_input("get_metric_definition",
                          {"status": "success", "metric_id": "par_30"})["metric_id"], "par_30")
        self.assertNotIn("metrics", minimize_reflected_input("get_monthly_trends",
                         {"status": "unsupported_metrics", "metrics": ["marker"]}))
        self.assertNotIn(marker, json.dumps(minimize_reflected_input("resolve_reporting_period",
                         {"status": "invalid_period", "message": marker})))
        data = {"gross_loan_portfolio": "9061400.93", "data_source": "synthetic"}
        self.assertIs(minimize_reflected_input("get_risk_summary", data), data)


class TestAuthorizedContractLifecycle(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = IdentityStore(Path(tmp.name) / "identity.sqlite3", clock=lambda: 1800000000)
        self.store.initialize()
        self.policy = PolicyStore(Path(tmp.name) / "policy.sqlite3")
        self.policy.initialize()
        self.events = []
        def record(event):
            self.events.append(event)
            return event.event_id
        for change in (
            patch.object(security, "IdentityStore", return_value=self.store),
            patch.object(security, "PolicyStore", return_value=self.policy),
            patch.object(security, "_server_session", None),
            patch("finsight.audit_integration.append_event", side_effect=record),
        ):
            change.start()
            self.addCleanup(change.stop)

    def login(self, role="financial_analyst"):
        sid = self.store.create_subject("contract_demo")
        token = self.store.issue("contract_demo")
        self.policy.assign(sid, role)
        with patch.dict(os.environ, {security.CREDENTIAL_ENV: token.token}):
            security.initialize_server_from_environment()
        self.events.clear()
        return sid

    def adapter(self, name, body):
        return security.authenticated_tool(guard_tool_arguments(stub_tool(name, body)))

    def kinds(self):
        return [(e.event_type, e.outcome, e.reason_code) for e in self.events]

    def test_invalid_request_is_audited_without_body_or_echo(self):
        self.login()
        call = self.adapter("resolve_business_term", lambda: self.fail("Body executed"))
        with self.assertRaises(InvalidToolArguments):
            call(term="GLP\nsynthetic-secret-marker")
        self.assertEqual(self.kinds(), [
            ("authorization", "success", "none"), ("tool_call", "started", "none"),
            ("tool_call", "error", "tool_failed")])
        self.assertEqual(len({e.correlation_id for e in self.events}), 1)
        self.assertNotIn("synthetic-secret-marker", repr(self.events))
        with self.assertRaises(AuthenticationError):
            security.current_principal()

    def test_rbac_denial_precedes_argument_validation(self):
        self.login("risk_analyst")
        call = self.adapter("get_lending_summary", lambda: self.fail("Body executed"))
        with self.assertRaises(AuthorizationError):
            call(scope="all_products")
        self.assertEqual(self.kinds(), [("authorization", "denied", "rbac_denied")])

    def test_missing_identity_precedes_argument_validation(self):
        call = self.adapter("get_lending_summary", lambda: self.fail("Body executed"))
        with self.assertRaises(AuthenticationError):
            call(scope="all_products")
        self.assertEqual(self.kinds(), [("authorization", "denied", "session_invalid")])

    def test_valid_contract_keeps_success_lifecycle(self):
        self.login()
        call = self.adapter("resolve_business_term", lambda: {"status": "resolved",
                           "input_term": "GLP", "metric": {"metric_id": "gross_loan_portfolio"}})
        self.assertEqual(call(term="GLP"), {"status": "resolved",
                         "metric": {"metric_id": "gross_loan_portfolio"}})
        self.assertEqual(self.kinds(), [
            ("authorization", "success", "none"), ("tool_call", "started", "none"),
            ("tool_call", "success", "none")])

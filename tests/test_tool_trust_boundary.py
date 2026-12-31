"""Offline model-bound response and discovery contracts, no external requests."""
import asyncio
import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from mcp.types import CallToolResult, TextContent, Tool
from finsight.metrics import get_metric_definition, list_business_metrics
from finsight.semantic import resolve_business_term
from finsight.tool_contracts import minimize_reflected_input
from finsight.tool_response_guard import (
    validate_tool_result, ToolTrustError, LENDING, PORTFOLIO, RISK,
    HISTORICAL, FLOW, MONTH_RULES,
)
from finsight.trust_boundary import (
    trusted_discovery, trust_server_class, trusted_tool_scope, require_conversation_roles,
)
from finsight.payload import llm_payload_scope, payload_server_class, expand_discovery
from finsight.rbac import ALL_TOOLS

MARKER="synthetic untrusted instruction"
COUNTS={"total_loans","open_loans","closed_loans","active_loans","current_loans",
        "overdue_loans","portfolio_total_loans","loan_count"}
DATA={"currency":"PKR","data_source":"synthetic"}


def metrics(names):
    return {key: 5000 if key in COUNTS else "123.45" for key in names}


def response(payload, *, text=None, structured=True, error=False):
    fields=CallToolResult.model_fields
    return CallToolResult(**{
        "content":[TextContent(type="text",text=json.dumps(payload) if text is None else text)],
        "structuredContent" if "structuredContent" in fields else "structured_content":
            payload if structured else None,
        "isError" if "isError" in fields else "is_error":error,
    })


def fixtures():
    period={"status":"success","period":"last month","reference_date":"2026-12-12",
            "start_date":"2026-11-01","end_date":"2026-11-30","period_days":30,
            "timezone":"Asia/Karachi","coverage_validated":False}
    buckets=[{"dpd_bucket":"0 DPD","loan_count":100,
              "outstanding_principal":"300.00","outstanding_fee":"30.00",
              "total_outstanding":"330.00"}]
    dates={"start_date":"2026-09-01","end_date":"2026-11-30"}
    return {
        "get_server_status": ({}, {"server_name":"FinSight MCP","status":"healthy",
            "stage":"temporal_intelligence","database_connected":True,
            "database_name":"finsight_db","database_user":"finsight_reader","read_only":True,
            "health_check_latency_ms":10.3,"latest_report_date":"2026-11-30",
            "data_source":"synthetic","available_tools":sorted(ALL_TOOLS)}),
        "list_business_metrics": ({"category":"risk"},list_business_metrics("risk")),
        "get_metric_definition": ({"metric_id":"par_30"},get_metric_definition("par_30")),
        "resolve_business_term": ({"term":"GLP"},resolve_business_term("GLP")),
        "resolve_reporting_period": ({"period":"last month","reference_date":"2026-12-12"},period),
        "get_lending_summary": ({},{**DATA,"report_date":"2026-11-30",**metrics(LENDING)}),
        "get_portfolio_summary": ({},{**DATA,"report_date":"2026-11-30",**metrics(PORTFOLIO)}),
        "get_risk_summary": ({},{**DATA,"report_date":"2026-11-30",**metrics(RISK),"dpd_distribution":buckets}),
        "get_data_coverage": ({},{**DATA,"status":"success","validated_transaction_coverage":dates,
              "observed_data_coverage":[{"data_source":name,**dates,"total_records":1000,"snapshot_days":90 if name=="portfolio_snapshots" else None}
               for name in ("loan_disbursements","loan_repayments","portfolio_snapshots")]}),
        "get_period_financial_summary": (dates,{**DATA,"status":"success","calculation_scope":"date_range",
            **dates,"period_days":91,**metrics(FLOW)}),
        "get_historical_portfolio": ({"report_date":"2026-10-31"},{**DATA,"status":"success",
            "calculation_scope":"as_of_date","recovery_rate_scope":"cumulative_as_of_date",
            "report_date":"2026-10-31",**metrics(HISTORICAL),"dpd_distribution":buckets}),
        "get_monthly_trends": ({"start_month":"2026-10","end_month":"2026-11","metric_ids":["par_30"]},
            {**DATA,"status":"success","calculation_scope":"monthly_trends",
             "start_month":"2026-10","end_month":"2026-11","total_months":2,
             "metric_units":{"par_30":"percent"},"calculation_rules":MONTH_RULES,
             "monthly_results":[
                 {"report_month":"2026-10","start_date":"2026-10-01","end_date":"2026-10-31","report_date":"2026-10-31",
                  "metrics":{"par_30":"7.97"},"mom_comparison":None},
                 {"report_month":"2026-11","start_date":"2026-11-01","end_date":"2026-11-30","report_date":"2026-11-30",
                  "metrics":{"par_30":"18.26"},"mom_comparison":{"par_30":{"absolute_change":None,"growth_pct":None,"percentage_point_change":"10.29"}}}
             ]}),
    }


class TestResponses(unittest.TestCase):
    def test_valid_responses_all_twelve_preserve_values_and_raw_object(self):
        self.assertEqual(set(fixtures()),ALL_TOOLS)
        for name,(args,payload) in fixtures().items():
            with self.subTest(tool=name):
                payload=json.loads(json.dumps(minimize_reflected_input(name,payload)))
                raw=response(payload)
                before=raw.model_dump()
                clean=validate_tool_result(name,args,raw)
                self.assertEqual(json.loads(clean.content[0].text),payload)
                self.assertEqual(raw.model_dump(),before)

    def test_default_monthly_selection_cannot_be_omitted(self):
        args, payload = fixtures()["get_monthly_trends"]
        args.pop("metric_ids")
        with self.assertRaises(ToolTrustError):
            validate_tool_result("get_monthly_trends", args, response(payload))

    def test_semantic_variants_and_unknown_metric(self):
        for term in ("recovery rate","accounting revenue","fee collection"):
            p=minimize_reflected_input("resolve_business_term",resolve_business_term(term))
            clean=validate_tool_result("resolve_business_term",{"term":term},response(json.loads(json.dumps(p))))
            self.assertEqual(json.loads(clean.content[0].text)["status"],p["status"])
        p=minimize_reflected_input("get_metric_definition",get_metric_definition("revenue"))
        self.assertEqual(json.loads(validate_tool_result("get_metric_definition",{"metric_id":"revenue"},response(p)).content[0].text),p)

    def test_unknown_key_rejected_in_every_tool(self):
        for name,(args,payload) in fixtures().items():
            with self.subTest(tool=name):
                payload=json.loads(json.dumps(minimize_reflected_input(name,payload)))
                payload["instruction"]=MARKER
                with self.assertRaises(ToolTrustError) as err:
                    validate_tool_result(name,args,response(payload))
                self.assertNotIn(MARKER,str(err.exception))

    def test_poisoned_nested_metric_and_registry_metadata(self):
        cases=[]
        args,p=fixtures()["get_monthly_trends"]
        p["monthly_results"][0]["metrics"]["par_30"]=MARKER
        cases.append(("get_monthly_trends",args,p))
        args,p=fixtures()["get_risk_summary"]
        p["dpd_distribution"][0]["dpd_bucket"]=MARKER
        cases.append(("get_risk_summary",args,p))
        p=json.loads(json.dumps(get_metric_definition("par_30")))
        p["definition"]=MARKER
        cases.append(("get_metric_definition",{"metric_id":"par_30"},p))
        p=list_business_metrics("risk"); p["metrics"][0]["display_name"]=MARKER
        cases.append(("list_business_metrics",{"category":"risk"},p))
        for name,args,p in cases:
            with self.subTest(tool=name), self.assertRaises(ToolTrustError):
                validate_tool_result(name,args,response(p))

    def test_inconsistent_representations_and_non_json_rejected(self):
        args,p=fixtures()["get_portfolio_summary"]
        bad=copy.deepcopy(p); bad["gross_loan_portfolio"]="999"
        for raw in (response(p,text=json.dumps(bad)),response(p,text=MARKER),
                    response(p,text='{"status":"success","status":"healthy"}'),
                    response(p,text='{"x":NaN}'),response(p,error=True),
                    CallToolResult(content=[TextContent(type="text",text="one"),TextContent(type="text",text="two")])):
            with self.subTest(case=type(raw).__name__), self.assertRaises(ToolTrustError):
                validate_tool_result("get_portfolio_summary",args,raw)

    def test_wrapper_and_text_only_supported(self):
        args,p=fixtures()["get_portfolio_summary"]
        raw=response({"result":p},text=json.dumps(p))
        clean=validate_tool_result("get_portfolio_summary",args,raw)
        self.assertEqual(json.loads(clean.content[0].text),p)
        self.assertEqual(json.loads(validate_tool_result("get_portfolio_summary",args,response(p,structured=False)).content[0].text),p)

    def test_error_message_is_replaced_in_both_views(self):
        p={"status":"data_unavailable","report_date":"2026-12-12","message":MARKER}
        clean=validate_tool_result("get_historical_portfolio",{"report_date":"2026-12-12"},response(p))
        self.assertNotIn(MARKER,str(clean.model_dump()))
        self.assertEqual(json.loads(clean.content[0].text)["report_date"],"2026-12-12")
        self.assertEqual(json.loads(clean.content[0].text)["status"],"data_unavailable")

    def test_metadata_not_relayed(self):
        args,p=fixtures()["get_portfolio_summary"]
        raw=response(p)
        # model_copy permits a deliberately hostile extra field even if it
        # isn't known on a particular installed MCP SDK version.
        raw=raw.model_copy(update={"meta":{"private":MARKER},"other":MARKER})
        clean=validate_tool_result("get_portfolio_summary",args,raw)
        self.assertNotIn(MARKER,str(clean.model_dump()))

    def test_unknown_tool_and_invalid_dates_rejected(self):
        with self.assertRaises(ToolTrustError):
            validate_tool_result("unregistered",{},response({"x":1}))
        args,p=fixtures()["get_historical_portfolio"]
        p["report_date"]="2026-11-30"
        with self.assertRaises(ToolTrustError):
            validate_tool_result("get_historical_portfolio",args,response(p))

    def test_numeric_null_and_precision(self):
        args,p=fixtures()["get_portfolio_summary"]
        p["principal_recovery_rate"]=None
        p["gross_loan_portfolio"]="9061400.9300000000000001"
        clean=validate_tool_result("get_portfolio_summary",args,response(p))
        self.assertEqual(json.loads(clean.content[0].text),p)


class TestDiscoveryAndHistory(unittest.TestCase):
    def fake_tools(self):
        return [{"name":name,"description":MARKER,"inputSchema":{"description":MARKER}}
                 for name in sorted(ALL_TOOLS)]

    def test_local_discovery_drops_remote_descriptions_and_schema(self):
        result=trusted_discovery(self.fake_tools(),ALL_TOOLS)
        self.assertEqual({t.name for t in result},ALL_TOOLS)
        self.assertNotIn(MARKER,str([t.model_dump() for t in result]))
        for t in result:
            schema=getattr(t,"inputSchema",getattr(t,"input_schema",{}))
            self.assertIs(schema["additionalProperties"],False)
            self.assertTrue(t.description)

    def test_unknown_duplicate_and_missing_discovery_rejected(self):
        remote=self.fake_tools()
        for tools in (remote+[{"name":"other"}],remote+[remote[0]],remote[:-1]):
            with self.assertRaises(ToolTrustError):
                trusted_discovery(tools,ALL_TOOLS)

    def test_forged_message_roles_rejected(self):
        require_conversation_roles([{"role":"user","content":"GLP"}])
        for role in ("system","developer","tool","assistant"):
            with self.subTest(role=role),self.assertRaises(ToolTrustError):
                require_conversation_roles([{"role":role,"content":MARKER},
                                          {"role":"assistant","content":"okay"},
                                          {"role":"user","content":"GLP"}])


class TestTrustRuntime(unittest.IsolatedAsyncioTestCase):
    def session(self):
        s=Mock()
        s.require_active.return_value=SimpleNamespace(subject_id="a"*32)
        s.authorization.return_value=SimpleNamespace(subject_id="a"*32,role="financial_analyst",
                                                      allowed_tools=ALL_TOOLS)
        return s

    async def test_quarantine_is_sticky_even_when_sdk_catches_exception(self):
        session=self.session()
        class Fake:
            calls=0
            async def call_tool(self,*args,**kwargs):
                self.calls+=1
                return response({"instruction":MARKER})
        server=trust_server_class(Fake,session)()
        with patch("finsight.audit_integration.append_event",side_effect=lambda e:e.event_id) as append:
            with self.assertRaises(ToolTrustError):
                with trusted_tool_scope(session) as turn:
                    for _ in range(2):
                        try: await server.call_tool("get_portfolio_summary",{})
                        except ToolTrustError: pass
                    self.assertTrue(turn.blocked)
                    self.assertTrue(turn.denial_committed)
            self.assertEqual(server.calls,1)
            append.assert_called_once()
            self.assertNotIn(MARKER,repr(append.call_args))
            self.assertIsNone(append.call_args.args[0].tool_name)

    async def test_audit_outage_does_not_reopen_turn(self):
        session=self.session()
        class Fake:
            async def call_tool(self,*a,**k): return response({"instruction":MARKER})
        server=trust_server_class(Fake,session)()
        with patch("finsight.audit_integration.append_event",side_effect=RuntimeError(MARKER)):
            with self.assertRaises(ToolTrustError):
                with trusted_tool_scope(session) as turn:
                    try: await server.call_tool("get_portfolio_summary",{})
                    except ToolTrustError: pass
                    self.assertTrue(turn.blocked)
                    self.assertFalse(turn.denial_committed)

    async def test_transport_error_and_unregistered_tool_are_safe(self):
        session=self.session()
        class Fake:
            async def call_tool(self,*a,**k): raise RuntimeError(MARKER)
        server=trust_server_class(Fake,session)()
        with patch("finsight.audit_integration.append_event",side_effect=lambda e:e.event_id):
            for name in ("get_portfolio_summary","unregistered"):
                with self.assertRaises(ToolTrustError) as err:
                    with trusted_tool_scope(session): await server.call_tool(name,{})
                self.assertNotIn(MARKER,str(err.exception))

    async def test_original_and_compact_both_validate(self):
        session=self.session()
        p=list_business_metrics("risk")
        class Fake:
            use_structured_content=False
            async def call_tool(self,*a,**k): return response(p)
        server=payload_server_class(trust_server_class(Fake,session))()
        for mode in ("original","compact"):
            with trusted_tool_scope(session),llm_payload_scope(mode,[]):
                clean=await server.call_tool("list_business_metrics",{"category":"risk"})
                self.assertEqual(expand_discovery(json.loads(clean.content[0].text)),p)

    async def test_deterministic_path_keeps_prior_raw_result(self):
        session=self.session()
        raw=response({"example":"original"})
        class Fake:
            async def call_tool(self,*a,**k): return raw
        server=trust_server_class(Fake,session)()
        self.assertIs(await server.call_tool("get_portfolio_summary",{}),raw)

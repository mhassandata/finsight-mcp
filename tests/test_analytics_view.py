"""Offline structured financial analytics and security regressions."""
from copy import deepcopy
from dataclasses import asdict
from decimal import Decimal
import json
import os
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock

from finsight import application_service as app
from finsight.analytics_view import (
    MONTHS, TREND_IDS, RISK_IDS, UNITS, month_end, selection, full_view, scoped_view, payload,
)
from finsight.tool_response_guard import HISTORICAL, RISK, COUNTS, MONTH_RULES
from finsight.data_entitlement import NANO_SCOPE
from test_application_service import Auth, FakeTransport, NANO_SUBJECT, health
from test_tool_trust_boundary import response

VALUES = (
    ("6375300.00", "4218082.92", "421807.92", "7015292.42", 1705, "1.93", "0.00", "0.00"),
    ("6880700.00", "5595670.68", "559566.93", "8300321.74", 2056, "7.97", "1.68", "0.00"),
    ("6529300.00", "5768220.81", "576822.06", "9061400.93", 2315, "18.26", "7.31", "1.54"),
)


def trend(start="2026-09", end="2026-11"):
    rows = []
    for month, values in zip(MONTHS, VALUES):
        if start <= month <= end:
            rows.append({"report_month":month,"start_date":month+"-01","end_date":month_end(month),
                         "report_date":month_end(month),"metrics":dict(zip(TREND_IDS,values)),
                         "mom_comparison":None if not rows else {
                             k:{"absolute_change":None,"growth_pct":None,"percentage_point_change":None} for k in TREND_IDS}})
    return {"status":"success","currency":"PKR","data_source":"synthetic",
            "calculation_scope":"monthly_trends","start_month":start,"end_month":end,
            "total_months":len(rows),"metric_units":{k:UNITS[k] for k in TREND_IDS},
            "calculation_rules":dict(MONTH_RULES),"monthly_results":rows}


def _buckets(count, principal):
    # Fixture aggregate only: not a recreation of the real bucket distribution.
    return [{"dpd_bucket":"0 DPD","loan_count":count,
             "outstanding_principal":principal,"outstanding_fee":"0.00","total_outstanding":principal}]


def historical(month="2026-11"):
    v = dict(zip(TREND_IDS,VALUES[MONTHS.index(month)]))
    p = {k: (1 if k in COUNTS else "1.00") for k in HISTORICAL}
    p.update({k:v[k] for k in RISK_IDS if k in v})
    p.update(status="success",currency="PKR",data_source="synthetic",
             calculation_scope="as_of_date",recovery_rate_scope="cumulative_as_of_date",
             report_date=month_end(month),delinquency_rate="35.77",current_loans=p["active_loans"]-1,
             overdue_loans=1,dpd_distribution=_buckets(p["active_loans"],p["gross_loan_portfolio"]))
    return p


def nano():
    p = {k:(1 if k in COUNTS else "1.00") for k in RISK}
    p.update(currency="PKR",data_source="synthetic",report_date="2026-11-30",
             active_loans=526,current_loans=208,overdue_loans=318,
             gross_loan_portfolio="2022554.32",par_30="37.07",par_60="10.00",par_90="1.00",
             delinquency_rate="60.46",dpd_distribution=_buckets(526,"2022554.32"),
             data_scope=deepcopy(NANO_SCOPE))
    return p


def values(view):
    return {m.metric_id:m.value for m in view.kpis}


class TestAnalyticsContracts(TestCase):
    def test_full_range_reconciles_and_sums_flows_not_stocks(self):
        v = full_view(response(trend()),response(historical()),MONTHS[0],MONTHS[-1])
        self.assertEqual(values(v)["total_disbursement"],Decimal("19785300.00"))
        self.assertEqual(values(v)["fee_collection"],Decimal("1558196.91"))
        self.assertEqual(values(v)["gross_loan_portfolio"],Decimal("9061400.93"))
        self.assertEqual(values(v)["par_30"],Decimal("18.26"))
        self.assertEqual(v.report_date,"2026-11-30")
        self.assertEqual(len(v.monthly),3)

    def test_october_filter_exact_end_and_single_month_flow(self):
        v = full_view(trend("2026-10","2026-10"),historical("2026-10"),"2026-10","2026-10")
        self.assertEqual((v.report_date,values(v)["gross_loan_portfolio"],values(v)["par_30"]),
                         ("2026-10-31",Decimal("8300321.74"),Decimal("7.97")))
        self.assertEqual(values(v)["fee_collection"],Decimal("559566.93"))

    def test_scoped_data_no_monthly_or_flow(self):
        v = scoped_view(response(nano()),"2026-11-30")
        self.assertEqual(v.data_scope,"nano_loan")
        self.assertEqual(v.monthly,())
        self.assertNotIn("fee_collection",values(v))
        self.assertEqual(values(v)["gross_loan_portfolio"],Decimal("2022554.32"))

    def test_no_active_nano_data_unavailable_no_error_reflection(self):
        p={"status":"no_data","data_source":"synthetic","data_scope":deepcopy(NANO_SCOPE),
           "message":"private marker"}
        v=scoped_view(p,"2026-11-30")
        self.assertEqual((v.status,v.kpis,v.monthly,v.buckets),("unavailable",(),(),()))
        self.assertNotIn("private marker",str(v))
        p["gross_loan_portfolio"]="0.00"
        with self.assertRaises(Exception):
            scoped_view(p,"2026-11-30")

    def test_invalid_ranges_and_cross_scope(self):
        for args in (("all_products",None,None),("all_products","2026-11","2026-09"),
                     ("all_products","2026-08","2026-11"),("nano_loan","2026-09","2026-11"),
                     ("nano_loan",None,"2026-11"),("all_products",[],[]),("unknown",None,None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                selection(*args)

    def test_unknown_scope_and_wrong_snapshot_denied(self):
        for invalid in ({"data_scope":{}},{"report_date":"2026-10-31"},{"currency":"USD"},{"data_source":"real"}):
            p=nano();p.update(invalid)
            with self.subTest(invalid=invalid),self.assertRaises(Exception):
                scoped_view(p,"2026-11-30")

    def test_reject_conflicting_mcp_representations(self):
        p=nano();q=deepcopy(p);q["par_30"]="99.00"
        with self.assertRaises(Exception):
            scoped_view(response(p,text=json.dumps(q)),"2026-11-30")
        with self.assertRaises(Exception):
            payload(response(p,text='{"x":1,"x":2}'))

    def test_nonfinite_unexpected_and_inconsistent_values_denied(self):
        variants = [{"par_30":"101"},{"par_30":True},{"par_30":"NaN"},{"secret":"private"},
                    {"gross_loan_portfolio":"1.00"},{"active_loans":0}]
        for change in variants:
            p=nano();p.update(change)
            with self.subTest(change=change),self.assertRaises(Exception):
                scoped_view(p,"2026-11-30")

    def test_cross_tool_disagreement_and_missing_month_rejected(self):
        p=historical();p["par_30"]="17.00"
        with self.assertRaises(Exception):
            full_view(trend(),p,MONTHS[0],MONTHS[-1])
        t=trend();t["monthly_results"].pop(1)
        with self.assertRaises(Exception):
            full_view(t,historical(),MONTHS[0],MONTHS[-1])

    def test_missing_value_preserved_not_zero(self):
        t=trend();t["monthly_results"][0]["metrics"]["fee_collection"]=None
        v=full_view(t,historical(),MONTHS[0],MONTHS[-1])
        self.assertIsNone(values(v)["fee_collection"])
        self.assertIsNone(dict((m.metric_id,m.value) for m in v.monthly[0].metrics)["fee_collection"])

    def test_unavailable_has_no_financial_rows(self):
        t={"status":"data_unavailable","requested_start_month":MONTHS[0],"requested_end_month":MONTHS[-1],
           "available_start_date":"2026-09-01","available_end_date":"2026-11-30","message":"private ignored"}
        v=full_view(t,None,MONTHS[0],MONTHS[-1])
        self.assertEqual((v.status,v.kpis,v.monthly,v.buckets),("unavailable",(),(),()))
        self.assertNotIn("private ignored",str(v))


class TestAnalyticsService(IsolatedAsyncioTestCase):
    def setUp(self):
        self.backend=FakeTransport()
        self.events=[]
        self.env=patch.dict(os.environ,{"FINSIGHT_NANO_SUBJECT_ID":NANO_SUBJECT},clear=True)
        self.env.start();self.addCleanup(self.env.stop)
        async def override(session,scoped,name,args):
            if name=="get_monthly_trends":
                return response(trend(args["start_month"],args["end_month"]))
            if name=="get_historical_portfolio":
                return response(historical(args["report_date"][:7]))
            if name=="get_risk_summary":
                return response(nano())
        self.backend.override=override
        for p in (patch.object(app,"_open_server",self.backend.open),
                  patch.object(app,"_run_model",new_callable=AsyncMock),
                  patch("finsight.audit_integration.append_event",side_effect=lambda e:(self.events.append(e),e.event_id)[1])):
            obj=p.start();self.addCleanup(p.stop)
            if isinstance(obj,AsyncMock):
                self.model=obj
                obj.side_effect=AssertionError("unexpected model")

    async def test_full_one_connection_three_calls_no_usage_or_memory(self):
        s=app.ApplicationSession(Auth())
        before=s.view()
        r=await s.analytics(MONTHS[0],MONTHS[-1])
        self.assertEqual(r.session,before)
        self.assertEqual(r.mcp_attempts,3)
        self.assertEqual(self.backend.opens,self.backend.closes)
        self.assertEqual(self.backend.opens,1)
        self.assertEqual([n for _,n,_ in self.backend.calls],
                         ["get_server_status","get_monthly_trends","get_historical_portfolio"])
        self.model.assert_not_awaited()

    async def test_scoped_only_two_calls_and_deny_period_before_transport(self):
        s=app.ApplicationSession(Auth("risk_analyst"))
        with self.assertRaises(app.AnalyticsSelectionError):
            await s.analytics(MONTHS[0],MONTHS[-1])
        self.assertEqual(self.backend.opens,0)
        r=await s.analytics()
        self.assertEqual(r.mcp_attempts,2)
        self.assertEqual([n for _,n,_ in self.backend.calls],["get_server_status","get_risk_summary"])
        self.assertEqual(r.data.data_scope,"nano_loan")
        self.model.assert_not_awaited()

    async def test_failed_payload_audited_session_closed_without_release(self):
        async def bad(session,scoped,name,args):
            if name=="get_risk_summary":
                p=nano();p["secret"]="never release";return p
        self.backend.override=bad
        s=app.ApplicationSession(Auth("risk_analyst"))
        with self.assertRaises(app.ApplicationError) as err:
            await s.analytics()
        self.assertNotIn("never release",str(err.exception))
        self.assertTrue(self.events)
        with self.assertRaises(app.ApplicationClosed):
            s.view()

    async def test_revocation_on_transport_teardown_discards_result(self):
        a=Auth("risk_analyst")
        s=app.ApplicationSession(a)
        self.backend.on_close=lambda session:setattr(a,"active",False)
        with self.assertRaises(app.ApplicationClosed):
            await s.analytics()

    async def test_snapshot_later_than_health_unavailable_no_extra_calls(self):
        async def old(session,scoped,name,args):
            if name=="get_server_status":
                p=health(False);p["latest_report_date"]="2026-10-31";return p
        self.backend.override=old
        s=app.ApplicationSession(Auth())
        r=await s.analytics(MONTHS[0],MONTHS[-1])
        self.assertEqual(r.data.status,"unavailable")
        self.assertEqual(r.mcp_attempts,1)
        self.assertFalse(r.data.kpis)

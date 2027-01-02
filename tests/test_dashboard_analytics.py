"""Dashboard controller and real Streamlit AppTest with controlled data."""
from unittest import TestCase, skipIf
from unittest.mock import patch
from dataclasses import replace

from finsight.analytics_view import full_view, scoped_view
from finsight.application_service import AnalyticsResult
from finsight.dashboard_state import DashboardController, IDLE_TIMEOUT_SECONDS
from test_analytics_view import trend, historical, nano, MONTHS
from test_dashboard_state import FakeApplication
from test_dashboard_ui import AppTest, ROOT, CREDENTIAL, button


class AnalyticsApp(FakeApplication):
    def __init__(self, role="financial_analyst"):
        super().__init__(role)
        self.loads=[]
        self.bad_scope=False
        self.after_load=None

    async def analytics(self, start=None, end=None):
        self.loads.append((start,end))
        data = (scoped_view(nano(),"2026-11-30") if self.current.role=="risk_analyst"
                else full_view(trend(start,end),historical(end),start,end))
        if self.bad_scope:
            data=replace(data,data_scope="all_products")
        if self.after_load:
            self.after_load()
        return AnalyticsResult(data,self.current,2 if start is None else 3,0.125)


class TestAnalyticsController(TestCase):
    def connect(self,role="financial_analyst"):
        self.now=1000
        self.app=AnalyticsApp(role)
        self.c=DashboardController(clock=lambda:self.now)
        with patch("finsight.dashboard_state.login",return_value=self.app):
            self.assertTrue(self.c.sign_in("test"))

    def test_load_explicit_only_and_reset_clears_data(self):
        self.connect()
        self.assertTrue(self.c.select_workspace("Financial KPIs"))
        self.assertFalse(self.app.loads)
        self.assertTrue(self.c.load_analytics(MONTHS[0],MONTHS[-1]))
        for _ in range(3):
            self.assertIsNotNone(self.c.snapshot().analytics)
        self.assertEqual(len(self.app.loads),1)
        self.assertEqual(self.c.snapshot().session.usage.questions,0)
        self.assertTrue(self.c.clear_conversation())
        self.assertIsNone(self.c.snapshot().analytics)

    def test_cross_scope_rejected_without_service_and_clears_old_view(self):
        self.connect("risk_analyst")
        self.assertTrue(self.c.load_analytics())
        self.assertFalse(self.c.load_analytics(MONTHS[0],MONTHS[-1]))
        self.assertEqual(self.app.loads,[(None,None)])
        self.assertIsNone(self.c.snapshot().analytics)

    def test_wrong_scope_result_closes_session(self):
        self.connect("risk_analyst")
        self.app.bad_scope=True
        self.assertFalse(self.c.load_analytics())
        self.assertIsNone(self.c.snapshot())
        self.assertTrue(self.app.closed)

    def test_timeout_during_load_discards_result(self):
        self.connect()
        self.app.after_load=lambda:setattr(self,"now",self.now+IDLE_TIMEOUT_SECONDS)
        self.assertFalse(self.c.load_analytics(MONTHS[0],MONTHS[-1]))
        self.assertIsNone(self.c.snapshot())

    def test_revocation_clears_loaded_result(self):
        self.connect()
        self.assertTrue(self.c.load_analytics(MONTHS[0],MONTHS[-1]))
        self.app.fail_view=True
        self.assertIsNone(self.c.snapshot())
        self.assertFalse(self.c.load_analytics(MONTHS[0],MONTHS[-1]))

    def test_health_refresh_clears_snapshot_and_no_reload(self):
        self.connect()
        self.assertTrue(self.c.load_analytics(MONTHS[0],MONTHS[-1]))
        self.assertTrue(self.c.refresh_health())
        self.assertIsNone(self.c.snapshot().analytics)
        self.assertEqual(len(self.app.loads),1)


@skipIf(AppTest is None,"Install requirements-dashboard.txt")
class TestAnalyticsUI(TestCase):
    def login(self,app):
        with patch("finsight.dashboard_state.login",return_value=app):
            at=AppTest.from_file(str(ROOT/"dashboard.py"),default_timeout=20).run()
            at.text_input(key=CREDENTIAL).set_value("private fake credential")
            button(at,"Sign in").click().run()
        self.assertFalse(at.exception)
        return at

    def test_full_filters_chart_load_and_rerun_no_extra_calls(self):
        a=AnalyticsApp()
        at=self.login(a)
        at.radio[0].set_value("Financial KPIs").run()
        self.assertFalse(a.loads)
        self.assertEqual(len(at.selectbox),2)
        button(at,"Load financial KPIs").click().run()
        self.assertFalse(at.exception)
        self.assertIn("PKR 9,061,400.93",[m.value for m in at.metric])
        self.assertIn("PKR 19,785,300.00",[m.value for m in at.metric])
        self.assertGreaterEqual(len(at.get("vega_lite_chart")),5)
        at.run()
        self.assertEqual(a.loads,[(MONTHS[0],MONTHS[-1])])
        at.selectbox[0].set_value("2026-10")
        at.selectbox[1].set_value("2026-10")
        button(at,"Load financial KPIs").click().run()
        self.assertFalse(at.exception)
        self.assertIn("PKR 8,300,321.74",[m.value for m in at.metric])
        self.assertIn("7.97%",[m.value for m in at.metric])

    def test_nano_no_period_filters_and_no_full_data(self):
        a=AnalyticsApp("risk_analyst")
        at=self.login(a)
        at.radio[0].set_value("Nano risk KPIs").run()
        self.assertFalse(at.selectbox)
        button(at,"Load scoped KPIs").click().run()
        self.assertFalse(at.exception)
        self.assertIn("PKR 2,022,554.32",[m.value for m in at.metric])
        self.assertIn("37.07%",[m.value for m in at.metric])
        self.assertEqual(len(at.get("vega_lite_chart")),2)
        self.assertNotIn("Disbursement",[m.label for m in at.metric])
        self.assertEqual(a.loads,[(None,None)])
        button(at,"Sign out").click().run()
        self.assertFalse(at.metric)
        self.assertFalse(at.get("vega_lite_chart"))

    def test_revoked_screen_has_no_charts_after_rerun(self):
        a=AnalyticsApp("risk_analyst")
        at=self.login(a)
        at.radio[0].set_value("Nano risk KPIs").run()
        button(at,"Load scoped KPIs").click().run()
        a.fail_view=True
        at.run()
        self.assertFalse(at.exception)
        self.assertFalse(at.metric)
        self.assertFalse(at.get("vega_lite_chart"))
        self.assertEqual(len(at.text_input),1)

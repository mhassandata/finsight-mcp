"""Test security monitoring contracts without PostgreSQL, credentials or API calls."""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from finsight import audit_report as report

NOW=datetime(2026,12,29,7,30,tzinfo=timezone.utc)
START=NOW-timedelta(hours=24)
GRACE=timedelta(seconds=120)


def row(states, *, age=5, consistent=True, admin=False, first_age=None):
    return {"correlation_id":uuid4(),"states":list(states),"consistent":consistent,
            "first_event":NOW-timedelta(seconds=first_age if first_age is not None else age+1),
            "last_event":NOW-timedelta(seconds=age),
            **({"action":"assign_role","target_subject_id":"a"*32,"previous_role":"auditor",
                "new_role":"risk_analyst","previous_assignment_id":"b"*32,"new_assignment_id":"c"*32}
               if admin else {"tool_name":"get_risk_summary","app_role":"risk_analyst"})}


MCP_OK=("authorization:success","tool_call:started","tool_call:success")
ADMIN_OK=("started","prepared","success")
SAFE=dict(database_name="finsight_db",effective_user=report.REPORTER,login_user=report.REPORTER,
          **{flag:True for flag in report.FLAGS})


class TestAuditReportRules(unittest.TestCase):
    def test_completed_mcp(self):
        self.assertEqual(report.classify(row(MCP_OK),"mcp",NOW,GRACE),"completed")

    def test_mcp_rejection_before_start(self):
        self.assertEqual(report.classify(row(("authorization:denied",)),"mcp",NOW,GRACE),"denied")

    def test_mcp_preflight_error(self):
        self.assertEqual(report.classify(row(("authorization:error",)),"mcp",NOW,GRACE),"error")

    def test_mcp_denial_during_tool(self):
        self.assertEqual(report.classify(row((*MCP_OK[:2],"tool_call:denied")),"mcp",NOW,GRACE),"denied")

    def test_mcp_execution_error(self):
        self.assertEqual(report.classify(row((*MCP_OK[:2],"tool_call:error")),"mcp",NOW,GRACE),"error")

    def test_release_denial_not_completed(self):
        self.assertEqual(report.classify(row((*MCP_OK,"authorization:denied")),"mcp",NOW,GRACE),"release_denied")

    def test_release_error_not_completed(self):
        self.assertEqual(report.classify(row((*MCP_OK,"authorization:error")),"mcp",NOW,GRACE),"release_error")

    def test_mcp_in_progress(self):
        self.assertEqual(report.classify(row(MCP_OK[:2],age=119),"mcp",NOW,GRACE),"in_progress")

    def test_mcp_exact_stale_boundary(self):
        self.assertEqual(report.classify(row(MCP_OK[:2],age=120),"mcp",NOW,GRACE),"stale_incomplete")

    def test_mcp_authorization_without_start_stale(self):
        self.assertEqual(report.classify(row(MCP_OK[:1],age=200),"mcp",NOW,GRACE),"stale_incomplete")

    def test_admin_success(self):
        self.assertEqual(report.classify(row(ADMIN_OK,admin=True),"admin",NOW,GRACE),"completed")

    def test_admin_denied(self):
        self.assertEqual(report.classify(row(("started","denied"),admin=True),"admin",NOW,GRACE),"denied")

    def test_admin_error_before_or_after_prepare(self):
        for states in (("started","error"),("started","prepared","error")):
            with self.subTest(states=states):
                self.assertEqual(report.classify(row(states,admin=True),"admin",NOW,GRACE),"error")

    def test_admin_pending_before_or_after_prepare(self):
        for states in (("started",),("started","prepared")):
            with self.subTest(states=states):
                self.assertEqual(report.classify(row(states,admin=True,age=121),"admin",NOW,GRACE),"stale_incomplete")

    def test_malformed_lifecycle_not_success(self):
        for states in (("prepared","success"),("started","success"),("started","prepared","success","error")):
            with self.subTest(states=states):
                self.assertEqual(report.classify(row(states,admin=True),"admin",NOW,GRACE),"review")

    def test_inconsistent_metadata_review(self):
        self.assertEqual(report.classify(row(MCP_OK,consistent=False),"mcp",NOW,GRACE),"review")

    def test_old_stale_included_not_recent(self):
        old=row(MCP_OK[:2],age=100000)
        info=report.correlation_summary([old],"mcp",START,NOW,GRACE,False)
        self.assertEqual(info["correlations_touched_in_window"],0)
        self.assertEqual(info["stale_incomplete_all_ages"],1)

    def test_window_crossing_complete_preserved(self):
        crossing=row(MCP_OK,first_age=100000,age=1)
        info=report.correlation_summary([crossing],"mcp",START,NOW,GRACE,False)
        self.assertEqual(info["lifecycle_counts_in_window"],{"completed":1})

    def test_aggregate_default_no_ids(self):
        info=report.correlation_summary([row(ADMIN_OK,admin=True)],"admin",START,NOW,GRACE,False)
        self.assertNotIn("recent_details",info)
        self.assertNotIn("a"*32,repr(info))

    def test_details_include_role_history_cap(self):
        rows=[row(ADMIN_OK,admin=True) for _ in range(30)]
        info=report.correlation_summary(rows,"admin",START,NOW,GRACE,True)
        self.assertEqual(info["correlations_touched_in_window"],30)
        self.assertEqual(len(info["recent_details"]),20)
        self.assertEqual(info["recent_details"][0]["previous_role"],"auditor")
        self.assertEqual(info["recent_details"][0]["new_role"],"risk_analyst")

    def test_cap_rejects_partial_results(self):
        with patch.object(report,"MAX_CORRELATIONS",1), self.assertRaises(report.ReportError):
            report.correlation_summary([row(MCP_OK),row(MCP_OK)],"mcp",START,NOW,GRACE,False)

    def test_alert_boundary_and_no_false_alert_below(self):
        zero={"stale_incomplete_all_ages":0,"review_in_report_scope":0}
        self.assertEqual(report.evaluate_alerts(dict(auth_denials=4,access_denials=2),zero,zero,0),[])
        codes={a["rule"] for a in report.evaluate_alerts(dict(auth_denials=5,access_denials=3),zero,zero,0)}
        self.assertEqual(codes,{"AUTH_DENIAL_BURST","ACCESS_DENIAL_BURST"})

    def test_alert_stale_both_review_and_error(self):
        dirty={"stale_incomplete_all_ages":1,"review_in_report_scope":2}
        codes={a["rule"] for a in report.evaluate_alerts(dict(auth_denials=0,access_denials=0),dirty,dirty,1)}
        self.assertEqual(codes,{"STALE_MCP_LIFECYCLE","STALE_ADMIN_LIFECYCLE","UNEXPECTED_LIFECYCLE","AUDIT_RECORDED_ERRORS"})

    def test_in_progress_is_not_stale(self):
        info=report.correlation_summary([row(MCP_OK[:2],age=20)],"mcp",START,NOW,GRACE,False)
        self.assertEqual(info["in_progress_all_ages"],1)
        self.assertEqual(info["stale_incomplete_all_ages"],0)


class TestReportDatabase(unittest.TestCase):
    def test_fixed_reporter_configuration(self):
        config=report.database_config(dict(DB_HOST="localhost",DB_PORT="5433",DB_NAME="finsight_db",
                                          DB_AUDIT_REPORT_PASSWORD="report-only",DB_AUDIT_PASSWORD="writer",
                                          DB_USER="postgres",DB_PASSWORD="reader"))
        self.assertEqual(config["user"],report.REPORTER)
        self.assertEqual(config["password"],"report-only")
        self.assertIn("default_transaction_read_only=on",config["options"])

    def test_invalid_config_no_fallback(self):
        base=dict(DB_HOST="localhost",DB_PORT="5433",DB_NAME="finsight_db",DB_AUDIT_REPORT_PASSWORD="private")
        for change in ({"DB_HOST":"example.org"},{"DB_NAME":"wrong"},{"DB_PORT":"x"},
                       {"DB_PORT":"99999"},{"DB_AUDIT_REPORT_PASSWORD":"","DB_AUDIT_PASSWORD":"writer"}):
            with self.subTest(change=change),self.assertRaises(report.ReportError):
                report.database_config(base|change)

    def test_snapshot_sets_transaction_before_catalog_read(self):
        conn=MagicMock()
        cursor=MagicMock()
        cursor.fetchone.side_effect=[SAFE,{"as_of":NOW}]
        conn.execute.return_value=cursor
        self.assertEqual(report.start_snapshot(conn),NOW)
        self.assertEqual(conn.execute.call_args_list[0].args[0],"SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")

    def test_catalog_gate_rejects_each_unsafe_condition(self):
        for flag in report.FLAGS+("login_user","effective_user","database_name"):
            with self.subTest(flag=flag),self.assertRaises(report.ReportError):
                conn=MagicMock()
                conn.execute.return_value.fetchone.return_value=SAFE|{flag:False}
                report.start_snapshot(conn)

    def test_invalid_database_time_denied(self):
        conn=MagicMock()
        conn.execute.return_value.fetchone.side_effect=[SAFE,{"as_of":NOW.replace(tzinfo=None)}]
        with self.assertRaises(report.ReportError):
            report.start_snapshot(conn)

    def test_lifecycle_queries_window_after_grouping(self):
        for sql in (report.MCP_LIFECYCLE_SQL,report.ADMIN_LIFECYCLE_SQL):
            self.assertIn("WHERE recorded_at <= %s",sql)
            self.assertIn("HAVING max(recorded_at) >= %s",sql)
            self.assertNotIn("WHERE recorded_at >= %s",sql)

    def make_conn(self, empty=False):
        conn=MagicMock()
        responses={
            report.MCP_EVENT_SQL:[{"event_type":"authentication","outcome":"success","reason_code":"none","event_count":2},
                                  {"event_type":"authorization","outcome":"denied","reason_code":"rbac_denied","event_count":1}],
            report.ADMIN_EVENT_SQL:[{"action":"assign_role","outcome":"success","reason_code":"none","event_count":1}],
            report.DENIAL_SQL:[{"app_role":"risk_analyst","tool_name":"get_lending_summary","reason_code":"rbac_denied","denial_events":1,"correlations":1}],
            report.MCP_LIFECYCLE_SQL:[row(MCP_OK)],
            report.ADMIN_LIFECYCLE_SQL:[row(ADMIN_OK,admin=True)],
        }
        if empty:
            responses={k:[] for k in responses}
        def execute(sql,params):
            cursor=MagicMock()
            if sql==report.BURST_SQL:
                cursor.fetchone.return_value=dict(auth_denials=0,access_denials=0)
            else:
                cursor.fetchall.return_value=responses[sql]
            return cursor
        conn.execute.side_effect=execute
        return conn

    def test_full_report_reconciles_event_counts_and_no_ids(self):
        info=report.collect_report(self.make_conn(),NOW)
        self.assertEqual(info["event_totals"],dict(mcp=3,administrative=1,combined=4))
        self.assertEqual(info["authentication_session_events"]["success"],2)
        self.assertEqual(info["monitoring_status"],"no_rules_triggered")
        self.assertEqual(info["openai_requests"],0)
        self.assertNotIn("a"*32,json.dumps(info))

    def test_no_recent_events_not_claimed_healthy(self):
        info=report.collect_report(self.make_conn(empty=True),NOW)
        self.assertEqual(info["monitoring_status"],"no_recent_events")

    def test_parameterized_windows_and_burst(self):
        conn=self.make_conn()
        report.collect_report(conn,NOW,24,120)
        self.assertEqual(conn.execute.call_args_list[0].args[1],(START,NOW))
        self.assertEqual(conn.execute.call_args_list[3].args[1],(NOW-timedelta(minutes=15),NOW))
        self.assertEqual(conn.execute.call_args_list[4].args[1],(NOW,START,report.MAX_CORRELATIONS+1))

    def test_invalid_window_before_queries(self):
        conn=MagicMock()
        with self.assertRaises(report.ReportError):
            report.collect_report(conn,NOW,0)
        conn.execute.assert_not_called()

    def test_generate_sanitizes_driver_error(self):
        with patch.object(report,"connect_reporter",side_effect=RuntimeError("password=private")):
            with self.assertRaises(report.ReportError) as raised:
                report.generate_report()
        self.assertNotIn("private",str(raised.exception))

    def test_cli_alert_exit(self):
        with patch.object(report,"generate_report",return_value={"alerts":[{"rule":"TEST"}]}):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(report.main(["--fail-on-alerts"]),2)
                self.assertEqual(report.main([]),0)

    def test_cli_failure_no_fake_report(self):
        out,err=io.StringIO(),io.StringIO()
        with patch.object(report,"generate_report",side_effect=report.ReportError("failed")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(report.main([]),1)
        self.assertEqual(out.getvalue(),"")
        self.assertIn("failed",err.getvalue())

    def test_migrations_no_writer_membership_or_admin_password(self):
        base=Path(__file__).resolve().parents[1]/"sql"
        sql=(base/"008_create_audit_reporter.sql").read_text()
        self.assertIn("CREATE ROLE finsight_audit_reporter NOLOGIN",sql)
        self.assertIn("GRANT SELECT ON governance.audit_events,governance.admin_audit_events",sql)
        self.assertNotIn("GRANT finsight_auditor",sql)
        enable=(base/"009_enable_audit_reporter_login.sql").read_text()
        self.assertIn("SCRAM-SHA-256",enable)
        self.assertIn("ALTER ROLE finsight_audit_reporter LOGIN",enable)


if __name__=="__main__":
    unittest.main()

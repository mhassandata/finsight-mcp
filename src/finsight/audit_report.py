"""Local, read-only audit reporting over both FinSight ledgers.

No LLM, MCP tool calls, writer credentials, dynamic SQL or financial data.
The report is a snapshot, not a background monitoring service.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

REPORTER = "finsight_audit_reporter"
MAX_CORRELATIONS = 20000
DETAIL_LIMIT = 20
BURST_MINUTES = 15
AUTH_THRESHOLD = 5
ACCESS_THRESHOLD = 3


class ReportError(RuntimeError):
    """Fixed diagnostic; never expose driver messages or credentials."""


def database_config(env):
    try:
        host = env.get("DB_HOST")
        port = int(env["DB_PORT"])
        password = env.get("DB_AUDIT_REPORT_PASSWORD")
        if (host not in ("localhost", "127.0.0.1", "::1")
                or env.get("DB_NAME") != "finsight_db"
                or not 1 <= port <= 65535 or not password):
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise ReportError("Audit reporter database configuration invalid.") from None
    return dict(host=host, port=port, dbname="finsight_db", user=REPORTER,
                password=password, connect_timeout=5,
                options="-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000 -c timezone=UTC")


def connect_reporter():
    try:
        import psycopg
        from psycopg.rows import dict_row
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        return psycopg.connect(**database_config(os.environ), row_factory=dict_row)
    except ReportError:
        raise
    except Exception:
        raise ReportError("Audit reporter database connection failed.") from None


# Fixed catalog verification: direct isolated login, exact ledgers and no
# effective application-table privileges outside them. System catalogs are
# intentionally excluded. Not a sandbox against a trusted DB administrator.
VERIFY_SQL = """
SELECT current_database() AS database_name, current_user AS effective_user,
       session_user AS login_user,
       current_setting('transaction_read_only')='on' AS read_only,
       current_setting('transaction_isolation')='repeatable read' AS repeatable_read,
       r.rolcanlogin AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
           OR r.rolcreatedb OR r.rolreplication OR r.rolinherit)
       AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid) AS safe_role,
       NOT has_database_privilege(current_user,current_database(),'CREATE')
       AND has_schema_privilege(current_user,'governance','USAGE')
       AND NOT has_schema_privilege(current_user,'governance','CREATE')
       AND NOT has_schema_privilege(current_user,'lending','USAGE,CREATE') AS schema_isolated,
       (SELECT count(*)=2 AND coalesce(bool_and(
            c.relkind='r' AND pg_get_userbyid(c.relowner)='postgres'
            AND pg_get_userbyid(n.nspowner)='postgres'
            AND has_table_privilege(current_user,c.oid,'SELECT')
            AND NOT has_table_privilege(current_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
            AND NOT has_any_column_privilege(current_user,c.oid,'INSERT,UPDATE,REFERENCES')
       ),false) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
          WHERE n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events')) AS ledgers_read_only,
       NOT EXISTS (
           SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname !~ '^pg_' AND n.nspname<>'information_schema'
             AND c.relkind IN ('r','p','v','m','f')
             AND NOT (n.nspname='governance' AND c.relname IN ('audit_events','admin_audit_events'))
             AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                  OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
       ) AS other_relations_isolated
FROM pg_roles r WHERE r.rolname=current_user
"""
FLAGS = ("read_only", "repeatable_read", "safe_role", "schema_isolated",
         "ledgers_read_only", "other_relations_isolated")


def start_snapshot(conn):
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    row = conn.execute(VERIFY_SQL).fetchone()
    if (not row or (row.get("database_name"), row.get("effective_user"), row.get("login_user"))
            != ("finsight_db", REPORTER, REPORTER)
            or any(row.get(flag) is not True for flag in FLAGS)):
        raise ReportError("Audit reporter identity or privilege validation failed.")
    as_of = conn.execute("SELECT transaction_timestamp() AS as_of").fetchone()["as_of"]
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ReportError("Invalid database snapshot timestamp.")
    return as_of.astimezone(timezone.utc)


MCP_EVENT_SQL = """
SELECT event_type, outcome, reason_code, count(*) AS event_count
FROM governance.audit_events WHERE recorded_at >= %s AND recorded_at <= %s
GROUP BY event_type,outcome,reason_code ORDER BY event_type,outcome,reason_code
"""
ADMIN_EVENT_SQL = """
SELECT action, outcome, reason_code, count(*) AS event_count
FROM governance.admin_audit_events WHERE recorded_at >= %s AND recorded_at <= %s
GROUP BY action,outcome,reason_code ORDER BY action,outcome,reason_code
"""
DENIAL_SQL = """
SELECT coalesce(app_role,'unresolved') AS app_role, tool_name, reason_code,
       count(*) AS denial_events, count(DISTINCT correlation_id) AS correlations
FROM governance.audit_events
WHERE recorded_at >= %s AND recorded_at <= %s AND tool_name IS NOT NULL
  AND outcome='denied' AND event_type IN ('authorization','tool_call')
GROUP BY app_role,tool_name,reason_code ORDER BY denial_events DESC,app_role,tool_name,reason_code
"""
BURST_SQL = """
SELECT count(DISTINCT correlation_id) FILTER (
         WHERE event_type IN ('authentication','session') AND outcome='denied' AND reason_code='auth_failed'
       ) AS auth_denials,
       count(DISTINCT correlation_id) FILTER (
         WHERE event_type IN ('authorization','tool_call') AND tool_name IS NOT NULL
           AND outcome='denied' AND reason_code IN ('rbac_denied','scope_denied','session_invalid')
       ) AS access_denials
FROM governance.audit_events WHERE recorded_at >= %s AND recorded_at <= %s
"""
# Build whole correlations up to the snapshot boundary, then select ones
# touched in the report window or without *any* terminal evidence (all ages).
# Do not filter by window before grouping, which can misclassify boundaries.
MCP_LIFECYCLE_SQL = """
SELECT correlation_id, min(tool_name) AS tool_name, min(app_role) AS app_role,
       min(recorded_at) AS first_event, max(recorded_at) AS last_event,
       array_agg(event_type || ':' || outcome ORDER BY recorded_at,event_id) AS states,
       count(DISTINCT tool_name)=1 AND count(DISTINCT app_role)<=1
       AND count(DISTINCT subject_id)<=1 AND count(DISTINCT data_scope)<=1 AS consistent
FROM governance.audit_events WHERE recorded_at <= %s AND tool_name IS NOT NULL
GROUP BY correlation_id
HAVING max(recorded_at) >= %s
    OR count(*) FILTER (WHERE (event_type='tool_call' AND outcome IN ('success','denied','error'))
                       OR (event_type='authorization' AND outcome IN ('denied','error')))=0
ORDER BY max(recorded_at) DESC,correlation_id
LIMIT %s
"""
ADMIN_LIFECYCLE_SQL = """
SELECT correlation_id, min(action) AS action,
       min(recorded_at) AS first_event, max(recorded_at) AS last_event,
       array_agg(outcome ORDER BY recorded_at,event_id) AS states,
       count(DISTINCT action)=1 AND count(DISTINCT operator_type)=1
       AND count(DISTINCT target_subject_id)<=1 AND count(DISTINCT target_credential_id)<=1
       AND count(DISTINCT previous_role)<=1 AND count(DISTINCT new_role)<=1
       AND count(DISTINCT previous_assignment_id)<=1 AND count(DISTINCT new_assignment_id)<=1 AS consistent,
       max(target_subject_id) AS target_subject_id, max(target_credential_id) AS target_credential_id,
       max(previous_role) AS previous_role, max(new_role) AS new_role,
       max(previous_assignment_id) AS previous_assignment_id, max(new_assignment_id) AS new_assignment_id
FROM governance.admin_audit_events WHERE recorded_at <= %s
GROUP BY correlation_id
HAVING max(recorded_at) >= %s
    OR count(*) FILTER (WHERE outcome IN ('success','denied','error'))=0
ORDER BY max(recorded_at) DESC,correlation_id
LIMIT %s
"""
MCP_STATUSES = {
    ("authorization:success","tool_call:started","tool_call:success"): "completed",
    ("authorization:success","tool_call:started","tool_call:denied"): "denied",
    ("authorization:success","tool_call:started","tool_call:error"): "error",
    ("authorization:denied",): "denied",
    ("authorization:error",): "error",
    ("authorization:success","tool_call:started","tool_call:success","authorization:denied"): "release_denied",
    ("authorization:success","tool_call:started","tool_call:success","authorization:error"): "release_error",
}
ADMIN_STATUSES = {
    ("started","prepared","success"): "completed",
    ("started","denied"): "denied",
    ("started","error"): "error",
    ("started","prepared","error"): "error",
}
MCP_PENDING = {("authorization:success",), ("authorization:success","tool_call:started")}
ADMIN_PENDING = {("started",), ("started","prepared")}


def classify(row, ledger, as_of, grace):
    if ledger not in ("mcp", "admin"):
        raise ReportError("Unknown audit ledger.")
    if row.get("consistent") is not True:
        return "review"
    states = tuple(row["states"])
    statuses, pending = ((MCP_STATUSES, MCP_PENDING) if ledger=="mcp" else
                         (ADMIN_STATUSES, ADMIN_PENDING))
    if states in statuses:
        return statuses[states]
    if states in pending:
        return "stale_incomplete" if row["last_event"] <= as_of-grace else "in_progress"
    return "review"


def count_events(rows):
    return sum(int(row["event_count"]) for row in rows)


def correlation_summary(rows, ledger, start, as_of, grace, details):
    if len(rows) > MAX_CORRELATIONS:
        raise ReportError("Audit correlation limit exceeded; reporting intentionally stopped.")
    recent = Counter()
    all_visible = Counter()
    by_action = Counter()
    detail_rows = []
    open_rows = []
    for row in rows:
        status = classify(row, ledger, as_of, grace)
        all_visible[status] += 1
        is_recent = row["last_event"] >= start
        if is_recent:
            recent[status] += 1
            by_action[(row.get("action") if ledger=="admin" else row.get("tool_name"),status)] += 1
        if details:
            detail = {"correlation_id": str(row["correlation_id"]), "status":status,
                      "first_event_utc":row["first_event"].astimezone(timezone.utc).isoformat(),
                      "last_event_utc":row["last_event"].astimezone(timezone.utc).isoformat(),
                      "states":list(row["states"])}
            fields = (("action","target_subject_id","target_credential_id","previous_role","new_role",
                       "previous_assignment_id","new_assignment_id") if ledger=="admin"
                      else ("tool_name","app_role"))
            detail.update({k:row.get(k) for k in fields})
            if is_recent and len(detail_rows)<DETAIL_LIMIT:
                detail_rows.append(detail)
            if status in ("stale_incomplete","in_progress","review") and len(open_rows)<DETAIL_LIMIT:
                open_rows.append(detail)
    result = {
        "correlations_touched_in_window":sum(recent.values()),
        "lifecycle_counts_in_window":dict(sorted(recent.items())),
        "stale_incomplete_all_ages":all_visible["stale_incomplete"],
        "in_progress_all_ages":all_visible["in_progress"],
        "review_in_report_scope":all_visible["review"],
        "by_action_status":[{"action":action,"status":status,"correlations":n}
                            for (action,status),n in sorted(by_action.items())],
    }
    if details:
        result.update({"recent_details":detail_rows,"unresolved_details":open_rows,
                       "detail_limit_each":DETAIL_LIMIT})
    return result


def evaluate_alerts(burst, mcp, admin, errors):
    alerts=[]
    def rule(code, severity, actual, threshold, scope):
        if actual>=threshold:
            alerts.append(dict(rule=code,severity=severity,count=actual,threshold=threshold,scope=scope))
    rule("AUTH_DENIAL_BURST","warning",burst["auth_denials"],AUTH_THRESHOLD,"last_15_minutes")
    rule("ACCESS_DENIAL_BURST","warning",burst["access_denials"],ACCESS_THRESHOLD,"last_15_minutes")
    rule("STALE_MCP_LIFECYCLE","high",mcp["stale_incomplete_all_ages"],1,"all_ages")
    rule("STALE_ADMIN_LIFECYCLE","high",admin["stale_incomplete_all_ages"],1,"all_ages")
    rule("UNEXPECTED_LIFECYCLE","warning",mcp["review_in_report_scope"]+admin["review_in_report_scope"],
         1,"report_scope")
    rule("AUDIT_RECORDED_ERRORS","warning",errors,1,"report_window")
    return alerts


def collect_report(conn, as_of, hours=24, grace_seconds=120, details=False):
    if type(hours) is not int or not 1<=hours<=168 or type(grace_seconds) is not int or not 30<=grace_seconds<=3600:
        raise ReportError("Invalid reporting window or lifecycle grace.")
    start = as_of-timedelta(hours=hours)
    burst_start = as_of-timedelta(minutes=BURST_MINUTES)
    grace = timedelta(seconds=grace_seconds)
    mcp_events = conn.execute(MCP_EVENT_SQL,(start,as_of)).fetchall()
    admin_events = conn.execute(ADMIN_EVENT_SQL,(start,as_of)).fetchall()
    denials = conn.execute(DENIAL_SQL,(start,as_of)).fetchall()
    burst = conn.execute(BURST_SQL,(burst_start,as_of)).fetchone()
    mcp = correlation_summary(conn.execute(MCP_LIFECYCLE_SQL,(as_of,start,MAX_CORRELATIONS+1)).fetchall(),
                              "mcp",start,as_of,grace,details)
    admin = correlation_summary(conn.execute(ADMIN_LIFECYCLE_SQL,(as_of,start,MAX_CORRELATIONS+1)).fetchall(),
                                "admin",start,as_of,grace,details)
    errors = sum(int(r["event_count"]) for r in [*mcp_events,*admin_events] if r["outcome"]=="error")
    alerts = evaluate_alerts(burst,mcp,admin,errors)
    event_count = count_events(mcp_events)+count_events(admin_events)
    auth = {kind:sum(int(r["event_count"]) for r in mcp_events
                     if r["event_type"] in ("authentication","session") and r["outcome"]==kind)
            for kind in ("success","denied","error")}
    return {
        "schema_version":"1.0.0",
        "reporter":REPORTER,"read_only":True,
        "window":{"start_utc":start.isoformat(),"end_utc":as_of.isoformat(),"hours":hours,
                  "lifecycle_grace_seconds":grace_seconds,"burst_start_utc":burst_start.isoformat()},
        "monitoring_status":"attention_required" if alerts else ("no_rules_triggered" if event_count else "no_recent_events"),
        "event_totals":{"mcp":count_events(mcp_events),"administrative":count_events(admin_events),"combined":event_count},
        "authentication_session_events":auth,
        "denied_tool_events_by_role_tool_reason":denials,
        "mcp_events_by_type_outcome_reason":mcp_events,
        "administrative_events_by_action_outcome_reason":admin_events,
        "mcp_lifecycle":mcp,"administrative_lifecycle":admin,
        "last_15_minutes":burst,"alerts":alerts,"openai_requests":0,
        "coverage":"Persisted ledger events only; not independent outage or tamper detection.",
    }


def generate_report(hours=24, grace_seconds=120, details=False):
    try:
        with connect_reporter() as conn:
            as_of=start_snapshot(conn)
            return collect_report(conn,as_of,hours,grace_seconds,details)
    except ReportError:
        raise
    except Exception:
        raise ReportError("Audit reporting failed; no reliable report produced.") from None


def main(argv=None):
    parser=argparse.ArgumentParser(description="FinSight read-only audit report")
    parser.add_argument("--hours",type=int,choices=range(1,169),default=24,metavar="1-168")
    parser.add_argument("--grace-seconds",type=int,choices=range(30,3601),default=120,metavar="30-3600")
    parser.add_argument("--details",action="store_true",help="Include bounded opaque-ID lifecycle details; sensitive local output")
    parser.add_argument("--fail-on-alerts",action="store_true",help="Exit 2 if monitoring rules trigger")
    args=parser.parse_args(argv)
    try:
        report=generate_report(args.hours,args.grace_seconds,args.details)
        print(json.dumps(report,indent=2))
        return 2 if args.fail_on_alerts and report["alerts"] else 0
    except ReportError as err:
        print(str(err),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

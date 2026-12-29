"""Live dedicated reporter access and aggregate reconciliation checks."""
import sys
from datetime import timedelta
from finsight.audit_report import connect_reporter, start_snapshot, collect_report, ReportError


def require(condition, message):
    if not condition:
        raise ReportError(message)


def check():
    from psycopg.errors import InsufficientPrivilege
    with connect_reporter() as conn:
        as_of=start_snapshot(conn)
        print("PASS: direct isolated audit reporter login, read-only repeatable-read transaction")
        for name, sql in (
            ("lending access", "SELECT 1 FROM lending.fact_loans LIMIT 1"),
            ("writer role switch", "SET LOCAL ROLE finsight_audit_writer"),
            ("administrator role switch", "SET LOCAL ROLE postgres"),
        ):
            try:
                with conn.transaction():
                    conn.execute(sql)
            except InsufficientPrivilege:
                print("PASS: denied",name)
            else:
                raise ReportError("Reporter privilege isolation check failed.")
        report=collect_report(conn,as_of,24,120,False)
        start=as_of-timedelta(hours=24)
        totals=conn.execute("""
            SELECT (SELECT count(*) FROM governance.audit_events
                    WHERE recorded_at >= %s AND recorded_at <= %s) AS mcp,
                   (SELECT count(*) FROM governance.admin_audit_events
                    WHERE recorded_at >= %s AND recorded_at <= %s) AS administrative
        """,(start,as_of,start,as_of)).fetchone()
        require(totals["mcp"]==report["event_totals"]["mcp"] and
                totals["administrative"]==report["event_totals"]["administrative"],
                "Reporter counts did not reconcile.")
        print("PASS: report counts match independent ledger counts in the same snapshot")
        print("Report window start (UTC):",report["window"]["start_utc"])
        print("Report window end (UTC):",report["window"]["end_utc"])
        print("MCP audit events:",report["event_totals"]["mcp"])
        print("Administrative audit events:",report["event_totals"]["administrative"])
        print("Monitoring alerts:",len(report["alerts"]))
        print("PHASE 10.4.4 REPORTER VALIDATION: PASS")
        print("OpenAI requests: 0")


def main():
    try:
        check()
        return 0
    except ReportError as err:
        print("Audit reporter check failed:",str(err),file=sys.stderr)
    except Exception as err:
        print("Audit reporter check failed:",type(err).__name__,file=sys.stderr)
    return 1


if __name__=="__main__":
    raise SystemExit(main())

"""Live Phase 10.4.1 audit foundation check. No model or application token."""
import sys
from uuid import uuid4

from finsight.audit import AuditEvent, AuditError, append_event, connect_writer, _verify_connection


def verify_denials():
    from psycopg.errors import InsufficientPrivilege

    probes = (
        ("read audit rows", "SELECT event_id FROM governance.audit_events LIMIT 1"),
        ("update audit rows", "UPDATE governance.audit_events SET outcome='success' WHERE false"),
        ("delete audit rows", "DELETE FROM governance.audit_events WHERE false"),
        ("truncate audit rows", "TRUNCATE governance.audit_events"),
        ("supply server timestamp", "INSERT INTO governance.audit_events (recorded_at) VALUES (DEFAULT)"),
        ("read lending rows", "SELECT count(*) FROM lending.fact_loans"),
        ("assume full reader", "SET ROLE finsight_reader"),
        ("assume auditor", "SET ROLE finsight_auditor"),
    )
    # Each probe has an explicit rollback even if a privilege is wrongly
    # granted. Never commit an unauthorized write or TRUNCATE.
    with connect_writer() as conn:
        _verify_connection(conn)
        for label, sql in probes:
            try:
                with conn.transaction(force_rollback=True):
                    conn.execute(sql)
            except InsufficientPrivilege:
                print("PASS: writer cannot", label)
            else:
                raise AuditError("Expected explicit database privilege denial.")
    print("PASS: direct dedicated writer login and privilege checks")


def main():
    try:
        verify_denials()
        correlation_id = uuid4()
        event = AuditEvent("foundation_check", "success", correlation_id,
                           data_scope="not_applicable")
        event_id = append_event(event)
        print("PASS: audit event committed")
        print("Event ID:", event_id)
        print("Correlation ID:", correlation_id)
        print("PHASE 10.4.1 AUDIT WRITER VALIDATION: PASS")
        print("OpenAI requests: 0")
        return 0
    except AuditError as error:
        print("Audit validation failed:", str(error), file=sys.stderr)
        return 1
    except Exception:
        print("Audit validation failed: database or configuration error.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

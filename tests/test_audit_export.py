"""Retention and export contracts tested without PostgreSQL or OpenAI."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from finsight import audit_evidence as ev
from finsight import audit_export as export
from finsight import audit_verify as verify
from finsight.audit_report import ReportError

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
AS_OF = ev.utc(NOW)


def mcp(correlation=None, *, age=100, timestamp=None, event_type="foundation_check",
        outcome="success", **extra):
    row = dict(event_id=str(uuid4()), correlation_id=str(correlation or uuid4()),
               recorded_at=ev.utc(timestamp or (NOW - timedelta(days=age))),
               event_type=event_type, outcome=outcome, reason_code="none",
               subject_id=None, app_role=None, data_scope="not_applicable",
               tool_name=None, duration_ms=1)
    row.update(extra)
    return row


def tool_group(*, age=100, terminal="success", suffix=None):
    correlation = uuid4()
    t = NOW - timedelta(days=age)
    base = dict(tool_name="get_risk_summary", subject_id="a"*32,
                app_role="risk_analyst", data_scope="nano_loan")
    rows = [mcp(correlation, timestamp=t, event_type="authorization", **base),
            mcp(correlation, timestamp=t+timedelta(seconds=1), event_type="tool_call",
                outcome="started", duration_ms=None, **base)]
    if terminal:
        rows.append(mcp(correlation, timestamp=t+timedelta(seconds=2), event_type="tool_call",
                        outcome=terminal, reason_code="none" if terminal=="success" else "tool_failed", **base))
    if suffix:
        rows.append(mcp(correlation, timestamp=t+timedelta(seconds=3), event_type="authorization",
                        outcome="denied", reason_code="session_invalid", **base))
    return rows


def admin_group(*, age=400, terminal="success"):
    cid = str(uuid4())
    base = dict(correlation_id=cid, operator_type="local_os_operator", action="assign_role",
                reason_code="none", target_subject_id=None, target_credential_id=None,
                previous_role=None, new_role=None, previous_assignment_id=None,
                new_assignment_id=None, duration_ms=None)
    result = []
    for i, outcome in enumerate(["started", "prepared"] + ([terminal] if terminal else [])):
        row = dict(base, event_id=str(uuid4()), outcome=outcome,
                   recorded_at=ev.utc(NOW-timedelta(days=age)+timedelta(seconds=i)))
        if outcome != "started":
            row.update(target_subject_id="b"*32, new_role="risk_analyst", new_assignment_id="c"*32)
        if outcome == "error":
            row["reason_code"]="local_change_failed"
        result.append(row)
    return result


def ledgers(mcp_rows=(), admin_rows=()):
    return {"mcp":sorted(mcp_rows,key=lambda r:(r["recorded_at"],r["event_id"])),
            "administrative":sorted(admin_rows,key=lambda r:(r["recorded_at"],r["event_id"]))}


def report(mcp_rows=(), admin_rows=(), **kwargs):
    return ev.assess(ledgers(mcp_rows,admin_rows), AS_OF, **kwargs)["ledgers"]


def db_form(row):
    from uuid import UUID
    return dict(row, event_id=UUID(row["event_id"]), correlation_id=UUID(row["correlation_id"]),
                recorded_at=ev.parse_utc(row["recorded_at"]))


class TestRetention(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(report()["mcp"]["total_events"],0)
        self.assertEqual(report()["administrative"]["total_correlations"],0)

    def test_defaults_and_cutoff(self):
        r = report()
        self.assertEqual(r["mcp"]["cutoff_utc"], ev.utc(NOW-timedelta(days=90)))
        self.assertEqual(r["administrative"]["cutoff_utc"], ev.utc(NOW-timedelta(days=365)))

    def test_exact_boundary_kept(self):
        self.assertEqual(report([mcp(age=90)])["mcp"]["events_by_disposition"]["within_window"],1)

    def test_old_successful_singleton_candidate(self):
        self.assertEqual(report([mcp(age=91)])["mcp"]["events_by_disposition"]["aged_success_candidate"],1)

    def test_whole_successful_tool_candidate(self):
        r=report(tool_group())["mcp"]
        self.assertEqual(r["events_by_disposition"]["aged_success_candidate"],3)
        self.assertEqual(r["correlations_by_disposition"]["aged_success_candidate"],1)

    def test_cross_cutoff_never_split(self):
        rows=tool_group()
        rows[-1]["recorded_at"]=ev.utc(NOW-timedelta(days=1))
        r=report(rows)["mcp"]
        self.assertEqual(r["individual_events_older_than_cutoff"],2)
        self.assertEqual(r["events_by_disposition"]["within_window"],3)

    def test_incomplete_preserved(self):
        self.assertEqual(report(tool_group(terminal=None))["mcp"]["events_by_disposition"]["aged_preserve_for_review"],2)

    def test_error_preserved(self):
        self.assertEqual(report(tool_group(terminal="error"))["mcp"]["events_by_disposition"]["aged_preserve_for_review"],3)

    def test_release_denied_preserved(self):
        self.assertEqual(report(tool_group(suffix=True))["mcp"]["events_by_disposition"]["aged_preserve_for_review"],4)

    def test_inconsistent_subject_preserved(self):
        rows=tool_group()
        rows[-1]["subject_id"]="d"*32
        self.assertEqual(report(rows)["mcp"]["events_by_disposition"]["aged_preserve_for_review"],3)

    def test_auth_denied_preserved(self):
        row=mcp(event_type="authentication",outcome="denied",reason_code="auth_failed")
        self.assertEqual(report([row])["mcp"]["events_by_disposition"]["aged_preserve_for_review"],1)

    def test_auth_success_candidate(self):
        row=mcp(event_type="authentication",subject_id="a"*32,app_role="auditor")
        self.assertEqual(report([row])["mcp"]["events_by_disposition"]["aged_success_candidate"],1)

    def test_admin_completed_candidate(self):
        self.assertEqual(report(admin_rows=admin_group())["administrative"]["events_by_disposition"]["aged_success_candidate"],3)

    def test_admin_incomplete_and_error_preserved(self):
        for term,n in ((None,2),("error",3)):
            with self.subTest(term=term):
                self.assertEqual(report(admin_rows=admin_group(terminal=term))["administrative"]
                                 ["events_by_disposition"]["aged_preserve_for_review"],n)

    def test_admin_revision_conflict_preserved(self):
        rows=admin_group()
        rows[-1]["new_assignment_id"]="e"*32
        self.assertEqual(report(admin_rows=rows)["administrative"]["events_by_disposition"]["aged_preserve_for_review"],3)

    def test_future_timestamp_preserved_and_flagged(self):
        r=report([mcp(age=-1)])["mcp"]
        self.assertEqual(r["future_timestamp_events"],1)
        self.assertEqual(r["events_by_disposition"]["within_window"],1)

    def test_custom_days(self):
        self.assertEqual(report([mcp(age=2)],mcp_days=1)["mcp"]["events_by_disposition"]["aged_success_candidate"],1)

    def test_invalid_days(self):
        for value in (0,3651,True,1.5,"90"):
            with self.subTest(value=value), self.assertRaises(ev.EvidenceError):
                report(mcp_days=value)

    def test_extra_payload_field_rejected(self):
        with self.assertRaises(ev.EvidenceError):
            report([mcp(prompt="secret")])

    def test_bad_timestamp_rejected(self):
        with self.assertRaises(ev.EvidenceError):
            report([dict(mcp(),recorded_at="2026-01-01")])

    def test_bad_uuid_rejected(self):
        with self.assertRaises(ev.EvidenceError):
            report([dict(mcp(),event_id="not-a-uuid")])

    def test_duplicate_id_rejected(self):
        row=mcp()
        with self.assertRaises(ev.EvidenceError):
            report([row,dict(row, recorded_at=ev.utc(NOW))])

    def test_unordered_rows_rejected(self):
        rows=ledgers([mcp(age=1),mcp(age=2)])
        rows["mcp"].reverse()
        with self.assertRaises(ev.EvidenceError):
            ev.assess(rows,AS_OF)


class TestSnapshot(unittest.TestCase):
    def make_conn(self, rows):
        conn=MagicMock()
        responses={}
        for ledger in ev.LEDGERS:
            responses[export.COUNT_SQL[ledger]] = MagicMock(**{"fetchone.return_value":{"total":len(rows[ledger])}})
            responses[export.SELECT_SQL[ledger]] = MagicMock(**{"fetchall.return_value":[db_form(r) for r in rows[ledger]]})
        conn.execute.side_effect=lambda sql,*args: responses[sql]
        return conn,responses

    def test_selected_rows_and_counts_in_same_connection(self):
        rows=ledgers(tool_group(),admin_group())
        conn,_=self.make_conn(rows)
        with patch.object(export,"start_snapshot",return_value=NOW) as start:
            actual,got=export.collect_snapshot(conn)
        self.assertEqual((actual,got),(AS_OF,rows))
        start.assert_called_once_with(conn)
        self.assertEqual(conn.execute.call_count,4)
        for sql in export.SELECT_SQL.values():
            self.assertIn("ORDER BY recorded_at,event_id LIMIT %s",sql)
            conn.execute.assert_any_call(sql,(ev.MAX_ROWS+1,))

    def test_count_limit_fails_before_select(self):
        conn,responses=self.make_conn(ledgers())
        responses[export.COUNT_SQL["mcp"]].fetchone.return_value={"total":ev.MAX_ROWS+1}
        with patch.object(export,"start_snapshot",return_value=NOW), self.assertRaises(ev.EvidenceError):
            export.collect_snapshot(conn)
        self.assertEqual(conn.execute.call_count,1)

    def test_count_mismatch_fails(self):
        conn,responses=self.make_conn(ledgers())
        responses[export.COUNT_SQL["mcp"]].fetchone.return_value={"total":1}
        with patch.object(export,"start_snapshot",return_value=NOW), self.assertRaises(ev.EvidenceError):
            export.collect_snapshot(conn)

    def test_failed_identity_check_prevents_queries(self):
        conn,_=self.make_conn(ledgers())
        with patch.object(export,"start_snapshot",side_effect=ReportError("denied")), self.assertRaises(ReportError):
            export.collect_snapshot(conn)
        conn.execute.assert_not_called()

    def test_cli_invalid_policy_no_database_call(self):
        with patch.object(export,"read_snapshot") as read, redirect_stderr(io.StringIO()):
            self.assertEqual(export.main(["assess","--mcp-days","0"]),1)
        read.assert_not_called()

    def test_cli_assessment_only(self):
        out=io.StringIO()
        with patch.object(export,"read_snapshot",return_value=(AS_OF,ledgers())), redirect_stdout(out):
            self.assertEqual(export.main(["assess"]),0)
        self.assertTrue(json.loads(out.getvalue())["assessment_only"])
        self.assertEqual(json.loads(out.getvalue())["rows_deleted"],0)


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.target=self.root/"evidence"
        self.rows=ledgers(tool_group(),admin_group())

    def create(self):
        return export.export_snapshot(self.target,self.rows,AS_OF)["manifest_sha256"]

    def reanchor(self):
        manifest_path=self.target/ev.MANIFEST_FILE
        manifest=json.loads(manifest_path.read_bytes())
        for name in ev.PAYLOAD_FILES:
            data=(self.target/name).read_bytes()
            manifest["files"][name]={"sha256":ev.digest(data),"bytes":len(data)}
        data=ev.canonical(manifest)
        manifest_path.write_bytes(data)
        return ev.digest(data)

    def test_export_verify_round_trip(self):
        anchor=self.create()
        self.assertEqual(ev.verify_directory(self.target, anchor)["record_counts"],{"mcp":3,"administrative":3})
        self.assertEqual({p.name for p in self.target.iterdir()}, {*ev.PAYLOAD_FILES,ev.MANIFEST_FILE})

    def test_empty_export(self):
        result=export.export_snapshot(self.target,ledgers(),AS_OF)
        self.assertEqual(ev.verify_directory(self.target,result["manifest_sha256"])["record_counts"],{"mcp":0,"administrative":0})

    def test_output_no_overwrite(self):
        anchor=self.create()
        before=(self.target/ev.MANIFEST_FILE).read_bytes()
        with self.assertRaises(ev.EvidenceError):
            self.create()
        self.assertEqual((self.target/ev.MANIFEST_FILE).read_bytes(),before)
        ev.verify_directory(self.target,anchor)

    def test_wrong_anchor(self):
        self.create()
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,"0"*64)

    def test_bad_digest(self):
        self.create()
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,"not a digest")

    def test_payload_modified_rejected(self):
        anchor=self.create()
        with (self.target/ev.FILES["mcp"]).open("ab") as f: f.write(b"x")
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)

    def test_payload_and_manifest_rehashed_original_anchor_rejects(self):
        anchor=self.create()
        (self.target/ev.FILES["mcp"]).write_bytes(b"")
        new_anchor=self.reanchor()
        self.assertNotEqual(anchor,new_anchor)
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)

    def test_fully_rebuilt_consistent_forgery_rejected_by_original_anchor(self):
        anchor=self.create()
        payloads,manifest=ev.build_payloads(ledgers(),AS_OF,90,365)
        for name,data in payloads.items(): (self.target/name).write_bytes(data)
        new_manifest=ev.canonical(manifest)
        (self.target/ev.MANIFEST_FILE).write_bytes(new_manifest)
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)
        # This demonstrates why an independently held anchor is required.
        ev.verify_directory(self.target,ev.digest(new_manifest))

    def test_rehashed_inconsistent_retention_rejected(self):
        self.create()
        (self.target/ev.RETENTION_FILE).write_bytes(ev.canonical({"rows_deleted":99}))
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,self.reanchor())

    def test_unknown_row_field_rejected_even_rehashed(self):
        self.create()
        (self.target/ev.FILES["mcp"]).write_bytes(ev.canonical(dict(mcp(), raw_prompt="secret")))
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,self.reanchor())

    def test_noncanonical_manifest_rejected(self):
        self.create()
        path=self.target/ev.MANIFEST_FILE
        raw=path.read_bytes()+b" "
        path.write_bytes(raw)
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,ev.digest(raw))

    def test_missing_file_rejected(self):
        anchor=self.create()
        (self.target/ev.RETENTION_FILE).unlink()
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)

    def test_unexpected_file_rejected(self):
        anchor=self.create()
        (self.target/"extra.json").write_text("{}")
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)

    @unittest.skipIf(os.name=="nt","symlink privileges vary on Windows")
    def test_symlink_payload_rejected(self):
        anchor=self.create()
        file=self.target/ev.FILES["mcp"]
        outside=self.root/"outside"
        outside.write_bytes(file.read_bytes())
        file.unlink()
        file.symlink_to(outside)
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,anchor)

    @unittest.skipIf(os.name=="nt","POSIX mode check")
    def test_private_permissions(self):
        self.create()
        self.assertEqual(self.target.stat().st_mode & 0o777,0o700)
        for path in self.target.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777,0o600)

    @unittest.skipIf(os.name=="nt","POSIX mode check")
    def test_public_parent_rejected(self):
        self.root.chmod(0o755)
        with self.assertRaises(ev.EvidenceError):
            self.create()

    def test_repo_output_rejected(self):
        within=Path(export.__file__).resolve().parents[2]/"test_never_create_evidence"
        with self.assertRaises(ev.EvidenceError):
            export.validate_destination(within)
        self.assertFalse(within.exists())

    def test_write_failure_no_success_no_overwrite(self):
        with patch.object(export,"write_exclusive",side_effect=OSError("secret")):
            with self.assertRaisesRegex(ev.EvidenceError,"Evidence write failed"):
                self.create()
        self.assertFalse((self.target/ev.MANIFEST_FILE).exists())

    def test_schema_version_and_manifest_metadata_rejected(self):
        self.create()
        path=self.target/ev.MANIFEST_FILE
        obj=json.loads(path.read_bytes())
        obj["schema_version"]="2.0"
        raw=ev.canonical(obj)
        path.write_bytes(raw)
        with self.assertRaises(ev.EvidenceError):
            ev.verify_directory(self.target,ev.digest(raw))

    def test_verify_cli_success_and_failure(self):
        anchor=self.create()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(verify.main(["--directory",str(self.target),"--expected-manifest-sha256",anchor]),0)
            self.assertEqual(verify.main(["--directory",str(self.target),"--expected-manifest-sha256","0"*64]),1)


if __name__ == "__main__":
    unittest.main()

"""Admin lifecycle/rollback tests using real SQLite and fake PG writes."""
import contextlib
import io
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, MagicMock
from uuid import uuid4

from finsight import identity, rbac
from finsight.admin_audit import (
    AdminEvent, AdminAuditError, run_admin, append_admin_event, verify_admin_writer,
    ACTIONS, OUTCOMES, REASONS, COLUMNS, INSERT_SQL,
)


class TestAdminAudit(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ids = identity.IdentityStore(Path(temp.name) / "identity.sqlite3")
        self.policy = rbac.PolicyStore(Path(temp.name) / "authorization.sqlite3")
        self.ids.initialize()
        self.policy.initialize()
        self.sid = self.ids.create_subject("demo_test")
        self.events = []
        self.fail = None
        self.observe = None
        for p in (
            patch("finsight.admin_audit.append_admin_event", side_effect=self.write),
            patch.object(identity, "IdentityStore", return_value=self.ids),
            patch.object(rbac, "IdentityStore", return_value=self.ids),
            patch.object(rbac, "PolicyStore", return_value=self.policy),
        ):
            p.start()
            self.addCleanup(p.stop)

    def write(self, event):
        if self.observe:
            self.observe(event)
        if self.fail == event.outcome:
            raise AdminAuditError("sensitive simulation")
        self.events.append(event)
        return event.event_id

    def cli(self, main, args):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(args)
        return status, out.getvalue(), err.getvalue()

    def event(self, action="create_subject", outcome="started", **kwargs):
        return AdminEvent(action, outcome, uuid4(), **kwargs)

    def lifecycle(self, *outcomes):
        self.assertEqual([e.outcome for e in self.events], list(outcomes))
        self.assertEqual(len({e.correlation_id for e in self.events}), 1)

    def test_create_cli_lifecycle(self):
        status, out, _ = self.cli(identity.main, ["create-user","--username","demo_new"])
        self.assertEqual(status, 0)
        self.lifecycle("started","prepared","success")
        self.assertIsNone(self.events[0].target_subject_id)
        sid = next(s["subject_id"] for s in self.ids.subjects() if s["username"]=="demo_new")
        self.assertEqual(self.events[-1].target_subject_id, sid)
        self.assertNotIn("demo_new", repr(self.events))

    def test_prepare_before_local_commit_and_success_after(self):
        def observe(event):
            exists = any(s["username"]=="demo_new" for s in self.ids.subjects())
            self.assertEqual(exists, event.outcome=="success")
        self.observe = observe
        self.assertEqual(self.cli(identity.main, ["create-user","--username","demo_new"])[0],0)
        self.lifecycle("started","prepared","success")

    def test_duplicate_attempt_denied(self):
        status, _, _ = self.cli(identity.main, ["create-user","--username","demo_test"])
        self.assertEqual(status,1)
        self.lifecycle("started","denied")
        self.assertEqual(self.events[-1].reason_code,"operation_rejected")
        self.assertEqual(len(self.ids.subjects()),1)

    def test_noninteractive_issue_denied(self):
        status, out, _ = self.cli(identity.main, ["issue-token","--username","demo_test"])
        self.assertEqual(status,1)
        self.lifecycle("started","denied")
        self.assertEqual(self.ids.credentials("demo_test"),[])
        self.assertNotIn("fs1_",out)

    def test_interactive_issue_logs_only_identifiers(self):
        out = io.StringIO()
        out.isatty = lambda: True
        with contextlib.redirect_stdout(out):
            self.assertEqual(identity.main(["issue-token","--username","demo_test"]),0)
        token = out.getvalue().splitlines()[-1]
        principal = self.ids.authenticate(token)
        self.lifecycle("started","prepared","success")
        self.assertEqual(self.events[-1].target_credential_id,principal.credential_id)
        self.assertEqual(self.events[-1].target_subject_id,self.sid)
        self.assertNotIn(token,repr(self.events))
        self.assertNotIn("demo_test",repr(self.events))

    def test_issue_failed_prepare_rolls_back_and_does_not_print(self):
        self.fail="prepared"
        out = io.StringIO()
        out.isatty=lambda: True
        err=io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(identity.main(["issue-token","--username","demo_test"]),1)
        self.assertEqual(self.ids.credentials("demo_test"),[])
        self.assertNotIn("fs1_",out.getvalue())
        self.assertNotIn("sensitive",err.getvalue())

    def test_terminal_outage_withholds_issued_bearer_discloses_committed_state(self):
        self.fail="success"
        out=io.StringIO()
        out.isatty=lambda: True
        err=io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(identity.main(["issue-token","--username","demo_test"]),1)
        self.assertEqual(len(self.ids.credentials("demo_test")),1)
        self.assertNotIn("fs1_",out.getvalue())
        self.assertIn("change committed",err.getvalue())
        self.lifecycle("started","prepared")

    def test_revoke_cli(self):
        issued=self.ids.issue("demo_test")
        self.assertEqual(self.cli(identity.main, ["revoke-token","--credential-id",issued.credential_id])[0],0)
        self.lifecycle("started","prepared","success")
        self.assertEqual(self.events[-1].target_credential_id,issued.credential_id)
        with self.assertRaises(identity.AuthenticationError):
            self.ids.authenticate(issued.token)

    def test_unknown_revoke_does_not_log_argument(self):
        raw="not-a-valid-id-PRIVATE"
        self.assertEqual(self.cli(identity.main, ["revoke-token","--credential-id",raw])[0],1)
        self.lifecycle("started","denied")
        self.assertNotIn(raw,repr(self.events))

    def test_disable_cli(self):
        issued=self.ids.issue("demo_test")
        self.assertEqual(self.cli(identity.main, ["disable-user","--username","demo_test"])[0],0)
        self.lifecycle("started","prepared","success")
        self.assertEqual(self.events[-1].target_subject_id,self.sid)
        with self.assertRaises(identity.AuthenticationError):
            self.ids.authenticate(issued.token)

    def test_assign_cli_old_and_new_revision(self):
        old=self.policy.assign(self.sid,"auditor")
        self.assertEqual(self.cli(rbac.main, ["assign","--username","demo_test","--role","risk_analyst"])[0],0)
        new=self.policy.lookup(self.sid)
        self.lifecycle("started","prepared","success")
        event=self.events[-1]
        self.assertEqual((event.previous_role,event.new_role),("auditor","risk_analyst"))
        self.assertEqual((event.previous_assignment_id,event.new_assignment_id),
                         (old.assignment_id,new.assignment_id))

    def test_initial_assignment_has_no_previous_role(self):
        self.assertEqual(self.cli(rbac.main, ["assign","--username","demo_test","--role","auditor"])[0],0)
        self.assertIsNone(self.events[-1].previous_role)
        self.assertIsNone(self.events[-1].previous_assignment_id)

    def test_same_role_change_gets_new_revision(self):
        old=self.policy.assign(self.sid,"auditor")
        self.assertEqual(self.cli(rbac.main, ["assign","--username","demo_test","--role","auditor"])[0],0)
        self.assertNotEqual(self.events[-1].new_assignment_id,old.assignment_id)
        self.assertEqual(self.events[-1].previous_assignment_id,old.assignment_id)

    def test_unassign_cli(self):
        old=self.policy.assign(self.sid,"risk_analyst")
        self.assertEqual(self.cli(rbac.main, ["unassign","--username","demo_test"])[0],0)
        self.lifecycle("started","prepared","success")
        self.assertEqual(self.events[-1].previous_assignment_id,old.assignment_id)
        self.assertIsNone(self.events[-1].new_role)
        with self.assertRaises(rbac.AuthorizationError):
            self.policy.lookup(self.sid)

    def test_missing_assignment_denied(self):
        self.assertEqual(self.cli(rbac.main, ["unassign","--username","demo_test"])[0],1)
        self.lifecycle("started","denied")

    def test_disabled_subject_assignment_denied(self):
        self.ids.disable_subject("demo_test")
        self.assertEqual(self.cli(rbac.main, ["assign","--username","demo_test","--role","auditor"])[0],1)
        self.lifecycle("started","denied")

    def test_start_outage_no_mutation(self):
        self.fail="started"
        status, out, err=self.cli(identity.main, ["create-user","--username","demo_new"])
        self.assertEqual(status,1)
        self.assertFalse(out)
        self.assertIn("no change attempted",err)
        self.assertEqual(len(self.ids.subjects()),1)

    def test_create_prepare_outage_rolls_back(self):
        self.fail="prepared"
        self.assertEqual(self.cli(identity.main, ["create-user","--username","demo_new"])[0],1)
        self.assertEqual(len(self.ids.subjects()),1)
        self.lifecycle("started")

    def test_role_prepare_outage_keeps_old_revision(self):
        old=self.policy.assign(self.sid,"auditor")
        self.fail="prepared"
        self.assertEqual(self.cli(rbac.main, ["assign","--username","demo_test","--role","financial_analyst"])[0],1)
        self.assertEqual(self.policy.lookup(self.sid),old)

    def test_remove_prepare_outage_keeps_role(self):
        old=self.policy.assign(self.sid,"auditor")
        self.fail="prepared"
        self.assertEqual(self.cli(rbac.main, ["unassign","--username","demo_test"])[0],1)
        self.assertEqual(self.policy.lookup(self.sid),old)

    def test_revocation_prepare_outage_rolls_back(self):
        issued=self.ids.issue("demo_test")
        self.fail="prepared"
        self.assertEqual(self.cli(identity.main, ["revoke-token","--credential-id",issued.credential_id])[0],1)
        self.ids.authenticate(issued.token)

    def test_disable_prepare_outage_rolls_back(self):
        self.fail="prepared"
        self.assertEqual(self.cli(identity.main, ["disable-user","--username","demo_test"])[0],1)
        self.assertIsNone(self.ids.subjects()[0]["disabled_at"])

    def test_terminal_outage_does_not_claim_success(self):
        self.fail="success"
        status,out,err=self.cli(rbac.main, ["assign","--username","demo_test","--role","auditor"])
        self.assertEqual(status,1)
        self.assertNotIn("Role assigned",out)
        self.assertIn("change committed",err)
        self.assertEqual(self.policy.lookup(self.sid).role,"auditor")
        self.lifecycle("started","prepared")

    def test_local_failure_after_prepare_records_error(self):
        def work(prepare):
            prepare(target_subject_id=self.sid)
            raise sqlite3.OperationalError("private-error-details")
        with self.assertRaises(sqlite3.OperationalError):
            run_admin("create_subject",work)
        self.lifecycle("started","prepared","error")
        self.assertNotIn("private-error-details",repr(self.events))

    def test_read_only_cli_does_not_require_audit(self):
        self.fail="started"
        self.assertEqual(self.cli(identity.main,["list-users"])[0],0)
        self.assertEqual(self.cli(rbac.main,["list"])[0],0)
        self.assertEqual(self.events,[])

    def test_initializer_refuses_overwrite(self):
        self.assertEqual(self.cli(identity.main,["init"])[0],1)
        self.lifecycle("started","prepared","error")
        self.assertEqual(self.ids.subjects()[0]["subject_id"],self.sid)

    def test_bad_event_free_text_rejected(self):
        for kwargs in ({"target_subject_id":"secret text"},{"target_credential_id":"fs1_x"},
                       {"new_role":"raw SQL"},{"duration_ms":True},{"reason_code":"arbitrary"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(AdminAuditError):
                self.event(**kwargs)

    def test_prepared_requires_subject_and_role_revision(self):
        for action in ("create_subject","issue_credential","assign_role","remove_role"):
            with self.subTest(action=action), self.assertRaises(AdminAuditError):
                self.event(action=action,outcome="prepared")

    def test_no_raw_payload_or_actor_id(self):
        for key in ("token","username","password","prompt","sql","actor_id"):
            with self.subTest(key=key), self.assertRaises(TypeError):
                self.event(**{key:"private"})

    def test_bad_outcome_reason_pairs(self):
        for outcome,reason in (("success","operation_rejected"),("denied","none"),("error","none")):
            with self.subTest(outcome=outcome), self.assertRaises(AdminAuditError):
                self.event(outcome=outcome,reason_code=reason)

    def test_unique_correlation_per_attempt(self):
        self.cli(identity.main,["create-user","--username","demo_new"])
        self.cli(identity.main,["create-user","--username","demo_new2"])
        self.assertEqual(len({e.correlation_id for e in self.events}),2)


class TestAdminWriter(unittest.TestCase):
    def safe_conn(self):
        conn=MagicMock()
        conn.__enter__.return_value=conn
        conn.__exit__.return_value=False
        conn.execute.return_value.fetchone.return_value=dict(
            effective_user="finsight_audit_writer",login_user="finsight_audit_writer",
            database_name="finsight_db",writable=True,safe_role=True,safe_owner=True,
            insert_only=True,lending_isolated=True)
        return conn

    def test_writer_insert_and_commit(self):
        conn=self.safe_conn()
        event=AdminEvent("identity_init","started",uuid4())
        with patch("finsight.admin_audit.connect_writer",return_value=conn):
            self.assertEqual(append_admin_event(event),event.event_id)
        conn.execute.assert_called_with(INSERT_SQL,event.parameters())
        conn.__exit__.assert_called_once_with(None,None,None)
        self.assertNotIn("recorded_at",INSERT_SQL)
        self.assertEqual(INSERT_SQL.count("%s"),len(COLUMNS))

    def test_writer_checks_administrative_table(self):
        conn=self.safe_conn()
        verify_admin_writer(conn)
        self.assertIn("c.relname='admin_audit_events'",conn.execute.call_args.args[0])

    def test_bad_writer_no_insert(self):
        conn=self.safe_conn()
        conn.execute.return_value.fetchone.return_value["insert_only"]=False
        with patch("finsight.admin_audit.connect_writer",return_value=conn), self.assertRaises(AdminAuditError):
            append_admin_event(AdminEvent("identity_init","started",uuid4()))
        self.assertEqual(conn.execute.call_count,1)

    def test_writer_commit_failure_sanitized(self):
        conn=self.safe_conn()
        conn.__exit__.side_effect=RuntimeError("private-db-password")
        with patch("finsight.admin_audit.connect_writer",return_value=conn), self.assertRaises(AdminAuditError) as err:
            append_admin_event(AdminEvent("identity_init","started",uuid4()))
        self.assertNotIn("private-db-password",str(err.exception))

    def test_smoke_flow_with_isolated_real_sqlite_and_mock_writer(self):
        from finsight.admin_audit_check import check
        events=[]
        def writer(event):
            if not os.environ.get("DB_AUDIT_PASSWORD"):
                raise AdminAuditError("audit unavailable")
            events.append(event)
            return event.event_id
        out=io.StringIO()
        with patch.dict(os.environ, {"DB_AUDIT_PASSWORD":"test-only"}), \
             patch("finsight.admin_audit.append_admin_event", side_effect=writer), \
             contextlib.redirect_stdout(out):
            check()
        self.assertEqual(len(events),31)
        self.assertEqual(sum(e.outcome=="success" for e in events),9)
        self.assertEqual(sum(e.outcome=="denied" for e in events),2)
        self.assertNotIn("fs1_",out.getvalue())
        self.assertIn("Real local identity/policy stores changed: 0",out.getvalue())

    def test_sql_contract(self):
        sql=(Path(__file__).resolve().parents[1]/"sql"/"007_create_admin_audit.sql").read_text(encoding="utf-8")
        for value in ACTIONS|OUTCOMES|REASONS:
            self.assertIn("'"+value+"'",sql)
        self.assertIn("CREATE UNIQUE INDEX admin_audit_terminal_idx",sql)
        self.assertIn("GRANT SELECT ON governance.admin_audit_events TO finsight_auditor",sql)


if __name__=="__main__":
    unittest.main()

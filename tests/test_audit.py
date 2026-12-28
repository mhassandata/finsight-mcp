import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4
from pathlib import Path

from finsight.audit import (
    AuditEvent, AuditError, WRITER, COLUMNS, INSERT_SQL, append_event,
    _database_config, _verify_connection, EVENT_TYPES, OUTCOMES, REASONS,
    ROLES, SCOPES, TOOLS,
)


def foundation(**kwargs):
    return AuditEvent("foundation_check", "success", uuid4(),
                      data_scope="not_applicable", **kwargs)


def safe_row():
    return dict(effective_user=WRITER, login_user=WRITER, database_name="finsight_db",
                writable=True, safe_role=True, safe_owner=True, insert_only=True,
                lending_isolated=True)


def fake_conn(row=None):
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.__exit__.return_value = False
    conn.execute.return_value.fetchone.return_value = safe_row() if row is None else row
    return conn


class TestAudit(unittest.TestCase):
    def test_foundation_event(self):
        event = foundation()
        self.assertEqual(len(event.parameters()), len(COLUMNS))
        self.assertIsNone(event.subject_id)
        self.assertIsNone(event.tool_name)
        self.assertNotEqual(event.event_id, event.correlation_id)

    def test_correlated_tool_events(self):
        cid = uuid4()
        args = dict(correlation_id=cid, subject_id="b" * 32, app_role="risk_analyst",
                    data_scope="nano_loan", tool_name="get_risk_summary")
        attempt = AuditEvent("tool_call", "started", **args)
        result = AuditEvent("tool_call", "success", duration_ms=18, **args)
        self.assertEqual(attempt.correlation_id, result.correlation_id)
        self.assertNotEqual(attempt.event_id, result.event_id)

    def test_denied_tool_event(self):
        event = AuditEvent("tool_call", "denied", uuid4(), reason_code="rbac_denied",
                           tool_name="get_lending_summary")
        self.assertEqual(event.outcome, "denied")

    def test_unknown_authentication_has_no_identity(self):
        event = AuditEvent("authentication", "denied", uuid4(), reason_code="auth_failed")
        self.assertIsNone(event.subject_id)
        self.assertIsNone(event.app_role)

    def test_disallow_unknown_or_free_text(self):
        for kwargs in (
            {"event_type": "raw user prompt"}, {"outcome": "secret"},
            {"reason_code": "password=secret"}, {"data_scope": "all user rows"},
            {"tool_name": "select * from customers"}, {"subject_id": "customer@mail.com"},
            {"app_role": ["risk_analyst"]}, {"duration_ms": float("nan")},
        ):
            with self.subTest(kwargs=kwargs):
                base = dict(event_type="tool_call", outcome="success", correlation_id=uuid4(),
                            tool_name="get_risk_summary")
                with self.assertRaises(AuditError):
                    AuditEvent(**(base | kwargs))

    def test_no_extra_payload_fields(self):
        for name in ("token", "password", "username", "prompt", "raw_sql", "answer", "exception"):
            with self.subTest(name=name), self.assertRaises(TypeError):
                foundation(**{name: "sensitive"})

    def test_bad_uuid(self):
        with self.assertRaises(AuditError):
            AuditEvent("authentication", "success", "not-a-uuid")

    def test_invalid_outcome_reason_pair(self):
        for outcome, reason in (("success", "auth_failed"), ("denied", "none"),
                                ("started", "tool_failed"), ("error", "none")):
            with self.subTest(outcome=outcome, reason=reason), self.assertRaises(AuditError):
                AuditEvent("authentication", outcome, uuid4(), reason_code=reason)

    def test_role_requires_subject(self):
        with self.assertRaises(AuditError):
            AuditEvent("authentication", "success", uuid4(), app_role="risk_analyst")

    def test_scoped_event_requires_known_role(self):
        with self.assertRaises(AuditError):
            AuditEvent("tool_call", "success", uuid4(), data_scope="nano_loan", tool_name="get_risk_summary")

    def test_tool_call_requires_tool(self):
        with self.assertRaises(AuditError):
            AuditEvent("tool_call", "success", uuid4())

    def test_foundation_not_fake_identity(self):
        with self.assertRaises(AuditError):
            foundation(subject_id="a" * 32)

    def test_duration_bounds(self):
        for value in (False, -1, 86400001, 1.5, "10"):
            with self.subTest(value=value), self.assertRaises(AuditError):
                foundation(duration_ms=value)

    def test_config_uses_dedicated_password_and_fixed_role(self):
        config = _database_config(dict(DB_HOST="localhost", DB_PORT="5433",
            DB_NAME="finsight_db", DB_USER="finsight_reader", DB_PASSWORD="reader",
            DB_AUDIT_PASSWORD="audit"))
        self.assertEqual(config["user"], WRITER)
        self.assertEqual(config["password"], "audit")
        self.assertEqual(config["port"], 5433)

    def test_bad_config_never_falls_back(self):
        base = dict(DB_HOST="localhost", DB_PORT="5433", DB_NAME="finsight_db",
                    DB_AUDIT_PASSWORD="secret", DB_PASSWORD="full")
        for values in ({"DB_HOST": "remote"}, {"DB_NAME": "wrong"}, {"DB_PORT": "0"},
                       {"DB_PORT": "invalid"}, {"DB_AUDIT_PASSWORD": ""}):
            with self.subTest(values=values), self.assertRaises(AuditError):
                _database_config(base | values)

    def test_catalog_gate_rejects_wrong_roles_or_perms(self):
        for field, bad in (("effective_user", "postgres"), ("login_user", "postgres"),
            ("database_name", "wrong"), ("writable", False), ("safe_role", False),
            ("safe_owner", False), ("insert_only", False), ("lending_isolated", False)):
            with self.subTest(field=field), self.assertRaises(AuditError):
                _verify_connection(fake_conn(safe_row() | {field: bad}))

    def test_parameterized_insert_and_commit(self):
        event = foundation()
        conn = fake_conn()
        with patch("finsight.audit.connect_writer", return_value=conn):
            self.assertEqual(append_event(event), event.event_id)
        conn.execute.assert_called_with(INSERT_SQL, event.parameters())
        self.assertEqual(INSERT_SQL.count("%s"), len(COLUMNS))
        self.assertNotIn("RETURNING", INSERT_SQL)
        self.assertNotIn("recorded_at", INSERT_SQL)
        conn.__exit__.assert_called_once_with(None, None, None)

    def test_denied_catalog_never_inserts(self):
        conn = fake_conn(safe_row() | {"insert_only": False})
        with patch("finsight.audit.connect_writer", return_value=conn), self.assertRaises(AuditError):
            append_event(foundation())
        self.assertEqual(conn.execute.call_count, 1)

    def test_invalid_object_never_connects(self):
        with patch("finsight.audit.connect_writer") as connect, self.assertRaises(AuditError):
            append_event({"event_type": "foundation_check"})
        connect.assert_not_called()

    def test_insert_failure_no_secret_leak(self):
        conn = fake_conn()
        check_result = MagicMock()
        check_result.fetchone.return_value = safe_row()
        conn.execute.side_effect = [check_result, RuntimeError("password=private-value")]
        with patch("finsight.audit.connect_writer", return_value=conn), self.assertRaises(AuditError) as raised:
            append_event(foundation())
        self.assertNotIn("private-value", str(raised.exception))
        self.assertTrue(raised.exception.__suppress_context__)

    def test_commit_failure_never_reports_success(self):
        conn = fake_conn()
        conn.__exit__.side_effect = RuntimeError("secret")
        with patch("finsight.audit.connect_writer", return_value=conn), self.assertRaises(AuditError):
            append_event(foundation())

    def test_sql_schema_contains_allowed_enum_contract(self):
        sql = (Path(__file__).resolve().parents[1] / "sql" / "005_create_governance.sql").read_text()
        for value in EVENT_TYPES | OUTCOMES | REASONS | ROLES | SCOPES | TOOLS:
            self.assertIn("'" + value + "'", sql)

    def test_policy_registry_matches(self):
        from finsight.rbac import ALL_TOOLS, ROLE_TOOLS
        self.assertEqual(TOOLS - {"unknown_tool"}, ALL_TOOLS)
        self.assertEqual(ROLES, frozenset(ROLE_TOOLS))


if __name__ == "__main__":
    unittest.main()

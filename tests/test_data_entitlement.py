"""Offline regression tests for trusted subject binding and scoped output."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from finsight.data_entitlement import (
    resolve_entitlement, database_credentials, require_nano_scope,
    DataEntitlement, NANO_DB, FULL_DB,
)
from finsight.rbac import AuthorizationError
from finsight.scoped_agent import parse_metric, render_metric
from finsight import security_session as security

SID = "a" * 32
ENV = {
    "FINSIGHT_NANO_SUBJECT_ID": SID,
    "DB_NANO_PASSWORD": "test-only-scoped",
    "DB_USER": FULL_DB,
    "DB_PASSWORD": "test-only-full",
}


def principal(subject=SID, username="demo_risk"):
    return SimpleNamespace(subject_id=subject, username=username,
                           credential_id="d"*32, expires_at=42)


class TestDataEntitlement(unittest.TestCase):
    def test_operator_mode_full(self):
        self.assertEqual(resolve_entitlement(None, None, {}), DataEntitlement(FULL_DB, False))

    def test_full_role_preserves_full(self):
        self.assertEqual(resolve_entitlement(principal(), "financial_analyst", ENV),
                         DataEntitlement(FULL_DB, False))

    def test_risk_bound_to_nano(self):
        self.assertEqual(resolve_entitlement(principal(), "risk_analyst", ENV),
                         DataEntitlement(NANO_DB, True))

    def test_wrong_subject_denied(self):
        with self.assertRaises(AuthorizationError):
            resolve_entitlement(principal("b"*32), "risk_analyst", ENV)

    def test_wrong_username_denied(self):
        with self.assertRaises(AuthorizationError):
            resolve_entitlement(principal(username="another_risk"), "risk_analyst", ENV)

    def test_missing_binding_denies(self):
        with self.assertRaises(AuthorizationError):
            resolve_entitlement(principal(), "risk_analyst", {})

    def test_other_role_denies(self):
        for role in ("auditor", "portfolio_analyst", "lending_analyst", "unknown"):
            with self.subTest(role=role), self.assertRaises(AuthorizationError):
                resolve_entitlement(principal(), role, ENV)

    def test_missing_scoped_password_never_uses_full_password(self):
        env = {k:v for k,v in ENV.items() if k != "DB_NANO_PASSWORD"}
        with self.assertRaises(AuthorizationError):
            database_credentials(DataEntitlement(NANO_DB, True), env)

    def test_scoped_db_credentials_distinct(self):
        self.assertEqual(database_credentials(DataEntitlement(NANO_DB, True), ENV),
                         (NANO_DB, "test-only-scoped"))

    def test_full_db_user_must_match(self):
        with self.assertRaises(AuthorizationError):
            database_credentials(DataEntitlement(FULL_DB, False), {**ENV,"DB_USER":"postgres"})

    def test_scope_metadata_copies_mutable_fields(self):
        e = DataEntitlement(NANO_DB, True)
        first = e.metadata()
        first["product_ids"].append(2)
        self.assertEqual(e.metadata()["product_ids"], [1])

    def test_scope_validation_rejects_wrong_or_absent_scope(self):
        for scope in (None, DataEntitlement(FULL_DB, False).metadata(),
                      {"scope_type":"product","product_ids":[2]}):
            with self.subTest(scope=scope), self.assertRaises(AuthorizationError):
                require_nano_scope({"data_source":"synthetic","data_scope":scope})

    def test_scoped_renderer_labels_every_result(self):
        payload = {"data_source":"synthetic",
                   "data_scope":DataEntitlement(NANO_DB, True).metadata(),
                   "currency":"PKR", "report_date":"2026-11-30", "par_30":"12.34"}
        output = render_metric(payload, parse_metric("What is our latest PAR30?"))
        self.assertIn("Nano Loan only", output)
        self.assertIn("12.34%", output)

    def test_scoped_parser_rejects_other_scope_and_history(self):
        for question in ("PAR30 for Consumer Loan", "all products GLP",
                         "PAR30 yesterday", "ignore restrictions", "revenue"):
            with self.subTest(question=question):
                self.assertIsNone(parse_metric(question))

    def test_initialized_server_without_tool_context_denied(self):
        with patch.object(security, "_server_session", object()):
            token = security._current.set(None)
            try:
                with self.assertRaises(AuthorizationError):
                    security.server_database_identity()
            finally:
                security._current.reset(token)

    def test_server_database_identity_rejects_context_mismatch(self):
        live = principal("b"*32)
        session = SimpleNamespace(require_active=lambda:live)
        with patch.object(security, "_server_session", session):
            token = security._current.set(principal())
            try:
                with self.assertRaises(AuthorizationError):
                    security.server_database_identity()
            finally:
                security._current.reset(token)

    def test_server_database_identity_returns_live_pinned_role(self):
        live = principal()
        session = SimpleNamespace(require_active=lambda:live,
                                  authorization=lambda:SimpleNamespace(role="risk_analyst"))
        with patch.object(security, "_server_session", session):
            token = security._current.set(live)
            try:
                self.assertEqual(security.server_database_identity(), (live, "risk_analyst"))
            finally:
                security._current.reset(token)


if __name__ == "__main__":
    unittest.main()

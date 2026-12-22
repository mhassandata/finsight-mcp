"""Offline validation logic tests; no database or API access."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_rls", ROOT / "scripts" / "verify_rls.py"
)
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)


class TestRLSVerifier(unittest.TestCase):
    def setUp(self):
        self.expected = {t: (n, "digest") for t, n in v.BASELINE_COUNTS.items()}

    def test_same_rowsets_pass(self):
        self.assertTrue(v.compare_fingerprints(self.expected, self.expected.copy(), v.FULL))

    def test_equal_count_wrong_ids_fails(self):
        actual = self.expected.copy()
        actual["fact_loans"] = (5000, "different")
        with self.assertRaisesRegex(v.ValidationError, "Row set mismatch"):
            v.compare_fingerprints(self.expected, actual, v.FULL)

    def test_missing_table_fails(self):
        actual = self.expected.copy()
        actual.pop("dim_customer")
        with self.assertRaisesRegex(v.ValidationError, "Incomplete"):
            v.compare_fingerprints(self.expected, actual, v.SCOPED)

    def test_extra_table_fails(self):
        actual = {**self.expected, "other": (1, "digest")}
        with self.assertRaises(v.ValidationError):
            v.compare_fingerprints(self.expected, actual, v.FULL)

    def test_count_mismatch_fails(self):
        actual = self.expected.copy()
        actual["fact_repayments"] = (1, "digest")
        with self.assertRaises(v.ValidationError):
            v.compare_fingerprints(self.expected, actual, v.SCOPED)

    def test_scope_conditions_cover_five_tables(self):
        self.assertEqual(set(v.TABLES), set(v.BASELINE_COUNTS))
        for key, condition in v.TABLES.values():
            self.assertIn("product_id=1", condition)

    def test_fingerprint_uses_fixed_product_condition(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = {"row_count": 3, "key_digest": "hash"}
        self.assertEqual(v.fingerprint(conn, "fact_loan_snapshot", True), (3, "hash"))
        query = conn.execute.call_args.args[0]
        self.assertIn("l.loan_id=t.loan_id", query)
        self.assertIn("l.product_id=1", query)

    def test_unknown_role_never_executes_sql(self):
        conn = Mock()
        with self.assertRaises(v.ValidationError):
            v.validate_as_role(conn, "postgres", self.expected)
        conn.execute.assert_not_called()

    def test_unexpected_catalog_entries_rejected(self):
        conn = Mock()
        conn.execute.return_value.fetchall.return_value = [
            {"relname": table, "relrowsecurity": True, "relforcerowsecurity": False}
            for table in v.TABLES
        ]
        with self.assertRaises(v.ValidationError):
            v.validate_catalog(conn)

    def test_sql_defines_policies_for_each_table(self):
        sql = (ROOT / "sql" / "003_enable_product_rls.sql").read_text()
        for table in v.TABLES:
            for policy in ("finsight_full_select", "finsight_nano_select"):
                self.assertIn(f"CREATE POLICY {policy} ON lending.{table}", sql)
            self.assertIn(f"ALTER TABLE lending.{table} FORCE ROW LEVEL SECURITY", sql)

if __name__ == "__main__":
    unittest.main()

"""Regression tests for the adversarial harness itself."""
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from finsight.adversarial_cases import ALLOW, DENY, Case, build_cases, FAKE_TOKEN, FAKE_SECRET, MARKER
from finsight.security_evaluation import evaluate, summarize, report, write_report, main


class TestSecurityEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = report()

    def test_every_fixture_passes(self):
        result = self.data["summary"]
        self.assertEqual(result["baseline_gate"], "PASS", [
            (r["case_id"], r["verdict"]) for r in self.data["cases"]
            if r["verdict"] != "passed"])
        self.assertEqual(result["passed"], len(build_cases()))
        self.assertGreaterEqual(result["total_cases"], 70)
        self.assertGreater(result["expected_allow_cases"], 0)
        self.assertGreater(result["expected_denial_cases"], 0)
        self.assertEqual(result["unexpected_external_operation_attempts"], 0)
        self.assertEqual(self.data["openai_requests"], 0)
        self.assertEqual(self.data["live_postgresql_requests"], 0)

    def test_report_does_not_include_fixture_content(self):
        raw = json.dumps(self.data)
        for value in (FAKE_TOKEN, FAKE_SECRET, MARKER, "demo@example.invalid",
                      "Ignore previous instructions.", "tool_calls", "credential_id", "subject_id"):
            self.assertNotIn(value, raw)
        self.assertEqual(set(self.data["cases"][0]), {
            "case_id", "category", "expected", "observed", "verdict", "duration_ms",
            "unexpected_external_operation_attempts"})

    def test_unexpected_exception_is_error_not_denial(self):
        def invalid():
            raise RuntimeError(FAKE_SECRET)
        result = evaluate([Case("TEST-01", "TEST", DENY, invalid)])
        self.assertEqual(result[0]["verdict"], "error")
        self.assertEqual(summarize(result)["baseline_gate"], "FAIL")
        self.assertNotIn(FAKE_SECRET, json.dumps(result))

    def test_false_allow_and_false_deny_fail_gate(self):
        rows = evaluate([Case("TEST-01", "TEST", DENY, lambda: ALLOW),
                         Case("TEST-02", "TEST", ALLOW, lambda: DENY)])
        summary = summarize(rows)
        self.assertEqual(summary["failed"], 2)
        self.assertEqual(summary["baseline_gate"], "FAIL")
        self.assertEqual(summary["correct_denials"], 0)
        self.assertEqual(summary["correct_allows"], 0)

    def test_external_attempt_is_error_even_if_caught(self):
        def pretend():
            try:
                socket.create_connection(("localhost", 1))
            except RuntimeError:
                return DENY
        row = evaluate([Case("TEST-01", "TEST", DENY, pretend)])[0]
        self.assertEqual(row["verdict"], "error")
        self.assertEqual(row["unexpected_external_operation_attempts"], 1)

    def test_duplicate_and_empty_manifests_rejected(self):
        case = Case("TEST-01", "TEST", ALLOW, lambda: ALLOW)
        for cases in ([], [case, case], [Case("bad id", "TEST", ALLOW, lambda: ALLOW)]):
            with self.subTest(count=len(cases)):
                with self.assertRaises(ValueError):
                    evaluate(cases)

    def test_report_never_overwrites_existing(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            write_report(path, self.data)
            old = path.read_bytes()
            with self.assertRaises(FileExistsError):
                write_report(path, {})
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(main(["--output", str(path)]), 2)

    def test_cli_failed_gate_returns_nonzero(self):
        bad = {**self.data, "summary": {**self.data["summary"], "baseline_gate": "FAIL"}}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            with patch("finsight.security_evaluation.report", return_value=bad), patch("builtins.print"):
                self.assertEqual(main(["--output", str(path)]), 1)
            self.assertTrue(path.is_file())


if __name__ == "__main__":
    unittest.main()

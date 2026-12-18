"""Offline tests for read-only diagnostic plan parsing and workload selection."""
from datetime import date
import json
import unittest

from finsight.db_profiler import (
    EXPLAIN, _plan_document, build_workload, profile_query,
    summarize_plan, validate_identity,
)


def document(ms=2.0):
    return {"Plan": {
        "Node Type": "Aggregate", "Shared Hit Blocks": 50, "Shared Read Blocks": 2,
        "Plans": [{
            "Node Type": "Bitmap Heap Scan", "Relation Name": "fact_loan_snapshot",
            "Plan Rows": 5000, "Actual Rows": 5000, "Actual Loops": 1,
            "Shared Hit Blocks": 40, "Shared Read Blocks": 2,
            "Plans": [{
                "Node Type": "Bitmap Index Scan", "Index Name": "snapshot_date_idx",
                "Actual Rows": 5000, "Actual Loops": 1, "Index Cond": "(report_date = '2026-11-30')",
                "Shared Hit Blocks": 10,
            }],
        }],
    }, "Planning Time": 0.3, "Execution Time": ms}


class Cursor:
    def __init__(self):
        self.calls = []
        self.times = iter((2.0, 1.0, 3.0))

    def execute(self, sql, args):
        self.calls.append((sql, args))

    def fetchone(self):
        return {"QUERY PLAN": [document(next(self.times))]}


class TestDatabaseProfiler(unittest.TestCase):
    def test_identity_expected(self):
        validate_identity({"database_name":"finsight_db", "database_user":"finsight_reader",
                           "transaction_read_only":"on"})

    def test_identity_guards(self):
        valid = {"database_name":"finsight_db", "database_user":"finsight_reader",
                 "transaction_read_only":"on"}
        for patch in ({"database_name":"other_db"}, {"database_user":"postgres"},
                      {"transaction_read_only":"off"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate_identity({**valid, **patch})

    def test_parse_json_list_and_string(self):
        expected = document()
        for value in ([expected], json.dumps([expected])):
            self.assertEqual(_plan_document({"QUERY PLAN":value}), expected)

    def test_invalid_plan(self):
        for row in ({}, {"QUERY PLAN":[]}, {"QUERY PLAN":[{"Plan":{}}]}):
            with self.assertRaises(ValueError):
                _plan_document(row)

    def test_root_buffers_not_double_counted(self):
        summary = summarize_plan(document())
        self.assertEqual(summary["buffers"]["shared_hit"], 50)
        self.assertEqual(summary["buffers"]["shared_read"], 2)
        self.assertEqual(len(summary["scans"]), 2)
        self.assertEqual(summary["scans"][1]["index_name"], "snapshot_date_idx")

    def test_missing_optional_counters(self):
        summary = summarize_plan({"Plan":{"Node Type":"Result"}, "Execution Time":0.1})
        self.assertEqual(summary["buffers"]["temp_written"], 0)
        self.assertEqual(summary["scans"], [])

    def test_fixed_query_and_parameters_preserved(self):
        cursor = Cursor()
        result = profile_query(cursor, "test", "SELECT %s", (date(2026,11,30),), 3)
        self.assertEqual(cursor.calls, [(EXPLAIN + "SELECT %s", (date(2026,11,30),))] * 3)
        self.assertEqual(result["server_execution_ms_runs"], [2.0,1.0,3.0])
        self.assertEqual(result["server_execution_ms_median"], 2.0)

    def test_repeat_limit(self):
        for count in (0,6):
            with self.assertRaises(ValueError):
                profile_query(Cursor(), "test", "SELECT 1", (), count)

    def test_workload_uses_existing_constants_all_months(self):
        workload = build_workload("flow", "portfolio", "dpd", "risk")
        self.assertEqual(len(workload), 10)
        self.assertEqual(workload[0][2], (date(2026,9,1), date(2026,9,30),
                                          date(2026,9,1), date(2026,9,30)))
        self.assertEqual(workload[7][1:], ("portfolio", (date(2026,11,30),)))
        self.assertEqual(workload[8][1:], ("dpd", (date(2026,11,30),)))
        self.assertEqual(workload[-1][1:], ("risk", ()))

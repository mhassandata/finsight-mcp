"""Read-only PostgreSQL diagnostics for the FinSight synthetic database.

Run: python -m finsight.db_profiler --repeats 3
No OpenAI calls, schema edits, index creation, or source data exports.
EXPLAIN ANALYZE actually executes the fixed SELECT queries.
"""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter


EXPLAIN = "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) "
TABLES = ("fact_loans", "fact_repayments", "fact_loan_snapshot")
TEST_MONTHS = (
    (date(2026, 9, 1), date(2026, 9, 30)),
    (date(2026, 10, 1), date(2026, 10, 31)),
    (date(2026, 11, 1), date(2026, 11, 30)),
)


IDENTITY_SQL = """
    SELECT current_database() AS database_name,
           current_user AS database_user,
           current_setting('transaction_read_only') AS transaction_read_only,
           current_setting('server_version') AS server_version
"""

TABLE_SQL = """
    SELECT relname AS table_name,
           n_live_tup AS estimated_live_rows,
           seq_scan,
           idx_scan,
           pg_relation_size(relid) AS table_bytes,
           pg_total_relation_size(relid) AS total_bytes,
           last_analyze,
           last_autoanalyze
    FROM pg_stat_user_tables
    WHERE schemaname = 'lending' AND relname = ANY(%s)
    ORDER BY relname
"""

INDEX_SQL = """
    SELECT s.relname AS table_name,
           s.indexrelname AS index_name,
           i.indisprimary AS is_primary,
           i.indisunique AS is_unique,
           i.indisvalid AS is_valid,
           s.idx_scan AS index_scans_since_stats_reset,
           pg_relation_size(s.indexrelid) AS index_bytes,
           pg_get_indexdef(s.indexrelid) AS index_definition
    FROM pg_stat_user_indexes s
    JOIN pg_index i ON i.indexrelid = s.indexrelid
    WHERE s.schemaname = 'lending' AND s.relname = ANY(%s)
    ORDER BY s.relname, s.indexrelname
"""


def validate_identity(identity):
    """Fail closed instead of accidentally profiling another database/role."""
    if not isinstance(identity, dict):
        raise ValueError("Could not verify database identity.")
    if identity.get("database_name") != "finsight_db":
        raise ValueError("Expected the FinSight synthetic database.")
    if identity.get("database_user") != "finsight_reader":
        raise ValueError("Expected the dedicated FinSight reader role.")
    if identity.get("transaction_read_only") != "on":
        raise ValueError("The diagnostic transaction must be read-only.")


def _plan_document(row):
    if not isinstance(row, dict) or "QUERY PLAN" not in row:
        raise ValueError("Missing PostgreSQL JSON EXPLAIN output.")
    value = row["QUERY PLAN"]
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
        raise ValueError("Unexpected PostgreSQL JSON EXPLAIN shape.")
    result = value[0]
    if not isinstance(result.get("Plan"), dict) or "Execution Time" not in result:
        raise ValueError("Missing analyzed plan or execution time.")
    return result


def _walk_plan(node):
    yield node
    for child in node.get("Plans", []):
        yield from _walk_plan(child)


def summarize_plan(document):
    """Extract actual scan/index choices and root-level buffer counts.

    Root counters include descendants; do not sum every node's buffer counts.
    Actual Rows and Rows Removed by Filter are PostgreSQL per-loop averages.
    """
    root = document["Plan"]
    scans = []
    for node in _walk_plan(root):
        node_type = node.get("Node Type", "")
        if "Scan" not in node_type:
            continue
        scans.append({
            "node_type": node_type,
            "relation": node.get("Relation Name"),
            "index_name": node.get("Index Name"),
            "estimated_rows": node.get("Plan Rows"),
            "actual_rows_per_loop": node.get("Actual Rows"),
            "actual_loops": node.get("Actual Loops"),
            "rows_removed_by_filter_per_loop": node.get("Rows Removed by Filter", 0),
            "index_condition": node.get("Index Cond"),
            "filter": node.get("Filter"),
        })

    return {
        "planning_ms": document.get("Planning Time"),
        "execution_ms": document["Execution Time"],
        "root_node": root.get("Node Type"),
        "buffers": {
            "shared_hit": root.get("Shared Hit Blocks", 0),
            "shared_read": root.get("Shared Read Blocks", 0),
            "temp_read": root.get("Temp Read Blocks", 0),
            "temp_written": root.get("Temp Written Blocks", 0),
        },
        "scans": scans,
    }


def profile_query(cursor, name, query, parameters=(), repeats=3):
    """Time the existing fixed SELECT with EXPLAIN, not a rewritten query."""
    if not 1 <= repeats <= 5:
        raise ValueError("repeats must be between 1 and 5")
    server_times = []
    wall_times = []
    summary = None
    for _ in range(repeats):
        started = perf_counter()
        cursor.execute(EXPLAIN + query, parameters)
        document = _plan_document(cursor.fetchone())
        wall_times.append(round((perf_counter() - started) * 1000, 3))
        summary = summarize_plan(document)
        server_times.append(summary["execution_ms"])
    return {
        "query": name,
        "parameters": list(parameters),
        "repeats": repeats,
        "server_execution_ms_runs": server_times,
        "server_execution_ms_median": round(median(server_times), 3),
        "client_explain_wall_ms_runs": wall_times,
        "client_explain_wall_ms_median": round(median(wall_times), 3),
        "last_run_plan": summary,
    }


def build_workload(period_query, portfolio_query, dpd_query, risk_query):
    """The same query constants used by historical.py and risk.py."""
    result = []
    for start, end in TEST_MONTHS:
        month = start.strftime("%Y-%m")
        result.extend([
            (f"{month}:monthly_financial_flows", period_query, (start, end, start, end)),
            (f"{month}:historical_portfolio", portfolio_query, (end,)),
            (f"{month}:dpd_distribution", dpd_query, (end,)),
        ])
    result.append(("latest:risk_summary", risk_query, ()))
    return result


def run_profile(repeats=3):
    # Keep these imports local so plan parsing tests require neither a database
    # driver nor a live database or environment configuration.
    from finsight.database import get_connection
    from finsight.historical import PERIOD_FINANCIAL_QUERY, HISTORICAL_PORTFOLIO_QUERY
    from finsight.risk import DPD_QUERY, RISK_QUERY
    from psycopg import IsolationLevel

    started = perf_counter()
    connect_started = perf_counter()
    with get_connection() as connection:
        connection_ms = round((perf_counter() - connect_started) * 1000, 3)
        # Set attributes before the first query opens a transaction.
        connection.read_only = True
        connection.isolation_level = IsolationLevel.REPEATABLE_READ

        with connection.cursor() as cursor:
            cursor.execute(IDENTITY_SQL)
            identity = cursor.fetchone()
            validate_identity(identity)
            cursor.execute("SET LOCAL statement_timeout = '15s'")
            cursor.execute(TABLE_SQL, (list(TABLES),))
            tables = cursor.fetchall()
            cursor.execute(INDEX_SQL, (list(TABLES),))
            indexes = cursor.fetchall()

            if {row["table_name"] for row in tables} != set(TABLES):
                raise ValueError("Expected the three FinSight fact tables.")

            results = [
                profile_query(cursor, name, query, parameters, repeats)
                for name, query, parameters in build_workload(
                    PERIOD_FINANCIAL_QUERY, HISTORICAL_PORTFOLIO_QUERY,
                    DPD_QUERY, RISK_QUERY,
                )
            ]

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "database": identity,
        "connection_ms": connection_ms,
        "total_wall_seconds": round(perf_counter() - started, 6),
        "tables": tables,
        "indexes": indexes,
        "query_plans": results,
        "measurement_notes": [
            "EXPLAIN ANALYZE executed the existing SELECT queries in one read-only repeatable-read transaction.",
            "Each statement has a 15-second timeout. No DDL, writes, API calls or source records are exported.",
            "Server execution metrics exclude connection setup and differ from MCP end-to-end timing.",
            "Repeated runs may benefit from warmed database and operating-system caches.",
            "Table live-row counts and index scan counts are PostgreSQL statistics, not exact row counts or proof of index necessity.",
            "Buffer counters are from the root plan node; scan row counts are per-loop averages.",
            "The test workload covers the validated September-November 2026 synthetic reporting window.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 6))
    parser.add_argument("--output", type=Path, help="Optional new JSON report path; never overwrites")
    args = parser.parse_args()
    try:
        if args.output is not None and args.output.exists():
            raise FileExistsError("Output path already exists.")
        report = run_profile(args.repeats)
        output = json.dumps(report, indent=2, default=str)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as file:
                file.write(output + "\n")
        print(output)
        if args.output is not None:
            print(f"Report: {args.output}")
        return 0
    except Exception as exc:
        # Do not print exceptions which may contain database credentials.
        print(f"Database profiling failed: {type(exc).__name__}. "
              "Verify the local FinSight reader connection and configuration.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

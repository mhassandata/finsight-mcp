"""Benchmark the existing monthly trend tool, before and after optimization.

Runs the certified synthetic September-November 2026 workload with all
registered scalar metrics. Executes no LLM calls or writes to PostgreSQL.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from finsight.database import get_connection
from finsight.metrics import METRIC_REGISTRY
from finsight.trends import get_monthly_trends


def validate_database():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT current_database() AS database_name,
                       current_user AS database_user,
                       current_setting('transaction_read_only') AS read_only
            """)
            identity = cursor.fetchone()
    expected = {
        "database_name": "finsight_db",
        "database_user": "finsight_reader",
        "read_only": "on",
    }
    if identity != expected:
        raise RuntimeError("Expected the read-only FinSight synthetic database.")
    return identity


def response_digest(response):
    if response.get("status") != "success":
        raise RuntimeError(f"Monthly trends failed: {response.get('status')}")
    canonical = json.dumps(response, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def benchmark(repeats):
    identity = validate_database()
    metric_ids = sorted(
        key for key, metric in METRIC_REGISTRY.items() if metric.unit != "distribution"
    )
    workload = {"start_month": "2026-09", "end_month": "2026-11", "metric_ids": metric_ids}
    # Warm up once; the warm-up is not included in measured results.
    expected = response_digest(get_monthly_trends(**workload))
    runs = []
    for _ in range(repeats):
        start = perf_counter()
        response = get_monthly_trends(**workload)
        elapsed_ms = (perf_counter() - start) * 1000
        if response_digest(response) != expected:
            raise RuntimeError("Results changed between benchmark runs.")
        runs.append(round(elapsed_ms, 3))
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "database": identity,
        "workload": workload,
        "scalar_metrics": len(metric_ids),
        "repeats": repeats,
        "warmup_runs": 1,
        "response_sha256": expected,
        "elapsed_ms_runs": runs,
        "median_elapsed_ms": round(median(runs), 3),
        "min_elapsed_ms": min(runs),
        "max_elapsed_ms": max(runs),
        "measurement_scope": "Direct Python tool execution including DB connection setup",
    }


def compare(baseline, current):
    for key in ("database", "workload", "repeats", "warmup_runs"):
        if baseline[key] != current[key]:
            raise RuntimeError(f"Baseline is not comparable: {key} differs.")
    before = baseline["median_elapsed_ms"]
    after = current["median_elapsed_ms"]
    if before <= 0:
        raise ValueError("Baseline median must be positive.")
    return {
        "exact_response_match": baseline["response_sha256"] == current["response_sha256"],
        "before_median_ms": before,
        "after_median_ms": after,
        "latency_reduction_pct": round((before - after) / before * 100, 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5, choices=range(1, 21))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare-to", type=Path)
    args = parser.parse_args()
    if args.compare_to and args.compare_to.resolve() == args.output.resolve():
        parser.error("Use a different output path from the saved baseline.")
    baseline = (
        json.loads(args.compare_to.read_text(encoding="utf-8"))
        if args.compare_to else None
    )
    report = benchmark(args.repeats)
    if baseline is not None:
        report["comparison"] = compare(baseline, report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report: {args.output}")
    if baseline is not None and not report["comparison"]["exact_response_match"]:
        raise SystemExit("Response mismatch: do not accept the optimization.")


if __name__ == "__main__":
    main()

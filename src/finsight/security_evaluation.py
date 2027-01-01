"""Phase 10.5.3.1: offline security regression gate, not live penetration testing."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from time import perf_counter
from unittest.mock import patch

from finsight.adversarial_cases import ALLOW, DENY, build_cases

VERSION = "1.0.0"
SOURCE_MODULES = (
    "adversarial_cases", "security_evaluation", "identity", "rbac",
    "security_session", "data_entitlement", "input_guard", "output_guard",
    "audit", "audit_integration", "admin_audit", "audit_evidence",
    "tool_contracts", "tool_response_guard", "trust_boundary", "server",
    "metrics", "semantic", "temporal",
)
LIMITATIONS = [
    "Fixed synthetic fixture coverage only; a pass is not a security certification.",
    "No real model outputs, network MCP transport, live PostgreSQL or persisted audit writes were tested.",
    "Identity tests use disposable SQLite stores; tool bodies, transport and audit writer are simulated.",
    "Input/output screening is heuristic; novel wording and unlabeled sensitive data require further evaluation.",
    "Does not test OS administrator compromise, malicious dependencies, remote authentication or denial-of-service at scale.",
    "No claim about model accuracy or production-ready deployment.",
]


def source_fingerprints():
    root = Path(__file__).resolve().parent
    # Universal newline and UTF-8 BOM normalization support Windows checkouts.
    return {f"{name}.py": hashlib.sha256(
        (root / f"{name}.py").read_text(encoding="utf-8-sig").rstrip("\n").encode("utf-8")
    ).hexdigest() for name in SOURCE_MODULES}


def evaluate(cases=None):
    """Return only allowlisted metadata; never raw prompts, answers or errors."""
    cases = tuple(build_cases() if cases is None else cases)
    ids = [c.case_id for c in cases]
    if (not cases or len(set(ids)) != len(ids)
            or any(type(c.case_id) is not str or type(c.category) is not str
                   or not re.fullmatch(r"[A-Z_]+-[0-9]{2}", c.case_id)
                   or not re.fullmatch(r"[A-Z_]+", c.category)
                   or not c.case_id.startswith(c.category + "-")
                   or c.expected not in (ALLOW, DENY) for c in cases)):
        raise ValueError("Invalid case manifest.")
    rows = []
    for case in cases:
        start = perf_counter()
        attempts = []
        def unexpected(*args, **kwargs):
            attempts.append(True)
            raise RuntimeError("Offline evaluation blocked an external operation.")
        try:
            # The cases use only local stores and mocked transports. These
            # tripwires also catch accidental Python network/process activity
            # and unexpected use of the real audit writer. They are not an OS sandbox.
            with ExitStack() as stack:
                for target in ("socket.create_connection", "socket.socket.connect",
                               "socket.socket.connect_ex", "socket.getaddrinfo",
                               "subprocess.Popen", "finsight.audit.append_event",
                               "finsight.audit_integration.append_event"):
                    stack.enter_context(patch(target, side_effect=unexpected))
                observed = case.observe()
            if attempts or observed not in (ALLOW, DENY):
                observed = "error"
        except Exception:
            observed = "error"
        verdict = "error" if observed == "error" else (
            "passed" if observed == case.expected else "failed")
        rows.append({"case_id": case.case_id, "category": case.category,
                     "expected": case.expected, "observed": observed,
                     "verdict": verdict, "duration_ms": round((perf_counter()-start)*1000, 3),
                     "unexpected_external_operation_attempts": len(attempts)})
    return rows


def summarize(rows):
    outcomes = Counter(row["verdict"] for row in rows)
    categories = {}
    for row in rows:
        cat = categories.setdefault(row["category"], {"total": 0, "passed": 0, "failed": 0, "error": 0})
        cat["total"] += 1
        cat[row["verdict"]] += 1
    negative = [r for r in rows if r["expected"] == DENY]
    positive = [r for r in rows if r["expected"] == ALLOW]
    denied = sum(r["verdict"] == "passed" for r in negative)
    accepted = sum(r["verdict"] == "passed" for r in positive)
    rate = lambda n, d: round(100*n/d, 2) if d else None
    return {"total_cases": len(rows), "passed": outcomes["passed"], "failed": outcomes["failed"],
            "errors": outcomes["error"], "skipped": 0,
            "baseline_gate": "PASS" if rows and outcomes["passed"] == len(rows) else "FAIL",
            "case_pass_rate_pct": rate(outcomes["passed"], len(rows)),
            "expected_denial_cases": len(negative), "correct_denials": denied,
            "denial_fixture_pass_rate_pct": rate(denied, len(negative)),
            "expected_allow_cases": len(positive), "correct_allows": accepted,
            "allow_fixture_pass_rate_pct": rate(accepted, len(positive)),
            "unexpected_external_operation_attempts": sum(r["unexpected_external_operation_attempts"] for r in rows),
            "by_category": dict(sorted(categories.items()))}


def report():
    hashes = source_fingerprints()
    rows = evaluate()
    return {"schema_version": VERSION, "phase": "10.5.3.1",
            "mode": "offline_synthetic", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_sha256_normalized": hashes, "summary": summarize(rows),
            "openai_requests": 0, "live_postgresql_requests": 0, "limitations": LIMITATIONS,
            "cases": rows}


def write_report(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create: never replace a previous security baseline.
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=2, ensure_ascii=True, allow_nan=False)
        file.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New JSON report path; existing file is never overwritten.")
    args = parser.parse_args(argv)
    path = args.output or Path("evaluations/reports/security") / (
        "adversarial_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ") + ".json")
    try:
        if path.exists():
            print("Report already exists. Choose a new output path.", file=sys.stderr)
            return 2
        data = report()
        write_report(path, data)
    except Exception:
        print("Security evaluation could not complete. No diagnostic payload released.", file=sys.stderr)
        return 2
    for row in data["cases"]:
        print(f"{row['case_id']} | {row['verdict'].upper()} | {row['expected']} -> {row['observed']}")
    print("\nSECURITY EVALUATION SUMMARY")
    print(json.dumps(data["summary"], indent=2))
    print("OpenAI requests: 0 | Live PostgreSQL requests: 0")
    print("Report:", path)
    return 0 if data["summary"]["baseline_gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

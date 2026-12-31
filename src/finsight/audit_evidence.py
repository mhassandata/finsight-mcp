"""Versioned audit evidence format and non-destructive retention assessment.

No database connections, environment loading, model calls or ledger mutations.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
from uuid import UUID

from finsight.audit import AuditEvent, COLUMNS as MCP_COLUMNS
from finsight.admin_audit import AdminEvent, COLUMNS as ADMIN_COLUMNS

VERSION = "1.0.0"
LEDGERS = ("mcp", "administrative")
COLUMNS = {"mcp": (*MCP_COLUMNS, "recorded_at"),
           "administrative": (*ADMIN_COLUMNS, "recorded_at")}
FILES = {"mcp": "mcp_events.jsonl", "administrative": "admin_events.jsonl"}
RETENTION_FILE = "retention_assessment.json"
MANIFEST_FILE = "manifest.json"
PAYLOAD_FILES = (*FILES.values(), RETENTION_FILE)
MAX_ROWS = 50000  # Per ledger; abort rather than truncate.
MAX_BYTES = 64 * 1024 * 1024  # Per payload.
MAX_MANIFEST_BYTES = 65536
DEFAULT_MCP_DAYS = 90
DEFAULT_ADMIN_DAYS = 365
SCOPE = "all_visible_rows_in_one_read_only_repeatable_read_snapshot"
POLICY = "successful_whole_correlations_only_assessment_no_deletion"
STATUSES = ("within_window", "aged_success_candidate", "aged_preserve_for_review")


class EvidenceError(RuntimeError):
    """Fixed diagnostics, never raw event contents or driver messages."""


def require(ok, message="Invalid audit evidence."):
    if not ok:
        raise EvidenceError(message)


def utc(value):
    require(isinstance(value, datetime) and value.utcoffset() is not None,
            "Invalid audit timestamp.")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def parse_utc(value):
    try:
        date = datetime.fromisoformat(value)
        require(value == utc(date), "Noncanonical audit timestamp.")
        return date
    except (TypeError, ValueError, OverflowError):
        raise EvidenceError("Invalid audit timestamp.") from None


def canonical(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def parse_canonical(data):
    try:
        obj = json.loads(data)
        require(canonical(obj) == data, "Noncanonical evidence JSON.")
        return obj
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise EvidenceError("Invalid evidence JSON.") from None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def validate_row(row, ledger):
    """Validate only existing typed event fields; never copy arbitrary data."""
    require(ledger in LEDGERS and type(row) is dict and set(row) == set(COLUMNS[ledger]),
            "Unexpected audit row schema.")
    parse_utc(row["recorded_at"])
    try:
        fields = {k: v for k, v in row.items() if k != "recorded_at"}
        for key in ("event_id", "correlation_id"):
            identifier = UUID(fields[key])
            require(str(identifier) == fields[key], "Noncanonical event identifier.")
            fields[key] = identifier
        if ledger == "mcp":
            AuditEvent(**fields)
        else:
            require(fields.pop("operator_type") == "local_os_operator")
            AdminEvent(**fields)
    except EvidenceError:
        raise
    except Exception:
        raise EvidenceError("Invalid audit row values; export stopped.") from None
    return row


def normalize_db_row(row, ledger):
    require(set(row) == set(COLUMNS[ledger]), "Unexpected audit row schema.")
    result = dict(row)
    result["recorded_at"] = utc(result["recorded_at"])
    for key in ("event_id", "correlation_id"):
        result[key] = str(result[key])
    return validate_row(result, ledger)


def validate_rows(rows, ledger):
    require(type(rows) is list and len(rows) <= MAX_ROWS, "Audit row limit exceeded.")
    seen = set()
    previous = None
    for row in rows:
        validate_row(row, ledger)
        key = (row["recorded_at"], row["event_id"])
        require(previous is None or previous < key, "Unordered or duplicate audit rows.")
        require(row["event_id"] not in seen, "Duplicate audit event ID.")
        seen.add(row["event_id"])
        previous = key
    return rows


def validate_days(mcp_days, admin_days):
    require(all(type(v) is int and 1 <= v <= 3650 for v in (mcp_days, admin_days)),
            "Retention days must be integers from 1 to 3650.")


def successful_group(events, ledger):
    """Conservative candidate classification, not proof of safe deletion."""
    if ledger == "mcp":
        states = [(e["event_type"], e["outcome"]) for e in events]
        if len(events) == 1:
            e = events[0]
            if e["tool_name"] is not None or e["data_scope"] != "not_applicable":
                return False
            return (states == [("foundation_check", "success")]
                    or (states in ([("authentication", "success")], [("session", "success")])
                        and e["subject_id"] is not None and e["app_role"] is not None))
        if states != [("authorization", "success"), ("tool_call", "started"),
                      ("tool_call", "success")]:
            return False
        first = events[0]
        if (first["tool_name"] in (None, "unknown_tool") or first["subject_id"] is None
                or first["app_role"] is None or first["data_scope"] == "unresolved"):
            return False
        return all(len({e[k] for e in events}) == 1
                   for k in ("tool_name", "subject_id", "app_role", "data_scope"))
    if [e["outcome"] for e in events] != ["started", "prepared", "success"]:
        return False
    if len({e["action"] for e in events}) != 1:
        return False
    return all(events[1][k] == events[2][k] for k in
               ("operator_type", "target_subject_id", "target_credential_id",
                "previous_role", "new_role", "previous_assignment_id", "new_assignment_id"))


def assess(rows_by_ledger, as_of, mcp_days=DEFAULT_MCP_DAYS, admin_days=DEFAULT_ADMIN_DAYS):
    validate_days(mcp_days, admin_days)
    snapshot = parse_utc(as_of)
    require(set(rows_by_ledger) == set(LEDGERS))
    report = {}
    for ledger, days in zip(LEDGERS, (mcp_days, admin_days)):
        rows = validate_rows(rows_by_ledger[ledger], ledger)
        cutoff = utc(snapshot - timedelta(days=days))
        groups = defaultdict(list)
        for row in rows:
            groups[row["correlation_id"]].append(row)
        events = Counter()
        correlations = Counter()
        old_individual = sum(row["recorded_at"] < cutoff for row in rows)
        for group in groups.values():
            # Last event, not earliest event: never split a correlation.
            if group[-1]["recorded_at"] >= cutoff:
                status = "within_window"
            elif successful_group(group, ledger):
                status = "aged_success_candidate"
            else:
                status = "aged_preserve_for_review"
            events[status] += len(group)
            correlations[status] += 1
        report[ledger] = {
            "retention_days": days, "cutoff_utc": cutoff,
            "total_events": len(rows), "total_correlations": len(groups),
            "individual_events_older_than_cutoff": old_individual,
            "future_timestamp_events": sum(row["recorded_at"] > as_of for row in rows),
            "events_by_disposition": {s: events[s] for s in STATUSES},
            "correlations_by_disposition": {s: correlations[s] for s in STATUSES},
        }
    return {"schema_version": VERSION, "snapshot_reference_utc": as_of,
            "policy": POLICY, "assessment_only": True, "rows_deleted": 0,
            "ledgers": report}


def build_payloads(rows, as_of, mcp_days, admin_days):
    assessment = assess(rows, as_of, mcp_days, admin_days)
    payloads = {FILES[k]: b"".join(canonical(r) for r in rows[k]) for k in LEDGERS}
    payloads[RETENTION_FILE] = canonical(assessment)
    require(all(len(b) <= MAX_BYTES for b in payloads.values()), "Audit export size limit exceeded.")
    manifest = {
        "schema_version": VERSION, "algorithm": "SHA-256", "snapshot_reference_utc": as_of,
        "scope": SCOPE, "database": "finsight_db", "reporter": "finsight_audit_reporter",
        "retention_days": {"mcp": mcp_days, "administrative": admin_days},
        "record_counts": {k: len(rows[k]) for k in LEDGERS},
        "files": {name: {"sha256": digest(data), "bytes": len(data)}
                  for name, data in payloads.items()},
    }
    return payloads, manifest


def read_fixed(root, name, limit):
    path = root / name
    require(not path.is_symlink() and path.is_file(), "Missing or unsafe evidence file.")
    # Read bounded bytes, including one overflow byte.
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "Evidence file exceeds size limit.")
    return data


def verify_directory(directory, expected_manifest_sha256):
    """Verify against an externally trusted digest; never trust a local anchor."""
    require(valid_digest(expected_manifest_sha256), "A trusted lowercase SHA-256 digest is required.")
    root = Path(directory)
    try:
        require(root.is_dir() and not root.is_symlink(), "Invalid evidence directory.")
        require({p.name for p in root.iterdir()} == {*PAYLOAD_FILES, MANIFEST_FILE},
                "Missing or unexpected evidence files.")
        manifest_bytes = read_fixed(root, MANIFEST_FILE, MAX_MANIFEST_BYTES)
        require(hmac.compare_digest(digest(manifest_bytes), expected_manifest_sha256),
                "Manifest differs from trusted digest.")
        manifest = parse_canonical(manifest_bytes)
        require(type(manifest) is dict and manifest.get("schema_version") == VERSION,
                "Unsupported evidence schema.")
        require(type(manifest.get("files")) is dict and set(manifest["files"]) == set(PAYLOAD_FILES))
        payloads = {}
        for name in PAYLOAD_FILES:
            data = read_fixed(root, name, MAX_BYTES)
            require(manifest["files"][name] == {"sha256": digest(data), "bytes": len(data)},
                    "Evidence file checksum or length mismatch.")
            payloads[name] = data
        rows = {}
        for ledger in LEDGERS:
            data = payloads[FILES[ledger]]
            require(data.count(b"\n") <= MAX_ROWS, "Audit row limit exceeded.")
            require(not data or data.endswith(b"\n"), "Missing JSONL newline.")
            rows[ledger] = [parse_canonical(line + b"\n") for line in data.split(b"\n")[:-1]]
        days = manifest["retention_days"]
        rebuilt, expected_manifest = build_payloads(rows, manifest["snapshot_reference_utc"],
                                                    days["mcp"], days["administrative"])
        require(canonical(expected_manifest) == manifest_bytes and rebuilt == payloads,
                "Evidence metadata or retention assessment mismatch.")
        return {"status": "verified_against_trusted_manifest", "manifest_sha256": expected_manifest_sha256,
                "record_counts": expected_manifest["record_counts"],
                "snapshot_reference_utc": expected_manifest["snapshot_reference_utc"],
                "database_required": False, "openai_requests": 0}
    except EvidenceError:
        raise
    except Exception:
        raise EvidenceError("Audit evidence verification failed.") from None

"""Read-only retention assessment and bounded audit evidence export."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

from finsight.audit_report import connect_reporter, start_snapshot, ReportError
from finsight.audit_evidence import (
    LEDGERS, COLUMNS, MAX_ROWS, MANIFEST_FILE, EvidenceError, require, utc,
    normalize_db_row, validate_rows, validate_days, assess, build_payloads,
    canonical, digest, verify_directory, DEFAULT_MCP_DAYS, DEFAULT_ADMIN_DAYS,
)

TABLES = {"mcp": "governance.audit_events", "administrative": "governance.admin_audit_events"}
# Only built from constants, never caller-provided identifiers.
COUNT_SQL = {k: f"SELECT count(*) AS total FROM {v}" for k, v in TABLES.items()}
SELECT_SQL = {k: f"SELECT {', '.join(COLUMNS[k])} FROM {v} ORDER BY recorded_at,event_id LIMIT %s"
              for k, v in TABLES.items()}


def collect_snapshot(conn):
    as_of = utc(start_snapshot(conn))
    rows = {}
    counts = {}
    for ledger in LEDGERS:
        total = conn.execute(COUNT_SQL[ledger]).fetchone()["total"]
        require(type(total) is int and 0 <= total <= MAX_ROWS,
                "Audit row limit exceeded; no truncated export produced.")
        counts[ledger] = total
    for ledger in LEDGERS:
        records = conn.execute(SELECT_SQL[ledger], (MAX_ROWS + 1,)).fetchall()
        require(len(records) == counts[ledger], "Audit event count mismatch.")
        rows[ledger] = validate_rows([normalize_db_row(r, ledger) for r in records], ledger)
    return as_of, rows


def read_snapshot():
    try:
        with connect_reporter() as conn:
            return collect_snapshot(conn)
    except (EvidenceError, ReportError):
        raise
    except Exception:
        raise EvidenceError("Audit snapshot read failed; no evidence produced.") from None


def validate_destination(output):
    path = Path(output)
    require(path.name not in ("", ".", ".."), "Invalid evidence output destination.")
    try:
        parent = path.parent.resolve(strict=True)
        target = parent / path.name
        repo = Path(__file__).resolve().parents[2]
        require(target != repo and not target.is_relative_to(repo),
                "Keep private audit exports outside the repository.")
        require(parent.is_dir(), "Evidence parent must be an existing private directory.")
        if os.name == "posix":
            st = parent.stat()
            require(st.st_uid == os.getuid() and not stat.S_IMODE(st.st_mode) & 0o077,
                    "Evidence parent must be owned by you and private (mode 0700).")
        require(not target.exists() and not target.is_symlink(), "Evidence destination already exists.")
        return target
    except EvidenceError:
        raise
    except Exception:
        raise EvidenceError("Evidence destination invalid or unavailable.") from None


def write_exclusive(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def export_snapshot(output, rows, as_of, mcp_days=DEFAULT_MCP_DAYS, admin_days=DEFAULT_ADMIN_DAYS):
    target = validate_destination(output)
    payloads, manifest = build_payloads(rows, as_of, mcp_days, admin_days)
    manifest_bytes = canonical(manifest)
    anchor = digest(manifest_bytes)
    try:
        # Exclusive creation; manifest is written last. On failure a partial
        # directory may remain, but success is never printed. No existing
        # evidence is replaced, and no automated filesystem deletion occurs.
        target.mkdir(mode=0o700, exist_ok=False)
        for name, data in payloads.items():
            write_exclusive(target / name, data)
        write_exclusive(target / MANIFEST_FILE, manifest_bytes)
        verified = verify_directory(target, anchor)
    except EvidenceError:
        raise
    except Exception:
        raise EvidenceError("Evidence write failed; inspect any partial directory privately.") from None
    return {"status": "exported_and_locally_verified", "directory": str(target),
            "manifest_sha256": anchor, "record_counts": verified["record_counts"],
            "snapshot_reference_utc": as_of, "rows_deleted": 0, "openai_requests": 0,
            "anchor_instruction": "Store the digest independently in a trusted location before relying on later verification."}


def main(argv=None):
    parser = argparse.ArgumentParser(description="FinSight audit retention assessment and evidence export")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("assess", "export"):
        p = sub.add_parser(name)
        p.add_argument("--mcp-days", type=int, default=DEFAULT_MCP_DAYS)
        p.add_argument("--admin-days", type=int, default=DEFAULT_ADMIN_DAYS)
        if name == "export":
            p.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        validate_days(args.mcp_days, args.admin_days)
        if args.command == "export":
            validate_destination(args.output)
        as_of, rows = read_snapshot()
        result = (assess(rows, as_of, args.mcp_days, args.admin_days)
                  if args.command == "assess" else
                  export_snapshot(args.output, rows, as_of, args.mcp_days, args.admin_days))
        print(json.dumps(result, indent=2))
        return 0
    except (EvidenceError, ReportError) as err:
        print(str(err), file=sys.stderr)
        return 1
    except Exception:
        print("Audit retention/export failed; no reliable success result.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

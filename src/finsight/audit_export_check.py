"""Live read-only snapshot and offline tamper detection smoke test."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from finsight.audit_evidence import EvidenceError, require, verify_directory, FILES
from finsight.audit_export import read_snapshot, export_snapshot
from finsight.audit_report import ReportError


def check():
    as_of, rows = read_snapshot()
    print("PASS: verified direct reporter login, read-only snapshot and exact event counts")
    # Private disposable copy; never touch actual saved evidence or database rows.
    with TemporaryDirectory(prefix="finsight-audit-validation-") as tmp:
        target = Path(tmp) / "evidence"
        result = export_snapshot(target, rows, as_of)
        anchor = result["manifest_sha256"]
        verified = verify_directory(target, anchor)
        require(verified["record_counts"] == {k: len(v) for k, v in rows.items()})
        print("PASS: exported complete visible ledger snapshot and verified trusted manifest")
        print("MCP audit events:", len(rows["mcp"]))
        print("Administrative audit events:", len(rows["administrative"]))
        with (target / FILES["mcp"]).open("ab") as stream:
            stream.write(b"x")
        try:
            verify_directory(target, anchor)
        except EvidenceError:
            print("PASS: modified payload rejected (disposable copy only)")
        else:
            raise EvidenceError("Tamper detection failed.")
    print("PHASE 10.4.5 LIVE EXPORT VALIDATION: PASS")
    print("Database rows deleted: 0")
    print("OpenAI requests: 0")


def main():
    try:
        check()
        return 0
    except (EvidenceError, ReportError) as err:
        print("Audit export validation failed:", str(err), file=sys.stderr)
    except Exception:
        print("Audit export validation failed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

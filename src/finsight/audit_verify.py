"""Independent offline audit verification; no credentials or database needed."""
import argparse
import json
import sys
from finsight.audit_evidence import EvidenceError, verify_directory


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify exported evidence against an independently trusted digest")
    parser.add_argument("--directory", required=True)
    parser.add_argument("--expected-manifest-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(verify_directory(args.directory, args.expected_manifest_sha256), indent=2))
        return 0
    except EvidenceError as err:
        print(str(err), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

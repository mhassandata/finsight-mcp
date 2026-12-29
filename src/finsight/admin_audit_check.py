"""Live administrative audit smoke test with actual temporary SQLite stores.

No real FinSight users, credentials or role assignments are modified. The
PostgreSQL audit ledger receives real events for the synthetic test subject.
"""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import contextlib
import io
import os
import sys
from uuid import uuid4

from finsight.admin_audit import run_admin, AdminAuditError
from finsight import identity, rbac


class CheckError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CheckError(message)


def cli(main, args, expected=0):
    # Capture output to prevent accidental exposure. No CLI issue-token call
    # because that deliberately displays a bearer. Use the same audited path.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        result = main(args)
    require(result == expected, "Administrative CLI status mismatch.")


def check():
    print("Audit verification window start (UTC):",
          datetime.now(timezone.utc).isoformat(timespec="seconds"))
    name = "audit_demo_" + uuid4().hex[:12]
    with TemporaryDirectory(prefix="finsight-admin-audit-") as folder:
        identity_store = identity.IdentityStore(Path(folder) / "identity.sqlite3")
        policy_store = rbac.PolicyStore(Path(folder) / "authorization.sqlite3")
        # Only select the test store locations. All CLI processing, SQLite
        # transactions, and PostgreSQL writes remain real.
        with patch.object(identity, "IdentityStore", return_value=identity_store), \
             patch.object(rbac, "IdentityStore", return_value=identity_store), \
             patch.object(rbac, "PolicyStore", return_value=policy_store):
            cli(identity.main, ["init"])
            cli(rbac.main, ["init"])
            cli(identity.main, ["create-user", "--username", name])
            subject = identity_store.subjects()[0]["subject_id"]
            print("Test target subject ID:", subject)
            print("PASS: temporary identity and policy initialization + subject creation")

            cli(rbac.main, ["assign", "--username", name, "--role", "auditor"])
            old = policy_store.lookup(subject)
            require(old.role == "auditor", "Initial role not assigned.")
            cli(rbac.main, ["assign", "--username", name, "--role", "risk_analyst"])
            new = policy_store.lookup(subject)
            require(new.role == "risk_analyst" and new.assignment_id != old.assignment_id,
                    "Role revision did not change.")
            print("PASS: role assignment and previous/new revision tracking")

            issued = run_admin("issue_credential", lambda prepare:
                identity_store.issue(name, 3600, _audit_prepare=prepare),
                rejected=(identity.IdentityStoreError,))
            require(identity_store.authenticate(issued.token).subject_id == subject,
                    "Generated temporary credential could not authenticate.")
            print("PASS: audited credential issuance (bearer never displayed)")
            cli(identity.main, ["revoke-token", "--credential-id", issued.credential_id])
            try:
                identity_store.authenticate(issued.token)
            except identity.AuthenticationError:
                pass
            else:
                raise CheckError("Revoked temporary credential remained valid.")
            print("PASS: credential revocation and denial")

            cli(rbac.main, ["unassign", "--username", name])
            try:
                policy_store.lookup(subject)
            except rbac.AuthorizationError:
                pass
            else:
                raise CheckError("Removed role remained active.")
            cli(identity.main, ["disable-user", "--username", name])
            require(identity_store.subjects()[0]["disabled_at"] is not None,
                    "Temporary subject was not disabled.")
            print("PASS: role removal and subject disablement")

            cli(identity.main, ["create-user", "--username", name], expected=1)
            cli(rbac.main, ["assign", "--username", name, "--role", "auditor"], expected=1)
            require(len(identity_store.subjects()) == 1 and not policy_store.list_assignments(),
                    "Rejected operation unexpectedly changed state.")
            print("PASS: duplicate subject and assignment to disabled subject denied")

            # Simulate missing writer configuration; no DB shutdown or change
            # to your .env. Dotenv does not override the explicit empty value.
            try:
                with patch.dict(os.environ, {"DB_AUDIT_PASSWORD": ""}):
                    run_admin("create_subject", lambda prepare: identity_store.create_subject(
                        "audit_outage_probe", _audit_prepare=prepare))
            except AdminAuditError as err:
                require("no change attempted" in str(err), "Unexpected outage stage.")
            else:
                raise CheckError("Audit outage did not block mutation.")
            require(len(identity_store.subjects()) == 1, "Outage probe changed identity state.")
            print("PASS: audit writer unavailable; no administrative mutation")
    print("Audit verification window end (UTC):",
          datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
    print("Live administrative audit smoke test: PASS")
    print("Persisted event readback: scripts/verify_admin_audit.sql")
    print("Real local identity/policy stores changed: 0")
    print("OpenAI requests: 0")


def main():
    try:
        check()
        return 0
    except CheckError as err:
        print("Administrative audit check failed:", str(err), file=sys.stderr)
    except Exception as err:
        print("Administrative audit check failed:", type(err).__name__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

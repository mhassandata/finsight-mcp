"""Offline identity foundation tests; no real credentials, DB or API calls."""
import contextlib
from dataclasses import FrozenInstanceError
import hashlib
import io
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from finsight.identity import (
    AUTH_FAILURE, AuthenticationError, IdentityStore, IdentityStoreError,
    MAX_TTL_SECONDS, main,
)


class TestIdentity(unittest.TestCase):
    def setUp(self):
        # CLI mutations now require an audited write; tests use real temporary
        # SQLite stores with fake PostgreSQL persistence.
        audit_patch = patch("finsight.admin_audit.append_admin_event", side_effect=lambda event: event.event_id)
        audit_patch.start()
        self.addCleanup(audit_patch.stop)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "identity.sqlite3"
        self.now = 1800000000
        self.store = IdentityStore(self.path, clock=lambda: self.now)
        self.store.initialize()
        self.subject = self.store.create_subject("demo_analyst")

    def issue(self, ttl=3600):
        return self.store.issue("demo_analyst", ttl)

    def assert_denied(self, token, store=None):
        with self.assertRaisesRegex(AuthenticationError, r"^Authentication failed\.$"):
            (store or self.store).authenticate(token)

    def test_valid_generated_credential(self):
        issued = self.issue()
        principal = self.store.authenticate(issued.token)
        self.assertEqual(principal.subject_id, self.subject)
        self.assertEqual(principal.username, "demo_analyst")
        self.assertEqual(principal.credential_id, issued.credential_id)
        self.assertEqual(principal.authenticated_at, self.now)
        self.assertEqual(principal.expires_at, self.now + 3600)

    def test_multiple_credentials_same_subject(self):
        a, b = self.issue(), self.issue()
        self.assertNotEqual(a.token, b.token)
        self.assertNotEqual(a.credential_id, b.credential_id)
        self.assertEqual(self.store.authenticate(a.token).subject_id,
                         self.store.authenticate(b.token).subject_id)

    def test_principal_is_immutable(self):
        p = self.store.authenticate(self.issue().token)
        with self.assertRaises(FrozenInstanceError):
            p.username = "admin"

    def test_cross_user_identity_not_caller_supplied(self):
        second = self.store.create_subject("risk_analyst")
        a = self.issue()
        b = self.store.issue("risk_analyst")
        self.assertEqual(self.store.authenticate(a.token).subject_id, self.subject)
        self.assertEqual(self.store.authenticate(b.token).subject_id, second)
        # An issued secret is bound to its entire credential ID and token.
        forged = f"fs1_{a.credential_id}.{b.token.split('.')[1]}"
        self.assert_denied(forged)

    def test_modified_secret_rejected(self):
        issued = self.issue()
        replacement = "A" if issued.token[-1] != "A" else "B"
        self.assert_denied(issued.token[:-1] + replacement)

    def test_unknown_credential_rejected(self):
        issued = self.issue()
        unknown_id = "a"*32 if issued.credential_id != "a"*32 else "b"*32
        self.assert_denied(f"fs1_{unknown_id}.{issued.token.split('.')[1]}")

    def test_invalid_input(self):
        for value in (None, 123, "", "demo_analyst", "admin", "fs1_",
                      "x"*100000, self.issue().token+"\n", {"username": "admin"}):
            with self.subTest(value_type=type(value).__name__):
                self.assert_denied(value)

    def test_expiry_exact_boundary(self):
        issued = self.issue(10)
        self.now += 9
        self.store.authenticate(issued.token)
        self.now += 1
        self.assert_denied(issued.token)

    def test_clock_before_issue_fails_closed(self):
        issued = self.issue()
        self.now -= 1
        self.assert_denied(issued.token)

    def test_revocation_rechecked(self):
        a, b = self.issue(), self.issue()
        self.store.authenticate(a.token)
        self.assertTrue(self.store.revoke(a.credential_id))
        self.assertFalse(self.store.revoke(a.credential_id))
        self.assert_denied(a.token)
        self.store.authenticate(b.token)

    def test_disable_invalidates_every_credential(self):
        a, b = self.issue(), self.issue()
        self.assertTrue(self.store.disable_subject("demo_analyst"))
        self.assertFalse(self.store.disable_subject("demo_analyst"))
        for issued in (a, b):
            self.assert_denied(issued.token)
        with self.assertRaises(IdentityStoreError):
            self.issue()

    def test_unknown_subject_cannot_issue(self):
        with self.assertRaises(IdentityStoreError):
            self.store.issue("unregistered")

    def test_invalid_ttl(self):
        for ttl in (0, -1, 1.5, True, MAX_TTL_SECONDS+1):
            with self.subTest(ttl=ttl), self.assertRaises(IdentityStoreError):
                self.issue(ttl)

    def test_invalid_username(self):
        for name in ("x", "Admin", "a/b", "admin' OR 1=1", "a"*65, "a b", None):
            with self.subTest(name=name), self.assertRaises(IdentityStoreError):
                self.store.create_subject(name)

    def test_duplicate_subject_preserves_original(self):
        with self.assertRaises(IdentityStoreError):
            self.store.create_subject("demo_analyst")
        self.assertEqual(self.store.authenticate(self.issue().token).subject_id, self.subject)

    def test_store_not_reinitialized(self):
        issued = self.issue()
        with self.assertRaises(IdentityStoreError):
            self.store.initialize()
        self.store.authenticate(issued.token)

    def test_token_digest_only_and_safe_metadata(self):
        issued = self.issue()
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            digest, = conn.execute("SELECT token_digest FROM credentials").fetchone()
        self.assertEqual(digest, hashlib.sha256(issued.token.encode("ascii")).digest())
        self.assertNotIn(issued.token.encode(), self.path.read_bytes())
        self.assertNotIn(issued.token, repr(issued))
        principal = self.store.authenticate(issued.token)
        self.assertNotIn(issued.token, repr(principal.public_metadata()))
        self.assertNotIn("token_digest", self.store.credentials("demo_analyst")[0])
        self.assertNotIn("role", principal.public_metadata())

    def test_authentication_does_not_mutate_store(self):
        issued = self.issue()
        before = self.path.read_bytes()
        self.store.authenticate(issued.token)
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_store_fails_without_creation(self):
        issued = self.issue()
        missing = Path(self.temp.name) / "unconfigured.sqlite3"
        self.assert_denied(issued.token, IdentityStore(missing))
        self.assertFalse(missing.exists())

    def test_wrong_schema_fails_closed(self):
        issued = self.issue()
        with contextlib.closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("PRAGMA user_version = 99")
        self.assert_denied(issued.token)

    def test_corrupt_store_fails_closed(self):
        issued = self.issue()
        self.path.write_bytes(b"invalid sqlite")
        self.assert_denied(issued.token)

    @unittest.skipUnless(os.name == "posix", "POSIX file mode test")
    def test_broad_permissions_denied(self):
        issued = self.issue()
        self.path.chmod(0o644)
        self.assert_denied(issued.token)

    def test_cli_verify_success_and_no_secret_output(self):
        issued = self.issue()
        out = io.StringIO()
        with patch("finsight.identity.IdentityStore", return_value=self.store), \
             patch("finsight.identity._read_secret", return_value=issued.token), \
             contextlib.redirect_stdout(out):
            self.assertEqual(main(["verify"]), 0)
        self.assertIn("Authentication successful.", out.getvalue())
        self.assertIn(self.subject, out.getvalue())
        self.assertNotIn(issued.token, out.getvalue())

    def test_cli_verify_failure_generic(self):
        out = io.StringIO()
        with patch("finsight.identity.IdentityStore", return_value=self.store), \
             patch("finsight.identity._read_secret", return_value="incorrect"), \
             contextlib.redirect_stderr(out):
            self.assertEqual(main(["verify"]), 1)
        self.assertEqual(out.getvalue().strip(), AUTH_FAILURE)

    def test_issue_noninteractive_rejected(self):
        out = io.StringIO()
        with patch("finsight.identity.IdentityStore", return_value=self.store), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(main(["issue-token", "--username", "demo_analyst"]), 1)
        self.assertEqual(self.store.credentials("demo_analyst"), [])


if __name__ == "__main__":
    unittest.main()

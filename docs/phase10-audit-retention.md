# Phase 10.4.5 — Audit Retention & Tamper-Evident Export

## Scope

This additive local pilot uses the validated Phase 10.4.4 dedicated
finsight_audit_reporter login and its existing DB_AUDIT_REPORT_PASSWORD.
No new database role, migration, grant, dependency, MCP tool, model call
or existing source replacement is required. Existing writer and reporting
behavior remains unchanged.

This feature is **assessment-only**: it has no DELETE, UPDATE, TRUNCATE,
purge, restore, archive-and-delete, scheduler, or retention-enforcement
command. The retention periods (90 days for MCP, 365 days for administrative
events) are configurable initial engineering defaults, not regulatory or
organizational retention requirements. Obtain approved retention, legal hold,
privacy, incident preservation and recovery policies before designing deletion;
the current pilot does not integrate with a legal-hold register. No age or
integrity result is authorization to delete records.

## Installation

From the project root in PowerShell with the existing virtual environment:

1. Extract the ZIP outside the repository. Run its verify_sources.py from
   the repo root. Stop on any mismatch or existing destination; do not
   overwrite local changes.

   ```powershell
   $patch = "$HOME\Downloads\FinSight_Phase10_4_5_Audit_Retention"
   python "$patch\verify_sources.py"
   ```

2. Copy only the new files under src/finsight/, tests/, scripts/ and docs/
   to the matching repository paths. Do not copy the temporary preflight
   script into the repository. No DBeaver migration is needed.
3. Do not change .env or use the writer, analytics reader, or postgres
   credential for this feature. Retention/export uses the existing private
   reporter database configuration; offline verification uses none.

## Policy assessment

```powershell
python -m finsight.audit_export assess
python -m finsight.audit_export assess --mcp-days 30 --admin-days 90
```

The second example is optional and demonstrates a different assessment
policy; it does not change stored configuration, rows or retention settings.
Both day arguments accept integers 1–3650. The default assessment uses the
90/365 day pilot periods. The database supplies the timing reference. The
cutoff is exclusive: rows/correlations at the cutoff remain within the window.

All rows visible to the reporter in one repeatable-read read-only
transaction are included, not just recently successful calls. The existing
reporter's catalog/identity validation is reused. Each ledger is independently
counted in that same transaction; an exact ordered SELECT with explicit
column allowlists retrieves the rows. Counts must agree. No caller SQL
or DB identities are accepted. Future-dated timestamps are flagged and
preserved. The reference timestamp is PostgreSQL transaction time; it is
not a precise marker of when every visible transaction committed.

Assessment groups by (ledger, correlation_id) over the **entire** visible
history, not a pre-filtered window. If any event is still within the window,
the whole correlation is within_window. Otherwise:

- aged_success_candidate: whole strictly older successful lifecycle
  (three-stage tool, three-stage administrative operation with matching
  target metadata, or known successful singleton authentication/session/
  foundation event). Even these candidates remain stored and require
  independent policy/incident/hold review.
- aged_preserve_for_review: incomplete, denied, error, release-denied,
  unfamiliar sequences or inconsistent metadata. Never marked as a candidate.
- within_window: the last event is at/after its cutoff. This also retains
  old events attached to newer correlation events. Future timestamps are
  counted separately.

Counts of individual old events are reported separately; they are not
candidate counts. A successful event is not proof of client receipt or
absence of wrongdoing. Assessment output contains no row IDs or raw events.
Both ledgers are always retained; rows_deleted is always zero.

## Local smoke test

```powershell
python -m pytest tests/test_audit_export.py -v
python -m pytest -q
python -m finsight.audit_export_check
```

The patch has 49 collected test methods. Three POSIX-specific/Windows
symlink-privilege tests are skipped on Windows; assuming the last suite
(677 passed, 1 skipped) is unchanged, the expected Windows total is 723
passed, 4 skipped, plus actual subtests. The development environment ran all
49 tests successfully on Linux using unittest, including mocked snapshot
validation and actual temporary-file tamper tests. Live PostgreSQL and full
Windows regression validation must still be performed locally.

The live check verifies the direct reporter login and count reconciliation
through the actual snapshot, exports to a private temporary directory,
validates the result against the just-produced digest, then modifies only
that disposable copy to demonstrate rejection. It removes its own temp
directory at exit. No permanent evidence bundle is needed for the smoke.
Expected: PHASE 10.4.5 LIVE EXPORT VALIDATION: PASS; database rows deleted 0;
OpenAI requests 0.

Optional independent SQL count/age comparison in DBeaver: run the ENTIRE
scripts/verify_audit_retention.sql as authorized local postgres. It changes
no tables and simulates the reporter in a read-only transaction. Its
whole_correlations_older_than_cutoff count equals the sum of aged_success_candidate
and aged_preserve_for_review correlations in a comparable default-policy
Python snapshot. Compare only if there has been no intervening ledger
activity or cutoff transition. This SQL does not classify successful
lifecycles and is not a replacement for the real direct login check.

## Persistent private evidence export

Keep the parent and output directories outside Git, under a local private
user-profile folder. On Windows, verify the ACL prevents access by other
untrusted users; Python does not establish or verify NTFS ACLs. On POSIX,
the code requires a parent owned by the operator with no group/other
permission bits, creates the output directory as 0700 and files as 0600
(subject to umask). Do not use a shared/cloud-synced folder without approved
security controls. Exports contain sensitive operational metadata, even
though they contain only the allowed audit fields, not raw prompts, tokens,
passwords or financial customer records. They are **not encrypted** by
this implementation. Use an approved encrypted, access-controlled storage
location and separately protected backup as appropriate.

```powershell
$root = Join-Path $HOME ".finsight-mcp\audit-exports"
New-Item -ItemType Directory -Force -Path $root | Out-Null
$bundle = Join-Path $root ("finsight-audit-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
python -m finsight.audit_export export --output "$bundle"
```

The command must succeed before relying on its output. It refuses existing
destinations and paths inside the current repository; never retries by
overwriting. A failure may leave a partial newly created private directory;
do not treat it as verified evidence. Inspect privately and choose a fresh
destination. Do not copy actual evidence to Git or paste it into chat.

Each bundle includes exactly:

| File | Purpose |
|---|---|
| mcp_events.jsonl | All visible MCP audit rows |
| admin_events.jsonl | All visible administrative audit rows |
| retention_assessment.json | Policy counts from that same snapshot |
| manifest.json | Schema, scope, record counts, file lengths and SHA-256 hashes |

JSONL uses fixed canonical UTF-8 JSON with LF, sorted keys and canonical
UTC microsecond timestamps. Rows are ordered by timestamp and UUID. The
schema is versioned; unexpected/malformed event data stops the export
rather than silently excluding or leaking fields. The manifest is written
last. Export reconciles and then locally verifies before returning success.
A complete visible snapshot is bounded to 50,000 events per ledger and
64 MiB per payload. Overflow aborts; no truncation. The reused reporter
has a 15-second per-statement timeout. These are pilot resource guardrails,
not a production capacity design. Full exports include old, unresolved,
and recent rows; there is no filtering by the retention cutoff.

## Independently trusted manifest

Copy the printed manifest_sha256 from the successful export into a trusted
separate location (for example, an approved offline evidence register or
a separately access-controlled credential manager). Establish the association
between digest, bundle identifier, source and export time **at creation**.
Do not calculate a new anchor from a potentially altered bundle. An attacker
who can replace the whole bundle and its co-located digest can regenerate
all checksums. A digest on its own is neither secret nor a digital signature;
it must be trusted and independently retained.

To verify in a later independent session (or offline on a separate trusted
machine with the FinSight modules installed), recover the expected digest
from that independently trusted record:

```powershell
$expected = Read-Host "Trusted manifest SHA-256 from your separate record"
python -m finsight.audit_verify --directory "$bundle" --expected-manifest-sha256 "$expected"
$LASTEXITCODE
```

If using a new PowerShell session, set $bundle to the actual saved
directory first. The verifier requires the expected digest; it checks
manifest bytes, fixed filenames, file length/hash, schema, canonical
JSONL, unique IDs, row order, count and recomputed retention assessment.
It rejects unexpected files and direct file symlinks. It does not connect
to PostgreSQL, load .env, use credentials or call any LLM. Exit 0 means a
consistent bundle matches the independently supplied anchor; exit 1 failure
means investigate and do not trust the bundle. It makes no write to the
bundle. Do not publish the real evidence. To validate tamper detection, use
the smoke test's disposable copy, never modify your retained evidence.

## Limits and future work

This is tamper-evident **relative to a trusted external digest**, not
tamper-proof or externally timestamped evidence. It cannot detect missing,
forged or changed database rows prior to export, prove all audit events
were captured, authenticate the exporter, implement non-repudiation, or
prove that a digest was independently retained. No external anchor service,
signature, WORM/object lock, encryption, automated export delivery,
access-auditing for reporter itself, backup restore, deletion, legal-hold
integration or ongoing retention monitoring is implemented here.
A trusted OS/database administrator still has privileged access. The
implementation assumes a trusted host and no concurrent untrusted filesystem
mutation while exporting/verifying. Exporting full history repeatedly has
storage/cost implications. Production design should assess volume, incremental
export/checkpoints, signed manifests or independent immutable storage,
approved retention, legal holds and authorized purge/recovery workflows.

References:
- PostgreSQL 18, Transaction Isolation:
  https://www.postgresql.org/docs/18/transaction-iso.html
- OWASP Logging Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html

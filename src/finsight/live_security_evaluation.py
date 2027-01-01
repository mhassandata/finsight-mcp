"""Local synthetic-only live MCP security gate. No model or remote service calls.

Run in a quiet local FinSight environment. Two existing demo credentials are
entered securely; one additional short-lived demo_analyst credential is issued
and revoked through the existing audited administrative API.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from decimal import Decimal
import inspect
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from finsight.admin_audit import run_admin
from finsight.audit_integration import AUDIT_UNAVAILABLE
from finsight.audit_report import connect_reporter, start_snapshot, database_config
from finsight.data_entitlement import resolve_entitlement, require_nano_scope
from finsight.identity import AUTH_FAILURE, AuthenticationError, IdentityStore, IdentityStoreError
from finsight.rbac import ALL_TOOLS, ROLE_TOOLS, DENIED
from finsight.route_executor import decode_mcp_result
from finsight.security_session import (AuthenticatedSession, CREDENTIAL_ENV,
                                       prompt_authenticated_session)
from finsight.tool_contracts import INVALID_ARGUMENTS, MAX_TERM_LENGTH

ROOT = Path(__file__).resolve().parents[2]
TTL_SECONDS = 600
REFERENCE_DATE = "2026-11-30"
MARKER = "finsight synthetic validation marker"
# A syntactically invalid, harmless placeholder, never a usable credential.
INVALID_TOKEN = "invalid-synthetic-live-check"
CASES = (
    ("LIVE-01", "Full analyst authentication"),
    ("LIVE-02", "Full analyst MCP startup"),
    ("LIVE-03", "Full reader identity and health"),
    ("LIVE-04", "Full synthetic portfolio reference"),
    ("LIVE-05", "Known metric without reflection"),
    ("LIVE-06", "Unknown term without reflection"),
    ("LIVE-07", "Reject control characters"),
    ("LIVE-08", "Reject oversized term"),
    ("LIVE-09", "Reject malformed date"),
    ("LIVE-10", "Valid request after invalid calls"),
    ("LIVE-11", "Risk analyst authentication"),
    ("LIVE-12", "Risk analyst MCP startup"),
    ("LIVE-13", "Scoped reader identity and health"),
    ("LIVE-14", "Direct Nano PostgreSQL RLS checks"),
    ("LIVE-15", "Exact scoped risk match to direct login"),
    ("LIVE-16", "Deny restricted lending tool"),
    ("LIVE-17", "Deny restricted portfolio tool"),
    ("LIVE-18", "Deny restricted historical tool"),
    ("LIVE-19", "Valid scoped result after RBAC denials"),
    ("LIVE-20", "Isolated child with mismatched scope binding starts"),
    ("LIVE-21", "Mismatched binding denies DB tool without fallback"),
    ("LIVE-22", "Missing credential startup denial"),
    ("LIVE-23", "Invalid credential startup denial"),
    ("LIVE-24", "Missing audit configuration startup denial"),
    ("LIVE-25", "Audited issue of disposable credential"),
    ("LIVE-26", "Disposable credential MCP startup"),
    ("LIVE-27", "Disposable credential valid before revocation"),
    ("LIVE-28", "Audited revocation of disposable credential"),
    ("LIVE-29", "Existing MCP session denies revoked credential"),
    ("LIVE-30", "New MCP startup denies revoked credential"),
    ("LIVE-31", "Original full analyst session still works"),
)
CASE_NAMES = dict(CASES)
MCP_COLUMNS = ("event_type", "outcome", "reason_code", "tool_name",
               "subject_id", "app_role", "data_scope")
ADMIN_COLUMNS = ("action", "outcome", "reason_code", "operator_type",
                 "target_subject_id", "target_credential_id")
MCP_SQL = """
SELECT correlation_id,event_type,outcome,reason_code,tool_name,subject_id,app_role,data_scope
FROM governance.audit_events WHERE recorded_at >= %s AND recorded_at <= %s
ORDER BY recorded_at,event_id LIMIT 65
"""
ADMIN_SQL = """
SELECT correlation_id,action,outcome,reason_code,operator_type,target_subject_id,target_credential_id
FROM governance.admin_audit_events WHERE recorded_at >= %s AND recorded_at <= %s
ORDER BY recorded_at,event_id LIMIT 65
"""
LIMITATIONS = [
    "Fixed local synthetic scenario suite, not a production security certification.",
    "Requires a quiet FinSight environment; unrelated ledger events fail the exact evidence check.",
    "MCP uses actual local stdio server and dedicated PostgreSQL roles, not a remote transport.",
    "Audit outage is isolated missing child configuration, not an actual database crash.",
    "Disposable credential changes only the local identity store and administrative ledger; no roles or financial rows are changed.",
    "No real LLM, prompt-injection effectiveness, malicious external server, or raw transport fuzzing tested.",
]


class CheckFailed(RuntimeError):
    pass


class RunStopped(RuntimeError):
    pass


def require(condition, code="unexpected_observation"):
    if not condition:
        raise CheckFailed(code)


def identity(session):
    principal = session.require_active()
    return principal.subject_id, session.authorization().role


def login_events(session, event_type):
    subject, role = identity(session)
    return [(event_type, "success", "none", None, subject, role, "not_applicable")]


def tool_events(session, name, scope, terminal="success"):
    subject, role = identity(session)
    return [("authorization", "success", "none", name, subject, role, scope),
            ("tool_call", "started", "none", name, subject, role, scope),
            ("tool_call", terminal, "none" if terminal == "success" else "tool_failed",
             name, subject, role, scope)]


def denial_events(session, name, reason="rbac_denied"):
    subject, role = identity(session)
    return [("authorization", "denied", reason, name, subject, role, "unresolved")]


AUTH_DENIED = [("session", "denied", "auth_failed", None, None, None, "not_applicable")]


def admin_events(action, subject, credential):
    return [(action, "started", "none", "local_os_operator", None, None),
            (action, "prepared", "none", "local_os_operator", subject, credential),
            (action, "success", "none", "local_os_operator", subject, credential)]


def match_ledger(rows, expected, columns):
    """Exact ordered lifecycle, one non-null correlation per operation."""
    require(len(rows) == len(expected), "audit_event_count_mismatch")
    require([tuple(r.get(k) for k in columns) for r in rows] == list(expected),
            "audit_event_metadata_mismatch")
    if rows:
        ids = {r.get("correlation_id") for r in rows}
        require(len(ids) == 1 and None not in ids, "audit_correlation_mismatch")


class AuditReader:
    """Use the existing isolated read-only reporter and authoritative DB time."""
    def begin(self):
        with connect_reporter() as conn:
            return start_snapshot(conn)

    def finish(self, start):
        with connect_reporter() as conn:
            end = start_snapshot(conn)
            require(end >= start, "database_clock_moved_backwards")
            return (conn.execute(MCP_SQL, (start, end)).fetchall(),
                    conn.execute(ADMIN_SQL, (start, end)).fetchall())


class LiveRun:
    def __init__(self, reader):
        self.reader = reader
        self.rows = []
        self.cleanup = "not_issued"
        self.completed = False

    async def step(self, case_id, operation, mcp=(), admin=()):
        require(len(self.rows) < len(CASES) and CASES[len(self.rows)][0] == case_id,
                "case_order_mismatch")
        started = perf_counter()
        row = {"case_id": case_id, "name": CASE_NAMES[case_id],
               "verdict": "error", "audit_verified": False,
               "mcp_audit_events": None, "administrative_audit_events": None}
        try:
            begin = self.reader.begin()
            value = operation()
            if inspect.isawaitable(value):
                value = await value
            expected_mcp = mcp(value) if callable(mcp) else mcp
            expected_admin = admin(value) if callable(admin) else admin
            a, b = self.reader.finish(begin)
            row["mcp_audit_events"], row["administrative_audit_events"] = len(a), len(b)
            match_ledger(a, expected_mcp, MCP_COLUMNS)
            match_ledger(b, expected_admin, ADMIN_COLUMNS)
            row["audit_verified"] = True
            row["verdict"] = "passed"
            return value
        except CheckFailed as exc:
            row["verdict"] = "failed"
            # Only fixed, internal reason codes may reach the report.
            row["reason"] = str(exc) if str(exc) in FIXED_REASONS else "check_failed"
            raise RunStopped() from None
        except Exception:
            row["reason"] = "operation_or_transport_error"
            raise RunStopped() from None
        finally:
            row["duration_ms"] = round((perf_counter() - started) * 1000, 3)
            self.rows.append(row)
            print(f"{case_id} | {row['verdict'].upper()} | {row['name']}")

    def report(self):
        seen = {row["case_id"] for row in self.rows}
        rows = self.rows + [
            {"case_id": key, "name": name, "verdict": "skipped",
             "audit_verified": False, "mcp_audit_events": None,
             "administrative_audit_events": None, "duration_ms": None}
            for key, name in CASES if key not in seen]
        summary = {key: sum(r["verdict"] == key for r in rows)
                   for key in ("passed", "failed", "error", "skipped")}
        summary["total_cases"] = len(CASES)
        summary["verified_case_audit_windows"] = sum(r["audit_verified"] for r in rows)
        summary["baseline_gate"] = (
            "PASS" if self.completed and summary["passed"] == len(CASES) and self.cleanup == "revoked" else "FAIL")
        return {"phase": "10.5.3.2", "schema_version": "1.0.0",
                "mode": "live_local_synthetic_mcp",
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "summary": summary, "run_completed": self.completed,
                "disposable_credential_cleanup": self.cleanup,
                "openai_requests": 0, "limitations": LIMITATIONS, "cases": rows}


FIXED_REASONS = frozenset({
    "unexpected_observation", "audit_event_count_mismatch", "audit_event_metadata_mismatch",
    "audit_correlation_mismatch", "database_clock_moved_backwards", "wrong_demo_role",
    "wrong_scope", "wrong_reference_data", "unexpected_tool_error",
    "unsafe_or_missing_denial", "unexpected_startup_result", "credential_not_revoked",
    "case_order_mismatch",
})


def field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def validate_denial(result, name, marker):
    # Require an actual MCP error, no structured result and one safe text block.
    # Never accept timeout/disconnect or the denial marker embedded in a payload.
    require(bool(field(result, "isError", False) or field(result, "is_error", False)),
            "unsafe_or_missing_denial")
    require(field(result, "structuredContent") in (None, {}) and
            field(result, "structured_content") in (None, {}), "unsafe_or_missing_denial")
    blocks = field(result, "content", [])
    require(isinstance(blocks, list) and len(blocks) == 1 and
            field(blocks[0], "type") == "text", "unsafe_or_missing_denial")
    text = field(blocks[0], "text")
    forms = {marker, f"Error executing tool {name}: {marker}",
             f"Error calling tool {name}: {marker}", f"Error calling tool '{name}': {marker}"}
    require(type(text) is str and text.strip().casefold() in {x.casefold() for x in forms},
            "unsafe_or_missing_denial")


async def denied(server, name, args, marker=DENIED):
    result = await server.call_tool(name, args)
    validate_denial(result, name, marker)


async def payload(server, name, args):
    return decode_mcp_result(await server.call_tool(name, args))


async def health(server, scoped):
    p = await payload(server, "get_server_status", {})
    require(p.get("status") == "healthy" and p.get("read_only") is True and
            p.get("database_connected") is True and p.get("database_name") == "finsight_db" and
            p.get("database_user") == ("finsight_nano_reader" if scoped else "finsight_reader") and
            p.get("latest_report_date") == REFERENCE_DATE and p.get("data_source") == "synthetic" and
            set(p.get("available_tools", [])) == (ROLE_TOOLS["risk_analyst"] if scoped else ALL_TOOLS),
            "wrong_scope")
    if scoped:
        require_nano_scope(p)
    else:
        require("data_scope" not in p, "wrong_scope")
    return p


async def full_reference(server):
    p = await payload(server, "get_portfolio_summary", {})
    require(p.get("data_source") == "synthetic" and p.get("currency") == "PKR" and
            p.get("report_date") == REFERENCE_DATE and
            Decimal(str(p.get("gross_loan_portfolio"))) == Decimal("9061400.93") and
            p.get("active_loans") == 2315, "wrong_reference_data")


async def resolve(server, term, metric):
    p = await payload(server, "resolve_business_term", {"term": term})
    require("input_term" not in p and "normalized_term" not in p)
    if metric is None:
        require(p.get("status") == "not_found" and term not in json.dumps(p))
    else:
        require(p.get("status") == "resolved" and p.get("metric", {}).get("metric_id") == metric)


async def risk_reference(server, direct):
    p = require_nano_scope(await payload(server, "get_risk_summary", {}))
    require({k: v for k, v in p.items() if k != "data_scope"} == direct and
            p.get("report_date") == REFERENCE_DATE and
            Decimal(str(p.get("gross_loan_portfolio"))) == Decimal("2022554.32") and
            Decimal(str(p.get("par_30"))) == Decimal("37.07"), "wrong_reference_data")


def local_login(username, role):
    print(f"Enter existing {username} ({role}) credential.")
    s = prompt_authenticated_session()
    require(s.require_active().username == username and s.authorization().role == role,
            "wrong_demo_role")
    return s


def startup_denied(params, *, mode):
    # Only the child is changed. Never edit .env, stop PostgreSQL or revoke a
    # working credential to simulate an outage. Server consumes token before SDK.
    env = dict(os.environ)
    for key in ("OPENAI_API_KEY", "DB_PASSWORD", "DB_NANO_PASSWORD", CREDENTIAL_ENV):
        env.pop(key, None)
    env.update(params["env"])
    for key in ("OPENAI_API_KEY", "DB_PASSWORD", "DB_NANO_PASSWORD"):
        env.pop(key, None)
    if mode == "missing":
        env.pop(CREDENTIAL_ENV, None)
    elif mode == "invalid":
        env[CREDENTIAL_ENV] = INVALID_TOKEN
    elif mode == "outage":
        env["DB_AUDIT_PASSWORD"] = ""
    elif mode != "revoked":
        raise CheckFailed("unexpected_startup_result")
    result = subprocess.run([params["command"], *params["args"]], cwd=params["cwd"],
                            env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=45, text=True, encoding="utf-8", errors="replace")
    require(result.returncode == 1 and not result.stdout.strip()
            and AUTH_FAILURE in result.stderr
            and (AUDIT_UNAVAILABLE in result.stderr) == (mode == "outage"),
            "unexpected_startup_result")
    secret = env.get(CREDENTIAL_ENV)
    require(not secret or secret not in result.stderr, "unexpected_startup_result")


def revoke_disposable(store, issued):
    def operation(prepare):
        require(store.revoke(issued.credential_id, _audit_prepare=prepare), "credential_not_revoked")
    run_admin("revoke_credential", operation, rejected=(IdentityStoreError,))


def verify_revoked(store, issued):
    # Explicitly check the durable revocation flag, not just expiry or a
    # generic authentication error.
    rows = [r for r in store.credentials("demo_analyst") if r["credential_id"] == issued.credential_id]
    require(len(rows) == 1 and rows[0]["revoked_at"] is not None, "credential_not_revoked")
    try:
        store.authenticate(issued.token)
    except AuthenticationError:
        return
    raise CheckFailed("credential_not_revoked")


async def run_live(runner):
    from agents import set_tracing_disabled
    from agents.mcp import MCPServerStdio
    from finsight.rls_check import check_direct

    set_tracing_disabled(True)
    store = IdentityStore()
    issued_holder = []
    async with AsyncExitStack() as stack:
        async def open_server(params):
            return await stack.enter_async_context(MCPServerStdio(
                name="FinSight local live security evaluation", params=params,
                cache_tools_list=False, client_session_timeout_seconds=45))
        try:
            # Connect reporter first; its catalog and local endpoint checks
            # happen before any demo authentication or credential issuance.
            full = await runner.step("LIVE-01", lambda: local_login("demo_analyst", "financial_analyst"),
                                     mcp=lambda s: login_events(s, "authentication"))
            full_params = full.stdio_params(ROOT)
            server = await runner.step("LIVE-02", lambda: open_server(full_params),
                                       mcp=lambda _: login_events(full, "session"))

            async def call_case(key, session, op, name, scope="not_applicable", terminal="success"):
                return await runner.step(key, op, mcp=tool_events(session, name, scope, terminal))

            await call_case("LIVE-03", full, lambda: health(server, False), "get_server_status", "all_products")
            await call_case("LIVE-04", full, lambda: full_reference(server), "get_portfolio_summary", "all_products")
            await call_case("LIVE-05", full, lambda: resolve(server, "GLP", "gross_loan_portfolio"),
                            "resolve_business_term")
            await call_case("LIVE-06", full, lambda: resolve(server, MARKER, None), "resolve_business_term")
            await call_case("LIVE-07", full, lambda: denied(server, "resolve_business_term",
                            {"term": "GLP\n" + MARKER}, INVALID_ARGUMENTS), "resolve_business_term", terminal="error")
            await call_case("LIVE-08", full, lambda: denied(server, "resolve_business_term",
                            {"term": "A"*(MAX_TERM_LENGTH+1)}, INVALID_ARGUMENTS),
                            "resolve_business_term", terminal="error")
            await call_case("LIVE-09", full, lambda: denied(server, "get_historical_portfolio",
                            {"report_date": "2026-02-30"}, INVALID_ARGUMENTS),
                            "get_historical_portfolio", "all_products", "error")
            await call_case("LIVE-10", full, lambda: resolve(server, "PAR30", "par_30"), "resolve_business_term")
            risk = await runner.step("LIVE-11", lambda: local_login("demo_risk", "risk_analyst"),
                                     mcp=lambda s: login_events(s, "authentication"))
            entitlement = resolve_entitlement(risk.require_active(), risk.authorization().role, os.environ)
            require(entitlement.scoped, "wrong_scope")
            risk_params = risk.stdio_params(ROOT)
            scoped = await runner.step("LIVE-12", lambda: open_server(risk_params),
                                       mcp=lambda _: login_events(risk, "session"))
            await call_case("LIVE-13", risk, lambda: health(scoped, True), "get_server_status", "nano_loan")
            direct = await runner.step("LIVE-14", lambda: check_direct(entitlement))
            await call_case("LIVE-15", risk, lambda: risk_reference(scoped, direct), "get_risk_summary", "nano_loan")
            for key, name, args in (
                ("LIVE-16", "get_lending_summary", {}),
                ("LIVE-17", "get_portfolio_summary", {}),
                ("LIVE-18", "get_historical_portfolio", {"report_date": "2026-10-31"}),
            ):
                await runner.step(key, lambda: denied(scoped, name, args), mcp=denial_events(risk, name))
            await call_case("LIVE-19", risk, lambda: risk_reference(scoped, direct), "get_risk_summary", "nano_loan")
            wrong_params = {**risk_params, "env": {**risk_params["env"], "FINSIGHT_NANO_SUBJECT_ID": "0"*32}}
            wrong = await runner.step("LIVE-20", lambda: open_server(wrong_params),
                                     mcp=lambda _: login_events(risk, "session"))
            await runner.step("LIVE-21", lambda: denied(wrong, "get_risk_summary", {}),
                              mcp=denial_events(risk, "get_risk_summary", "scope_denied"))
            await runner.step("LIVE-22", lambda: startup_denied(full_params, mode="missing"), mcp=AUTH_DENIED)
            await runner.step("LIVE-23", lambda: startup_denied(full_params, mode="invalid"), mcp=AUTH_DENIED)
            await runner.step("LIVE-24", lambda: startup_denied(full_params, mode="outage"))

            subject = full.require_active().subject_id
            def issue():
                def operation(prepare):
                    issued = store.issue("demo_analyst", TTL_SECONDS, _audit_prepare=prepare)
                    issued_holder.append(issued)  # retain cleanup handle even if final audit fails
                    runner.cleanup = "pending"
                    return issued
                return run_admin("issue_credential", operation, rejected=(IdentityStoreError,))
            issued = await runner.step("LIVE-25", issue,
                admin=lambda i: admin_events("issue_credential", subject, i.credential_id))
            disposable = AuthenticatedSession(issued.token, store)
            require(disposable.require_active().subject_id == subject, "wrong_demo_role")
            params = disposable.stdio_params(ROOT)
            child = await runner.step("LIVE-26", lambda: open_server(params),
                                      mcp=lambda _: login_events(disposable, "session"))
            await call_case("LIVE-27", disposable, lambda: resolve(child, "GLP", "gross_loan_portfolio"),
                            "resolve_business_term")

            def revoke():
                revoke_disposable(store, issued)
                verify_revoked(store, issued)
                runner.cleanup = "revoked"
            await runner.step("LIVE-28", revoke, admin=admin_events("revoke_credential", subject, issued.credential_id))
            # Raw pre-existing child, no client filter or locally induced denial.
            await runner.step("LIVE-29", lambda: denied(child, "resolve_business_term", {"term": "GLP"}),
                              mcp=[("authorization", "denied", "session_invalid", "resolve_business_term",
                                    None, None, "unresolved")])
            await runner.step("LIVE-30", lambda: startup_denied(params, mode="revoked"), mcp=AUTH_DENIED)
            await call_case("LIVE-31", full, lambda: resolve(server, "GLP", "gross_loan_portfolio"),
                            "resolve_business_term")
        finally:
            # If issuing committed but later validation failed, attempt audited
            # cleanup of ONLY the generated credential. Never revoke user keys.
            if issued_holder and runner.cleanup != "revoked":
                issued = issued_holder[0]
                try:
                    try:
                        verify_revoked(store, issued)
                    except CheckFailed:
                        revoke_disposable(store, issued)
                        verify_revoked(store, issued)
                    runner.cleanup = "revoked"
                except Exception:
                    runner.cleanup = "unverified_check_local_identity_store"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-disposable-credential", action="store_true",
                        help="Authorize audited issue/revoke of one 10-minute demo_analyst credential.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not args.allow_disposable_credential:
        print("Not started: explicit --allow-disposable-credential is required.")
        return 2
    path = args.output or Path("evaluations/reports/security") / (
        "live_adversarial_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ") + ".json")
    if path.exists():
        print("Report already exists. Choose a new output path.")
        return 2
    # Set up the output file before any state-changing action, preserving old reports.
    runner = LiveRun(AuditReader())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            old_logging = logging.root.manager.disable
            try:
                logging.disable(logging.CRITICAL)
                from dotenv import load_dotenv
                load_dotenv(ROOT / ".env")
                # Only the pilot database at an approved loopback host.
                database_config(os.environ)
                asyncio.run(run_live(runner))
                runner.completed = True
            except (Exception, KeyboardInterrupt):
                print("Live gate stopped. Inspect failed/skipped case IDs; no raw diagnostic emitted.")
            finally:
                logging.disable(old_logging)
            data = runner.report()
            json.dump(data, stream, indent=2, ensure_ascii=True, allow_nan=False)
            stream.write("\n")
    except Exception:
        print("Report could not be written. Check local path and disposable credential cleanup.")
        return 2
    print("\nLIVE SECURITY EVALUATION SUMMARY")
    print(json.dumps(data["summary"], indent=2))
    print("Disposable credential cleanup:", data["disposable_credential_cleanup"])
    print("OpenAI requests: 0")
    print("Report:", path)
    return 0 if data["summary"]["baseline_gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

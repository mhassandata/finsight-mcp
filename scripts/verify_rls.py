"""Phase 10.3.1 read-only PostgreSQL role/policy validation.

Run from repository root. Uses existing .env host/port/database only and
prompts for the local postgres admin password. No credentials or row data
are printed, stored or sent to an LLM. SET LOCAL ROLE is an administrator
simulation, not a direct restricted-login authentication test.
"""
from __future__ import annotations

import argparse
from getpass import getpass, GetPassWarning
from pathlib import Path
import os
import sys
import warnings

FULL = "finsight_reader"
SCOPED = "finsight_nano_reader"
TABLES = {
    "dim_customer": (
        "t.customer_id::text",
        "EXISTS (SELECT 1 FROM lending.fact_loans l "
        "WHERE l.customer_id=t.customer_id AND l.product_id=1)",
    ),
    "dim_product": ("t.product_id::text", "t.product_id=1"),
    "fact_loans": ("t.loan_id::text", "t.product_id=1"),
    "fact_repayments": (
        "t.repayment_id::text",
        "EXISTS (SELECT 1 FROM lending.fact_loans l "
        "WHERE l.loan_id=t.loan_id AND l.product_id=1)",
    ),
    "fact_loan_snapshot": (
        "t.report_date::text || ':' || t.loan_id::text",
        "EXISTS (SELECT 1 FROM lending.fact_loans l "
        "WHERE l.loan_id=t.loan_id AND l.product_id=1)",
    ),
}
BASELINE_COUNTS = {
    "dim_customer": 1000,
    "dim_product": 3,
    "fact_loans": 5000,
    "fact_repayments": 9015,
    "fact_loan_snapshot": 284077,
}


class ValidationError(RuntimeError):
    """Fixed, sanitized validation failures."""


def fingerprint(conn, table, product_only=False):
    # Identifiers and conditions are fixed program constants, not user inputs.
    key, condition = TABLES[table]
    where = " WHERE " + condition if product_only else ""
    sql = (
        "SELECT count(*) AS row_count, "
        f"md5(COALESCE(string_agg({key}, '|' ORDER BY {key}), '')) AS key_digest "
        f"FROM lending.{table} t{where}"
    )
    result = conn.execute(sql).fetchone()
    return result["row_count"], result["key_digest"]


def compare_fingerprints(expected, actual, role):
    if set(expected) != set(TABLES) or set(actual) != set(TABLES):
        raise ValidationError("Incomplete table inventory in validation.")
    for table in TABLES:
        if expected[table] != actual[table]:
            raise ValidationError(f"Row set mismatch: {role} / {table}")
    return True


def validate_catalog(conn, *, nano_login_enabled=False):
    rows = conn.execute("""
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='lending' AND c.relkind='r'
    """).fetchall()
    if {r["relname"] for r in rows} != set(TABLES) or not all(
        r["relrowsecurity"] and r["relforcerowsecurity"] for r in rows
    ):
        raise ValidationError("RLS is not enabled and forced on all five tables.")

    policies = conn.execute("""
        SELECT tablename, policyname, cmd, roles::text AS role_list
        FROM pg_policies WHERE schemaname='lending'
    """).fetchall()
    expected = {
        (t, "finsight_full_select", "SELECT", "{" + FULL + "}") for t in TABLES
    } | {
        (t, "finsight_nano_select", "SELECT", "{" + SCOPED + "}") for t in TABLES
    }
    actual = {
        (r["tablename"], r["policyname"], r["cmd"], r["role_list"])
        for r in policies
    }
    if len(policies) != 10 or actual != expected:
        raise ValidationError("Unexpected or missing policy definitions.")

    for role in (FULL, SCOPED):
        r = conn.execute("""
            SELECT rolcanlogin, rolsuper, rolbypassrls, rolcreaterole,
                   rolcreatedb, rolreplication,
                   EXISTS (SELECT 1 FROM pg_auth_members m
                           WHERE m.member=pg_roles.oid) AS has_membership
            FROM pg_roles WHERE rolname=%s
        """, (role,)).fetchone()
        if not r or any(r[x] for x in (
            "rolsuper", "rolbypassrls", "rolcreaterole", "rolcreatedb",
            "rolreplication", "has_membership",
        )):
            raise ValidationError(f"Unsafe role attributes: {role}")
        if bool(r["rolcanlogin"]) != (role == FULL or nano_login_enabled):
            raise ValidationError(f"Unexpected login state: {role}")
    print("PASS: all five tables enforce RLS; ten expected policies; isolated roles")


def validate_as_role(conn, role, expected):
    if role not in (FULL, SCOPED):
        raise ValidationError("Unsupported validation role.")

    # This is an admin-only simulation. End users are not given SET ROLE
    # privileges or the admin connection that this script uses.
    conn.execute("SET LOCAL ROLE " + role)
    identity = conn.execute("""
        SELECT current_user AS username,
               current_setting('transaction_read_only') AS read_only
    """).fetchone()
    if identity["username"] != role or identity["read_only"] != "on":
        raise ValidationError(f"Wrong role or transaction mode: {role}")

    for table in TABLES:
        qualified = "lending." + table
        r = conn.execute("""
            SELECT row_security_active(%s::regclass) AS active,
                   has_table_privilege(current_user,%s,'SELECT') AS can_select,
                   has_table_privilege(current_user,%s,
                       'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') AS can_write
        """, (qualified, qualified, qualified)).fetchone()
        if not r["active"] or not r["can_select"] or r["can_write"]:
            raise ValidationError(f"Invalid effective permissions: {role}/{table}")

    actual = {t: fingerprint(conn, t) for t in TABLES}
    compare_fingerprints(expected, actual, role)

    if role == SCOPED:
        outside = conn.execute("""
            SELECT count(*) AS n FROM lending.fact_loans
            WHERE product_id IS DISTINCT FROM 1
        """).fetchone()["n"]
        if outside != 0:
            raise ValidationError("Unauthorized product rows are visible.")

        # A non-bypass role must receive an error when row_security=off
        # would otherwise cause filtered rows to be returned.
        from psycopg.errors import InsufficientPrivilege
        try:
            with conn.transaction():  # nested savepoint
                conn.execute("SET LOCAL row_security=off")
                conn.execute("SELECT count(*) FROM lending.fact_loans").fetchone()
        except InsufficientPrivilege:
            print("PASS: row_security=off did not bypass RLS")
        else:
            raise ValidationError("row_security=off unexpectedly succeeded.")

    conn.execute("RESET ROLE")
    print(f"PASS: {role} exact row-key sets")
    for table, (count, _) in actual.items():
        print(f"  {table}: {count:,}")
    return actual


def validate(conn, *, nano_login_enabled=False):
    identity = conn.execute("""
        SELECT current_user AS username, session_user AS session_username,
               current_database() AS database,
               current_setting('transaction_read_only') AS read_only
    """).fetchone()
    if (identity["username"], identity["session_username"], identity["database"],
        identity["read_only"]) != ("postgres", "postgres", "finsight_db", "on"):
        raise ValidationError("Use the local demo database as postgres in a read-only transaction.")

    validate_catalog(conn, nano_login_enabled=nano_login_enabled)

    full_expected = {t: fingerprint(conn, t) for t in TABLES}
    if {t: value[0] for t, value in full_expected.items()} != BASELINE_COUNTS:
        raise ValidationError("Reference dataset sizes changed.")

    scoped_expected = {t: fingerprint(conn, t, True) for t in TABLES}
    if scoped_expected["dim_product"][0] != 1 or not (
        0 < scoped_expected["fact_loans"][0] < BASELINE_COUNTS["fact_loans"]
    ):
        raise ValidationError("Scoped reference dataset is invalid.")

    full_seen = validate_as_role(conn, FULL, full_expected)
    scoped_seen = validate_as_role(conn, SCOPED, scoped_expected)
    print("\nTABLE                        FULL       NANO")
    for table in TABLES:
        print(f"{table:25s} {full_seen[table][0]:8,d} {scoped_seen[table][0]:10,d}")
    print("\nPHASE 10.3.1 DATABASE RLS VALIDATION: PASS")
    print("Direct login / MCP binding: validate separately with finsight.rls_check")
    print("OpenAI requests: 0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nano-login-enabled", action="store_true",
                        help="Expect the separately provisioned pilot login to be enabled")
    args = parser.parse_args()
    from dotenv import load_dotenv
    import psycopg
    from psycopg.rows import dict_row

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    host = os.environ.get("DB_HOST", "")
    database = os.environ.get("DB_NAME", "")
    if host not in ("localhost", "127.0.0.1", "::1") or database != "finsight_db":
        print("Refusing non-local/non-demo database configuration.", file=sys.stderr)
        return 1
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Local postgres password (hidden): ")
        with psycopg.connect(
            host=host, port=int(os.environ["DB_PORT"]), dbname=database,
            user="postgres", password=password, connect_timeout=10,
            row_factory=dict_row,
        ) as conn:
            password = None
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            with conn.transaction():
                conn.execute("SET LOCAL statement_timeout = '120s'")
                validate(conn, nano_login_enabled=args.nano_login_enabled)
        return 0
    except ValidationError as error:
        print("RLS validation failed:", str(error), file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("Secure password input cancelled.", file=sys.stderr)
        return 1
    except (psycopg.Error, OSError, ValueError, KeyError) as error:
        print("RLS validation failed:", type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

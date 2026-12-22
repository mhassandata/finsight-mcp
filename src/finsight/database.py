"""PostgreSQL RLS-aware connection selection for authenticated FinSight tools."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

from finsight.data_entitlement import (
    database_credentials, resolve_entitlement, DataEntitlement,
)
from finsight.rbac import AuthorizationError, DENIED
from finsight.security_session import server_database_identity

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

TABLES = (
    "dim_customer", "dim_product", "fact_loans",
    "fact_repayments", "fact_loan_snapshot",
)


def current_entitlement():
    principal, role = server_database_identity()
    return resolve_entitlement(principal, role, os.environ)


def current_data_scope():
    return current_entitlement().metadata()


def connect_entitlement(entitlement: DataEntitlement):
    """Internal trusted-host helper. Never use untrusted tool arguments here."""
    host = os.environ.get("DB_HOST")
    database = os.environ.get("DB_NAME")
    if host not in ("localhost", "127.0.0.1", "::1") or database != "finsight_db":
        raise AuthorizationError(DENIED)
    username, password = database_credentials(entitlement, os.environ)

    # Catalog checks run in autocommit; callers receive an idle connection
    # so they can still choose REPEATABLE READ before their first query.
    conn = psycopg.connect(
        host=host, port=int(os.environ["DB_PORT"]), dbname=database,
        user=username, password=password, connect_timeout=10,
        row_factory=dict_row, autocommit=True,
    )
    try:
        row = conn.execute("""
            SELECT current_user AS username, session_user AS session_username,
                   current_database() AS database,
                   current_setting('default_transaction_read_only') = 'on' AS read_only,
                   current_setting('row_security') = 'on' AS row_security,
                   NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR
                        r.rolcreatedb OR r.rolreplication) AS safe_role,
                   NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)
                       AS no_memberships,
                   (SELECT count(*) FROM pg_class c
                     JOIN pg_namespace n ON n.oid=c.relnamespace
                     WHERE n.nspname='lending' AND c.relkind='r'
                       AND c.relname::text=ANY(%s::text[])
                       AND c.relrowsecurity AND c.relforcerowsecurity
                       AND row_security_active(c.oid::regclass)
                       AND has_table_privilege(current_user,c.oid,'SELECT')
                       AND NOT has_table_privilege(current_user,c.oid,
                           'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))=5
                       AS all_tables_protected
            FROM pg_roles r WHERE r.rolname=current_user
        """, (list(TABLES),)).fetchone()
        if not row or any(row.get(k) is not True for k in (
            "read_only", "row_security", "safe_role", "no_memberships",
            "all_tables_protected",
        )) or (row["username"], row["session_username"], row["database"]) != (
            username, username, "finsight_db",
        ):
            raise AuthorizationError(DENIED)
        if entitlement.scoped:
            scope = conn.execute("""
                SELECT (SELECT array_agg(product_id ORDER BY product_id)
                        FROM lending.dim_product) AS product_ids,
                       (SELECT count(*) FROM lending.fact_loans
                        WHERE product_id IS DISTINCT FROM 1) AS outside_rows,
                       (SELECT count(*) FROM lending.fact_loans) AS visible_loans,
                       EXISTS (SELECT 1 FROM lending.fact_repayments t
                               WHERE NOT EXISTS (SELECT 1 FROM lending.fact_loans l
                                                 WHERE l.loan_id=t.loan_id)) AS outside_repayments,
                       EXISTS (SELECT 1 FROM lending.fact_loan_snapshot t
                               WHERE NOT EXISTS (SELECT 1 FROM lending.fact_loans l
                                                 WHERE l.loan_id=t.loan_id)) AS outside_snapshots,
                       EXISTS (SELECT 1 FROM lending.dim_customer t
                               WHERE NOT EXISTS (SELECT 1 FROM lending.fact_loans l
                                                 WHERE l.customer_id=t.customer_id)) AS outside_customers
            """).fetchone()
            if (scope["product_ids"] != [1] or scope["outside_rows"] != 0
                    or scope["visible_loans"] <= 0
                    or any(scope[k] for k in ("outside_repayments",
                                             "outside_snapshots", "outside_customers"))):
                raise AuthorizationError(DENIED)

        conn.autocommit = False
        conn.read_only = True
        return conn
    except BaseException:
        conn.close()
        raise


def get_connection():
    return connect_entitlement(current_entitlement())


def test_connection():
    with get_connection() as conn:
        row = conn.execute("""
            SELECT current_database() AS database, current_user AS username,
                   current_setting('transaction_read_only') AS read_only,
                   COUNT(*) AS total_loans FROM lending.fact_loans
        """).fetchone()
        print("Database connected successfully!")
        print(row)


if __name__ == "__main__":
    test_connection()

"""Mock connection gate tests (real database checked separately by rls_check)."""
from unittest import TestCase
from unittest.mock import Mock, patch

from finsight import database
from finsight.data_entitlement import DataEntitlement, NANO_DB, FULL_DB
from finsight.rbac import AuthorizationError

ENV = {"DB_HOST":"localhost", "DB_PORT":"5432", "DB_NAME":"finsight_db",
       "DB_USER":FULL_DB, "DB_PASSWORD":"full-test-only",
       "DB_NANO_PASSWORD":"nano-test-only"}

def role_row(role):
    return {"username":role, "session_username":role, "database":"finsight_db",
            "read_only":True, "row_security":True, "safe_role":True,
            "no_memberships":True, "all_tables_protected":True}

def safe_scope():
    return {"product_ids":[1], "outside_rows":0, "visible_loans":1666,
            "outside_repayments":False, "outside_snapshots":False,
            "outside_customers":False}

class TestDatabaseScope(TestCase):
    def connect(self, entitlement, rows):
        conn=Mock()
        conn.execute.side_effect=[Mock(fetchone=Mock(return_value=r)) for r in rows]
        return conn, patch.object(database.psycopg, "connect", return_value=conn)

    def test_full_connection_uses_full_login(self):
        ent=DataEntitlement(FULL_DB,False)
        conn,p=self.connect(ent,[role_row(FULL_DB)])
        with patch.dict(database.os.environ,ENV,clear=True), p as connect:
            self.assertIs(database.connect_entitlement(ent),conn)
        self.assertEqual(connect.call_args.kwargs["user"],FULL_DB)
        self.assertEqual(connect.call_args.kwargs["password"],"full-test-only")
        self.assertFalse(conn.autocommit)
        self.assertTrue(conn.read_only)

    def test_nano_connection_only_uses_nano_password(self):
        ent=DataEntitlement(NANO_DB,True)
        conn,p=self.connect(ent,[role_row(NANO_DB),safe_scope()])
        with patch.dict(database.os.environ,ENV,clear=True), p as connect:
            self.assertIs(database.connect_entitlement(ent),conn)
        self.assertEqual(connect.call_args.kwargs["user"],NANO_DB)
        self.assertEqual(connect.call_args.kwargs["password"],"nano-test-only")
        self.assertFalse(conn.autocommit)

    def test_wrong_actual_login_closes_and_denies(self):
        ent=DataEntitlement(NANO_DB,True)
        conn,p=self.connect(ent,[role_row(FULL_DB)])
        with patch.dict(database.os.environ,ENV,clear=True), p:
            with self.assertRaises(AuthorizationError):
                database.connect_entitlement(ent)
        conn.close.assert_called_once()

    def test_rls_inactive_closes_and_denies(self):
        ent=DataEntitlement(FULL_DB,False)
        row={**role_row(FULL_DB),"all_tables_protected":False}
        conn,p=self.connect(ent,[row])
        with patch.dict(database.os.environ,ENV,clear=True), p:
            with self.assertRaises(AuthorizationError):
                database.connect_entitlement(ent)
        conn.close.assert_called_once()

    def test_outside_scope_closes_and_denies(self):
        ent=DataEntitlement(NANO_DB,True)
        for key,val in (("outside_rows",1),("outside_snapshots",True),
                        ("outside_repayments",True),("outside_customers",True),
                        ("product_ids",[1,2])):
            with self.subTest(key=key):
                conn,p=self.connect(ent,[role_row(NANO_DB),{**safe_scope(),key:val}])
                with patch.dict(database.os.environ,ENV,clear=True), p:
                    with self.assertRaises(AuthorizationError):
                        database.connect_entitlement(ent)
                conn.close.assert_called_once()

    def test_missing_scoped_password_never_opens_connection(self):
        ent=DataEntitlement(NANO_DB,True)
        env={k:v for k,v in ENV.items() if k!="DB_NANO_PASSWORD"}
        with patch.dict(database.os.environ,env,clear=True), patch.object(database.psycopg,"connect") as connect:
            with self.assertRaises(AuthorizationError):
                database.connect_entitlement(ent)
        connect.assert_not_called()

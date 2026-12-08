from finsight.database import get_connection


def test_database_connection():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 AS result")
            assert cursor.fetchone()["result"] == 1


def test_database_identity():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT
                    current_database() AS db,
                    current_user AS username
            """)
            result = cursor.fetchone()

            assert result["db"] == "finsight_db"
            assert result["username"] == "finsight_reader"


def test_read_only_access():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            result = cursor.fetchone()

            assert result["transaction_read_only"] == "on"


def test_table_permissions():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT
                    tablename,
                    has_table_privilege(
                        current_user,
                        'lending.' || tablename,
                        'SELECT'
                    ) AS can_select,
                    has_table_privilege(
                        current_user,
                        'lending.' || tablename,
                        'INSERT'
                    ) AS can_insert,
                    has_table_privilege(
                        current_user,
                        'lending.' || tablename,
                        'UPDATE'
                    ) AS can_update,
                    has_table_privilege(
                        current_user,
                        'lending.' || tablename,
                        'DELETE'
                    ) AS can_delete
                FROM pg_tables
                WHERE schemaname = 'lending'
            """)

            results = cursor.fetchall()

            assert len(results) == 5

            for row in results:
                assert row["can_select"] is True
                assert row["can_insert"] is False
                assert row["can_update"] is False
                assert row["can_delete"] is False
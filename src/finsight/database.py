import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def get_connection():
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=10,
        row_factory=dict_row
    )


def test_connection():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT
                    current_database() AS database,
                    current_user AS username,
                    current_setting(
                        'transaction_read_only'
                    ) AS read_only,
                    COUNT(*) AS total_loans
                FROM lending.fact_loans;
            """)

            print("Database connected successfully!")
            print(cursor.fetchone())


if __name__ == "__main__":
    test_connection()
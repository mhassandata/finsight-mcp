BEGIN;

CREATE TEMP TABLE historical_snapshot
ON COMMIT DROP
AS

WITH daily_repayments AS (

    SELECT
        loan_id,
        repayment_datetime::date AS payment_date,
        SUM(principal_collection) AS principal_paid,
        SUM(fee_collection) AS fee_paid

    FROM lending.fact_repayments

    WHERE repayment_datetime < DATE '2026-12-01'

    GROUP BY 1, 2
),

loan_calendar AS (

    SELECT
        l.loan_id,
        l.loan_datetime::date AS issued_date,
        l.due_date,
        l.disbursement_amount,
        l.applied_fee,
        d.day::date AS report_date

    FROM lending.fact_loans l

    CROSS JOIN LATERAL GENERATE_SERIES(
        l.loan_datetime::date::timestamp,
        TIMESTAMP '2026-11-30',
        INTERVAL '1 day'
    ) AS d(day)
),

running_balances AS (

    SELECT
        c.*,

        disbursement_amount -
        SUM(COALESCE(r.principal_paid, 0))
            OVER (
                PARTITION BY c.loan_id
                ORDER BY c.report_date
                ROWS BETWEEN UNBOUNDED PRECEDING
                AND CURRENT ROW
            ) AS outstanding_principal,

        applied_fee -
        SUM(COALESCE(r.fee_paid, 0))
            OVER (
                PARTITION BY c.loan_id
                ORDER BY c.report_date
                ROWS BETWEEN UNBOUNDED PRECEDING
                AND CURRENT ROW
            ) AS outstanding_fee

    FROM loan_calendar c

    LEFT JOIN daily_repayments r
        ON c.loan_id = r.loan_id
        AND c.report_date = r.payment_date
),

loan_lifecycle AS (

    SELECT
        *,

        MIN(report_date) FILTER (
            WHERE outstanding_principal = 0
            AND outstanding_fee = 0
        ) OVER (
            PARTITION BY loan_id
            ORDER BY report_date
            ROWS BETWEEN UNBOUNDED PRECEDING
            AND CURRENT ROW
        ) AS close_date

    FROM running_balances
)

SELECT
    report_date,
    loan_id,

    CASE
        WHEN close_date IS NOT NULL THEN 'closed'
        ELSE 'open'
    END AS loan_status,

    outstanding_principal,
    outstanding_fee,

    CASE
        WHEN close_date IS NOT NULL THEN 0
        ELSE GREATEST(0, report_date - due_date)
    END AS days_past_due,

    COALESCE(close_date, report_date)
        - issued_date AS portfolio_days

FROM loan_lifecycle

WHERE report_date >= DATE '2026-09-01';


-- Validate reconstructed snapshots against
-- the existing November reference dataset.

DO $$
BEGIN

    IF NOT EXISTS (
        SELECT 1
        FROM historical_snapshot
        WHERE report_date = DATE '2026-11-30'
    ) THEN

        RAISE EXCEPTION
            'Historical reconstruction returned no reference data.';

    END IF;

    IF EXISTS (

        SELECT 1

        FROM (
            SELECT *
            FROM lending.fact_loan_snapshot
            WHERE report_date BETWEEN
                DATE '2026-09-01' AND DATE '2026-11-30'
        ) actual

        FULL JOIN historical_snapshot expected
            ON actual.loan_id = expected.loan_id
            AND actual.report_date = expected.report_date

        WHERE
            (
                actual.loan_id IS NULL
                AND expected.report_date >= DATE '2026-11-01'
            )

            OR

            (
                actual.loan_id IS NOT NULL
                AND (
                    expected.loan_id IS NULL
                    OR ROW(
                        actual.loan_status,
                        actual.outstanding_principal,
                        actual.outstanding_fee,
                        actual.days_past_due,
                        actual.portfolio_days
                    ) IS DISTINCT FROM ROW(
                        expected.loan_status,
                        expected.outstanding_principal,
                        expected.outstanding_fee,
                        expected.days_past_due,
                        expected.portfolio_days
                    )
                )
            )

    ) THEN

        RAISE EXCEPTION
            'Snapshot validation failed. Backfill cancelled.';

    END IF;

END $$;


-- Insert missing historical records only.

INSERT INTO lending.fact_loan_snapshot (
    report_date,
    loan_id,
    loan_status,
    outstanding_principal,
    outstanding_fee,
    days_past_due,
    portfolio_days
)

SELECT
    report_date,
    loan_id,
    loan_status,
    outstanding_principal,
    outstanding_fee,
    days_past_due,
    portfolio_days

FROM historical_snapshot

WHERE report_date < DATE '2026-11-01'

ON CONFLICT (report_date, loan_id)
DO NOTHING;


COMMIT;
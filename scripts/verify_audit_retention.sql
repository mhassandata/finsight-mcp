-- Independent local administrator readback; no migration or data changes.
-- Uses the same initial 90/365 day pilot policy; this query only checks
-- counts and ages, not the application's successful-lifecycle classification.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL ROLE finsight_audit_reporter;

WITH ids AS (
    SELECT 'mcp'::text AS ledger, 90 AS retention_days, correlation_id,
           count(*) AS event_count, min(recorded_at) AS first_event,
           max(recorded_at) AS last_event,
           count(*) FILTER (WHERE recorded_at < transaction_timestamp()-interval '90 days') AS older_events
    FROM governance.audit_events GROUP BY correlation_id
    UNION ALL
    SELECT 'administrative', 365, correlation_id,
           count(*), min(recorded_at), max(recorded_at),
           count(*) FILTER (WHERE recorded_at < transaction_timestamp()-interval '365 days')
    FROM governance.admin_audit_events GROUP BY correlation_id
), ledgers(ledger, retention_days) AS (VALUES ('mcp',90),('administrative',365))
SELECT l.ledger, l.retention_days,
       transaction_timestamp() AT TIME ZONE 'UTC' AS snapshot_reference_utc,
       coalesce(sum(i.event_count),0) AS total_events,
       count(i.correlation_id) AS total_correlations,
       coalesce(sum(i.older_events),0) AS individual_events_older_than_cutoff,
       count(i.correlation_id) FILTER
           (WHERE i.last_event < transaction_timestamp()-make_interval(days => l.retention_days))
           AS whole_correlations_older_than_cutoff
FROM ledgers l LEFT JOIN ids i ON i.ledger=l.ledger
GROUP BY l.ledger,l.retention_days ORDER BY l.ledger;
COMMIT;

-- The last day with a capability, for the subjects whose data all ends before a day.
-- A subject with data on that day, or later, has no row: a gap is not the end of its data.
-- $1 text: domain.
-- $2 text: subject kind.
-- $3 text: subject key, or NULL for every subject.
-- $4 date: day consulted.
-- $5 timestamp with time zone: instant used to judge staleness, normally now.
-- $6 text: capability.
-- Same conditions as contracts/data-coverage/v1/capabilities.sql.
SELECT record.subject_key, max(record.valid_to) - 1 AS day
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
WHERE record.domain = $1
  AND record.subject_kind = $2
  AND (record.subject_key = $3 OR $3 IS NULL)
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $5 OR policy.accepts_stale)
  AND policy.capability = $6
GROUP BY record.subject_key
HAVING bool_and(record.valid_to IS NOT NULL AND record.valid_to <= $4)

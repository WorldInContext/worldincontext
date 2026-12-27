-- Codes of the datasets that grant a capability on a subject, for a domain and a day.
-- $1 text: domain.
-- $2 text: subject kind.
-- $3 text: subject key.
-- $4 date: day consulted.
-- $5 timestamp with time zone: instant used to judge staleness, normally now.
-- $6 text: capability.
-- Same conditions as contracts/data-coverage/v1/capabilities.sql, but it tells the datasets
-- apart: one published dataset must not reveal the figures of another that is not.
SELECT DISTINCT dataset.code
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
JOIN django_data_coverage_dataset AS dataset ON dataset.id = record.dataset_id
WHERE record.domain = $1
  AND record.subject_kind = $2
  AND record.subject_key = $3
  AND (record.valid_from IS NULL OR record.valid_from <= $4)
  AND (record.valid_to IS NULL OR record.valid_to > $4)
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $5 OR policy.accepts_stale)
  AND policy.capability = $6

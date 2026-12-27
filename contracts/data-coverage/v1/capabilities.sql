-- Data coverage SQL contract, version 1: what can be opened in a domain on a day.
-- Same parameters and same visibility as status.sql.
-- One row per subject and capability. What has no row is refused, in the API as on screen.
SELECT DISTINCT
    record.subject_key,
    policy.capability
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
WHERE record.domain = $1
  AND record.subject_kind = $2
  AND (record.subject_key = $3 OR $3 IS NULL)
  AND (record.valid_from IS NULL OR record.valid_from <= $4)
  AND (record.valid_to IS NULL OR record.valid_to > $4)
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $5 OR policy.accepts_stale)
ORDER BY record.subject_key, policy.capability

-- The periods when at least one territory of a perspective has a capability, for a cursor of time.
-- Same parameters and rules as contracts/data-coverage/v1/capabilities.sql, for every day.
-- $1 text: domain.
-- $2 text: kind of subject that a territory is.
-- $3 text: capability.
-- $4 timestamp: instant used to judge staleness.
-- $5 text: key of the perspective.
SELECT DISTINCT record.valid_from, record.valid_to
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
WHERE record.domain = $1
  AND record.subject_kind = $2
  AND policy.capability = $3
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $4 OR policy.accepts_stale)
  AND EXISTS (
    SELECT FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE perspective.key = $5
      AND shape.known_to IS NULL
      AND shape.territory_id::text = record.subject_key
  )

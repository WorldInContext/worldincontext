-- What each territory of a map opens on a day besides its indicators, such as its government.
-- $1 text: kind of subject that a territory is.
-- $2 date: day consulted.
-- $3 timestamp with time zone: instant used to judge staleness, normally now.
-- $4 text: capability.
-- $5 text: key of the perspective.
-- Same conditions as contracts/data-coverage/v1/capabilities.sql, for every domain that is not the
-- code of an indicator: openings.sql gives those, if they are published. Only the
-- territories drawn that day: other places can have data too.
SELECT DISTINCT record.subject_key, record.domain
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
WHERE record.subject_kind = $1
  AND (record.valid_from IS NULL OR record.valid_from <= $2)
  AND (record.valid_to IS NULL OR record.valid_to > $2)
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $3 OR policy.accepts_stale)
  AND policy.capability = $4
  AND NOT EXISTS (
    SELECT FROM django_indicators_indicatordefinition AS indicator
    WHERE indicator.code = record.domain
  )
  AND record.subject_key IN (
    SELECT shape.territory_id::text
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE perspective.key = $5
      AND shape.known_to IS NULL
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $2)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $2)
  )

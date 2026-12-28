-- What each territory opens on a day besides its indicators, such as its government.
-- $1 text: kind of subject that a territory is.
-- $2 date: day consulted.
-- $3 timestamp with time zone: instant used to judge staleness, normally now.
-- $4 text: capability.
-- Same conditions as contracts/data-coverage/v1/capabilities.sql, for every domain that is not the
-- code of an indicator: openings.sql gives those, if they are published. Other places than those
-- of the map can have data too: ask for the rows of the territories drawn.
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

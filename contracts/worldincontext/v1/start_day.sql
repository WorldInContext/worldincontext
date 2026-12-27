-- The day to show first: the most recent one with a capability on most territories.
-- "Most" is more than half of the best day: a source that is ahead of the others, for one
-- country, does not hide the rest of the world. Only days when some data starts are compared.
-- No row if there is none. Same conditions as profile_periods.sql.
-- $1 text: domain.
-- $2 text: kind of subject that a territory is.
-- $3 text: capability.
-- $4 timestamp: now, to judge staleness and leave out the future.
-- $5 text: key of the perspective.
WITH opening AS (
    SELECT DISTINCT record.subject_key, record.valid_from, record.valid_to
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
),
shown AS (
    SELECT shape.territory_id::text AS subject_key, shape.valid_from_earliest, shape.valid_to_latest
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE perspective.key = $5
      AND shape.known_to IS NULL
),
counted AS (
    SELECT start.day, count(DISTINCT opening.subject_key) AS territories
    FROM (SELECT DISTINCT valid_from AS day FROM opening) AS start
    JOIN opening
      ON (opening.valid_from IS NULL OR opening.valid_from <= start.day)
     AND (opening.valid_to IS NULL OR opening.valid_to > start.day)
    JOIN shown
      ON shown.subject_key = opening.subject_key
     AND (shown.valid_from_earliest IS NULL OR shown.valid_from_earliest <= start.day)
     AND (shown.valid_to_latest IS NULL OR shown.valid_to_latest > start.day)
    WHERE start.day <= ($4 AT TIME ZONE 'UTC')::date
    GROUP BY start.day
)
SELECT max(day) AS day
FROM counted
WHERE territories * 2 > (SELECT max(territories) FROM counted)
HAVING max(day) IS NOT NULL

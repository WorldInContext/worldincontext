-- The periods when at least one territory of a perspective has a capability, for a cursor of time.
-- Data on a territory before it appears on the map, or after it is gone, cannot be opened.
-- Same parameters and rules as contracts/data-coverage/v1/capabilities.sql, for every day.
-- $1 text: domain.
-- $2 text: kind of subject that a territory is.
-- $3 text: capability.
-- $4 timestamp: instant used to judge staleness.
-- $5 text: key of the perspective.
--
-- "OFFSET 0" has the data read territory by territory, with its index: a domain can have figures
-- for thousands of places that this perspective does not show.
WITH shown AS MATERIALIZED (
    -- When each territory is on the map.
    SELECT
        shape.territory_id::text AS subject_key,
        range_agg(daterange(shape.valid_from_earliest, shape.valid_to_latest)) AS days
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE perspective.key = $5
      AND shape.known_to IS NULL
    GROUP BY shape.territory_id
)
SELECT DISTINCT lower(period.days) AS valid_from, upper(period.days) AS valid_to
FROM shown
CROSS JOIN LATERAL (
    SELECT record.valid_from, record.valid_to
    FROM django_data_coverage_coveragerecord AS record
    JOIN django_data_coverage_coveragepolicy AS policy
      ON policy.domain = record.domain
     AND (policy.granularity = '' OR policy.granularity = record.granularity)
    WHERE record.domain = $1
      AND record.subject_kind = $2
      AND record.subject_key = shown.subject_key
      AND policy.capability = $3
      AND record.audience = ''
      AND record.stage = 'published'
      AND (record.is_complete OR policy.accepts_partial)
      AND (record.expires_at IS NULL OR record.expires_at > $4 OR policy.accepts_stale)
    OFFSET 0
) AS opening
-- A period can begin long before the territory is on the map: only the days of both count.
CROSS JOIN LATERAL unnest(
    shown.days * datemultirange(daterange(opening.valid_from, opening.valid_to))
) AS period (days)

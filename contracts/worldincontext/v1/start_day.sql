-- The day to show first: the most recent one with a capability on most territories.
-- "Most" is more than half of the best day: a source that is ahead of the others, for one
-- country, does not hide the rest of the world. Only days when a figure starts, for a territory of
-- the perspective, are compared: the coverage has one period for all those that follow each other.
-- No row if there is none. Same conditions as profile_periods.sql.
-- $1 text: domain, which is the code of an indicator.
-- $2 text: kind of subject that a territory is.
-- $3 text: capability.
-- $4 timestamp: now, to judge staleness and leave out the future.
-- $5 text: key of the perspective.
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
),
opening AS MATERIALIZED (
    SELECT shown.subject_key, shown.days, opening.valid_from, opening.valid_to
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
    WHERE shown.days && daterange(opening.valid_from, opening.valid_to)
),
-- Years that follow each other are one period: far fewer rows to compare with each day.
known AS (
    SELECT subject_key, days * range_agg(daterange(valid_from, valid_to)) AS days
    FROM opening
    GROUP BY subject_key, days
),
started AS MATERIALIZED (
    SELECT DISTINCT observation.valid_from_latest AS day
    FROM (SELECT DISTINCT subject_key FROM opening) AS one
    JOIN django_indicators_subject AS subject
      ON subject.kind = $2 AND subject.key = one.subject_key
    JOIN django_indicators_indicatordefinition AS indicator ON indicator.code = $1
    JOIN django_indicators_series AS series
      ON series.indicator_id = indicator.id AND series.subject_id = subject.id
    CROSS JOIN LATERAL (
        SELECT figure.valid_from_latest
        FROM django_indicators_observation AS figure
        WHERE figure.series_id = series.id
          AND figure.known_to IS NULL
          AND figure.valid_from_latest <= ($4 AT TIME ZONE 'UTC')::date
        OFFSET 0
    ) AS observation
),
counted AS (
    SELECT started.day, count(*) AS territories
    FROM started
    JOIN known ON known.days @> started.day
    GROUP BY started.day
)
SELECT max(day) AS day
FROM counted
WHERE territories * 2 > (SELECT max(territories) FROM counted)
HAVING max(day) IS NOT NULL

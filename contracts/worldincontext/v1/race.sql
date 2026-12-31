-- One figure a year for each subject, to rank them: the one that a map shows on 1 July.
-- $1 text: indicator code.
-- $2 text: subject kind.
-- $3 timestamp with time zone: instant used to judge staleness, normally now. No later year.
-- $4 text: capability needed to see the figures.
--
-- Same rules as figures.sql when it is asked for a map: the totals in the unit of the indicator,
-- from sources published for that day, the reference first, and a figure given for a single day
-- stands for one year at most. But a figure never stands for the years after the last one, one
-- without a value leaves its place to that of the next source, and an indicator that does not keep
-- its last figure has no race: one day says nothing of a year of epidemic.
--
-- "NOT MATERIALIZED" and "OFFSET 0" have the data read subject by subject, among the figures of
-- all the cities.
WITH opening AS NOT MATERIALIZED (
    SELECT
        record.dataset_id,
        record.subject_key,
        range_agg(daterange(record.valid_from, record.valid_to)) AS days
    FROM django_data_coverage_coveragerecord AS record
    JOIN django_data_coverage_coveragepolicy AS policy
      ON policy.domain = record.domain
     AND (policy.granularity = '' OR policy.granularity = record.granularity)
    WHERE record.domain = $1
      AND record.subject_kind = $2
      AND record.audience = ''
      AND record.stage = 'published'
      AND (record.is_complete OR policy.accepts_partial)
      AND (record.expires_at IS NULL OR record.expires_at > $3 OR policy.accepts_stale)
      AND policy.capability = $4
    GROUP BY record.dataset_id, record.subject_key
)
SELECT DISTINCT ON (opening.subject_key, figure.day)
    opening.subject_key,
    extract(year FROM figure.day)::bigint AS year,
    figure.value,
    figure.value_decimals,
    figure.status,
    source.code AS source
FROM opening
JOIN django_data_coverage_dataset AS dataset ON dataset.id = opening.dataset_id
JOIN django_temporal_core_source AS source ON source.code = dataset.code AND source.is_published
JOIN django_indicators_indicatordefinition AS indicator ON indicator.code = $1
JOIN django_indicators_indicatordisplay AS display
  ON display.indicator_id = indicator.id AND display.is_published AND display.keeps_last
JOIN django_indicators_subject AS subject
  ON subject.kind = $2 AND subject.key = opening.subject_key
JOIN django_indicators_series AS series
  ON series.indicator_id = indicator.id
 AND series.subject_id = subject.id
 AND series.source_id = source.id
 AND series.unit_id = display.unit_id
 AND series.dimensions = '{}'
CROSS JOIN LATERAL (
    SELECT
        observation.id,
        observation.value,
        observation.value_decimals,
        observation.status,
        observation.valid_from_earliest,
        july.day
    FROM django_indicators_observation AS observation
    CROSS JOIN LATERAL (
        SELECT make_date(year, 7, 1) AS day
        FROM generate_series(
            extract(year FROM observation.valid_from_earliest)::int,
            extract(year FROM LEAST(observation.valid_to_latest, ($3 AT TIME ZONE 'UTC')::date))::int
        ) AS year
    ) AS july
    WHERE observation.series_id = series.id
      AND observation.known_to IS NULL
      AND observation.value IS NOT NULL
      AND observation.valid_from_earliest <= july.day
      AND (
        observation.valid_to_latest IS NULL
        OR observation.valid_to_latest > july.day
        OR (
            observation.valid_from_precision = 'day'
            AND observation.valid_to_precision = 'day'
            AND observation.valid_to_latest = observation.valid_from_earliest + 1
            AND observation.valid_from_earliest + interval '1 year' > july.day
        )
      )
    OFFSET 0
) AS figure
LEFT JOIN LATERAL (
    -- The rule for this subject replaces the general one.
    SELECT own.dataset_id, own.authority, own.position
    FROM django_data_coverage_sourcerule AS own
    WHERE own.dataset_id = opening.dataset_id
      AND own.domain = $1
      AND own.subject_kind = $2
      AND own.subject_key IN (opening.subject_key, '')
    ORDER BY own.subject_key = ''
    LIMIT 1
) AS rule ON true
WHERE opening.days @> figure.day
ORDER BY
    opening.subject_key,
    figure.day,
    rule.dataset_id IS NULL,
    rule.position,
    CASE rule.authority
        WHEN 'official' THEN 0
        WHEN 'international' THEN 1
        ELSE 2
    END,
    source.code,
    -- Of the figures of one source, the latest.
    figure.valid_from_earliest DESC,
    figure.id

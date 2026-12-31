-- The figures to show on a day, as known now: those of one subject, or of a whole map.
-- $1 text: indicator code, or NULL for every published one.
-- $2 text: subject kind.
-- $3 text: subject key, or NULL for every subject. Then only what a map can compare is given:
--    the totals, in the unit chosen for the indicator.
-- $4 date: day consulted.
-- $5 timestamp with time zone: instant used to judge staleness, normally now.
-- $6 text: capability needed to see the figures.
--
-- For each indicator and subject, the rows come from the most to the least trusted source, by
-- the rules of contracts/data-coverage/v1/source_rules.sql: the first one is the reference. For
-- each source, the totals come before their parts.
--
-- Which day: when all the data of a subject ends before the day consulted, its last day is
-- used, as openings.sql says. A map leaves the subject out instead if the indicator does not keep
-- its last figure: the peak of an epidemic says nothing of the years after it.
-- Which sources: only those published for that day. One must not reveal the figures of another.
-- Which figures: the same rows as contracts/indicators/v1/observations.sql, plus those that
-- still stand. One given for a single day, such as a population on 1 January, is used until the
-- next figure of its series, for one year at most. "is_earlier" then says that it was measured
-- before that day. publication.py declares the same days as covered.
--
-- A map only asks for the territories that it draws: "NOT MATERIALIZED" and "published.subject_key"
-- let PostgreSQL read those alone, among the millions of figures of the cities. "OFFSET 0" has each
-- series found with its whole key: with its subject alone, all those of the subject would be read
-- for each figure.
WITH opening AS NOT MATERIALIZED (
    SELECT record.dataset_id, record.domain, record.subject_key, record.valid_from, record.valid_to
    FROM django_data_coverage_coveragerecord AS record
    JOIN django_data_coverage_coveragepolicy AS policy
      ON policy.domain = record.domain
     AND (policy.granularity = '' OR policy.granularity = record.granularity)
    WHERE (record.domain = $1 OR $1 IS NULL)
      AND record.subject_kind = $2
      AND (record.subject_key = $3 OR $3 IS NULL)
      AND record.audience = ''
      AND record.stage = 'published'
      AND (record.is_complete OR policy.accepts_partial)
      AND (record.expires_at IS NULL OR record.expires_at > $5 OR policy.accepts_stale)
      AND policy.capability = $6
),
consulted AS (
    SELECT
        domain,
        subject_key,
        CASE WHEN bool_and(valid_to <= $4 AND valid_to IS NOT NULL)
            THEN max(valid_to) - 1
            ELSE $4
        END AS day
    FROM opening
    GROUP BY domain, subject_key
),
published AS (
    SELECT DISTINCT consulted.domain, consulted.subject_key, consulted.day, opening.dataset_id
    FROM consulted
    JOIN opening
      ON opening.domain = consulted.domain
     AND opening.subject_key = consulted.subject_key
     AND (opening.valid_from IS NULL OR opening.valid_from <= consulted.day)
     AND (opening.valid_to IS NULL OR opening.valid_to > consulted.day)
)
SELECT
    observation.id,
    series.id AS series_id,
    indicator.code AS indicator,
    published.subject_key,
    observation.value,
    observation.status,
    observation.value_decimals,
    observation.valid_from_earliest,
    observation.valid_from_latest,
    observation.valid_from_precision,
    observation.valid_to_earliest,
    observation.valid_to_latest,
    observation.valid_to_precision,
    (
        observation.valid_from_precision <> 'unknown'
        AND observation.valid_to_precision <> 'unknown'
        AND (observation.valid_from_latest IS NULL OR observation.valid_from_latest <= published.day)
        AND (observation.valid_to_earliest IS NULL OR observation.valid_to_earliest > published.day)
    ) AS certainly_valid,
    COALESCE(observation.valid_to_latest <= published.day, false) AS is_earlier,
    observation.published_on,
    unit.code AS unit,
    unit.name AS unit_name,
    unit.symbol AS unit_symbol,
    series.population,
    series.dimensions,
    series.dimensions <> '{}' AS is_part,
    method.code AS method,
    method.version AS method_version,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.url AS source_url,
    source.license AS source_license,
    rule.authority,
    rule.support,
    rule.dataset_id IS NULL AS is_unranked,
    rule.position,
    CASE rule.authority
        WHEN 'official' THEN 0
        WHEN 'international' THEN 1
        ELSE 2
    END AS authority_rank
FROM published
JOIN django_data_coverage_dataset AS dataset ON dataset.id = published.dataset_id
JOIN django_temporal_core_source AS source ON source.code = dataset.code AND source.is_published
JOIN django_indicators_indicatordefinition AS indicator ON indicator.code = published.domain
JOIN django_indicators_indicatordisplay AS display
  ON display.indicator_id = indicator.id AND display.is_published
JOIN django_indicators_subject AS subject
  ON subject.kind = $2 AND subject.key = published.subject_key
CROSS JOIN LATERAL (
    SELECT one.id, one.unit_id, one.population, one.dimensions
    FROM django_indicators_series AS one
    WHERE one.indicator_id = indicator.id
      AND one.subject_id = subject.id
      AND one.source_id = source.id
    OFFSET 0
) AS series
JOIN django_indicators_unit AS unit ON unit.id = series.unit_id
JOIN django_indicators_observation AS observation ON observation.series_id = series.id
LEFT JOIN django_indicators_methodversion AS method ON method.id = observation.method_id
LEFT JOIN LATERAL (
    -- The rule for this subject replaces the general one.
    SELECT own.dataset_id, own.authority, own.support, own.position
    FROM django_data_coverage_sourcerule AS own
    WHERE own.dataset_id = published.dataset_id
      AND own.domain = published.domain
      AND own.subject_kind = $2
      AND own.subject_key IN (published.subject_key, '')
    ORDER BY own.subject_key = ''
    LIMIT 1
) AS rule ON true
WHERE (
    $3 IS NOT NULL
    OR (
        series.unit_id = display.unit_id
        AND series.dimensions = '{}'
        AND (display.keeps_last OR published.day = $4)
    )
  )
  AND observation.known_to IS NULL
  AND (observation.valid_from_earliest IS NULL OR observation.valid_from_earliest <= published.day)
  AND (
    observation.valid_to_latest IS NULL
    OR observation.valid_to_latest > published.day
    OR (
        observation.valid_from_precision = 'day'
        AND observation.valid_to_precision = 'day'
        AND observation.valid_to_latest = observation.valid_from_earliest + 1
        AND observation.valid_from_earliest + interval '1 year' > published.day
        AND NOT EXISTS (
            SELECT FROM django_indicators_observation AS later
            WHERE later.series_id = observation.series_id
              AND later.known_to IS NULL
              AND later.valid_from_earliest > observation.valid_from_earliest
              AND later.valid_from_earliest <= published.day
        )
    )
  )

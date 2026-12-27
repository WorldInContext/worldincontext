-- The figures of one indicator to show for one subject on a day, as known now.
-- $1 text: indicator code.
-- $2 text: subject kind.
-- $3 text: subject key.
-- $4 date: day consulted.
-- Same rows as contracts/indicators/v1/observations.sql, plus the figures that still stand: one
-- given for a single day, such as a population on 1 January, is used until the next figure of
-- its series, for one year at most. "is_earlier" then says that it was measured before the day
-- consulted. publication.py declares the same days as covered.
SELECT
    observation.id,
    series.id AS series_id,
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
        AND (observation.valid_from_latest IS NULL OR observation.valid_from_latest <= $4)
        AND (observation.valid_to_earliest IS NULL OR observation.valid_to_earliest > $4)
    ) AS certainly_valid,
    COALESCE(observation.valid_to_latest <= $4, false) AS is_earlier,
    observation.published_on,
    unit.code AS unit,
    series.population,
    series.dimensions,
    method.code AS method,
    method.version AS method_version,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.url AS source_url,
    source.license AS source_license
FROM django_indicators_observation AS observation
JOIN django_indicators_series AS series ON series.id = observation.series_id
JOIN django_indicators_indicatordefinition AS indicator ON indicator.id = series.indicator_id
JOIN django_indicators_subject AS subject ON subject.id = series.subject_id
JOIN django_indicators_source AS source ON source.id = series.source_id
JOIN django_indicators_unit AS unit ON unit.id = series.unit_id
LEFT JOIN django_indicators_methodversion AS method ON method.id = observation.method_id
WHERE indicator.code = $1
  AND subject.kind = $2
  AND subject.key = $3
  AND observation.known_to IS NULL
  AND (observation.valid_from_earliest IS NULL OR observation.valid_from_earliest <= $4)
  AND (
    observation.valid_to_latest IS NULL
    OR observation.valid_to_latest > $4
    OR (
        observation.valid_from_precision = 'day'
        AND observation.valid_to_precision = 'day'
        AND observation.valid_to_latest = observation.valid_from_earliest + 1
        AND observation.valid_from_earliest + interval '1 year' > $4
        AND NOT EXISTS (
            SELECT FROM django_indicators_observation AS later
            WHERE later.series_id = observation.series_id
              AND later.known_to IS NULL
              AND later.valid_from_earliest > observation.valid_from_earliest
              AND later.valid_from_earliest <= $4
        )
    )
  )
ORDER BY series.id, observation.id

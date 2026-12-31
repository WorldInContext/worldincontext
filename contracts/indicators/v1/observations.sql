-- Indicators SQL contract, version 1: figures of one indicator for one subject on a day,
-- as known at an instant.
-- $1 text: indicator code.
-- $2 text: subject kind.
-- $3 text: subject key.
-- $4 date: a day of the reference period.
-- $5 timestamp with time zone: instant of knowledge, or NULL for the best knowledge available now.
-- The validity and knowledge filters are those of contracts/temporal-core/v1/as_of.sql.
-- One row per series: sources, populations, units and breakdowns are never mixed.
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
JOIN django_temporal_core_source AS source ON source.id = series.source_id
JOIN django_indicators_unit AS unit ON unit.id = series.unit_id
LEFT JOIN django_indicators_methodversion AS method ON method.id = observation.method_id
WHERE indicator.code = $1
  AND source.is_published
  AND subject.kind = $2
  AND subject.key = $3
  AND (observation.valid_from_earliest IS NULL OR observation.valid_from_earliest <= $4)
  AND (observation.valid_to_latest IS NULL OR observation.valid_to_latest > $4)
  AND (
    (observation.known_from <= $5 AND (observation.known_to IS NULL OR observation.known_to > $5))
    OR ($5 IS NULL AND observation.known_to IS NULL)
  )
ORDER BY series.id, observation.id

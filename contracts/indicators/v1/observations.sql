-- Indicators SQL contract, version 1: figures of one indicator for one subject on a day,
-- as known at an instant.
-- $1 text: indicator code.
-- $2 text: subject kind.
-- $3 text: subject key.
-- $4 date: a day of the reference period.
-- $5 timestamptz: instant of knowledge, or NULL for the best knowledge available now.
-- One row per series: sources, populations, units and breakdowns are never mixed.
SELECT
    observation.id,
    series.id AS series_id,
    observation.value,
    observation.status,
    observation.valid_possible,
    observation.valid_certain @> $4::date AS certainly_valid,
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
  AND observation.valid_possible @> $4::date
  AND observation.known_range @> coalesce($5::timestamptz, 'infinity'::timestamptz)
ORDER BY series.id, observation.id

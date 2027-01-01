-- Biographies SQL contract, version 1: the steps of a life, whichever source tells them.
-- $1 text: code of the person.
-- "position" is the order of the life. A step without any known date comes last.
SELECT
    step.id,
    step.kind,
    step.title,
    step.detail,
    step.location,
    step.latitude,
    step.longitude,
    step.url,
    step.valid_from_earliest,
    step.valid_from_latest,
    step.valid_from_precision,
    step.valid_to_earliest,
    step.valid_to_latest,
    step.valid_to_precision,
    source.code AS source,
    row_number() OVER (
        ORDER BY
            coalesce(step.valid_from_earliest, step.valid_to_earliest) IS NULL,
            -- Only the year of many steps is known: nothing is before the birth or after the death.
            CASE step.kind WHEN 'birth' THEN 0 WHEN 'death' THEN 2 ELSE 1 END,
            coalesce(step.valid_from_earliest, step.valid_to_earliest),
            step.id
    ) AS position
FROM django_biographies_step AS step
JOIN django_temporal_core_source AS source ON source.id = step.source_id
WHERE source.is_published
  AND step.known_to IS NULL
  AND step.person = $1

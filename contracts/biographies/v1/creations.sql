-- Biographies SQL contract, version 1: the discoveries and the works of a person.
-- $1 text: code of the person.
-- One row per source that describes a creation: the reader decides which to trust first.
SELECT
    creation.id,
    creation.code,
    creation.name,
    creation.description,
    creation.domain,
    creation.authors,
    creation.movement,
    creation.made,
    creation.location,
    creation.url,
    creation.renown,
    creation.valid_from_earliest,
    source.code AS source
FROM django_biographies_creation AS creation
JOIN django_temporal_core_source AS source ON source.id = creation.source_id
WHERE source.is_published
  AND creation.known_to IS NULL
  AND creation.authors @> jsonb_build_array(jsonb_build_object('code', $1::text))

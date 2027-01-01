-- Biographies SQL contract, version 1: who a person is.
-- $1 text: code of the person.
-- One row per source that describes this person: the reader decides which to trust first.
SELECT
    person.id,
    person.code,
    person.name,
    person.description,
    person.domains,
    person.born,
    person.died,
    person.url,
    person.valid_from_earliest,
    person.valid_from_latest,
    person.valid_from_precision,
    person.valid_to_earliest,
    person.valid_to_latest,
    person.valid_to_precision,
    source.code AS source
FROM django_biographies_person AS person
JOIN django_temporal_core_source AS source ON source.id = person.source_id
WHERE source.is_published
  AND person.known_to IS NULL
  AND person.code = $1

-- Biographies SQL contract, version 1: the published sources of people and of their steps.
-- Show them with the people: their licences can require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND (
    EXISTS (
        SELECT 1 FROM django_biographies_person AS person
        WHERE person.source_id = source.id AND person.known_to IS NULL
    )
    OR EXISTS (
        SELECT 1 FROM django_biographies_step AS step
        WHERE step.source_id = source.id AND step.known_to IS NULL
    )
  )

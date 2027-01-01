-- Biographies SQL contract, version 1: the published sources of discoveries and works.
-- Show them with the creations: their licences can require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND EXISTS (
    SELECT 1 FROM django_biographies_creation AS creation
    WHERE creation.source_id = source.id AND creation.known_to IS NULL
  )

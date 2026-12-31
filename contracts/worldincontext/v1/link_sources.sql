-- The published sources of links. Always show those of the links: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND EXISTS (SELECT FROM django_links_link AS link WHERE link.source_id = source.id AND link.known_to IS NULL)

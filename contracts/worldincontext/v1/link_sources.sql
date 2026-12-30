-- The published sources of links. Always show those of the links: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_links_source AS source
WHERE source.is_published

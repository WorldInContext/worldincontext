-- Heritage SQL contract, version 1: the published sources of the sites of a kind.
-- $1 text: code of the kind. Show them with the sites: their licences can require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND EXISTS (
    SELECT 1
    FROM django_heritage_site AS site
    JOIN django_heritage_kind AS kind ON kind.id = site.kind_id
    WHERE site.source_id = source.id AND site.known_to IS NULL AND kind.code = $1
  )

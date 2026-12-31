-- Parliament SQL contract, version 1: the page of each chamber about a text.
-- $1 bigint: version of the text.
SELECT chamber.name AS chamber_name, text.url
FROM django_parliament_text AS text
JOIN django_parliament_chamber AS chamber ON chamber.id = text.chamber_id
JOIN django_temporal_core_source AS source ON source.id = text.source_id
WHERE (text.id = $1 OR text.same_as_id = $1) AND text.url <> ''
  AND source.is_published

-- Elections SQL contract, version 1: the published sources. Show the source of an election with
-- its results: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_elections_source AS source
WHERE source.is_published

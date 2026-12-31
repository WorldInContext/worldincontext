-- Elections SQL contract, version 1: the published sources. Show the source of an election with
-- its results: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND EXISTS (SELECT FROM django_elections_election AS election WHERE election.source_id = source.id)

-- The published sources of events. Always show those of the events: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_events_source AS source
WHERE source.is_published

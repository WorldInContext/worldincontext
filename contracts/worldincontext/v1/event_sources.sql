-- The published sources of events. Always show those of the events: some licences require it.
SELECT source.code, source.name, source.publisher, source.url, source.license, source.note
FROM django_temporal_core_source AS source
WHERE source.is_published
  AND EXISTS (SELECT FROM django_events_event AS event WHERE event.source_id = source.id AND event.known_to IS NULL)

-- The sources of each topic, and when they were last read.
-- $1 timestamp with time zone: now.
-- "read_at" is NULL for a source that no import reads. A source is late when it should have been
-- read again more than two days ago. "copied_on" is the day of the copy that was read, when the
-- source could not be reached.
SELECT DISTINCT
    topic.code AS topic,
    source.code,
    source.name,
    source.publisher,
    source.url,
    source.license,
    source.refresh_days,
    state.published_at AS read_at,
    state.copied_on,
    coalesce(
        state.published_at + make_interval(days => source.refresh_days + 2) < $1, false
    ) AS is_late
FROM progress_entry AS entry
JOIN progress_topic AS topic ON topic.id = entry.topic_id
JOIN progress_topicsource AS source ON source.id = entry.source_id
LEFT JOIN django_data_bridge_pipelinestate AS state ON state.code = source.code
WHERE topic.is_published

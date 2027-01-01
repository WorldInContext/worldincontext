-- How fresh each source is, whatever it is about: when it was read, and the last day it knows of
-- each of its topics.
-- $1 timestamp with time zone: now.
-- A source without a topic has one row, whose "topic" is NULL. "last_day" is the last one for any
-- country: NULL if the data of one of them has no end, or has no date. See progress_sources.sql
-- for the other columns.
SELECT
    state.code AS source,
    state.name,
    state.published_at AS read_at,
    state.copied_on,
    coalesce(
        state.published_at + make_interval(days => source.refresh_days + 2) < $1, false
    ) AS is_late,
    topic.code AS topic,
    topic.name AS topic_name,
    topic.last_day
FROM django_data_bridge_pipelinestate AS state
LEFT JOIN progress_topicsource AS source ON source.code = state.code
LEFT JOIN LATERAL (
    SELECT
        known.code,
        known.name,
        CASE WHEN bool_and(entry.last_day IS NOT NULL) THEN max(entry.last_day) END AS last_day
    FROM progress_entry AS entry
    JOIN progress_topic AS known ON known.id = entry.topic_id
    WHERE entry.source_id = source.id AND known.is_published
    GROUP BY known.id
) AS topic ON true
WHERE state.published_at IS NOT NULL

-- How fresh each source is, whatever it is about: when it was read, and the last day it knows of
-- each of its topics.
-- $1 timestamp with time zone: now.
-- A source without a topic has one row, whose "topic" is NULL. "last_day" is the last one for any
-- country: NULL if the data of one of them has no end, or has no date. See progress_sources.sql
-- for the other columns.
-- "citations" are the texts that credit it, for what only keeps such a text: the borders and the
-- points of the places. When several sources have the same one, only those that give places keep it.
WITH credit AS (
    SELECT DISTINCT run.pipeline_id, snapshot.citation
    FROM django_data_bridge_run AS run
    -- All of its files: what did not change since a former one still has the text of that one.
    JOIN django_data_bridge_snapshot AS snapshot ON snapshot.id = run.snapshot_id
    WHERE snapshot.citation <> ''
),
-- Materialized: read once, and not again for each source.
known_credit AS MATERIALIZED (
    SELECT
        credit.pipeline_id,
        credit.citation,
        place.id IS NOT NULL AS gives_places,
        bool_or(place.id IS NOT NULL) OVER (PARTITION BY credit.citation) AS is_of_places
    FROM credit
    -- One fact is enough to know what a source writes. The order is the one of the index.
    LEFT JOIN LATERAL (
        SELECT target
        FROM django_data_bridge_recordedfact
        WHERE pipeline_id = credit.pipeline_id
        ORDER BY key_digest
        LIMIT 1
    ) AS fact ON true
    LEFT JOIN django_temporal_core_place AS place
        ON place.scheme = split_part(fact.target, '/', 1)
        AND place.code = substr(fact.target, strpos(fact.target, '/') + 1)
)
SELECT
    state.code AS source,
    state.name,
    state.published_at AS read_at,
    state.copied_on,
    coalesce(
        state.published_at + make_interval(days => source.refresh_days + 2) < $1, false
    ) AS is_late,
    ARRAY(
        SELECT known_credit.citation
        FROM known_credit
        WHERE known_credit.pipeline_id = state.id
          AND (known_credit.gives_places OR NOT known_credit.is_of_places)
        ORDER BY known_credit.citation
    ) AS citations,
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

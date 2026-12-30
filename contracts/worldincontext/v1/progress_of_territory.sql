-- What is known of one country: one row by topic, source and level.
-- $1 uuid: a territory on the map of today.
-- $2 date: today, to tell what is recent.
-- "is_recent" is about the whole topic: another source or level can go further than this one.
SELECT
    topic.code AS topic,
    source.code AS source,
    entry.level,
    entry.first_day,
    entry.last_day,
    entry.items,
    (
        topic.recent_days IS NULL
        OR bool_or(entry.last_day IS NULL OR entry.last_day >= $2 - topic.recent_days)
            OVER (PARTITION BY topic.id)
    ) AS is_recent
FROM progress_entry AS entry
JOIN progress_topic AS topic ON topic.id = entry.topic_id
JOIN progress_topicsource AS source ON source.id = entry.source_id
WHERE topic.is_published AND entry.territory_key = $1::text

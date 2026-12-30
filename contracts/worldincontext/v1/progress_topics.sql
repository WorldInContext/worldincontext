-- What can be known of a country, and for how many of them it is.
-- $1 date: today, to tell what is recent.
-- "countries" counts those with some data, "recent" those whose data goes far enough. "last_day" is
-- the last one known for any country: NULL if the data of one of them has no end, or if there is none.
WITH known AS (
    SELECT
        topic_id, territory_key,
        CASE WHEN bool_and(last_day IS NOT NULL) THEN max(last_day) END AS last_day
    FROM progress_entry
    GROUP BY topic_id, territory_key
)
SELECT
    topic.code,
    topic.name,
    topic.sector,
    topic.position,
    topic.is_expected,
    topic.recent_days,
    count(known.topic_id) AS countries,
    count(known.topic_id) FILTER (
        WHERE topic.recent_days IS NULL
           OR known.last_day IS NULL
           OR known.last_day >= $1 - topic.recent_days
    ) AS recent,
    CASE WHEN bool_and(known.last_day IS NOT NULL) THEN max(known.last_day) END AS last_day
FROM progress_topic AS topic
LEFT JOIN known ON known.topic_id = topic.id
WHERE topic.is_published
GROUP BY topic.id

-- What readers can look at, in the order of the lines and of their sectors.
-- "is_known" is false for a topic that is only announced, or that no import has filled yet.
SELECT
    topic.code,
    topic.name,
    topic.sector,
    topic.line,
    topic.position,
    EXISTS (SELECT 1 FROM progress_entry AS entry WHERE entry.topic_id = topic.id) AS is_known
FROM progress_topic AS topic
WHERE topic.is_published

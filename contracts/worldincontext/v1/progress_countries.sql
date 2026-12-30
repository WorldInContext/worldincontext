-- For each country that a map draws on a day, how many topics are known, and are recent.
-- $1 date: today, for the map and to tell what is recent.
-- $2 text: key of the perspective.
-- $3 text: language of the names.
-- Only the topics that are expected everywhere: a country without volcanoes lacks nothing.
-- Same names as race_countries.sql.
WITH known AS (
    SELECT
        entry.territory_key,
        topic.recent_days,
        CASE WHEN bool_and(entry.last_day IS NOT NULL) THEN max(entry.last_day) END AS last_day
    FROM progress_entry AS entry
    JOIN progress_topic AS topic ON topic.id = entry.topic_id
    WHERE topic.is_published AND topic.is_expected
    GROUP BY entry.territory_key, topic.id
),
counted AS (
    SELECT
        territory_key,
        count(*) AS known,
        count(*) FILTER (
            WHERE recent_days IS NULL OR last_day IS NULL OR last_day >= $1 - recent_days
        ) AS recent
    FROM known
    GROUP BY territory_key
)
SELECT
    territory.id AS territory_id,
    coalesce(counted.known, 0) AS known,
    coalesce(counted.recent, 0) AS recent,
    ARRAY(
        SELECT name.name
        FROM geography_territoryname AS name
        WHERE name.territory_id = territory.id
          AND name.language = $3
          AND (name.valid_from_earliest IS NULL OR name.valid_from_earliest <= $1)
          AND (name.valid_to_latest IS NULL OR name.valid_to_latest > $1)
          AND name.known_to IS NULL
        ORDER BY (
            name.valid_from_precision <> 'unknown'
            AND name.valid_to_precision <> 'unknown'
            AND (name.valid_from_latest IS NULL OR name.valid_from_latest <= $1)
            AND (name.valid_to_earliest IS NULL OR name.valid_to_earliest > $1)
        ) DESC, name.id
    ) AS names
FROM geography_territory AS territory
LEFT JOIN counted ON counted.territory_key = territory.id::text
WHERE EXISTS (
    SELECT FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE shape.territory_id = territory.id
      AND perspective.key = $2
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
      AND shape.known_to IS NULL
)

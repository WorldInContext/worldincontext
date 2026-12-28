-- The declared viewpoints among which a client must choose to draw a map. Those "by_parent" have
-- too many shapes for one map: they are only drawn inside one territory.
SELECT key, name, description, by_parent
FROM geography_perspective

-- Where the shapes of a map come from, to credit them.
-- $1 date: day of validity.
-- $2 text: key of the perspective.
-- Same shapes as contracts/geography-core/v1/map.sql, for present knowledge.
SELECT DISTINCT shape.source
FROM geography_geometryversion AS shape
JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
WHERE perspective.key = $2
  AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
  AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
  AND shape.known_to IS NULL

-- The days with shapes, for a cursor of time. One row, empty for a perspective without shapes.
-- $1 text: key of the perspective.
-- last_day is NULL if a shape has no end. There may be holes in between.
SELECT
    min(shape.valid_from_earliest) AS first_day,
    CASE
        WHEN bool_or(shape.valid_to_latest IS NULL) THEN NULL
        ELSE max(shape.valid_to_latest) - 1
    END AS last_day
FROM geography_geometryversion AS shape
JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
WHERE perspective.key = $1
  AND shape.known_to IS NULL

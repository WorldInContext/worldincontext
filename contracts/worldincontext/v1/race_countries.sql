-- The territories that a map draws on a day, with their names but without their shapes.
-- $1 date: day of validity.
-- $2 text: key of the perspective.
-- $3 text: language of the names.
-- Same rules as contracts/geography-core/v1/map.sql, for present knowledge.
SELECT
    territory.id AS territory_id,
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
WHERE EXISTS (
    SELECT FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE shape.territory_id = territory.id
      AND perspective.key = $2
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
      AND shape.known_to IS NULL
)

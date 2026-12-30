-- The territories that a map draws on a day, as known now, without their shapes.
-- $1 date: day of validity.
-- $2 text: key of the perspective.
-- $3 uuid: only the territories that are part of this one, or NULL for all.
-- Same territories as contracts/geography-core/v1/map.sql.
SELECT DISTINCT shape.territory_id
FROM geography_geometryversion AS shape
JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
WHERE perspective.key = $2
  AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
  AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
  AND shape.known_to IS NULL
  AND (
    $3 IS NULL
    OR shape.territory_id IN (
        SELECT part.subject_id
        FROM geography_territoryrelation AS part
        JOIN geography_relationtype AS type ON type.id = part.type_id
        JOIN geography_perspective AS drawn ON drawn.id = part.perspective_id
        WHERE part.object_id = $3
          AND type.key = 'part-of'
          AND drawn.key = $2
          AND (part.valid_from_earliest IS NULL OR part.valid_from_earliest <= $1)
          AND (part.valid_to_latest IS NULL OR part.valid_to_latest > $1)
          AND part.known_to IS NULL
    )
  )

-- Geography core SQL contract, version 1: shapes on a day, from one perspective.
-- $1 date: day of validity.
-- $2 timestamp with time zone: instant of knowledge, or NULL for the best knowledge available now.
-- $3 text: key of the perspective. There is no default: the caller must state it.
-- $4 text: language of the names.
-- $5 uuid: only the territories that are part of this one, or NULL for all.
-- The validity and knowledge filters are those of contracts/temporal-core/v1/as_of.sql.
SELECT
    shape.territory_id,
    shape.id AS geometry_version_id,
    (
        shape.valid_from_precision <> 'unknown'
        AND shape.valid_to_precision <> 'unknown'
        AND (shape.valid_from_latest IS NULL OR shape.valid_from_latest <= $1)
        AND (shape.valid_to_earliest IS NULL OR shape.valid_to_earliest > $1)
    ) AS certainly_valid,
    ARRAY(
        SELECT name.name
        FROM geography_territoryname AS name
        WHERE name.territory_id = shape.territory_id
          AND name.language = $4
          AND (name.valid_from_earliest IS NULL OR name.valid_from_earliest <= $1)
          AND (name.valid_to_latest IS NULL OR name.valid_to_latest > $1)
          AND (
            (name.known_from <= $2 AND (name.known_to IS NULL OR name.known_to > $2))
            OR ($2 IS NULL AND name.known_to IS NULL)
          )
        ORDER BY (
            name.valid_from_precision <> 'unknown'
            AND name.valid_to_precision <> 'unknown'
            AND (name.valid_from_latest IS NULL OR name.valid_from_latest <= $1)
            AND (name.valid_to_earliest IS NULL OR name.valid_to_earliest > $1)
        ) DESC, name.id
    ) AS names,
    shape.geometry
FROM geography_geometryversion AS shape
JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
WHERE perspective.key = $3
  AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
  AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
  AND (
    (shape.known_from <= $2 AND (shape.known_to IS NULL OR shape.known_to > $2))
    OR ($2 IS NULL AND shape.known_to IS NULL)
  )
  AND (
    $5 IS NULL
    OR shape.territory_id IN (
        SELECT part.subject_id
        FROM geography_territoryrelation AS part
        JOIN geography_relationtype AS type ON type.id = part.type_id
        JOIN geography_perspective AS drawn ON drawn.id = part.perspective_id
        WHERE part.object_id = $5
          AND type.key = 'part-of'
          AND drawn.key = $3
          AND (part.valid_from_earliest IS NULL OR part.valid_from_earliest <= $1)
          AND (part.valid_to_latest IS NULL OR part.valid_to_latest > $1)
          AND (
            (part.known_from <= $2 AND (part.known_to IS NULL OR part.known_to > $2))
            OR ($2 IS NULL AND part.known_to IS NULL)
          )
    )
  )
ORDER BY shape.id

-- Geography core SQL contract, version 1: shapes on a day, from one perspective.
-- $1 date: day of validity.
-- $2 timestamptz: instant of knowledge, or NULL for the best knowledge available now.
-- $3 text: key of the perspective. There is no default: the caller must state it.
-- $4 text: language of the names.
-- The validity and knowledge filters are those of contracts/temporal-core/v1/as_of.sql.
SELECT
    shape.territory_id,
    shape.id AS geometry_version_id,
    shape.valid_certain @> $1::date AS certainly_valid,
    ARRAY(
        SELECT name.name
        FROM geography_territoryname AS name
        WHERE name.territory_id = shape.territory_id
          AND name.language = $4::text
          AND name.valid_possible @> $1::date
          AND name.known_range @> coalesce($2::timestamptz, 'infinity'::timestamptz)
        ORDER BY name.valid_certain @> $1::date DESC, name.id
    ) AS names,
    shape.geometry
FROM geography_geometryversion AS shape
JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
WHERE perspective.key = $3::text
  AND shape.valid_possible @> $1::date
  AND shape.known_range @> coalesce($2::timestamptz, 'infinity'::timestamptz)
ORDER BY shape.id

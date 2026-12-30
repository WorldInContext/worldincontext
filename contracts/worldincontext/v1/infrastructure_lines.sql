-- The infrastructures of one kind that are lines, on a day: one drawing per category and source.
-- $1 date, $2 text, $3 uuid, $4 text: see infrastructures.sql.
-- The whole world only has the most important ones (rank 1). Those of a territory are drawn
-- whole, even beyond its borders. The drawing is as fine as its size needs.
WITH outline AS MATERIALIZED (
    SELECT shape.geometry
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE shape.territory_id = $3
      AND perspective.key = $4
      AND shape.known_to IS NULL
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
),
detail AS MATERIALIZED (
    -- In degrees. The extent of a country with a far island would say too much.
    SELECT coalesce(sqrt(sum(ST_Area(geometry))) / 2000, 0.02) AS tolerance FROM outline
)
SELECT
    category.code AS category,
    source.code AS source,
    count(*) AS lines,
    bool_and(one.valid_to_precision <> 'unknown' OR one.published_on >= $1) IS TRUE AS certainly_valid,
    ST_AsGeoJSON(
        ST_Multi(ST_Simplify(ST_LineMerge(ST_Collect(one.shape)), detail.tolerance, true)),
        CASE WHEN detail.tolerance >= 0.02 THEN 2 WHEN detail.tolerance >= 0.001 THEN 3 ELSE 4 END
    )::jsonb AS shape
FROM django_infrastructures_infrastructure AS one
JOIN django_infrastructures_category AS category ON category.id = one.category_id
JOIN django_infrastructures_kind AS kind ON kind.id = category.kind_id
JOIN django_infrastructures_source AS source ON source.id = one.source_id
CROSS JOIN detail
WHERE kind.code = $2
  AND kind.is_line
  AND source.is_published
  AND one.known_to IS NULL
  AND (one.valid_from_earliest IS NULL OR one.valid_from_earliest <= $1)
  AND (one.valid_from_precision <> 'unknown' OR one.seen_on <= $1)
  AND (one.valid_to_latest IS NULL OR one.valid_to_latest > $1)
  AND CASE WHEN $3 IS NULL THEN one.rank = 1 ELSE EXISTS (
    SELECT 1 FROM outline WHERE ST_Intersects(outline.geometry, one.shape)
  ) END
GROUP BY category.code, source.code, detail.tolerance

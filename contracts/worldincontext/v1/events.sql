-- What happened: epidemics, wars, battles, revolutions, treaties.
-- $1 date: day.
-- $2 uuid: NULL for the events of that day in the whole world. Otherwise, the whole history of
--          this territory, inside its outline on that day.
-- $3 text: key of the perspective that draws the outline. Not used without a territory.
-- One row per event. "places" are those recognized in the words of the source: it can be empty.
WITH drawn AS (
    SELECT shape.territory_id, shape.geometry
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE $2 IS NOT NULL
      AND perspective.key = $3
      AND shape.known_to IS NULL
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
),
outline AS (
    SELECT geometry, ST_Area(geometry::geography) / 1000000 AS area_km2
    FROM drawn
    WHERE territory_id = $2
),
located AS (
    SELECT
        scheme, code, area_km2,
        -- A point of its own, such as a battlefield: its size does not matter.
        EXISTS (
            SELECT 1 FROM django_events_event AS event WHERE event.code = django_events_place.code
        ) AS is_event,
        ST_SetSRID(ST_MakePoint(longitude::float8, latitude::float8), 4326) AS point
    FROM django_events_place
),
inside AS (
    -- The middle of a country is also inside one of its towns, and of the smaller states that
    -- were there before it: the territory must be at least a third of the size of the place.
    -- The outlines are simplified: a port can be drawn in the sea, 0.1 degree away at most.
    SELECT located.scheme, located.code
    FROM located
    WHERE EXISTS (
        SELECT 1
        FROM outline
        WHERE outline.area_km2 >= coalesce(located.area_km2, 0) / 3
          AND (located.area_km2 IS NOT NULL OR located.is_event)
          AND ST_DWithin(outline.geometry, located.point, 0.1)
          AND (
            ST_Intersects(outline.geometry, located.point)
            OR NOT EXISTS (
                SELECT 1 FROM drawn WHERE ST_Intersects(drawn.geometry, located.point)
            )
          )
    )
)
SELECT
    event.id,
    category.code AS category,
    category.name AS category_name,
    event.title,
    event.location,
    coalesce(place.list, '[]') AS places,
    event.deaths,
    event.deaths_below,
    event.citation,
    event.note,
    event.valid_from_earliest,
    event.valid_from_latest,
    event.valid_from_precision,
    event.valid_to_earliest,
    event.valid_to_latest,
    event.valid_to_precision,
    (
        event.valid_from_precision <> 'unknown'
        AND event.valid_to_precision <> 'unknown'
        AND (event.valid_from_latest IS NULL OR event.valid_from_latest <= $1)
        AND (event.valid_to_earliest IS NULL OR event.valid_to_earliest > $1)
    ) AS certainly_valid,
    source.code AS source
FROM django_events_event AS event
JOIN django_events_category AS category ON category.id = event.category_id
JOIN django_events_source AS source ON source.id = event.source_id
LEFT JOIN LATERAL (
    SELECT
        jsonb_agg(
            jsonb_build_object(
                'id', place.id,
                'name', place.name,
                'longitude', place.longitude::float8,
                'latitude', place.latitude::float8,
                'citation', place.citation
            )
            ORDER BY wanted.position
        ) AS list
    FROM jsonb_array_elements(event.places) WITH ORDINALITY AS wanted (item, position)
    JOIN django_events_place AS place
      ON place.scheme = wanted.item ->> 'scheme' AND place.code = wanted.item ->> 'code'
) AS place ON true
WHERE source.is_published
  AND event.known_to IS NULL
  AND CASE
    WHEN $2 IS NULL THEN
        (event.valid_from_earliest IS NULL OR event.valid_from_earliest <= $1)
        AND (event.valid_to_latest IS NULL OR event.valid_to_latest > $1)
    ELSE EXISTS (
        SELECT 1
        FROM jsonb_array_elements(event.places) AS wanted (item)
        JOIN inside
          ON inside.scheme = wanted.item ->> 'scheme' AND inside.code = wanted.item ->> 'code'
    )
  END

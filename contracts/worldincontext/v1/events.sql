-- What happened: epidemics, wars, battles, revolutions, treaties, earthquakes, eruptions, news.
-- $1 date: day.
-- $2 uuid: NULL for the events of that day in the whole world, with the earthquakes of the 365 days
--          before it and the news of the 7 days before it: they only last a moment. Otherwise, the whole history of this territory,
--          inside its outline on that day.
-- $3 text: key of the perspective that draws the outline. Not used without a territory.
-- The fights of a month are not given, but the conflict that they are part of.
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
outline AS MATERIALIZED (
    SELECT
        ST_Expand(ST_Envelope(geometry), 1) AS box,
        ST_Area(geometry::geography) / 1000000 AS area_km2
    FROM drawn
    WHERE territory_id = $2
),
located AS (
    SELECT
        scheme, code, area_km2,
        -- A point of its own, such as a battlefield or a volcano: its size does not matter.
        scheme IN ('epicentre', 'gvp-volcano') OR EXISTS (
            SELECT 1 FROM django_events_event AS event WHERE event.code = django_temporal_core_place.code
        ) AS is_event,
        -- In degrees. An earthquake under the sea belongs to the history of the nearest coasts.
        CASE WHEN scheme IN ('epicentre', 'gvp-volcano') THEN 1 ELSE 0.1 END AS margin,
        ST_SetSRID(ST_MakePoint(longitude::float8, latitude::float8), 4326) AS point
    FROM django_temporal_core_place
),
pieces AS MATERIALIZED (
    -- Small pieces: a point is compared with a few of them, not with a whole coast.
    SELECT drawn.territory_id = $2 AS is_inside, ST_Subdivide(drawn.geometry, 64) AS geometry
    FROM drawn
    JOIN outline ON drawn.geometry && outline.box
),
near AS MATERIALIZED (
    -- The middle of a country is also inside one of its towns, and of the smaller states that
    -- were there before it: the territory must be at least a third of the size of the place.
    SELECT located.*
    FROM located
    JOIN outline ON located.point && outline.box
    WHERE outline.area_km2 >= coalesce(located.area_km2, 0) / 3
      AND (located.area_km2 IS NOT NULL OR located.is_event)
),
cells AS MATERIALIZED (
    -- The squares of 1 degree where a place can be in a piece or near it: 1 is the largest margin.
    -- A place is then compared with the pieces of its square, not with those of the whole country.
    SELECT x, y, pieces.is_inside, pieces.geometry
    FROM pieces
    CROSS JOIN LATERAL generate_series(
        floor(ST_XMin(geometry) - 1)::int, floor(ST_XMax(geometry) + 1)::int
    ) AS x
    CROSS JOIN LATERAL generate_series(
        floor(ST_YMin(geometry) - 1)::int, floor(ST_YMax(geometry) + 1)::int
    ) AS y
),
compared AS MATERIALIZED (
    SELECT
        near.scheme, near.code,
        bool_or(cells.is_inside AND ST_Intersects(cells.geometry, near.point)) AS is_in,
        bool_or(
            cells.is_inside AND ST_DWithin(cells.geometry, near.point, near.margin)
        ) AS is_close,
        bool_or(ST_Intersects(cells.geometry, near.point)) AS is_drawn
    FROM near
    JOIN cells
      ON cells.x = floor(ST_X(near.point))::int AND cells.y = floor(ST_Y(near.point))::int
    GROUP BY near.scheme, near.code
),
inside AS MATERIALIZED (
    -- The outlines are simplified: a port can be drawn in the sea, a little further than the coast.
    SELECT scheme, code FROM compared WHERE is_in OR (is_close AND NOT is_drawn)
),
touched AS MATERIALIZED (
    SELECT DISTINCT event.id, event.source_id, event.part_of
    FROM django_events_event AS event
    CROSS JOIN LATERAL jsonb_array_elements(event.places) AS wanted (item)
    JOIN inside
      ON inside.scheme = wanted.item ->> 'scheme' AND inside.code = wanted.item ->> 'code'
    WHERE event.known_to IS NULL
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
    source.code AS source,
    -- No other source has codes like these.
    substring(event.code FROM '^Q[1-9][0-9]*$') AS wikidata
FROM django_events_event AS event
JOIN django_events_category AS category ON category.id = event.category_id
JOIN django_temporal_core_source AS source ON source.id = event.source_id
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
    CROSS JOIN LATERAL (
        -- One at a time, with the index: reading every place for each event would be slow.
        SELECT id, name, longitude, latitude, citation
        FROM django_temporal_core_place
        WHERE scheme = wanted.item ->> 'scheme' AND code = wanted.item ->> 'code'
        LIMIT 1
    ) AS place
) AS place ON true
WHERE source.is_published
  AND category.code <> 'fighting'
  AND event.known_to IS NULL
  AND CASE
    WHEN $2 IS NULL THEN
        (event.valid_from_earliest IS NULL OR event.valid_from_earliest <= $1)
        AND (
            event.valid_to_latest IS NULL
            OR event.valid_to_latest > $1
            OR category.code = 'earthquake' AND event.valid_to_latest > $1 - 365
            OR category.code = 'news' AND event.valid_to_latest > $1 - 7
        )
    ELSE event.id IN (SELECT touched.id FROM touched)
      OR (event.source_id, event.code) IN (
        SELECT touched.source_id, wide.code
        FROM touched
        JOIN django_events_event AS month ON month.id = touched.id
        JOIN django_events_category AS kind ON kind.id = month.category_id
        CROSS JOIN LATERAL jsonb_array_elements_text(touched.part_of) AS wide (code)
        WHERE kind.code = 'fighting'
    )
  END

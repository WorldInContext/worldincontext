-- Where the fighting was around a day, war by war: the land less than 150 km from a known fight.
-- It is not a front line: no source gives those of every war.
-- $1 date: day. The fights are those of the 183 days before and after.
-- One row per war, or per fight whose war is not known.
WITH fights AS (
    SELECT
        event.id,
        event.source_id,
        event.title,
        event.part_of,
        -- Sure to be on that very day. With only a year, nobody knows.
        event.valid_from_latest <= $1 AND event.valid_to_earliest > $1 AS is_ongoing,
        ST_Buffer(
            ST_MakePoint(place.longitude::float8, place.latitude::float8)::geography, 150000
        )::geometry AS area
    FROM django_events_event AS event
    JOIN django_events_category AS category ON category.id = event.category_id
    JOIN django_events_source AS source ON source.id = event.source_id
    CROSS JOIN LATERAL jsonb_array_elements(event.places) AS wanted (item)
    JOIN django_events_place AS place
      ON place.scheme = wanted.item ->> 'scheme' AND place.code = wanted.item ->> 'code'
    WHERE category.code = 'fight'
      AND source.is_published
      AND event.known_to IS NULL
      AND event.valid_from_earliest <= $1 + 183
      AND event.valid_to_latest > $1 - 183
      AND place.latitude IS NOT NULL
      -- The middle of a region says nothing about where the fight was.
      AND (place.area_km2 IS NULL OR place.area_km2 < 10000)
),
named AS (
    SELECT
        fights.*,
        coalesce(war.id, fights.id) AS zone_id,
        coalesce(war.title, fights.title) AS zone_title
    FROM fights
    LEFT JOIN LATERAL (
        SELECT event.id, event.title
        FROM jsonb_array_elements_text(fights.part_of) WITH ORDINALITY AS wanted (code, position)
        JOIN django_events_event AS event
          ON event.source_id = fights.source_id
         AND event.code = wanted.code
         AND event.known_to IS NULL
        ORDER BY wanted.position, event.id
        LIMIT 1
    ) AS war ON true
)
SELECT
    zone_id AS id,
    zone_title AS title,
    count(DISTINCT named.id) AS fights,
    count(DISTINCT named.id) FILTER (WHERE is_ongoing) AS ongoing_fights,
    ST_AsGeoJSON(ST_Union(area), 2)::jsonb AS shape,
    (ST_AsGeoJSON(ST_Union(area) FILTER (WHERE is_ongoing), 2))::jsonb AS ongoing_shape,
    source.code AS source
FROM named
JOIN django_events_source AS source ON source.id = named.source_id
GROUP BY zone_id, zone_title, source.code

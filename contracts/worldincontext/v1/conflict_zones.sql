-- Where the fighting was around a day, war by war: the land near the known fights.
-- It is not a front line: no source gives those of every war.
-- $1 date: day. The fights are those of the 183 days before and after.
-- Some sources give battles, others all the fights of a month, or of a longer period ("fighting"). In the years that the
-- second ones cover, they replace the first ones, which only know the most famous battles.
-- One row per war, or per fight whose war is not known.
WITH covered AS MATERIALIZED (
    SELECT min(event.valid_from_earliest) AS since, max(event.valid_to_latest) AS until
    FROM django_events_event AS event
    JOIN django_events_category AS category ON category.id = event.category_id
    JOIN django_temporal_core_source AS source ON source.id = event.source_id
    WHERE category.code = 'fighting' AND source.is_published AND event.known_to IS NULL
),
fights AS MATERIALIZED (
    SELECT
        event.id,
        event.source_id,
        event.title,
        event.part_of,
        event.places,
        -- The share of its days that is in the time looked at: some fights are only known to be
        -- somewhere in a year.
        event.deaths::float8
            * (least(event.valid_to_latest, $1 + 184) - greatest(event.valid_from_earliest, $1 - 183))
            / (event.valid_to_latest - event.valid_from_earliest) AS deaths,
        category.code = 'fight' AS is_battle,
        -- Sure to be on that very day, or in that very month. With only a year, nobody knows.
        event.valid_from_latest <= $1 AND event.valid_to_earliest > $1 AS is_ongoing
    FROM django_events_event AS event
    JOIN django_events_category AS category ON category.id = event.category_id
    JOIN django_temporal_core_source AS source ON source.id = event.source_id
    CROSS JOIN covered
    WHERE category.code IN ('fight', 'fighting')
      AND source.is_published
      AND event.known_to IS NULL
      AND event.valid_from_earliest <= $1 + 183
      AND event.valid_to_latest > $1 - 183
      AND (
        category.code = 'fighting'
        OR covered.since IS NULL
        OR event.valid_from_earliest < covered.since
        OR event.valid_from_earliest >= covered.until
      )
),
named AS MATERIALIZED (
    SELECT
        fights.*,
        -- The months of a war that is not recorded still belong together.
        coalesce(
            war.id::text,
            CASE WHEN NOT fights.is_battle THEN fights.part_of ->> 0 END,
            fights.id::text
        ) AS zone,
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
),
spots AS MATERIALIZED (
    SELECT DISTINCT
        named.zone,
        named.source_id,
        named.is_ongoing,
        place.longitude,
        place.latitude,
        -- Battles are few: a small circle around each would hide how far the war went.
        CASE WHEN named.is_battle THEN 150000 ELSE 75000 END AS radius
    FROM named
    CROSS JOIN LATERAL jsonb_array_elements(named.places) AS wanted (item)
    CROSS JOIN LATERAL (
        SELECT longitude, latitude, area_km2
        FROM django_temporal_core_place
        WHERE scheme = wanted.item ->> 'scheme' AND code = wanted.item ->> 'code'
        LIMIT 1
    ) AS place
    WHERE place.latitude IS NOT NULL
      -- The middle of a region says nothing about where the fight was.
      AND (place.area_km2 IS NULL OR place.area_km2 < 10000)
),
shapes AS (
    SELECT
        zone,
        source_id,
        ST_Union(area) AS shape,
        ST_Union(area) FILTER (WHERE is_ongoing) AS ongoing_shape
    FROM (
        SELECT
            zone,
            source_id,
            is_ongoing,
            ST_Buffer(
                ST_MakePoint(longitude::float8, latitude::float8)::geography, radius, 'quad_segs=4'
            )::geometry AS area
        FROM spots
    ) AS circles
    GROUP BY zone, source_id
)
SELECT
    min(named.zone_id) AS id,
    min(named.zone_title) AS title,
    count(*) FILTER (WHERE named.is_battle) AS fights,
    count(*) FILTER (WHERE named.is_battle AND named.is_ongoing) AS ongoing_fights,
    round(sum(named.deaths) FILTER (WHERE NOT named.is_battle))::bigint AS deaths,
    ST_AsGeoJSON(shapes.shape, 2)::jsonb AS shape,
    ST_AsGeoJSON(shapes.ongoing_shape, 2)::jsonb AS ongoing_shape,
    source.code AS source
FROM named
JOIN shapes ON shapes.zone = named.zone AND shapes.source_id = named.source_id
JOIN django_temporal_core_source AS source ON source.id = named.source_id
GROUP BY named.zone, shapes.shape, shapes.ongoing_shape, source.code

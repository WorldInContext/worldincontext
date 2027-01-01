-- The best known discoveries and works, with their authors.
-- $1 date: day. It also chooses the outline of the territory.
-- $2 text: code of a domain of the biographies.
-- $3 uuid: only those of this territory, inside its outline on that day, or NULL for the world.
-- $4 text: key of the perspective that draws the outline.
-- $5 text: "decade" for those of the ten years before that day, "past" for all those made before
--          it, or "all" for every time and for those that nobody dates.
-- $6 integer: number of creations. "total" counts all of them.
-- One without a place is only in the list of the world.
-- When several sources describe one, the best placed one is used, with a rule like those of people.sql.
WITH ranked AS (
    SELECT
        source.id,
        source.code,
        subject.kind,
        row_number() OVER (
            PARTITION BY subject.kind
            ORDER BY
                rule.position NULLS LAST,
                CASE rule.authority
                    WHEN 'official' THEN 0 WHEN 'international' THEN 1 WHEN 'community' THEN 2
                    ELSE 3
                END,
                source.code
        ) AS place
    FROM django_temporal_core_source AS source
    CROSS JOIN (VALUES ('creation')) AS subject (kind)
    LEFT JOIN django_data_coverage_dataset AS dataset ON dataset.code = source.code
    LEFT JOIN django_data_coverage_sourcerule AS rule
      ON rule.dataset_id = dataset.id
     AND rule.domain = 'biographies'
     AND rule.subject_kind = subject.kind
     AND rule.subject_key = ''
    WHERE source.is_published
),
told AS (
    SELECT DISTINCT ON (creation.code)
        creation.code, creation.name, creation.description, creation.domain, creation.authors,
        creation.movement, creation.made, creation.place_kind, creation.location,
        creation.latitude, creation.longitude, creation.url, ranked.code AS source,
        creation.valid_from_earliest, creation.valid_from_latest, creation.valid_from_precision,
        -- The sources do not count the same way: only the largest number is used.
        max(creation.renown) OVER (PARTITION BY creation.code) AS fame
    FROM django_biographies_creation AS creation
    JOIN ranked ON ranked.id = creation.source_id
    WHERE creation.known_to IS NULL
    ORDER BY creation.code, ranked.place, creation.id
),
chosen AS MATERIALIZED (
    SELECT
        told.*,
        ST_SetSRID(ST_MakePoint(longitude::float8, latitude::float8), 4326) AS point,
        -- Before the first day of the map, the start is open.
        coalesce(valid_from_latest <= $1, valid_from_precision = 'open') AS certain
    FROM told
    WHERE domain = $2
      AND (
        $5 = 'all'
        OR valid_from_earliest <= $1
            AND ($5 = 'past' OR valid_from_earliest > $1 - interval '10 years')
        OR valid_from_precision = 'open' AND $5 = 'past'
      )
),
drawn AS (
    SELECT shape.territory_id, shape.geometry
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE $3 IS NOT NULL
      AND perspective.key = $4
      AND shape.known_to IS NULL
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
),
outline AS MATERIALIZED (
    SELECT geometry, ST_Expand(ST_Envelope(geometry), 0.1) AS box FROM drawn WHERE territory_id = $3
),
pieces AS MATERIALIZED (
    -- Small pieces: a point is compared with a few of them, not with a whole coast.
    SELECT ST_Subdivide(geometry, 64) AS geometry FROM outline
),
town AS (
    SELECT DISTINCT chosen.point
    FROM chosen
    JOIN outline ON chosen.point && outline.box
),
near AS MATERIALIZED (
    SELECT town.point, bool_or(ST_Intersects(pieces.geometry, town.point)) AS is_inside
    FROM town
    JOIN pieces ON ST_DWithin(pieces.geometry, town.point, 0.1)
    GROUP BY town.point
),
inside AS MATERIALIZED (
    -- The outlines are simplified: a port can be drawn in the sea, a little further than the coast.
    SELECT near.point
    FROM near
    WHERE near.is_inside
       OR NOT EXISTS (SELECT 1 FROM drawn WHERE ST_Intersects(drawn.geometry, near.point))
),
listed AS (
    SELECT
        code, name, description, authors, movement, made, place_kind, location, latitude, longitude,
        url, source, certain AS certainly_valid,
        count(*) OVER () AS total,
        row_number() OVER (ORDER BY fame DESC, code) AS place_in_list
    FROM chosen
    WHERE $3 IS NULL OR point IN (SELECT point FROM inside)
)
SELECT * FROM listed WHERE place_in_list <= $6

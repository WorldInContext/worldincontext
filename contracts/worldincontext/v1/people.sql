-- The best known people, each at one place of their life.
-- $1 date: day. It also chooses the outline of the territory.
-- $2 text: code of a domain of the biographies.
-- $3 uuid: only those of this territory, inside its outline on that day, or NULL for the world.
-- $4 text: key of the perspective that draws the outline.
-- $5 text: "birth" to put them where they were born, whatever the day, or "life": where they were
--          last known to be on that day, or anywhere they ever were when $6 is "all".
-- $6 text: "day" for those who were alive on that day, or "all" for every time.
-- $7 integer: number of people. "total" counts all of them.
-- Someone without a place is only in the list of the world.
-- When several sources describe someone, the best placed one in the rules of the coverage is used:
-- the source of a country, then an impartial one, then the others. The people and the steps have
-- their own rules: a source can be right about a prize, and only know a name in English.
WITH ranked AS (
    SELECT
        source.id,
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
    CROSS JOIN (VALUES ('person'), ('step')) AS subject (kind)
    LEFT JOIN django_data_coverage_dataset AS dataset ON dataset.code = source.code
    LEFT JOIN django_data_coverage_sourcerule AS rule
      ON rule.dataset_id = dataset.id
     AND rule.domain = 'biographies'
     AND rule.subject_kind = subject.kind
     AND rule.subject_key = ''
    WHERE source.is_published
),
told AS (
    SELECT DISTINCT ON (person.code)
        person.code, person.name, person.description, person.born, person.died, person.domains,
        -- The sources do not count the same way: only the largest number is used.
        max(person.renown) OVER (PARTITION BY person.code) AS renown,
        person.valid_from_earliest, person.valid_from_latest, person.valid_from_precision,
        person.valid_to_earliest, person.valid_to_latest, person.valid_to_precision
    FROM django_biographies_person AS person
    JOIN ranked ON ranked.id = person.source_id AND ranked.kind = 'person'
    WHERE person.known_to IS NULL
    ORDER BY person.code, ranked.place, person.id
),
chosen AS MATERIALIZED (
    SELECT
        told.*,
        (
            valid_from_precision <> 'unknown'
            AND valid_to_precision <> 'unknown'
            AND (valid_from_latest IS NULL OR valid_from_latest <= $1)
            AND (valid_to_earliest IS NULL OR valid_to_earliest > $1)
        ) AS certain
    FROM told
    WHERE domains @> to_jsonb($2::text)
      AND (
        $6 = 'all'
        OR (valid_from_earliest IS NULL OR valid_from_earliest <= $1)
        AND (valid_to_latest IS NULL OR valid_to_latest > $1)
      )
),
spot AS MATERIALIZED (
    -- The places to look at, from the one to prefer.
    SELECT
        chosen.code, step.kind, step.location, step.latitude, step.longitude,
        ST_SetSRID(ST_MakePoint(step.longitude::float8, step.latitude::float8), 4326) AS point,
        row_number() OVER (
            PARTITION BY chosen.code
            ORDER BY
                CASE WHEN $6 = 'day' AND step.valid_from_earliest <= $1
                    THEN step.valid_from_earliest END DESC NULLS LAST,
                array_position(ARRAY['birth', 'work', 'study', 'residence', 'death'], step.kind::text),
                -- The last step of a year is not known: the one that is not over yet comes first.
                step.valid_to_latest DESC NULLS LAST,
                ranked.place,
                step.id
        ) AS place
    FROM chosen
    JOIN django_biographies_step AS step ON step.person = chosen.code AND step.known_to IS NULL
    JOIN ranked ON ranked.id = step.source_id AND ranked.kind = 'step'
    WHERE step.latitude IS NOT NULL
      AND (
        step.kind = 'birth'
        OR $5 = 'life' AND ($6 = 'all' OR step.valid_from_earliest <= $1)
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
    SELECT DISTINCT spot.point
    FROM spot
    JOIN outline ON spot.point && outline.box
    WHERE spot.place = 1 OR $6 = 'all'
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
seen AS (
    SELECT DISTINCT ON (code) code, kind, location, latitude, longitude
    FROM spot
    WHERE (place = 1 OR $6 = 'all')
      AND ($3 IS NULL OR point IN (SELECT point FROM inside))
    ORDER BY code, place
),
listed AS (
    SELECT
        chosen.code, chosen.name, chosen.description, chosen.born, chosen.died,
        coalesce(seen.kind, '') AS place_kind,
        coalesce(seen.location, '') AS location,
        seen.latitude,
        seen.longitude,
        chosen.certain AS certainly_valid,
        count(*) OVER () AS total,
        row_number() OVER (ORDER BY chosen.renown DESC, chosen.code) AS place_in_list
    FROM chosen
    LEFT JOIN seen USING (code)
    WHERE $3 IS NULL OR seen.code IS NOT NULL
)
SELECT * FROM listed WHERE place_in_list <= $7

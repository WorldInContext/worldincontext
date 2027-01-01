-- What readers can find by its name, the best first. See python/backoffice, search/collect.py.
-- $1 text: the words, as a tsquery.
-- $2 text: the same words in order, as the spellings are written.
-- $3 date: day consulted. What did not exist is shown on the closest day when it did.
-- $4 text: language of the names.
-- $5 text: key of the map that is open, or NULL. It is kept if it draws the territory.
-- $6 text: only this kind, or NULL for all.
-- $7 integer: how many of each kind. "total" counts all of them.
-- A whole name comes before the start of a name, and that before words inside of it.
WITH matched AS (
    SELECT
        entry.id, entry.kind,
        entry.weight + CASE
            WHEN strpos(entry.spellings, '|' || $2 || '|') > 0 THEN 3000
            WHEN strpos(entry.spellings, '|' || $2 || ' ') > 0 THEN 2000
            WHEN strpos(entry.spellings, '|' || $2) > 0 THEN 1000
            ELSE 0
        END AS score,
        length(entry.name) AS size
    FROM search_entry AS entry
    -- The same expression as the index.
    WHERE array_to_tsvector(regexp_split_to_array(btrim(entry.spellings, '|'), '[| ]+'))
            @@ $1::tsquery
      AND ($6 IS NULL OR entry.kind = $6)
),
placed AS (
    SELECT
        id, score,
        row_number() OVER (PARTITION BY kind ORDER BY score DESC, size, id) AS place,
        count(*) OVER (PARTITION BY kind) AS total
    FROM matched
)
SELECT
    row_number() OVER (ORDER BY placed.score DESC, placed.place, entry.kind) AS position,
    placed.total,
    entry.kind,
    split_part(entry.key, '#', 1) AS key,
    entry.nature,
    coalesce(entry.translations -> $4 ->> 0, entry.name) AS name,
    coalesce(entry.translations -> $4 ->> 1, entry.detail) AS detail,
    entry.first_day,
    entry.last_day,
    showing.day,
    map.perspective,
    map.entered
FROM placed
JOIN search_entry AS entry ON entry.id = placed.id
CROSS JOIN LATERAL (
    SELECT greatest(entry.first_day, least(entry.last_day, $3)) AS day
) AS showing
LEFT JOIN LATERAL (
    -- The way to a territory on that day: from the whole map that draws one around it, or the
    -- territory itself, through those whose parts are shown.
    WITH RECURSIVE step AS (
        SELECT
            0 AS depth, NULL::text AS perspective,
            CASE
                WHEN entry.kind IN ('country', 'division', 'city')
                    THEN split_part(entry.key, '#', 1)::uuid
            END AS within
        UNION ALL
        SELECT step.depth + 1, found.perspective, found.within
        FROM step
        CROSS JOIN LATERAL (
            SELECT
                drawn.key::text AS perspective,
                CASE WHEN drawn.key IS DISTINCT FROM $5 THEN (
                    SELECT part.object_id
                    FROM geography_territoryrelation AS part
                    JOIN geography_relationtype AS type
                      ON type.id = part.type_id AND type.key = 'part-of'
                    WHERE part.subject_id = shape.territory_id
                      AND part.perspective_id = shape.perspective_id
                      AND part.known_to IS NULL
                      AND (part.valid_from_earliest IS NULL
                        OR part.valid_from_earliest <= showing.day)
                      AND (part.valid_to_latest IS NULL OR part.valid_to_latest > showing.day)
                    -- A department is in its region and in its country: all those of the country
                    -- are shown.
                    ORDER BY
                        EXISTS (
                            SELECT FROM geography_territoryrelation AS above
                            WHERE above.subject_id = part.object_id
                              AND above.type_id = part.type_id
                              AND above.known_to IS NULL
                        ),
                        part.object_id
                    LIMIT 1
                ) END AS within
            FROM geography_geometryversion AS shape
            JOIN geography_perspective AS drawn ON drawn.id = shape.perspective_id
            WHERE shape.territory_id = step.within
              AND shape.known_to IS NULL
              AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= showing.day)
              AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > showing.day)
            ORDER BY
                drawn.key IS NOT DISTINCT FROM $5 DESC,
                -- The others are what a single source says.
                starts_with(drawn.key, 'reference') DESC,
                drawn.key
            LIMIT 1
        ) AS found
        WHERE step.within IS NOT NULL AND step.depth < 5
    )
    SELECT
        min(perspective) FILTER (WHERE within IS NULL) AS perspective,
        coalesce(
            jsonb_agg(
                jsonb_build_object('territory_id', within, 'perspective', perspective)
                ORDER BY depth DESC
            ) FILTER (WHERE within IS NOT NULL AND depth > 0),
            '[]'
        ) AS entered
    FROM step
) AS map ON true
WHERE placed.place <= $7

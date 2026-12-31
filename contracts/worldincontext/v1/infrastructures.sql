-- The infrastructures of one kind that are points, on a day: the largest and most important first.
-- $1 date: day.
-- $2 text: code of the kind, such as airports.
-- $3 uuid: only those inside the outline of this territory on that day, or NULL for the world.
-- $4 text: key of the perspective that draws the outline.
-- $5 integer: how many. "total" counts all of them.
-- Many sources do not say since when: they are then only shown from a day on which the source
-- saw them, or on a day when a published source counts their traffic: an airport with passengers
-- was open. When a source stopped looking, they are certain until its last edition.
-- "record" is the same in all the versions of an infrastructure: it is the key of its figures.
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
busy AS MATERIALIZED (
    SELECT DISTINCT record.subject_key
    FROM django_data_coverage_coveragerecord AS record
    WHERE record.subject_kind = 'infrastructure'
      AND record.audience = ''
      AND record.stage = 'published'
      AND (record.valid_from IS NULL OR record.valid_from <= $1)
      AND (record.valid_to IS NULL OR record.valid_to > $1)
),
found AS (
    SELECT
        one.id,
        one.record_id,
        one.code,
        one.name,
        one.place,
        one.owner,
        one.size,
        one.shape,
        one.valid_from_earliest,
        one.valid_from_latest,
        one.valid_from_precision,
        one.valid_to_earliest,
        one.valid_to_latest,
        one.valid_to_precision,
        one.published_on,
        one.seen_on,
        one.evidence,
        category.code AS category,
        source.code AS source,
        count(*) OVER () AS total,
        row_number() OVER (ORDER BY one.size DESC NULLS LAST, one.rank, one.name, one.id) AS place_in_list
    FROM django_infrastructures_infrastructure AS one
    JOIN django_infrastructures_category AS category ON category.id = one.category_id
    JOIN django_infrastructures_kind AS kind ON kind.id = category.kind_id
    JOIN django_infrastructures_source AS source ON source.id = one.source_id
    WHERE kind.code = $2
      AND NOT kind.is_line
      AND source.is_published
      AND one.known_to IS NULL
      AND (one.valid_from_earliest IS NULL OR one.valid_from_earliest <= $1)
      AND (
        one.valid_from_precision <> 'unknown'
        OR one.seen_on <= $1
        OR one.record_id::text IN (SELECT subject_key FROM busy)
      )
      AND (one.valid_to_latest IS NULL OR one.valid_to_latest > $1)
      AND ($3 IS NULL OR EXISTS (
        SELECT 1 FROM outline WHERE ST_Intersects(outline.geometry, one.shape)
      ))
)
SELECT
    id,
    record_id AS record,
    place_in_list,
    total,
    category,
    code,
    name,
    place,
    owner,
    size::text AS size,
    ST_X(shape)::numeric AS longitude,
    ST_Y(shape)::numeric AS latitude,
    valid_from_earliest,
    valid_from_latest,
    valid_from_precision,
    valid_to_earliest,
    valid_to_latest,
    valid_to_precision,
    seen_on,
    (
        (valid_from_latest IS NULL OR valid_from_latest <= $1)
        AND (valid_to_earliest IS NULL OR valid_to_earliest > $1)
        AND (valid_to_precision <> 'unknown' OR published_on >= $1)
    ) IS TRUE AS certainly_valid,
    evidence,
    source
FROM found
WHERE place_in_list <= $5

-- Public works SQL contract, version 1: the works of a place on a day.
-- $1 bigint: id of the place, or NULL for the works without a place.
-- $2 date, $3 text, $4 text: see places.sql.
-- A city can have thousands of them: only the 1000 with the largest amounts are given, by "rank",
-- and "total" says how many there are. An amount of another currency is not converted.
SELECT
    work.id,
    work.reference,
    work.title,
    work.owner_name,
    work.program,
    work.category_scheme,
    work.category_code,
    work.amounts,
    work.contractors,
    work.valid_from_earliest,
    work.valid_from_latest,
    work.valid_from_precision,
    work.valid_to_earliest,
    work.valid_to_latest,
    work.valid_to_precision,
    (
        work.valid_from_precision <> 'unknown'
        AND work.valid_to_precision <> 'unknown'
        AND (work.valid_from_latest IS NULL OR work.valid_from_latest <= $2)
        AND (work.valid_to_earliest IS NULL OR work.valid_to_earliest > $2)
    ) AS certainly_valid,
    work.published_on,
    source.code AS source,
    row_number() OVER by_amount AS rank,
    count(*) OVER () AS total
FROM django_public_works_work AS work
JOIN django_public_works_source AS source ON source.id = work.source_id
CROSS JOIN LATERAL (
    SELECT max((amount ->> 'value')::numeric) AS value
    FROM jsonb_array_elements(work.amounts) AS amount
) AS largest
WHERE source.is_published
  AND ($4 IS NULL OR source.nature = $4)
  AND work.known_to IS NULL
  AND work.place_id IS NOT DISTINCT FROM $1
  AND (work.valid_from_earliest IS NULL OR work.valid_from_earliest <= $2)
  AND (work.valid_to_latest IS NULL OR work.valid_to_latest > $2)
  AND ($3 IS NULL OR EXISTS (
    SELECT FROM unnest(string_to_array($3, ',')) AS wanted (words)
    WHERE strpos(work.title_search, wanted.words) > 0
  ))
WINDOW by_amount AS (ORDER BY largest.value DESC NULLS LAST, work.id)
ORDER BY rank
LIMIT 1000

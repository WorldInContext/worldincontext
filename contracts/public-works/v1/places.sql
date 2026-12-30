-- Public works SQL contract, version 1: the places with works on a day, and how many.
-- $1 date: a day of the period of the works.
-- $2 text: words to find in the titles, in the form of searchable.json, or NULL for all works.
--          Alternatives are separated by commas: 'giratoire,rond point' finds either.
-- $3 text: nature of the sources, works, purchases or grants, or NULL for all of them.
-- One row per place, even without a point, and one with a NULL id for the works without a place.
SELECT
    place.id,
    place.scheme,
    place.code,
    place.name,
    place.level,
    place.latitude,
    place.longitude,
    place.citation,
    count(*) AS works
FROM django_public_works_work AS work
JOIN django_public_works_source AS source ON source.id = work.source_id
LEFT JOIN django_public_works_place AS place ON place.id = work.place_id
WHERE source.is_published
  AND ($3 IS NULL OR source.nature = $3)
  AND work.known_to IS NULL
  AND (work.valid_from_earliest IS NULL OR work.valid_from_earliest <= $1)
  AND (work.valid_to_latest IS NULL OR work.valid_to_latest > $1)
  AND ($2 IS NULL OR EXISTS (
    SELECT FROM unnest(string_to_array($2, ',')) AS wanted (words)
    WHERE strpos(work.title_search, wanted.words) > 0
  ))
GROUP BY place.id

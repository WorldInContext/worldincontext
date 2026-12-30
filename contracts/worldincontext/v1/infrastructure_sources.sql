-- The published sources of a kind of infrastructures. Always show them: some licences require it.
-- $1 text: code of the kind.
-- "first_day" is the first day with something to show.
SELECT
    source.code,
    source.name,
    source.publisher,
    source.url,
    source.license,
    source.note,
    min(
        CASE WHEN one.valid_from_precision = 'unknown' THEN one.seen_on
             ELSE one.valid_from_earliest END
    ) AS first_day
FROM django_infrastructures_source AS source
JOIN django_infrastructures_infrastructure AS one ON one.source_id = source.id
JOIN django_infrastructures_category AS category ON category.id = one.category_id
JOIN django_infrastructures_kind AS kind ON kind.id = category.kind_id
WHERE source.is_published
  AND one.known_to IS NULL
  AND kind.code = $1
GROUP BY source.id

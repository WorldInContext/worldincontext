-- Public works SQL contract, version 1: the published sources and the period of their works.
-- $1 text: nature of the works, works, purchases or grants, or NULL for all of them:
--          a source then has one row for each of its natures.
-- The days are NULL when the works have no limit on that side. Show the sources with the works:
-- their licences require it.
SELECT
    source.code,
    source.name,
    source.publisher,
    source.url,
    source.license,
    source.note,
    work.nature,
    CASE WHEN bool_or(work.valid_from_earliest IS NULL) THEN NULL
         ELSE min(work.valid_from_earliest) END AS first_day,
    CASE WHEN bool_or(work.valid_to_latest IS NULL) THEN NULL
         ELSE max(work.valid_to_latest) - 1 END AS last_day
FROM django_temporal_core_source AS source
JOIN django_public_works_work AS work ON work.source_id = source.id
WHERE source.is_published
  AND ($1 IS NULL OR work.nature = $1)
  AND work.known_to IS NULL
GROUP BY source.id, work.nature

-- Heritage SQL contract, version 1: the kinds that have sites, and the first day of each.
-- first_day is NULL when a site of the kind has no known start.
SELECT
    kind.code,
    kind.name,
    kind.description,
    kind.position,
    CASE WHEN bool_or(site.valid_from_earliest IS NULL) THEN NULL
         ELSE min(site.valid_from_earliest) END AS first_day
FROM django_heritage_kind AS kind
JOIN django_heritage_site AS site ON site.kind_id = kind.id
JOIN django_temporal_core_source AS source ON source.id = site.source_id
WHERE source.is_published
  AND site.known_to IS NULL
GROUP BY kind.id

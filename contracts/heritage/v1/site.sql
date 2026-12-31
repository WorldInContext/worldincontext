-- Heritage SQL contract, version 1: everything that is known of a site.
-- $1 bigint: id of the site.
-- $2 date: day to judge the certainty.
SELECT
    site.id,
    kind.code AS kind,
    site.name,
    site.nature,
    site.location,
    site.starts_when,
    site.built,
    site.protections,
    site.url,
    site.valid_from_earliest,
    site.valid_from_latest,
    site.valid_from_precision,
    site.valid_to_earliest,
    site.valid_to_latest,
    site.valid_to_precision,
    (
        site.valid_from_precision <> 'unknown'
        AND site.valid_to_precision <> 'unknown'
        AND (site.valid_from_latest IS NULL OR site.valid_from_latest <= $2)
        AND (site.valid_to_earliest IS NULL OR site.valid_to_earliest > $2)
    ) AS certainly_valid,
    source.code AS source
FROM django_heritage_site AS site
JOIN django_heritage_kind AS kind ON kind.id = site.kind_id
JOIN django_temporal_core_source AS source ON source.id = site.source_id
WHERE source.is_published
  AND site.known_to IS NULL
  AND site.id = $1

-- Heritage SQL contract, version 1: the sites of a kind on a day.
-- $1 date: a day of the period of the sites.
-- $2 text: code of the kind.
SELECT
    site.id,
    site.name,
    site.nature,
    site.location,
    site.latitude,
    site.longitude,
    site.renown,
    (
        site.valid_from_precision <> 'unknown'
        AND site.valid_to_precision <> 'unknown'
        AND (site.valid_from_latest IS NULL OR site.valid_from_latest <= $1)
        AND (site.valid_to_earliest IS NULL OR site.valid_to_earliest > $1)
    ) AS certainly_valid
FROM django_heritage_site AS site
JOIN django_heritage_kind AS kind ON kind.id = site.kind_id
JOIN django_temporal_core_source AS source ON source.id = site.source_id
WHERE source.is_published
  AND site.known_to IS NULL
  AND kind.code = $2
  AND (site.valid_from_earliest IS NULL OR site.valid_from_earliest <= $1)
  AND (site.valid_to_latest IS NULL OR site.valid_to_latest > $1)

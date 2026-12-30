-- The names on a day of the territories that have links.
-- $1 date: day of validity.
-- $2 text: language of the names.
-- Same rules as contracts/geography-core/v1/map.sql, for present knowledge.
SELECT
    name.territory_id,
    name.name,
    (
        name.valid_from_precision <> 'unknown'
        AND name.valid_to_precision <> 'unknown'
        AND (name.valid_from_latest IS NULL OR name.valid_from_latest <= $1)
        AND (name.valid_to_earliest IS NULL OR name.valid_to_earliest > $1)
    ) AS certainly_valid,
    name.id
FROM geography_territoryname AS name
JOIN django_links_party AS party
  ON party.kind = 'territory' AND party.key = CAST(name.territory_id AS text)
WHERE name.language = $2
  AND (name.valid_from_earliest IS NULL OR name.valid_from_earliest <= $1)
  AND (name.valid_to_latest IS NULL OR name.valid_to_latest > $1)
  AND name.known_to IS NULL

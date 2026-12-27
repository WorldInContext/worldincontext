-- Names in the other languages, of the territories without a name in the language asked.
-- $1 date: day of validity.
-- $2 text: language asked.
-- $3 uuid: territory, or NULL for all.
-- Same rules as contracts/geography-core/v1/map.sql, for present knowledge.
SELECT
    name.territory_id,
    name.id,
    name.language,
    name.name,
    (
        name.valid_from_precision <> 'unknown'
        AND name.valid_to_precision <> 'unknown'
        AND (name.valid_from_latest IS NULL OR name.valid_from_latest <= $1)
        AND (name.valid_to_earliest IS NULL OR name.valid_to_earliest > $1)
    ) AS certainly_valid
FROM geography_territoryname AS name
WHERE (name.territory_id = $3 OR $3 IS NULL)
  AND name.language <> $2
  AND (name.valid_from_earliest IS NULL OR name.valid_from_earliest <= $1)
  AND (name.valid_to_latest IS NULL OR name.valid_to_latest > $1)
  AND name.known_to IS NULL
  AND NOT EXISTS (
    SELECT FROM geography_territoryname AS asked
    WHERE asked.territory_id = name.territory_id
      AND asked.language = $2
      AND (asked.valid_from_earliest IS NULL OR asked.valid_from_earliest <= $1)
      AND (asked.valid_to_latest IS NULL OR asked.valid_to_latest > $1)
      AND asked.known_to IS NULL
  )

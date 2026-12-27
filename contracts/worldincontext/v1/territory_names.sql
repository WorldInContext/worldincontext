-- Names of one territory on a day, by the rules of contracts/geography-core/v1/map.sql.
-- $1 uuid: territory.
-- $2 date: day of validity.
-- $3 text: language.
-- Several names are possible when their dates are uncertain; the certain ones come first.
SELECT
    name.id,
    name.name,
    (
        name.valid_from_precision <> 'unknown'
        AND name.valid_to_precision <> 'unknown'
        AND (name.valid_from_latest IS NULL OR name.valid_from_latest <= $2)
        AND (name.valid_to_earliest IS NULL OR name.valid_to_earliest > $2)
    ) AS certainly_valid
FROM geography_territoryname AS name
WHERE name.territory_id = $1
  AND name.language = $3
  AND (name.valid_from_earliest IS NULL OR name.valid_from_earliest <= $2)
  AND (name.valid_to_latest IS NULL OR name.valid_to_latest > $2)
  AND name.known_to IS NULL

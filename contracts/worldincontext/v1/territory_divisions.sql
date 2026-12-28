-- What each territory is divided into on a day, as known now: how many parts, by perspective.
-- $1 date: day of validity.
-- Same parts as contracts/geography-core/v1/map.sql shows inside a territory.
SELECT
    part.object_id AS territory_id,
    perspective.key AS perspective,
    count(DISTINCT part.subject_id) AS territories
FROM geography_territoryrelation AS part
JOIN geography_relationtype AS type ON type.id = part.type_id
JOIN geography_perspective AS perspective ON perspective.id = part.perspective_id
WHERE type.key = 'part-of'
  AND (part.valid_from_earliest IS NULL OR part.valid_from_earliest <= $1)
  AND (part.valid_to_latest IS NULL OR part.valid_to_latest > $1)
  AND part.known_to IS NULL
GROUP BY part.object_id, perspective.key

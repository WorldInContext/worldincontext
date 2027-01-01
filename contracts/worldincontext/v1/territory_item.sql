-- The Wikidata item of a territory on a day. One row at most.
-- $1 uuid: territory.
-- $2 date: day of validity. A country can have had another item under a former regime.
-- A historical atlas sometimes gives a related item, such as a king or a war. So a code of the past
-- is only used if a second source gives it, or if Wikidata named the territory with it: see
-- WikidataNames in python/backoffice. Towns and regions have schemes of their own. Without a
-- code, the page of an emblem says which item bears it.
WITH item AS (
    SELECT
        known.code,
        (
            known.valid_from_precision <> 'unknown'
            AND known.valid_to_precision <> 'unknown'
            AND (known.valid_from_latest IS NULL OR known.valid_from_latest <= $2)
            AND (known.valid_to_earliest IS NULL OR known.valid_to_earliest > $2)
        ) AS certain,
        known.source, known.valid_from_earliest, known.valid_to_latest
    FROM geography_territorycode AS known
    JOIN geography_codescheme AS scheme
      ON scheme.id = known.scheme_id
     AND scheme.key IN ('wikidata', 'wikidata-region', 'wikidata-division', 'wikidata-place')
    WHERE known.territory_id = $1 AND known.known_to IS NULL
),
found AS (
    SELECT item.code, CASE WHEN item.certain THEN 0 ELSE 1 END AS place
    FROM item
    WHERE (item.valid_from_earliest IS NULL OR item.valid_from_earliest <= $2)
      AND (item.valid_to_latest IS NULL OR item.valid_to_latest > $2)
      AND (
        item.valid_to_latest IS NULL
        OR EXISTS (
            SELECT 1 FROM item AS other WHERE other.code = item.code AND other.source <> item.source
        )
        OR EXISTS (
            SELECT 1
            FROM geography_territoryname AS name
            WHERE name.territory_id = $1
              AND name.known_to IS NULL
              AND name.source LIKE '%wikidata.org/wiki/' || item.code
        )
      )
    UNION ALL
    SELECT substring(emblem.source FROM '^https://www\.wikidata\.org/wiki/(Q[0-9]+)#'), 2
    FROM geography_territoryemblem AS emblem
    WHERE emblem.territory_id = $1
      AND emblem.known_to IS NULL
      AND NOT EXISTS (SELECT 1 FROM item)
)
SELECT code AS wikidata, min(place) AS place
FROM found
WHERE code ~ '^Q[1-9][0-9]*$'
GROUP BY code
ORDER BY min(place), code
LIMIT 1

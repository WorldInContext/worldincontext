-- The flags and coats of arms of a territory on a day, with the image and its credit.
-- $1 uuid: territory.
-- $2 date: day of validity.
-- Of each kind, only the best known: those certainly in use that day, or else those in a
-- transition whose day is not known, or else those without any date.
WITH possible AS (
    SELECT
        emblem.id,
        emblem.kind,
        emblem.image,
        emblem.is_unofficial,
        emblem.source,
        emblem.valid_from_earliest,
        emblem.valid_from_latest,
        emblem.valid_from_precision,
        emblem.valid_to_earliest,
        emblem.valid_to_latest,
        emblem.valid_to_precision,
        CASE
            WHEN emblem.valid_from_precision = 'unknown' OR emblem.valid_to_precision = 'unknown'
                THEN 2
            WHEN (emblem.valid_from_latest IS NULL OR emblem.valid_from_latest <= $2)
                AND (emblem.valid_to_earliest IS NULL OR emblem.valid_to_earliest > $2)
                THEN 0
            ELSE 1
        END AS doubt
    FROM geography_territoryemblem AS emblem
    WHERE emblem.territory_id = $1
      AND (emblem.valid_from_earliest IS NULL OR emblem.valid_from_earliest <= $2)
      AND (emblem.valid_to_latest IS NULL OR emblem.valid_to_latest > $2)
      AND emblem.known_to IS NULL
)
SELECT
    possible.id,
    possible.kind,
    possible.is_unofficial,
    possible.source AS evidence,
    possible.valid_from_earliest,
    possible.valid_from_latest,
    possible.valid_from_precision,
    possible.valid_to_earliest,
    possible.valid_to_latest,
    possible.valid_to_precision,
    possible.doubt = 0 AS certainly_valid,
    image.media_type,
    translate(encode(image.content, 'base64'), E'\n', '') AS content,
    image.author,
    image.license,
    image.license_url,
    image.page_url,
    image.restrictions
FROM possible
JOIN geography_emblemimage AS image ON image.key = possible.image
WHERE possible.doubt = (SELECT min(doubt) FROM possible AS other WHERE other.kind = possible.kind)

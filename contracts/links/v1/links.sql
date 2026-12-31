-- Links SQL contract, version 1: the links of one party on a day, in both directions.
-- $1 text: kind of the party.
-- $2 text: key of the party.
-- $3 date: day consulted.
-- Without a value, a link is given on the days when it is possibly valid. With one, it is given
-- if it is of the last period that the source knows by that day for this party, kind and
-- direction, unless that period started more than five years before. When the kind
-- "keeps_each_last", the last period is the one of each partner.
WITH side AS (
    SELECT link.id, link.destination_id AS partner_id, TRUE AS is_origin
    FROM django_links_link AS link
    JOIN django_links_party AS party ON party.id = link.origin_id
    WHERE party.kind = $1 AND party.key = $2 AND link.known_to IS NULL
    UNION ALL
    SELECT link.id, link.origin_id, FALSE
    FROM django_links_link AS link
    JOIN django_links_party AS party ON party.id = link.destination_id
    WHERE party.kind = $1 AND party.key = $2 AND link.known_to IS NULL
),
possible AS (
    SELECT
        link.id,
        link.source_id,
        link.kind_id,
        link.title,
        link.value,
        link.evidence,
        link.published_on,
        link.valid_from_earliest,
        link.valid_from_latest,
        link.valid_from_precision,
        link.valid_to_earliest,
        link.valid_to_latest,
        link.valid_to_precision,
        side.partner_id,
        side.is_origin,
        kind.unit <> '' AS has_value,
        RANK() OVER (
            PARTITION BY
                link.source_id, link.kind_id, side.is_origin,
                CASE WHEN kind.keeps_each_last THEN side.partner_id END
            ORDER BY link.valid_from_earliest DESC NULLS LAST
        ) AS age
    FROM side
    JOIN django_links_link AS link ON link.id = side.id
    JOIN django_links_kind AS kind ON kind.id = link.kind_id
    WHERE (link.valid_from_earliest IS NULL OR link.valid_from_earliest <= $3)
      AND (
        (kind.unit <> '' AND link.valid_from_earliest > $3 - INTERVAL '5 years')
        OR (kind.unit = '' AND (link.valid_to_latest IS NULL OR link.valid_to_latest > $3))
      )
)
SELECT
    possible.id,
    kind.code AS kind,
    kind.position AS kind_position,
    possible.is_origin,
    source.code AS source,
    partner.kind AS partner_kind,
    partner.key AS partner_key,
    partner.label AS partner_label,
    possible.title,
    possible.value,
    possible.evidence,
    possible.valid_from_earliest,
    possible.valid_from_latest,
    possible.valid_from_precision,
    possible.valid_to_earliest,
    possible.valid_to_latest,
    possible.valid_to_precision,
    (
        possible.valid_from_precision <> 'unknown'
        AND possible.valid_to_precision <> 'unknown'
        AND (possible.valid_from_latest IS NULL OR possible.valid_from_latest <= $3)
        AND (possible.valid_to_earliest IS NULL OR possible.valid_to_earliest > $3)
    ) AS certainly_valid,
    possible.published_on
FROM possible
JOIN django_links_kind AS kind ON kind.id = possible.kind_id
JOIN django_temporal_core_source AS source ON source.id = possible.source_id
JOIN django_links_party AS partner ON partner.id = possible.partner_id
WHERE source.is_published
  AND (NOT possible.has_value OR possible.age = 1)
ORDER BY
    kind.position, kind.code, possible.is_origin DESC, source.code,
    possible.value DESC NULLS LAST, partner.label, possible.id

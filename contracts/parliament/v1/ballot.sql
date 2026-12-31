-- Parliament SQL contract, version 1: one ballot, as known now.
-- $1 uuid: its record_id, which stays the same when the source corrects it.
SELECT
    ballot.record_id AS id,
    ballot.number,
    ballot.valid_from_earliest AS held_on,
    ballot.title,
    ballot.kind,
    ballot.outcome,
    ballot.detail,
    ballot.votes_for,
    ballot.votes_against,
    ballot.abstentions,
    ballot.required,
    ballot.url,
    ballot.known_from AS recorded_at,
    chamber.code AS chamber,
    chamber.name AS chamber_name,
    chamber.layout AS chamber_layout,
    legislature.name AS legislature,
    sitting.code AS sitting,
    text_chamber.code AS text_chamber,
    text.code AS text_code,
    text.title AS text_title,
    text.url AS text_url,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.url AS source_url,
    source.license AS source_license
FROM django_parliament_ballot AS ballot
JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
LEFT JOIN django_parliament_sitting AS sitting ON sitting.id = ballot.sitting_id
LEFT JOIN django_parliament_text AS text ON text.id = ballot.text_id
LEFT JOIN django_parliament_chamber AS text_chamber ON text_chamber.id = text.chamber_id
WHERE ballot.record_id = $1 AND ballot.known_to IS NULL AND source.is_published

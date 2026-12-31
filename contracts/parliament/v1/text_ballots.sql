-- Parliament SQL contract, version 1: the ballots of every chamber about a text.
-- $1 bigint: version of the text.
SELECT
    ballot.record_id AS id,
    ballot.valid_from_earliest AS held_on,
    chamber.name AS chamber_name,
    ballot.number,
    ballot.title,
    ballot.outcome,
    ballot.votes_for,
    ballot.votes_against,
    ballot.abstentions
FROM django_parliament_ballot AS ballot
JOIN django_parliament_text AS text ON text.id = ballot.text_id
JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
WHERE (text.id = $1 OR text.same_as_id = $1) AND ballot.known_to IS NULL
  AND source.is_published

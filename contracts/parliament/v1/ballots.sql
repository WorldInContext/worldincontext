-- Parliament SQL contract, version 1: the ballots held by a chamber on a day.
-- $1 text: code of the chamber.
-- $2 date: day.
-- Only the current version of each one: the others were corrected by their source.
SELECT
    ballot.record_id AS id,
    ballot.number,
    ballot.title,
    ballot.outcome,
    ballot.votes_for,
    ballot.votes_against,
    ballot.abstentions,
    source.code AS source
FROM django_parliament_ballot AS ballot
JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
WHERE chamber.code = $1
  AND ballot.valid_from_earliest = $2
  AND ballot.known_to IS NULL
  AND source.is_published

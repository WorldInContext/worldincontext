-- Parliament SQL contract, version 1: the last votes of a person until a day.
-- $1 text: scheme of the code of the person.
-- $2 text: code of the person.
-- $3 date: last day.
-- $4 integer: how many at most.
SELECT
    ballot.record_id AS ballot,
    ballot.id AS version,
    ballot.valid_from_earliest AS held_on,
    ballot.number,
    ballot.title,
    ballot.outcome,
    participant.name,
    parliament_group.name AS group_name,
    vote.position,
    vote.by_proxy,
    vote.intended,
    vote.reason,
    source.code AS source
FROM django_parliament_vote AS vote
JOIN django_parliament_participant AS participant ON participant.id = vote.participant_id
JOIN django_parliament_ballot AS ballot ON ballot.id = vote.ballot_id
JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
LEFT JOIN django_parliament_group AS parliament_group ON parliament_group.id = vote.group_id
WHERE participant.scheme = $1
  AND participant.code = $2
  AND ballot.known_to IS NULL
  AND source.is_published
  AND ballot.valid_from_earliest <= $3
ORDER BY ballot.valid_from_earliest DESC, ballot.id DESC
LIMIT $4

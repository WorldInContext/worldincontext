-- Parliament SQL contract, version 1: what each person voted.
-- $1 uuid: record_id of the ballot.
-- Someone who is not listed did not necessarily abstain: see ballot.detail.
SELECT
    participant.scheme,
    participant.code,
    participant.name,
    parliament_group.code AS group_code,
    vote.position,
    vote.by_proxy,
    vote.intended,
    vote.reason
FROM django_parliament_vote AS vote
JOIN django_parliament_ballot AS ballot ON ballot.id = vote.ballot_id
JOIN django_parliament_participant AS participant ON participant.id = vote.participant_id
LEFT JOIN django_parliament_group AS parliament_group ON parliament_group.id = vote.group_id
WHERE ballot.record_id = $1 AND ballot.known_to IS NULL

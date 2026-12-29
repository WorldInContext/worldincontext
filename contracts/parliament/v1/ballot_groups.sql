-- Parliament SQL contract, version 1: how each group voted, as the source counts it.
-- $1 uuid: record_id of the ballot.
SELECT
    parliament_group.code,
    parliament_group.name,
    parliament_group.short_name,
    parliament_group.color,
    parliament_group.place,
    result.position,
    result.members,
    result.votes_for,
    result.votes_against,
    result.abstentions
FROM django_parliament_groupresult AS result
JOIN django_parliament_ballot AS ballot ON ballot.id = result.ballot_id
JOIN django_parliament_group AS parliament_group ON parliament_group.id = result.group_id
WHERE ballot.record_id = $1 AND ballot.known_to IS NULL

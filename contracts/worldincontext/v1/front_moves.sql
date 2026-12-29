-- How the people who voted in two ballots voted in each of them.
-- $1 uuid: record_id of the first ballot.
-- $2 uuid: record_id of the second one.
-- Only votes: someone who is missing, or listed without voting, is not counted.
SELECT before.position AS was, after.position AS became, count(*) AS people
FROM django_parliament_vote AS before
JOIN django_parliament_ballot AS first ON first.id = before.ballot_id
JOIN django_parliament_vote AS after ON after.participant_id = before.participant_id
JOIN django_parliament_ballot AS second ON second.id = after.ballot_id
WHERE first.record_id = $1
  AND first.known_to IS NULL
  AND second.record_id = $2
  AND second.known_to IS NULL
  AND before.position <> 'not_voting'
  AND after.position <> 'not_voting'
GROUP BY before.position, after.position

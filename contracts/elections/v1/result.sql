-- Elections SQL contract, version 1: everything known of an election in one place.
-- $1 text: code of the election.
-- $2 text: type of the place.
-- $3 text: key of the place.
-- "votes" has every choice that the source gives there, the most voted for first.
SELECT
    result.label,
    result.registered,
    result.voters,
    result.blank,
    result.spoiled,
    result.expressed,
    result.published_on,
    (
        SELECT COALESCE(jsonb_agg(jsonb_build_object(
            'code', choice.code,
            'name', choice.name,
            'affiliation', affiliation.name,
            'color', COALESCE(affiliation.color, ''),
            'votes', item.value -> 'votes'
        ) ORDER BY item.position), '[]')
        FROM jsonb_array_elements(result.votes) WITH ORDINALITY AS item (value, position)
        JOIN django_elections_choice AS choice
          ON choice.election_id = election.id AND choice.code = item.value ->> 'choice'
        LEFT JOIN django_elections_affiliation AS affiliation
          ON affiliation.id = choice.affiliation_id
    ) AS votes
FROM django_elections_result AS result
JOIN django_elections_election AS election ON election.id = result.election_id
JOIN django_temporal_core_source AS source ON source.id = election.source_id
WHERE source.is_published
  AND result.known_to IS NULL
  AND election.code = $1
  AND result.place_kind = $2
  AND result.place_key = $3

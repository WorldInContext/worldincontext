-- Elections SQL contract, version 1: the elections that have results, and who came first.
-- The numbers are those of the place that votes, such as the whole country. They are NULL when
-- the source only gives the results of its parts.
-- "leading" has the choices with the most votes there: several if they are tied.
SELECT
    election.code,
    election.kind,
    election.name,
    election.round,
    election.question,
    election.held_on,
    election.place_key,
    election.note,
    source.code AS source,
    result.registered,
    result.voters,
    result.expressed,
    (
        SELECT COALESCE(jsonb_agg(jsonb_build_object(
            'code', choice.code,
            'name', choice.name,
            'affiliation', affiliation.name,
            'color', COALESCE(affiliation.color, ''),
            'votes', item -> 'votes'
        ) ORDER BY choice.code), '[]')
        FROM jsonb_array_elements(result.votes) AS item
        JOIN django_elections_choice AS choice
          ON choice.election_id = election.id AND choice.code = item ->> 'choice'
        LEFT JOIN django_elections_affiliation AS affiliation
          ON affiliation.id = choice.affiliation_id
        WHERE item -> 'votes' = result.votes -> 0 -> 'votes'
          AND item -> 'votes' <> '0'
    ) AS leading
FROM django_elections_election AS election
JOIN django_temporal_core_source AS source ON source.id = election.source_id
LEFT JOIN django_elections_result AS result
  ON result.election_id = election.id
 AND result.place_kind = election.place_kind
 AND result.place_key = election.place_key
 AND result.known_to IS NULL
WHERE source.is_published
  AND EXISTS (
    SELECT FROM django_elections_result AS known
    WHERE known.election_id = election.id AND known.known_to IS NULL
  )

-- Elections SQL contract, version 1: who came first in each place.
-- $1 text: code of the election, or NULL for all.
-- $2 text: type of the places.
-- $3 text: key of the place, or NULL for all. Give one of the two: there can be millions of rows.
-- $4 date: only the elections held until this day, or NULL for all.
-- "leading" is the same as in elections.sql.
SELECT
    election.code AS election,
    election.kind,
    election.name,
    election.round,
    election.held_on,
    result.place_key,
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
FROM django_elections_result AS result
JOIN django_elections_election AS election ON election.id = result.election_id
JOIN django_temporal_core_source AS source ON source.id = election.source_id
WHERE source.is_published
  AND result.known_to IS NULL
  AND ($1 IS NULL OR election.code = $1)
  AND result.place_kind = $2
  AND ($3 IS NULL OR result.place_key = $3)
  AND ($4 IS NULL OR election.held_on <= $4)

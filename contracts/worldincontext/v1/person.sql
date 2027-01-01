-- The usual name of a person, from a code. One row at most.
-- $1 text: scheme of the code.
-- $2 text: code.
-- Only someone that a published source shows: for a vote, a declaration of interests or an office.
-- The name of the chambers comes first: it is the one beside the votes.
SELECT found.name, found.place
FROM (
    SELECT participant.name, 1 AS place
    FROM django_parliament_participant AS participant
    WHERE participant.scheme = $1
      AND participant.code = $2
      AND (EXISTS (
            SELECT 1
            FROM django_parliament_vote AS vote
            JOIN django_parliament_ballot AS ballot ON ballot.id = vote.ballot_id
            JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
            WHERE vote.participant_id = participant.id
              AND ballot.known_to IS NULL
              AND source.is_published
        ) OR EXISTS (
            SELECT 1
            FROM django_parliament_declaration AS declaration
            JOIN django_temporal_core_source AS source ON source.id = declaration.source_id
            WHERE declaration.participant_id = participant.id AND source.is_published
        ))
    UNION ALL
    SELECT coalesce(kept.name, person.name), 2
    FROM django_mandates_identifierscheme AS scheme
    JOIN django_mandates_personcode AS known ON known.scheme_id = scheme.id
    JOIN django_mandates_person AS person ON person.id = known.person_id
    -- The row to use when two sources named one person.
    LEFT JOIN django_mandates_person AS kept ON kept.id = person.same_as_id
    WHERE scheme.key = $1
      AND known.code = $2
      AND EXISTS (
        SELECT 1
        FROM django_mandates_person AS same
        JOIN django_mandates_term AS term ON term.person_id = same.id
        JOIN django_temporal_core_source AS source ON source.id = term.source_id
        WHERE (same.id = coalesce(person.same_as_id, person.id)
            OR same.same_as_id = coalesce(person.same_as_id, person.id))
          AND term.known_to IS NULL
          AND source.is_published
    )
) AS found
ORDER BY found.place
LIMIT 1

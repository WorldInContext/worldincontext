-- The ballots that decide something on their own: on a whole text, on a part of a budget, on a
-- declaration of the government, on a motion of censure, and those that a chamber calls solemn.
-- Not those on an amendment, on one article among others or on the procedure.
-- $1 date: last day.
-- $2 date: first day.
-- The words are those of the two chambers of France. Those of another country are to be added here
-- when its ballots are imported: until then, none of its ballots makes a front page.
SELECT
    ballot.record_id AS id,
    ballot.number,
    ballot.valid_from_earliest AS held_on,
    ballot.title,
    ballot.kind = 'motion de censure' AS is_censure,
    ballot.kind = 'scrutin public solennel' AS is_solemn,
    ballot.outcome,
    ballot.votes_for,
    ballot.votes_against,
    ballot.abstentions,
    ballot.required,
    ballot.detail = 'full' AS names_everyone,
    chamber.code AS chamber,
    chamber.name AS chamber_name,
    chamber.place_key AS territory,
    source.code AS source,
    source.publisher AS publisher,
    source.license AS license
FROM django_parliament_ballot AS ballot
JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
WHERE ballot.valid_from_earliest BETWEEN $2 AND $1
  AND ballot.known_to IS NULL
  AND source.is_published
  AND chamber.place_kind = 'territory'
  AND (
    ballot.kind IN ('motion de censure', 'scrutin public solennel')
    OR ballot.title ~* concat(
        '^(sur )?(l[''’]ensemble (du|de l)|l[''’]article [^ ]+ constituant l[''’]ensemble (du|de l)',
        '|la (première|deuxième|seconde) partie (du|de l)|la proposition de (loi|résolution)',
        '|la déclaration )'
    )
  )

-- The usual name of a person, from a code. One row at most.
-- $1 text: scheme of the code.
-- $2 text: code.
-- Only someone that a source shows: for a vote, a declaration of interests, an office or a career.
-- The name of the chambers comes first: it is the one beside the votes.
-- "biography" is the code of the life of this person, if a source ties it to this code.
-- "wikidata" is the item of this person, whether the life is told or not.
WITH named AS (
    -- The record of a career that has this code: as its own, or as one that its sources give.
    SELECT coalesce(person.same_as_id, person.id) AS root_id
    FROM django_organizationatlas_organizationatlasperson AS person
    WHERE person.source = $1 AND person.code = $2
    UNION
    SELECT coalesce(person.same_as_id, person.id)
    FROM django_organizationatlas_organizationatlasdata AS item
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.id = item.data_type_id AND type.data_type = $1
    JOIN django_organizationatlas_organizationatlasreferencecategory AS category
      ON category.id = type.category_id AND category.name = 'Identifier'
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasperson'
    JOIN django_organizationatlas_organizationatlasperson AS person ON person.id = item.object_id
    WHERE item.value = $2
),
record AS (
    SELECT person.id, person.source, person.code
    FROM named
    JOIN django_organizationatlas_organizationatlasperson AS person
      ON person.id = named.root_id OR person.same_as_id = named.root_id
),
item AS (
    -- The Wikidata items that a source ties to this code.
    SELECT $2 AS code WHERE $1 = 'wikidata'
    UNION ALL
    SELECT other.code
    FROM django_mandates_personcode AS known
    JOIN django_mandates_identifierscheme AS scheme
      ON scheme.id = known.scheme_id AND scheme.key = $1
    JOIN django_mandates_person AS person ON person.id = known.person_id
    JOIN django_mandates_person AS same
      ON same.id = coalesce(person.same_as_id, person.id)
      OR same.same_as_id = coalesce(person.same_as_id, person.id)
    JOIN django_mandates_personcode AS other ON other.person_id = same.id
    JOIN django_mandates_identifierscheme AS wikidata
      ON wikidata.id = other.scheme_id AND wikidata.key = 'wikidata'
    WHERE known.code = $2
    UNION ALL
    SELECT record.code FROM record WHERE record.source = 'wikidata'
    UNION ALL
    SELECT item.value
    FROM record
    JOIN django_content_type AS owner
      ON owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasperson'
    JOIN django_organizationatlas_organizationatlasdata AS item
      ON item.content_type_id = owner.id AND item.object_id = record.id
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.id = item.data_type_id AND type.data_type = 'wikidata'
)
SELECT
    found.name, found.place,
    (
        SELECT life.code
        FROM django_biographies_person AS life
        JOIN django_temporal_core_source AS source
          ON source.id = life.source_id AND source.is_published
        WHERE life.known_to IS NULL
          AND life.code IN (SELECT item.code FROM item)
        ORDER BY life.code
        LIMIT 1
    ) AS biography,
    (
        SELECT item.code
        FROM item
        WHERE item.code ~ '^Q[1-9][0-9]*$'
        -- The one whose life is told, if there are several.
        ORDER BY
            NOT EXISTS (
                SELECT 1
                FROM django_biographies_person AS life
                JOIN django_temporal_core_source AS source
                  ON source.id = life.source_id AND source.is_published
                WHERE life.known_to IS NULL AND life.code = item.code
            ),
            item.code
        LIMIT 1
    ) AS wikidata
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
        ) OR EXISTS (
            -- A member who left for the government before any vote still has a career to read.
            SELECT 1
            FROM record
            JOIN django_content_type AS party
              ON party.app_label = 'django_organizationatlas'
             AND party.model = 'organizationatlasperson'
            JOIN django_organizationatlas_organizationatlaspartyrole AS role
              ON role.party_content_type_id = party.id AND role.party_object_id = record.id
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

-- The offices that a person held until a day, and the studies, in the words of the sources.
-- $1 text: scheme of the code of the person, as in the votes.
-- $2 text: code of the person.
-- $3 date: day consulted. A role that may have started by then is there, with its real end.
-- Nothing else of the person is read: birth, gender, occupation and contact details stay in the
-- back office. "place" gives the order: the main roles first, then the most recent ones.
WITH named AS (
    SELECT person.id, coalesce(person.same_as_id, person.id) AS root_id, true AS is_linked
    FROM django_organizationatlas_organizationatlasperson AS person
    WHERE person.source = $1 AND person.code = $2
    UNION ALL
    -- A source also gives the codes of its persons elsewhere. The record that was linked to the
    -- votes on purpose is the one to which somebody else gave this code.
    SELECT person.id, coalesce(person.same_as_id, person.id), item.source <> person.source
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
    -- Every record of this person. The one linked to the votes speaks first.
    SELECT
        person.id,
        row_number() OVER (
            PARTITION BY coalesce(person.same_as_id, person.id)
            ORDER BY
                (SELECT bool_or(named.is_linked) FROM named WHERE named.id = person.id)
                    DESC NULLS LAST,
                person.id
        ) > 1 AS is_other
    FROM django_organizationatlas_organizationatlasperson AS person
    WHERE coalesce(person.same_as_id, person.id) IN (SELECT root_id FROM named)
),
held AS (
    SELECT
        role.id, record.is_other, role.source, role.role_id, role.is_main, role.title,
        role.metadata, organization.denomination,
        coalesce(organization.same_as_id, organization.id) AS organization_id,
        -- The library gives the last day of a period, and the API the first one after it.
        role.valid_from AS valid_from_earliest,
        coalesce(role.valid_from_latest, role.valid_from) AS valid_from_latest,
        CASE WHEN role.valid_from_precision <> '' THEN role.valid_from_precision
            WHEN role.valid_from IS NULL THEN 'unknown' ELSE 'day' END AS valid_from_precision,
        CASE WHEN role.valid_to_precision IN ('', 'day') THEN role.valid_to + 1
            ELSE role.valid_to_earliest END AS valid_to_earliest,
        CASE WHEN role.valid_to_precision IN ('', 'day') THEN role.valid_to + 1
            ELSE role.valid_to END AS valid_to_latest,
        CASE WHEN role.valid_to_precision <> '' THEN role.valid_to_precision
            WHEN role.valid_to IS NULL THEN 'open' ELSE 'day' END AS valid_to_precision
    FROM record
    JOIN django_content_type AS party
      ON party.app_label = 'django_organizationatlas' AND party.model = 'organizationatlasperson'
    JOIN django_organizationatlas_organizationatlaspartyrole AS role
      ON role.party_content_type_id = party.id AND role.party_object_id = record.id
    LEFT JOIN django_content_type AS subject
      ON subject.id = role.subject_content_type_id
    LEFT JOIN django_organizationatlas_organizationatlasorganization AS organization
      ON organization.id = role.subject_object_id
     AND subject.app_label = 'django_organizationatlas'
     AND subject.model = 'organizationatlasorganization'
    WHERE role.valid_from IS NULL OR role.valid_from <= $3
)
SELECT
    held.title,
    lower(reference.code) AS role,
    held.is_main,
    coalesce(held.denomination, '') AS organization,
    coalesce(held.metadata ->> 'body', held.metadata ->> 'class_name', '') AS body,
    coalesce(held.metadata ->> 'legislature', '') AS legislature,
    coalesce(held.metadata ->> 'constituency_department', '') AS constituency,
    coalesce(held.metadata ->> 'constituency_number', '') AS constituency_number,
    held.valid_from_earliest, held.valid_from_latest, held.valid_from_precision,
    held.valid_to_earliest, held.valid_to_latest, held.valid_to_precision,
    held.source AS origin,
    coalesce(dataset.name, held.source) AS source_name,
    coalesce(dataset.source, '') AS source_publisher,
    coalesce(dataset.url, '') AS source_url,
    coalesce(dataset.license, '') AS source_license,
    row_number() OVER (
        ORDER BY
            held.is_main DESC,
            held.valid_from_earliest DESC NULLS LAST,
            held.id
    ) AS place
FROM held
JOIN django_organizationatlas_organizationatlasreference AS reference
  ON reference.id = held.role_id
LEFT JOIN django_data_coverage_dataset AS dataset ON dataset.code = held.source
-- Another source adds the studies, and the offices that it describes in full: a title, an
-- organization and an end. Without an end, it often forgot that the office is over.
WHERE NOT held.is_other
   OR (
    (lower(reference.code) = 'student'
        OR held.title <> '' AND held.organization_id IS NOT NULL AND held.valid_to_latest IS NOT NULL)
    -- What it repeats is left out.
    AND NOT EXISTS (
        SELECT 1
        FROM held AS known
        WHERE NOT known.is_other
          AND known.role_id = held.role_id
          AND (known.organization_id = held.organization_id
            OR lower(known.denomination) = lower(held.denomination))
          AND (known.valid_from_earliest IS NULL OR held.valid_to_latest IS NULL
            OR known.valid_from_earliest < held.valid_to_latest)
          AND (held.valid_from_earliest IS NULL OR known.valid_to_latest IS NULL
            OR held.valid_from_earliest < known.valid_to_latest)
    )
   )

-- For each person who holds an office of a subject on a day, the code that leads to the career.
-- $1 text: subject kind.
-- $2 text: subject key.
-- $3 date: day consulted, for the offices and for the career.
-- Someone without any known role by then is left out. A register that a country keeps is
-- preferred to Wikidata: its code is also the one of the votes.
WITH holder AS (
    SELECT DISTINCT COALESCE(person.same_as_id, person.id) AS person_id
    FROM django_mandates_term AS term
    JOIN django_mandates_office AS office ON office.id = term.office_id
    JOIN django_mandates_person AS person ON person.id = term.person_id
    JOIN django_temporal_core_source AS source ON source.id = term.source_id
    WHERE office.subject_kind = $1
      AND office.subject_key = $2
      AND (term.valid_from_earliest IS NULL OR term.valid_from_earliest <= $3)
      AND (term.valid_to_latest IS NULL OR term.valid_to_latest > $3)
      AND term.known_to IS NULL
      AND source.is_published
),
named AS (
    SELECT holder.person_id, scheme.key AS scheme, known.code
    FROM holder
    JOIN django_mandates_person AS person
      ON person.id = holder.person_id OR person.same_as_id = holder.person_id
    JOIN django_mandates_personcode AS known ON known.person_id = person.id
    JOIN django_mandates_identifierscheme AS scheme ON scheme.id = known.scheme_id
),
found AS (
    SELECT named.person_id, named.scheme, named.code, record.id AS record_id
    FROM named
    JOIN django_organizationatlas_organizationatlasperson AS record
      ON record.source = named.scheme AND record.code = named.code
    UNION ALL
    SELECT named.person_id, named.scheme, named.code, item.object_id
    FROM named
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.data_type = named.scheme
    JOIN django_organizationatlas_organizationatlasreferencecategory AS category
      ON category.id = type.category_id AND category.name = 'Identifier'
    JOIN django_organizationatlas_organizationatlasdata AS item
      ON item.data_type_id = type.id AND item.value = named.code
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasperson'
)
SELECT DISTINCT ON (found.person_id) found.person_id, found.scheme, found.code
FROM found
WHERE EXISTS (
    SELECT 1
    FROM django_organizationatlas_organizationatlaspartyrole AS role
    JOIN django_content_type AS party ON party.id = role.party_content_type_id
    WHERE party.app_label = 'django_organizationatlas'
      AND party.model = 'organizationatlasperson'
      AND role.party_object_id = found.record_id
      AND (role.valid_from IS NULL OR role.valid_from <= $3)
)
ORDER BY found.person_id, found.scheme = 'wikidata', found.scheme, found.code

-- Mandates SQL contract, version 1: who holds the offices of one subject on a day,
-- as known at an instant.
-- $1 text: subject kind.
-- $2 text: subject key.
-- $3 date: day of validity.
-- $4 timestamp with time zone: instant of knowledge, or NULL for the best knowledge available now.
-- The validity and knowledge filters are those of contracts/temporal-core/v1/as_of.sql.
-- One row per term: a person has several when several sources, or several titles, say so.
SELECT
    term.id,
    role.key AS role,
    role.name AS role_name,
    role.position AS role_position,
    office.id AS office_id,
    office.code AS office_code,
    office.is_shared,
    -- The row that stands for the person: two rows can be found to be one person later.
    COALESCE(same.id, person.id) AS person_id,
    COALESCE(same.name, person.name) AS person_name,
    COALESCE(same.family_name, person.family_name) AS person_family_name,
    term.title,
    term.constituency,
    term.end_reason,
    term.evidence,
    term.valid_from_earliest,
    term.valid_from_latest,
    term.valid_from_precision,
    term.valid_to_earliest,
    term.valid_to_latest,
    term.valid_to_precision,
    (
        term.valid_from_precision <> 'unknown'
        AND term.valid_to_precision <> 'unknown'
        AND (term.valid_from_latest IS NULL OR term.valid_from_latest <= $3)
        AND (term.valid_to_earliest IS NULL OR term.valid_to_earliest > $3)
    ) AS certainly_valid,
    term.published_on,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.url AS source_url,
    source.license AS source_license
FROM django_mandates_term AS term
JOIN django_mandates_office AS office ON office.id = term.office_id
JOIN django_mandates_role AS role ON role.id = office.role_id
JOIN django_mandates_person AS person ON person.id = term.person_id
LEFT JOIN django_mandates_person AS same ON same.id = person.same_as_id
JOIN django_temporal_core_source AS source ON source.id = term.source_id
WHERE office.subject_kind = $1
  AND office.subject_key = $2
  AND source.is_published
  AND (term.valid_from_earliest IS NULL OR term.valid_from_earliest <= $3)
  AND (term.valid_to_latest IS NULL OR term.valid_to_latest > $3)
  AND (
    (term.known_from <= $4 AND (term.known_to IS NULL OR term.known_to > $4))
    OR ($4 IS NULL AND term.known_to IS NULL)
  )
ORDER BY role.position, office.id, term.id

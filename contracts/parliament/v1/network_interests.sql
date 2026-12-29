-- Parliament SQL contract, version 1: the organizations of the last declaration of each person.
-- $1 date: day consulted.
-- The elected offices are left out: they name no organization. An organization is as declared:
-- two spellings can be the same one.
SELECT
    interest.id,
    interest.declaration_id AS version,
    interest.kind,
    interest.organization
FROM django_parliament_interest AS interest
JOIN (
    SELECT
        id,
        ROW_NUMBER() OVER (PARTITION BY participant_id ORDER BY filed_on DESC, id DESC) AS recency
    FROM django_parliament_declaration
    WHERE COALESCE(published_on, filed_on) <= $1
) AS declared ON declared.id = interest.declaration_id AND declared.recency = 1
WHERE interest.organization <> '' AND interest.kind <> 'office'

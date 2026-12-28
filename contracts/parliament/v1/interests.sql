-- Parliament SQL contract, version 1: the lines of a declaration of interests.
-- $1 bigint: declaration.id, given as version by declaration.sql.
SELECT
    interest.position,
    interest.kind,
    interest.organization,
    interest.activity,
    interest.starts,
    interest.ends
FROM django_parliament_interest AS interest
WHERE interest.declaration_id = $1

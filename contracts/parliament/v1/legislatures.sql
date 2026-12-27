-- Parliament SQL contract, version 1: the legislatures of a chamber.
-- $1 text: code of the chamber.
SELECT legislature.code, legislature.name, legislature.starts_on, legislature.ends_on
FROM django_parliament_legislature AS legislature
JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
WHERE chamber.code = $1

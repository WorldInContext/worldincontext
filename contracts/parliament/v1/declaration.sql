-- Parliament SQL contract, version 1: the last declaration of interests of a person, on a day.
-- $1 text: scheme of the code of the person.
-- $2 text: code of the person.
-- $3 date: day consulted. A declaration counts from the day it was published or, if the source
--    does not say when, from the day it was filed.
SELECT
    declaration.id AS version,
    declaration.role,
    declaration.filed_on,
    declaration.published_on,
    declaration.url,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.license AS source_license
FROM django_parliament_declaration AS declaration
JOIN django_parliament_participant AS participant ON participant.id = declaration.participant_id
JOIN django_temporal_core_source AS source ON source.id = declaration.source_id
WHERE participant.scheme = $1
  AND participant.code = $2
  AND source.is_published
  AND COALESCE(declaration.published_on, declaration.filed_on) <= $3
ORDER BY declaration.filed_on DESC, declaration.id DESC
LIMIT 1

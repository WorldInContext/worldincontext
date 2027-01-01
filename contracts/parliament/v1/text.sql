-- Parliament SQL contract, version 1: one text, by the chamber and the code that anyone gives it.
-- $1 text: code of the chamber.
-- $2 text: code of the text.
-- When another chamber follows it better, the answer is the text of that chamber.
SELECT
    text.id AS version,
    chamber.code AS chamber,
    chamber.name AS chamber_name,
    text.code,
    text.title,
    text.kind,
    text.status,
    text.law_number,
    text.summary,
    text.document_url,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.license AS source_license
FROM django_parliament_text AS asked
JOIN django_parliament_chamber AS asked_chamber ON asked_chamber.id = asked.chamber_id
JOIN django_parliament_text AS text ON text.id = COALESCE(asked.same_as_id, asked.id)
JOIN django_parliament_chamber AS chamber ON chamber.id = text.chamber_id
JOIN django_temporal_core_source AS source ON source.id = text.source_id
WHERE asked_chamber.code = $1 AND asked.code = $2 AND source.is_published

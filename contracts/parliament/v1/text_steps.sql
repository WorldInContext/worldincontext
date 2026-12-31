-- Parliament SQL contract, version 1: the steps of a text, to be read by position.
-- $1 bigint: version of the text.
SELECT position, happened_on, kind, title, body, stage, detail, step.url
FROM django_parliament_textstep AS step
JOIN django_temporal_core_source AS source ON source.id = step.source_id
WHERE text_id = $1 AND source.is_published

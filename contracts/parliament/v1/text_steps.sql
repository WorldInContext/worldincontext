-- Parliament SQL contract, version 1: the steps of a text, to be read by position.
-- $1 bigint: version of the text.
SELECT position, happened_on, kind, title, body, stage, detail, url
FROM django_parliament_textstep
WHERE text_id = $1

-- Parliament SQL contract, version 1: the last laws of a place, signed until a day.
-- $1 text: kind of the place.
-- $2 text: key of the place.
-- $3 date: last day.
-- $4 integer: how many at most.
-- A text that another chamber follows is only given once.
SELECT
    chamber.code AS chamber,
    text.code,
    text.title,
    text.kind,
    text.law_number,
    step.happened_on AS enacted_on,
    (
        -- A few articles can apply from a day before the law: they do not count, unless all do.
        SELECT COALESCE(
            MIN(CASE WHEN start.happened_on >= step.happened_on THEN start.happened_on END),
            MIN(start.happened_on)
        )
        FROM django_parliament_textstep AS start
        WHERE start.text_id = text.id AND start.kind = 'in_force'
    ) AS in_force_on,
    source.code AS source
FROM django_parliament_textstep AS step
JOIN django_parliament_text AS text ON text.id = step.text_id
JOIN django_parliament_chamber AS chamber ON chamber.id = text.chamber_id
JOIN django_temporal_core_source AS source ON source.id = text.source_id
JOIN django_temporal_core_source AS step_source ON step_source.id = step.source_id
WHERE chamber.place_kind = $1
  AND chamber.place_key = $2
  AND step.kind = 'enacted'
  AND step.happened_on <= $3
  AND text.same_as_id IS NULL
  AND source.is_published
  AND step_source.is_published
ORDER BY step.happened_on DESC, text.law_number DESC, text.id DESC
LIMIT $4

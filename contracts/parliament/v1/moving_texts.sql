-- Parliament SQL contract, version 1: the texts of a place that were under way on a day, with
-- their last step until then.
-- $1 text: kind of the place.
-- $2 text: key of the place.
-- $3 date: day.
-- $4 date: first day of the last step. An older text is likely to be forgotten.
-- $5 integer: how many at most.
-- Leaves out those that were only introduced: most of them never go further.
SELECT
    chamber.code AS chamber,
    text.code,
    text.title,
    text.kind,
    step.happened_on AS moved_on,
    step.title AS step,
    step.body,
    source.code AS source
FROM django_parliament_textstep AS step
JOIN django_parliament_text AS text ON text.id = step.text_id
JOIN django_parliament_chamber AS chamber ON chamber.id = text.chamber_id
JOIN django_temporal_core_source AS source ON source.id = text.source_id
JOIN django_temporal_core_source AS step_source ON step_source.id = step.source_id
WHERE chamber.place_kind = $1
  AND chamber.place_key = $2
  AND step.happened_on <= $3
  AND step.happened_on >= $4
  AND step.position > 1
  AND step.kind NOT IN ('withdrawn', 'enacted', 'published', 'in_force')
  AND text.same_as_id IS NULL
  AND source.is_published
  AND step_source.is_published
  AND NOT EXISTS (
      SELECT 1
      FROM django_parliament_textstep AS later
      WHERE later.text_id = text.id
        AND later.position > step.position
        AND later.happened_on <= $3
  )
  AND (
      text.status IN ('', 'pending')
      OR EXISTS (
          SELECT 1
          FROM django_parliament_textstep AS next
          WHERE next.text_id = text.id AND next.happened_on > $3
      )
  )
ORDER BY step.happened_on DESC, text.id DESC
LIMIT $5

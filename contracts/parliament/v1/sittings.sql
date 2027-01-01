-- Parliament SQL contract, version 1: the sittings of a chamber that start in a period.
-- $1 text: code of the chamber.
-- $2 timestamp with time zone: first instant.
-- $3 timestamp with time zone: first instant after the period.
SELECT
    sitting.code,
    sitting.kind,
    sitting.title,
    sitting.starts_at,
    sitting.time_known,
    sitting.ends_at,
    sitting.status,
    sitting.room,
    sitting.url,
    EXISTS (
        SELECT 1 FROM django_parliament_speech AS speech WHERE speech.sitting_id = sitting.id
    ) AS has_report,
    source.code AS source
FROM django_parliament_sitting AS sitting
JOIN django_parliament_chamber AS chamber ON chamber.id = sitting.chamber_id
JOIN django_temporal_core_source AS source ON source.id = sitting.source_id
WHERE chamber.code = $1
  AND source.is_published
  AND sitting.starts_at >= $2
  AND sitting.starts_at < $3

-- Parliament SQL contract, version 1: the agendas of the sittings that start in a period.
-- Same parameters as sittings.sql.
SELECT sitting.code AS sitting, item.position, item.title, text.url AS text_url
FROM django_parliament_agendaitem AS item
JOIN django_parliament_sitting AS sitting ON sitting.id = item.sitting_id
JOIN django_parliament_chamber AS chamber ON chamber.id = sitting.chamber_id
LEFT JOIN django_parliament_text AS text ON text.id = item.text_id
JOIN django_temporal_core_source AS source ON source.id = sitting.source_id
WHERE chamber.code = $1
  AND source.is_published
  AND sitting.starts_at >= $2
  AND sitting.starts_at < $3

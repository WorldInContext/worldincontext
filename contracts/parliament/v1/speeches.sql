-- Parliament SQL contract, version 1: a part of the official report of a sitting.
-- $1 text: code of the chamber.
-- $2 text: code of the sitting.
-- $3 integer: position after which to start, 0 for the beginning.
-- $4 integer: how many passages at most.
SELECT
    speech.position,
    speech.speaker,
    speech.heading,
    speech.content,
    participant.scheme,
    participant.code
FROM django_parliament_speech AS speech
JOIN django_parliament_sitting AS sitting ON sitting.id = speech.sitting_id
JOIN django_parliament_chamber AS chamber ON chamber.id = sitting.chamber_id
LEFT JOIN django_parliament_participant AS participant ON participant.id = speech.participant_id
JOIN django_temporal_core_source AS source ON source.id = sitting.source_id
WHERE chamber.code = $1
  AND source.is_published
  AND sitting.code = $2
  AND speech.position > $3
ORDER BY speech.position
LIMIT $4

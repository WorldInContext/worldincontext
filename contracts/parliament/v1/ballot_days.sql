-- Parliament SQL contract, version 1: the days with ballots around a day.
-- $1 text: code of the chamber.
-- $2 date: day consulted.
-- latest is the last one until that day, previous and next are its neighbours.
SELECT
    latest.day AS latest,
    (
        SELECT max(ballot.valid_from_earliest)
        FROM django_parliament_ballot AS ballot
        JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
        JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
        JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
        WHERE chamber.code = $1 AND ballot.known_to IS NULL AND source.is_published
          AND ballot.valid_from_earliest < latest.day
    ) AS previous,
    (
        SELECT min(ballot.valid_from_earliest)
        FROM django_parliament_ballot AS ballot
        JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
        JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
        JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
        WHERE chamber.code = $1 AND ballot.known_to IS NULL AND source.is_published
          AND ballot.valid_from_earliest > $2
    ) AS next
FROM (
    SELECT max(ballot.valid_from_earliest) AS day
    FROM django_parliament_ballot AS ballot
    JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
    JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
    JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
    WHERE chamber.code = $1 AND ballot.known_to IS NULL AND source.is_published
      AND ballot.valid_from_earliest <= $2
) AS latest

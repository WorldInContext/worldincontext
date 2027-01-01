-- Parliament SQL contract, version 1: the people who voted lately and declared interests.
-- $1 date: day consulted.
-- $2 date: first day of the ballots that count. Someone who has not voted since then may have
--    left the chamber: the declarations do not say it.
-- Each one comes with the group of their last vote, and their last declaration public that day.
WITH voter AS (
    SELECT
        vote.participant_id,
        vote.group_id,
        legislature.chamber_id,
        ROW_NUMBER() OVER (
            PARTITION BY vote.participant_id
            ORDER BY ballot.valid_from_earliest DESC, ballot.id DESC
        ) AS recency
    FROM django_parliament_ballot AS ballot
    JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
    JOIN django_parliament_vote AS vote ON vote.ballot_id = ballot.id
    JOIN django_temporal_core_source AS source ON source.id = ballot.source_id
    WHERE ballot.known_to IS NULL
      AND source.is_published
      AND ballot.valid_from_earliest BETWEEN $2 AND $1
      AND vote.participant_id IN (SELECT participant_id FROM django_parliament_declaration)
), declared AS (
    SELECT
        declaration.id,
        participant_id,
        source_id,
        ROW_NUMBER() OVER (
            PARTITION BY participant_id ORDER BY filed_on DESC, declaration.id DESC
        ) AS recency
    FROM django_parliament_declaration AS declaration
    JOIN django_temporal_core_source AS source ON source.id = declaration.source_id
    WHERE COALESCE(published_on, filed_on) <= $1 AND source.is_published
)
SELECT
    declared.id AS version,
    participant.scheme,
    participant.code,
    participant.name,
    chamber.code AS chamber,
    chamber.name AS chamber_name,
    parliament_group.name AS group_name,
    parliament_group.color AS group_color,
    source.code AS source,
    source.name AS source_name,
    source.publisher AS source_publisher,
    source.url AS source_url,
    source.license AS source_license
FROM voter
JOIN declared ON declared.participant_id = voter.participant_id AND declared.recency = 1
JOIN django_parliament_participant AS participant ON participant.id = voter.participant_id
JOIN django_parliament_chamber AS chamber ON chamber.id = voter.chamber_id
JOIN django_temporal_core_source AS source ON source.id = declared.source_id
LEFT JOIN django_parliament_group AS parliament_group ON parliament_group.id = voter.group_id
WHERE voter.recency = 1

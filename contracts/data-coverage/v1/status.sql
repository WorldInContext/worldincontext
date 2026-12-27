-- Data coverage SQL contract, version 1: status of the subjects of a domain on a day.
-- $1 text: domain.
-- $2 text: subject kind.
-- $3 text: subject key, or NULL for every subject.
-- $4 date: day consulted.
-- $5 timestamp with time zone: instant used to judge staleness, normally now.
-- A subject without a row is "unavailable". Only public data counts: see the README to add
-- the data reserved for the audiences of a signed-in user.
SELECT
    record.subject_key,
    CASE MAX(
        CASE
            WHEN record.stage = 'announced' THEN 1
            WHEN record.stage <> 'published' THEN 2
            WHEN record.expires_at <= $5 THEN 3
            WHEN NOT record.is_complete THEN 4
            ELSE 5
        END
    )
        WHEN 1 THEN 'identified'
        WHEN 2 THEN 'collecting'
        WHEN 3 THEN 'stale'
        WHEN 4 THEN 'partial'
        ELSE 'available'
    END AS status
FROM django_data_coverage_coveragerecord AS record
WHERE record.domain = $1
  AND record.subject_kind = $2
  AND (record.subject_key = $3 OR $3 IS NULL)
  AND (record.valid_from IS NULL OR record.valid_from <= $4)
  AND (record.valid_to IS NULL OR record.valid_to > $4)
  AND record.audience = ''
GROUP BY record.subject_key
ORDER BY record.subject_key

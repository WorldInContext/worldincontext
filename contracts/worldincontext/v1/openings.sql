-- The published indicators that can be opened on a day, for each subject.
-- $1 text: kind of subject.
-- $2 text: subject key, or NULL for every subject.
-- $3 date: day consulted.
-- $4 timestamp with time zone: instant used to judge staleness, normally now.
-- $5 text: capability.
-- The domain of the coverage is the code of the indicator. Same conditions as
-- contracts/data-coverage/v1/capabilities.sql, and as last_days.sql: when all the data ends
-- before the day, "last_day" is its last day and the indicator still opens.
SELECT
    record.domain AS indicator,
    record.subject_key,
    CASE WHEN bool_and(record.valid_to <= $3 AND record.valid_to IS NOT NULL)
        THEN max(record.valid_to) - 1
    END AS last_day
FROM django_data_coverage_coveragerecord AS record
JOIN django_data_coverage_coveragepolicy AS policy
  ON policy.domain = record.domain
 AND (policy.granularity = '' OR policy.granularity = record.granularity)
JOIN django_indicators_indicatordefinition AS indicator ON indicator.code = record.domain
JOIN django_indicators_indicatordisplay AS display
  ON display.indicator_id = indicator.id AND display.is_published
WHERE record.subject_kind = $1
  AND (record.subject_key = $2 OR $2 IS NULL)
  AND record.audience = ''
  AND record.stage = 'published'
  AND (record.is_complete OR policy.accepts_partial)
  AND (record.expires_at IS NULL OR record.expires_at > $4 OR policy.accepts_stale)
  AND policy.capability = $5
GROUP BY record.domain, record.subject_key
HAVING bool_and(record.valid_to <= $3 AND record.valid_to IS NOT NULL)
    OR bool_or(
        (record.valid_from IS NULL OR record.valid_from <= $3)
        AND (record.valid_to IS NULL OR record.valid_to > $3)
    )

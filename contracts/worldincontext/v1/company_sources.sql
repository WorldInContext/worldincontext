-- The published sources of companies, the most trusted first.
-- $1 timestamp with time zone: now, to judge staleness.
-- $2 text: domain of the coverage.
SELECT
    dataset.code,
    dataset.name,
    dataset.source AS publisher,
    dataset.url,
    dataset.license,
    rule.authority,
    row_number() OVER (
        ORDER BY
            rule.position NULLS LAST,
            CASE rule.authority
                WHEN 'official' THEN 0 WHEN 'international' THEN 1 WHEN 'community' THEN 2
                ELSE 3
            END,
            dataset.code
    ) AS place
FROM django_data_coverage_dataset AS dataset
LEFT JOIN django_data_coverage_sourcerule AS rule
  ON rule.dataset_id = dataset.id
 AND rule.domain = $2
 AND rule.subject_kind = 'organization'
 AND rule.subject_key = ''
WHERE EXISTS (
    SELECT 1
    FROM django_data_coverage_coveragerecord AS record
    WHERE record.dataset_id = dataset.id
      AND record.domain = $2
      AND record.stage = 'published'
      AND record.audience = ''
      AND (record.expires_at IS NULL OR record.expires_at > $1)
)

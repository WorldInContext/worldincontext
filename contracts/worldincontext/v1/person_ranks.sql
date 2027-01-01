-- The sources of biographies, the one to trust first first, with the same rule as people.sql.
SELECT
    source.code,
    row_number() OVER (
        ORDER BY
            rule.position NULLS LAST,
            CASE rule.authority
                WHEN 'official' THEN 0 WHEN 'international' THEN 1 WHEN 'community' THEN 2
                ELSE 3
            END,
            source.code
    ) AS place
FROM django_temporal_core_source AS source
LEFT JOIN django_data_coverage_dataset AS dataset ON dataset.code = source.code
LEFT JOIN django_data_coverage_sourcerule AS rule
  ON rule.dataset_id = dataset.id
 AND rule.domain = 'biographies'
 AND rule.subject_kind = 'person'
 AND rule.subject_key = ''
WHERE source.is_published

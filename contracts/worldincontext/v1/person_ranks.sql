-- The sources of biographies, the one to trust first first, with the same rules as people.sql:
-- those of the people, of the steps and of the creations.
SELECT
    source.code,
    subject.kind,
    row_number() OVER (
        PARTITION BY subject.kind
        ORDER BY
            rule.position NULLS LAST,
            CASE rule.authority
                WHEN 'official' THEN 0 WHEN 'international' THEN 1 WHEN 'community' THEN 2
                ELSE 3
            END,
            source.code
    ) AS place
FROM django_temporal_core_source AS source
CROSS JOIN (VALUES ('person'), ('step'), ('creation')) AS subject (kind)
LEFT JOIN django_data_coverage_dataset AS dataset ON dataset.code = source.code
LEFT JOIN django_data_coverage_sourcerule AS rule
  ON rule.dataset_id = dataset.id
 AND rule.domain = 'biographies'
 AND rule.subject_kind = subject.kind
 AND rule.subject_key = ''
WHERE source.is_published

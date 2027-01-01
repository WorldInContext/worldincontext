-- A discovery or a work, with its authors. One row at most.
-- $1 text: its code.
-- When several sources describe it, the best placed one is used, with the same rule as people.sql.
WITH ranked AS (
    SELECT
        source.id,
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
)
SELECT
    creation.code, creation.name, creation.description, creation.authors, creation.movement,
    creation.made, creation.place_kind, creation.location, creation.latitude, creation.longitude,
    creation.url,
    source.code AS source,
    ranked.place AS place_in_list
FROM django_biographies_creation AS creation
JOIN ranked ON ranked.id = creation.source_id
JOIN django_temporal_core_source AS source ON source.id = creation.source_id
WHERE creation.known_to IS NULL AND creation.code = $1
ORDER BY ranked.place, creation.id
LIMIT 1

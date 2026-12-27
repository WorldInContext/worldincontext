-- Data coverage SQL contract, version 1: the place of the sources of a domain, for one subject.
-- $1 text: domain.
-- $2 text: subject kind.
-- $3 text: subject key.
-- Sources come from the most to the least trusted. The first one that has data to show is the
-- reference, and "support" is the role of the others. A dataset without a row comes last, with
-- the role "enrichment". This does not say which sources have data, nor which may be shown.
SELECT
    dataset.code,
    rule.authority,
    rule.support,
    rule.position,
    CASE rule.authority
        WHEN 'official' THEN 0
        WHEN 'international' THEN 1
        ELSE 2
    END AS authority_rank
FROM django_data_coverage_sourcerule AS rule
JOIN django_data_coverage_dataset AS dataset ON dataset.id = rule.dataset_id
WHERE rule.domain = $1
  AND rule.subject_kind = $2
  AND (
    rule.subject_key = $3
    OR (
        rule.subject_key = ''
        AND NOT EXISTS (
            SELECT 1
            FROM django_data_coverage_sourcerule AS own
            WHERE own.dataset_id = rule.dataset_id
              AND own.domain = rule.domain
              AND own.subject_kind = rule.subject_kind
              AND own.subject_key = $3
        )
    )
  )
ORDER BY rule.position, authority_rank, dataset.code

-- Everything the published sources say of one company, over its whole history.
-- $1 uuid: company.
-- $2 timestamp with time zone: now, to judge staleness.
-- $3 text: domain of the coverage: only its sources are read.
-- "kind" is code, life, headquarters or the key of a property such as name. For a code, "value"
-- is the code and "label" its register; for the headquarters, "value" is the town.
-- "place" orders the sources, the most trusted first.
WITH body AS (
    -- An organization recorded twice is read as one, whichever is asked for.
    SELECT member.id
    FROM organizations_organization AS asked
    JOIN organizations_organization AS member
      ON coalesce(member.same_as_id, member.id) = coalesce(asked.same_as_id, asked.id)
    WHERE asked.id = $1
),
fact AS (
    SELECT
        'code' AS kind, item.code AS value, scheme.name AS label, scheme.key AS scheme,
        '' AS country, NULL::boolean AS is_approximate, item.origin, item.id,
        item.valid_from_earliest, item.valid_from_latest, item.valid_from_precision,
        item.valid_to_earliest, item.valid_to_latest, item.valid_to_precision
    FROM organizations_code AS item
    JOIN organizations_codescheme AS scheme ON scheme.id = item.scheme_id
    WHERE item.organization_id IN (SELECT id FROM body) AND item.known_to IS NULL
    UNION ALL
    SELECT
        'life', '', '', '', '', NULL, item.origin, item.id,
        item.valid_from_earliest, item.valid_from_latest, item.valid_from_precision,
        item.valid_to_earliest, item.valid_to_latest, item.valid_to_precision
    FROM organizations_lifespan AS item
    WHERE item.organization_id IN (SELECT id FROM body) AND item.known_to IS NULL
    UNION ALL
    SELECT
        kind.key, item.place, '', '', item.country, item.is_approximate, item.origin, item.id,
        item.valid_from_earliest, item.valid_from_latest, item.valid_from_precision,
        item.valid_to_earliest, item.valid_to_latest, item.valid_to_precision
    FROM organizations_site AS item
    JOIN organizations_sitekind AS kind ON kind.id = item.kind_id
    WHERE item.organization_id IN (SELECT id FROM body) AND item.known_to IS NULL
    UNION ALL
    SELECT
        property.key, item.value, item.label, '', '', NULL, item.origin, item.id,
        item.valid_from_earliest, item.valid_from_latest, item.valid_from_precision,
        item.valid_to_earliest, item.valid_to_latest, item.valid_to_precision
    FROM organizations_statement AS item
    JOIN organizations_property AS property ON property.id = item.property_id
    WHERE item.organization_id IN (SELECT id FROM body) AND item.known_to IS NULL
)
SELECT
    fact.*,
    dataset.name AS source_name,
    dataset.source AS source_publisher,
    dataset.url AS source_url,
    dataset.license AS source_license,
    rule.authority AS source_authority,
    row_number() OVER (
        ORDER BY
            fact.kind,
            fact.valid_from_earliest DESC NULLS LAST,
            rule.position NULLS LAST,
            CASE rule.authority
                WHEN 'official' THEN 0 WHEN 'international' THEN 1 WHEN 'community' THEN 2
                ELSE 3
            END,
            dataset.code,
            fact.scheme,
            fact.id
    ) AS place
FROM fact
JOIN django_data_coverage_dataset AS dataset ON dataset.code = fact.origin
LEFT JOIN django_data_coverage_sourcerule AS rule
  ON rule.dataset_id = dataset.id
 AND rule.domain = $3
 AND rule.subject_kind = 'organization'
 AND rule.subject_key = ''
WHERE EXISTS (
    SELECT 1
    FROM django_data_coverage_coveragerecord AS record
    WHERE record.dataset_id = dataset.id
      AND record.domain = $3
      AND record.stage = 'published'
      AND record.audience = ''
      AND (record.expires_at IS NULL OR record.expires_at > $2)
)

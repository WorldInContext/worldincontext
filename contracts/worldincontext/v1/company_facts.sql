-- Everything the published sources say of one company, over its whole history.
-- $1 uuid: company.
-- $2 timestamp with time zone: now, to judge staleness.
-- $3 text: domain of the coverage: only its sources are read.
-- "kind" is code, life, headquarters or the key of a property such as name. For a code, "value"
-- is the code and "label" its register; for the headquarters, "value" is the town.
-- "place" orders the sources, the most trusted first.
WITH body AS (
    -- An organization recorded by several sources is read as one, whichever record is asked for.
    SELECT member.id
    FROM django_organizationatlas_organizationatlasorganization AS asked
    JOIN django_organizationatlas_organizationatlasorganization AS member
      ON coalesce(member.same_as_id, member.id) = coalesce(asked.same_as_id, asked.id)
    WHERE asked.uuid = $1
),
item AS (
    SELECT
        CASE WHEN category.name = 'Identifier' THEN 'code' ELSE type.data_type END AS kind,
        CASE WHEN type.data_type = 'life' THEN '' ELSE data.value END AS value,
        coalesce(data.metadata ->> 'label', '') AS label,
        CASE WHEN category.name = 'Identifier' THEN type.data_type ELSE '' END AS scheme,
        '' AS country, NULL::boolean AS is_approximate, data.source AS origin, data.id,
        data.valid_from, data.valid_from_latest, data.valid_from_precision,
        data.valid_to, data.valid_to_earliest, data.valid_to_precision
    FROM django_organizationatlas_organizationatlasdata AS data
    JOIN django_organizationatlas_organizationatlasdatatype AS type ON type.id = data.data_type_id
    LEFT JOIN django_organizationatlas_organizationatlasreferencecategory AS category
      ON category.id = type.category_id
    JOIN django_content_type AS owner
      ON owner.id = data.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasorganization'
    WHERE data.object_id IN (SELECT id FROM body)
    UNION ALL
    SELECT
        'headquarters', coalesce(site.address ->> 'city', ''), '', '',
        coalesce(site.address ->> 'country_code', ''),
        coalesce((site.metadata ->> 'is_approximate')::boolean, false), site.source, site.id,
        site.valid_from, site.valid_from_latest, site.valid_from_precision,
        site.valid_to, site.valid_to_earliest, site.valid_to_precision
    FROM django_organizationatlas_organizationatlasaddress AS site
    WHERE site.organization_id IN (SELECT id FROM body)
      AND (site.is_headquarters OR (site.metadata ->> 'provider_headquarters')::boolean)
),
fact AS (
    -- The library gives the last day of a period, and the API the first one after it.
    SELECT
        kind, value, label, scheme, country, is_approximate, origin, id,
        valid_from AS valid_from_earliest,
        coalesce(valid_from_latest, valid_from) AS valid_from_latest,
        CASE WHEN valid_from_precision <> '' THEN valid_from_precision
            WHEN valid_from IS NULL THEN 'unknown' ELSE 'day' END AS valid_from_precision,
        CASE WHEN valid_to_precision IN ('', 'day') THEN valid_to + 1
            ELSE valid_to_earliest END AS valid_to_earliest,
        CASE WHEN valid_to_precision IN ('', 'day') THEN valid_to + 1
            ELSE valid_to END AS valid_to_latest,
        CASE WHEN valid_to_precision <> '' THEN valid_to_precision
            WHEN valid_to IS NULL THEN 'open' ELSE 'day' END AS valid_to_precision
    FROM item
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

-- The largest companies that existed on a day, where their headquarters were.
-- $1 date: day.
-- $2 timestamp with time zone: now, to judge staleness.
-- $3 uuid: only those inside the outline of this territory on that day, or NULL for the world.
-- $4 text: key of the perspective that draws the outline.
-- $5 integer: number of companies. "total" counts all of them.
-- $6 text: domain of the coverage: companies, or another kind of organization as institutions.
-- For each fact the best placed source that has one is used, and those that are not published
-- are ignored. A company without a position is not shown, nor one whose creation is not
-- dated, unless its headquarters are known on that day. What a source says to be so without
-- saying since when is certain from the day it was read.
WITH ranked AS (
    SELECT
        dataset.code,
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
     AND rule.domain = $6
     AND rule.subject_kind = 'organization'
     AND rule.subject_key = ''
    WHERE EXISTS (
        SELECT 1
        FROM django_data_coverage_coveragerecord AS record
        WHERE record.dataset_id = dataset.id
          AND record.domain = $6
          AND record.stage = 'published'
          AND record.audience = ''
          AND (record.expires_at IS NULL OR record.expires_at > $2)
    )
),
body AS (
    -- An organization recorded twice is read as one.
    SELECT id, coalesce(same_as_id, id) AS root_id FROM organizations_organization
),
life AS (
    SELECT DISTINCT ON (body.root_id)
        body.root_id AS organization_id,
        span.valid_from_earliest, span.valid_from_latest, span.valid_from_precision,
        span.valid_to_earliest, span.valid_to_latest, span.valid_to_precision,
        (span.valid_from_precision = 'unknown' AND span.known_from::date <= $1) AS read_before
    FROM organizations_lifespan AS span
    JOIN body ON body.id = span.organization_id
    JOIN ranked ON ranked.code = span.origin
    WHERE span.known_to IS NULL
    ORDER BY body.root_id, span.valid_from_precision = 'unknown', ranked.place
),
seat AS (
    SELECT DISTINCT ON (body.root_id)
        body.root_id AS organization_id, site.country, site.place, site.latitude, site.longitude,
        site.is_approximate,
        (
            (site.valid_from_precision <> 'unknown' OR site.known_from::date <= $1)
            AND site.valid_to_precision <> 'unknown'
            AND (site.valid_from_latest IS NULL OR site.valid_from_latest <= $1)
            AND (site.valid_to_earliest IS NULL OR site.valid_to_earliest > $1)
        ) AS certain
    FROM organizations_site AS site
    JOIN body ON body.id = site.organization_id
    JOIN organizations_sitekind AS kind ON kind.id = site.kind_id AND kind.key = 'headquarters'
    JOIN ranked ON ranked.code = site.origin
    WHERE site.known_to IS NULL
      AND site.latitude IS NOT NULL
      AND (site.valid_from_earliest IS NULL OR site.valid_from_earliest <= $1)
      AND (site.valid_to_latest IS NULL OR site.valid_to_latest > $1)
    ORDER BY body.root_id, certain DESC, ranked.place
),
outline AS (
    SELECT shape.geometry
    FROM geography_geometryversion AS shape
    JOIN geography_perspective AS perspective ON perspective.id = shape.perspective_id
    WHERE shape.territory_id = $3
      AND perspective.key = $4
      AND shape.known_to IS NULL
      AND (shape.valid_from_earliest IS NULL OR shape.valid_from_earliest <= $1)
      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > $1)
),
size AS (
    -- The largest number ever known: it only decides which companies come first.
    SELECT body.root_id AS organization_id, max(statement.number) AS number
    FROM organizations_statement AS statement
    JOIN body ON body.id = statement.organization_id
    JOIN organizations_property AS property
      ON property.id = statement.property_id AND property.key = 'workforce'
    JOIN ranked ON ranked.code = statement.origin
    WHERE statement.known_to IS NULL
    GROUP BY body.root_id
),
company AS (
    SELECT
        life.organization_id,
        seat.country, seat.place, seat.latitude, seat.longitude, seat.is_approximate,
        (
            seat.certain
            AND (life.valid_from_precision <> 'unknown' OR life.read_before)
            AND life.valid_to_precision <> 'unknown'
            AND (life.valid_from_latest IS NULL OR life.valid_from_latest <= $1)
            AND (life.valid_to_earliest IS NULL OR life.valid_to_earliest > $1)
        ) AS certainly_valid,
        count(*) OVER () AS total,
        row_number() OVER (ORDER BY size.number DESC NULLS LAST, life.organization_id) AS place_in_list
    FROM life
    JOIN seat USING (organization_id)
    LEFT JOIN size USING (organization_id)
    WHERE (life.valid_from_precision <> 'unknown' OR seat.certain)
      AND (life.valid_from_earliest IS NULL OR life.valid_from_earliest <= $1)
      AND (life.valid_to_latest IS NULL OR life.valid_to_latest > $1)
      AND (
        $3 IS NULL
        OR EXISTS (
            SELECT 1
            FROM outline
            WHERE ST_Intersects(
                outline.geometry,
                ST_SetSRID(ST_MakePoint(seat.longitude::float8, seat.latitude::float8), 4326)
            )
        )
      )
)
SELECT
    company.organization_id AS company_id,
    company.place_in_list,
    company.total,
    company.country,
    company.place,
    company.latitude,
    company.longitude,
    company.is_approximate,
    company.certainly_valid,
    coalesce(name.value, '') AS name,
    coalesce(nullif(activity.label, ''), activity.value, '') AS activity
FROM company
LEFT JOIN LATERAL (
    SELECT statement.value
    FROM organizations_statement AS statement
    JOIN organizations_property AS property
      ON property.id = statement.property_id AND property.key = 'name'
    JOIN ranked ON ranked.code = statement.origin
    WHERE statement.organization_id IN (
        SELECT company.organization_id
        UNION ALL
        SELECT alias.id
        FROM organizations_organization AS alias
        WHERE alias.same_as_id = company.organization_id
      )
      AND statement.known_to IS NULL
      AND (statement.valid_from_earliest IS NULL OR statement.valid_from_earliest <= $1)
      AND (statement.valid_to_latest IS NULL OR statement.valid_to_latest > $1)
    ORDER BY
        statement.valid_from_precision = 'unknown' OR statement.valid_to_precision = 'unknown',
        ranked.place,
        statement.id
    LIMIT 1
) AS name ON true
LEFT JOIN LATERAL (
    SELECT statement.value, statement.label
    FROM organizations_statement AS statement
    JOIN organizations_property AS property
      ON property.id = statement.property_id AND property.key = 'activity'
    JOIN ranked ON ranked.code = statement.origin
    WHERE statement.organization_id IN (
        SELECT company.organization_id
        UNION ALL
        SELECT alias.id
        FROM organizations_organization AS alias
        WHERE alias.same_as_id = company.organization_id
      )
      AND statement.known_to IS NULL
      AND (statement.valid_from_earliest IS NULL OR statement.valid_from_earliest <= $1)
      AND (statement.valid_to_latest IS NULL OR statement.valid_to_latest > $1)
    ORDER BY statement.label = '', ranked.place, statement.id
    LIMIT 1
) AS activity ON true
WHERE company.place_in_list <= $5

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
    -- An organization recorded by several sources is read as one: its first record gives its id.
    SELECT id, coalesce(same_as_id, id) AS root_id
    FROM django_organizationatlas_organizationatlasorganization
),
said AS (
    -- The library gives the last day of a period, and the queries read the first one after it.
    SELECT
        body.root_id, ranked.place, type.data_type AS kind,
        nullif(item.metadata ->> 'number', '')::numeric AS number,
        (item.metadata ->> 'read_on')::date AS read_on,
        item.valid_from AS from_earliest,
        coalesce(item.valid_from_latest, item.valid_from) AS from_latest,
        CASE WHEN item.valid_from IS NULL AND item.valid_from_precision = '' THEN 'unknown'
            ELSE item.valid_from_precision END AS from_precision,
        CASE WHEN item.valid_to_precision IN ('', 'day') THEN item.valid_to + 1
            ELSE item.valid_to_earliest END AS to_earliest,
        CASE WHEN item.valid_to_precision IN ('', 'day') THEN item.valid_to + 1
            ELSE item.valid_to END AS to_latest,
        item.valid_to_precision AS to_precision
    FROM django_organizationatlas_organizationatlasdata AS item
    JOIN django_organizationatlas_organizationatlasdatatype AS type ON type.id = item.data_type_id
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasorganization'
    JOIN body ON body.id = item.object_id
    JOIN ranked ON ranked.code = item.source
    WHERE type.data_type IN ('life', 'workforce')
),
life AS (
    SELECT DISTINCT ON (root_id)
        root_id AS organization_id, from_earliest, from_latest, from_precision,
        to_earliest, to_latest, to_precision, workforce,
        (from_precision = 'unknown' AND read_on <= $1) AS read_before
    FROM (
        -- The largest number ever known: it only decides which companies come first. Found here and
        -- not by a join: PostgreSQL expects one company, and would read them all for each other.
        SELECT
            said.*,
            max(number) FILTER (WHERE kind = 'workforce') OVER (PARTITION BY root_id) AS workforce
        FROM said
    ) AS said
    WHERE kind = 'life'
    ORDER BY root_id, from_precision = 'unknown', place
),
site AS (
    SELECT
        body.root_id, ranked.place AS rank,
        coalesce(item.address ->> 'country_code', '') AS country,
        coalesce(item.address ->> 'city', '') AS place,
        (item.address ->> 'latitude')::numeric(8, 5) AS latitude,
        (item.address ->> 'longitude')::numeric(8, 5) AS longitude,
        coalesce((item.metadata ->> 'is_approximate')::boolean, false) AS is_approximate,
        (item.metadata ->> 'read_on')::date AS read_on,
        item.valid_from AS from_earliest,
        coalesce(item.valid_from_latest, item.valid_from) AS from_latest,
        CASE WHEN item.valid_to_precision IN ('', 'day') THEN item.valid_to + 1
            ELSE item.valid_to_earliest END AS to_earliest,
        CASE WHEN item.valid_to_precision IN ('', 'day') THEN item.valid_to + 1
            ELSE item.valid_to END AS to_latest,
        item.valid_to_precision AS to_precision
    FROM django_organizationatlas_organizationatlasaddress AS item
    JOIN body ON body.id = item.organization_id
    JOIN ranked ON ranked.code = item.source
    WHERE (item.is_headquarters OR (item.metadata ->> 'provider_headquarters')::boolean)
      AND item.address ->> 'latitude' IS NOT NULL
),
seat AS (
    SELECT DISTINCT ON (root_id)
        root_id AS organization_id, country, place, latitude, longitude, is_approximate,
        (
            (from_earliest IS NOT NULL OR read_on <= $1)
            AND to_precision <> 'unknown'
            AND (from_latest IS NULL OR from_latest <= $1)
            AND (to_earliest IS NULL OR to_earliest > $1)
        ) AS certain
    FROM site
    WHERE (from_earliest IS NULL OR from_earliest <= $1)
      AND (to_latest IS NULL OR to_latest > $1)
    ORDER BY root_id, certain DESC, rank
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
company AS (
    SELECT
        life.organization_id,
        seat.country, seat.place, seat.latitude, seat.longitude, seat.is_approximate,
        (
            seat.certain
            AND (life.from_precision <> 'unknown' OR life.read_before)
            AND life.to_precision <> 'unknown'
            AND (life.from_latest IS NULL OR life.from_latest <= $1)
            AND (life.to_earliest IS NULL OR life.to_earliest > $1)
        ) AS certainly_valid,
        count(*) OVER () AS total,
        row_number() OVER (ORDER BY life.workforce DESC NULLS LAST, life.organization_id) AS place_in_list
    FROM life
    JOIN seat USING (organization_id)
    WHERE (life.from_precision <> 'unknown' OR seat.certain)
      AND (life.from_earliest IS NULL OR life.from_earliest <= $1)
      AND (life.to_latest IS NULL OR life.to_latest > $1)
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
    organization.uuid AS company_id,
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
JOIN django_organizationatlas_organizationatlasorganization AS organization
  ON organization.id = company.organization_id
LEFT JOIN LATERAL (
    SELECT item.value
    FROM django_organizationatlas_organizationatlasdata AS item
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.id = item.data_type_id AND type.data_type = 'name'
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasorganization'
    JOIN ranked ON ranked.code = item.source
    WHERE item.object_id IN (
        SELECT company.organization_id
        UNION ALL
        SELECT alias.id
        FROM django_organizationatlas_organizationatlasorganization AS alias
        WHERE alias.same_as_id = company.organization_id
      )
      AND (item.valid_from IS NULL OR item.valid_from <= $1)
      -- The library gives the last day included, but the end of an uncertain one is not.
      AND (
        item.valid_to IS NULL
        OR item.valid_to > $1
        OR (item.valid_to = $1 AND item.valid_to_precision IN ('', 'day'))
      )
    ORDER BY
        item.valid_from IS NULL AND item.valid_from_precision <> 'open'
            OR item.valid_to_precision = 'unknown',
        ranked.place,
        item.id
    LIMIT 1
) AS name ON true
LEFT JOIN LATERAL (
    SELECT item.value, item.metadata ->> 'label' AS label
    FROM django_organizationatlas_organizationatlasdata AS item
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.id = item.data_type_id AND type.data_type = 'activity'
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasorganization'
    JOIN ranked ON ranked.code = item.source
    WHERE item.object_id IN (
        SELECT company.organization_id
        UNION ALL
        SELECT alias.id
        FROM django_organizationatlas_organizationatlasorganization AS alias
        WHERE alias.same_as_id = company.organization_id
      )
      AND (item.valid_from IS NULL OR item.valid_from <= $1)
      -- The library gives the last day included, but the end of an uncertain one is not.
      AND (
        item.valid_to IS NULL
        OR item.valid_to > $1
        OR (item.valid_to = $1 AND item.valid_to_precision IN ('', 'day'))
      )
    ORDER BY
        coalesce(item.metadata ->> 'label', '') = '',
        ranked.place,
        item.id
    LIMIT 1
) AS activity ON true
WHERE company.place_in_list <= $5

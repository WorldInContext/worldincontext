-- Where the partners of a party have a page of their own, besides their links: the companies, and
-- the monuments on the map.
-- $1 text: kind of the party.
-- $2 text: key of the party.
-- $3 date: day, for the monuments: a page of another day could not be opened.
-- $4 timestamp with time zone: now, to judge staleness.
-- Only what a published source says. "place" gives the best page first.
WITH partner AS MATERIALIZED (
    SELECT DISTINCT other.kind, other.key
    FROM django_links_party AS asked
    JOIN django_links_link AS link
      ON asked.id IN (link.origin_id, link.destination_id) AND link.known_to IS NULL
    JOIN django_links_party AS other
      ON other.id IN (link.origin_id, link.destination_id) AND other.id <> asked.id
    WHERE asked.kind = $1
      AND asked.key = $2
      AND other.kind IN ('organization', 'monument')
),
page AS (
    SELECT
        partner.kind, partner.key, 'companies' AS topic,
        coalesce(root.uuid, company.uuid)::text AS id, 0 AS place
    FROM partner
    JOIN django_organizationatlas_organizationatlasdata AS item ON item.value = partner.key
    JOIN django_organizationatlas_organizationatlasdatatype AS type
      ON type.id = item.data_type_id AND type.data_type = 'wikidata'
    JOIN django_content_type AS owner
      ON owner.id = item.content_type_id
     AND owner.app_label = 'django_organizationatlas'
     AND owner.model = 'organizationatlasorganization'
    JOIN django_organizationatlas_organizationatlasorganization AS company
      ON company.id = item.object_id
    LEFT JOIN django_organizationatlas_organizationatlasorganization AS root
      ON root.id = company.same_as_id
    JOIN django_data_coverage_dataset AS dataset ON dataset.code = item.source
    WHERE partner.kind = 'organization'
      AND EXISTS (
        SELECT 1
        FROM django_data_coverage_coveragerecord AS record
        WHERE record.dataset_id = dataset.id
          AND record.domain = 'companies'
          AND record.stage = 'published'
          AND record.audience = ''
          AND (record.expires_at IS NULL OR record.expires_at > $4)
      )
    UNION ALL
    SELECT
        partner.kind, partner.key, 'heritage:' || kind.code, site.id::text, 1 + kind.position
    FROM partner
    JOIN django_heritage_site AS site
      ON site.url = 'https://www.wikidata.org/wiki/' || partner.key AND site.known_to IS NULL
    JOIN django_heritage_kind AS kind ON kind.id = site.kind_id
    JOIN django_temporal_core_source AS source ON source.id = site.source_id AND source.is_published
    WHERE partner.kind = 'monument'
      AND (site.valid_from_earliest IS NULL OR site.valid_from_earliest <= $3)
      AND (site.valid_to_latest IS NULL OR site.valid_to_latest > $3)
    UNION ALL
    SELECT
        partner.kind, partner.key, 'infrastructure:' || kind.code, one.id::text, 1000
    FROM partner
    JOIN django_infrastructures_infrastructure AS one
      ON one.code = partner.key AND one.known_to IS NULL
    JOIN django_infrastructures_category AS category ON category.id = one.category_id
    -- The map only has the most visited museums: a page could be missing.
    JOIN django_infrastructures_kind AS kind
      ON kind.id = category.kind_id AND kind.code = 'monuments'
    JOIN django_temporal_core_source AS source ON source.id = one.source_id AND source.is_published
    WHERE partner.kind = 'monument'
      AND (one.valid_from_precision <> 'unknown' OR one.seen_on <= $3)
      AND (one.valid_from_earliest IS NULL OR one.valid_from_earliest <= $3)
      AND (one.valid_to_latest IS NULL OR one.valid_to_latest > $3)
)
SELECT kind, key, topic, id, place FROM page

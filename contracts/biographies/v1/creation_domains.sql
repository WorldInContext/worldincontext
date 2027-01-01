-- Biographies SQL contract, version 1: the domains that have discoveries or works.
SELECT domain.code, domain.name, domain.description, domain.position
FROM django_biographies_domain AS domain
WHERE EXISTS (
    SELECT 1
    FROM django_biographies_creation AS creation
    JOIN django_temporal_core_source AS source ON source.id = creation.source_id
    WHERE source.is_published
      AND creation.known_to IS NULL
      AND creation.domain = domain.code
)

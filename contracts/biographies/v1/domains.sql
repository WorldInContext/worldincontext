-- Biographies SQL contract, version 1: the domains that have people.
SELECT domain.code, domain.name, domain.description, domain.position
FROM django_biographies_domain AS domain
WHERE EXISTS (
    SELECT 1
    FROM django_biographies_person AS person
    JOIN django_temporal_core_source AS source ON source.id = person.source_id
    WHERE source.is_published
      AND person.known_to IS NULL
      AND person.domains @> to_jsonb(domain.code)
)

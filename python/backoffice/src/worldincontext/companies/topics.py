"""The companies and the places of power, in the country of their headquarters."""

from worldincontext.government.topics import SECTOR as POLITICS
from worldincontext.progress.collect import TopicInfo
from worldincontext.progress.topics import datasets_of

from .pipelines import DOMAIN

SECTOR = "Entreprises"
INSTITUTIONS = "institutions"

#: What is on the map: the headquarters with a position, from a source that is published.
_HEADQUARTERS = """
    WITH spot AS MATERIALIZED (
        SELECT DISTINCT
            record.domain, dataset.code AS source,
            coalesce(organization.same_as_id, organization.id) AS organization_id,
            0.1 AS margin,
            ST_SetSRID(
                ST_MakePoint(
                    (site.address ->> 'longitude')::float8, (site.address ->> 'latitude')::float8
                ),
                4326
            ) AS point
        FROM django_organizationatlas_organizationatlasaddress AS site
        JOIN django_organizationatlas_organizationatlasorganization AS organization
          ON organization.id = site.organization_id
        JOIN django_data_coverage_dataset AS dataset ON dataset.code = site.source
        JOIN django_data_coverage_coveragerecord AS record
          ON record.dataset_id = dataset.id
         AND record.domain IN ('companies', 'institutions')
         AND record.stage = 'published' AND record.audience = ''
        WHERE (site.is_headquarters OR (site.metadata ->> 'provider_headquarters')::boolean)
          AND site.address ->> 'latitude' IS NOT NULL
          AND site.address ->> 'longitude' IS NOT NULL
    )
    SELECT
        spot.domain, spot.source, country.territory_id, count(DISTINCT spot.organization_id)
    FROM spot
    {nearest}
    GROUP BY spot.domain, spot.source, country.territory_id
"""


def collect(world):
    yield TopicInfo(code=DOMAIN, name="Grandes sociétés", sector=SECTOR, position=3000)
    yield TopicInfo(code=INSTITUTIONS, name="Lieux de pouvoir", sector=POLITICS, position=130)
    yield from datasets_of([DOMAIN, INSTITUTIONS])
    yield from world.entries(
        (domain, source, key, None, None, count)
        for domain, source, key, count in world.query(_HEADQUARTERS)
    )

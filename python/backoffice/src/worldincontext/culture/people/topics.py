"""One topic for each domain of people: a new domain appears by itself."""

from django_biographies.models import Domain

from worldincontext.progress.collect import TopicInfo
from worldincontext.themes import PEOPLE

#: The people of every time, in the country of today where they were born.
_BIRTHS = """
    WITH spot AS MATERIALIZED (
        SELECT
            step.person, step.source_id, step.valid_from_earliest, 0.1 AS margin,
            ST_SetSRID(ST_MakePoint(step.longitude::float8, step.latitude::float8), 4326) AS point
        FROM django_biographies_step AS step
        WHERE step.known_to IS NULL AND step.latitude IS NOT NULL AND step.kind = 'birth'
    )
    SELECT
        domain.code, source.code, country.territory_id, min(spot.valid_from_earliest),
        count(DISTINCT spot.person)
    FROM spot
    JOIN django_biographies_person AS person
      ON person.code = spot.person AND person.known_to IS NULL
    JOIN django_biographies_domain AS domain ON person.domains @> to_jsonb(domain.code)
    JOIN django_temporal_core_source AS source ON source.id = spot.source_id
    {nearest}
    WHERE source.is_published
    GROUP BY domain.code, source.code, country.territory_id
"""


def collect(world):
    for domain in Domain.objects.all():
        yield TopicInfo(
            code=f"people:{domain.code}",
            name=domain.name,
            sector=PEOPLE,
            position=domain.position,
            # Nobody of a small country may be that well known.
            is_expected=False,
        )
    yield from world.entries(
        (f"people:{domain}", source, key, first, None, count)
        for domain, source, key, first, count in world.query(_BIRTHS)
    )

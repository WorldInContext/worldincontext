"""Public works, purchases and grants, in the country where they are."""

from django_public_works.models import Nature, Source

from worldincontext.progress.collect import YEAR, TopicInfo, sources_of
from worldincontext.themes import PUBLIC_MONEY

_NAMES = {
    Nature.WORKS: "Travaux publics",
    Nature.PURCHASES: "Achats publics",
    Nature.GRANTS: "Subventions",
}
#: The works are added up by place first: there are millions of them in a few places.
_WORKS = """
    WITH spot AS MATERIALIZED (
        SELECT
            source.nature, source.code AS source,
            min(work.valid_from_earliest) AS first, max(work.valid_from_earliest) AS last,
            count(*) AS works, 0.1 AS margin,
            ST_SetSRID(ST_MakePoint(place.longitude::float8, place.latitude::float8), 4326) AS point
        FROM django_public_works_work AS work
        JOIN django_public_works_source AS source ON source.id = work.source_id
        JOIN django_public_works_place AS place ON place.id = work.place_id
        WHERE work.known_to IS NULL AND source.is_published
          AND place.latitude IS NOT NULL AND place.longitude IS NOT NULL
        GROUP BY source.nature, source.code, place.id
    )
    SELECT
        spot.nature, spot.source, country.territory_id, min(spot.first), max(spot.last),
        sum(spot.works)::bigint
    FROM spot
    {nearest}
    GROUP BY spot.nature, spot.source, country.territory_id
"""


def collect(world):
    for position, nature in enumerate(Nature):
        yield TopicInfo(
            code=f"public-{nature.value}",
            name=_NAMES[nature],
            sector=PUBLIC_MONEY,
            position=2900 + position,
            recent_days=2 * YEAR,
        )
    yield from sources_of(Source.objects.filter(is_published=True))
    yield from world.entries((f"public-{nature}", *row) for nature, *row in world.query(_WORKS))

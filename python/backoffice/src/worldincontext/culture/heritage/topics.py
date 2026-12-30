"""One topic for each kind of sites: a new kind appears by itself."""

from django_heritage.models import Kind, Source

from worldincontext.progress.collect import TopicInfo, sources_of
from worldincontext.themes import CULTURE

#: The sites that are still there, in the country where they are today.
_SITES = """
    WITH spot AS MATERIALIZED (
        SELECT
            site.kind_id, site.source_id, site.valid_from_earliest, 0.1 AS margin,
            ST_SetSRID(ST_MakePoint(site.longitude::float8, site.latitude::float8), 4326) AS point
        FROM django_heritage_site AS site
        WHERE site.known_to IS NULL AND site.latitude IS NOT NULL
          AND (site.valid_to_latest IS NULL OR site.valid_to_latest > CURRENT_DATE)
    )
    SELECT
        kind.code, source.code, country.territory_id, min(spot.valid_from_earliest), count(*)
    FROM spot
    JOIN django_heritage_kind AS kind ON kind.id = spot.kind_id
    JOIN django_heritage_source AS source ON source.id = spot.source_id
    {nearest}
    WHERE source.is_published
    GROUP BY kind.code, source.code, country.territory_id
"""


def collect(world):
    for kind in Kind.objects.all():
        yield TopicInfo(
            code=f"heritage:{kind.code}",
            name=kind.name,
            sector=CULTURE,
            position=kind.position,
            # Some countries have no site on the list.
            is_expected=False,
        )
    yield from sources_of(Source.objects.filter(is_published=True))
    yield from world.entries(
        (f"heritage:{kind}", source, key, first, None, count)
        for kind, source, key, first, count in world.query(_SITES)
    )

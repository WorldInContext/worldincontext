"""One topic for each domain of discoveries or works."""

from django_biographies.models import Domain

from worldincontext.progress.collect import TopicInfo
from worldincontext.providers.wikidata_people import ARTS, LETTERS, MUSIC, SCIENCES, STAGE
from worldincontext.themes import CREATIONS

_NAMES = {
    SCIENCES: "Découvertes et inventions",
    ARTS: "Œuvres d’art et bâtiments",
    MUSIC: "Œuvres musicales",
    LETTERS: "Livres et textes",
    STAGE: "Films et séries",
}
#: The creations of every time, in the country of today where their place is.
_PLACES = """
    WITH spot AS MATERIALIZED (
        SELECT
            creation.domain, creation.code, creation.source_id, creation.valid_from_earliest,
            0.1 AS margin,
            ST_SetSRID(
                ST_MakePoint(creation.longitude::float8, creation.latitude::float8), 4326
            ) AS point
        FROM django_biographies_creation AS creation
        WHERE creation.known_to IS NULL AND creation.latitude IS NOT NULL
    )
    SELECT
        spot.domain, source.code, country.territory_id, min(spot.valid_from_earliest),
        count(DISTINCT spot.code)
    FROM spot
    JOIN django_temporal_core_source AS source ON source.id = spot.source_id
    {nearest}
    WHERE source.is_published
    GROUP BY spot.domain, source.code, country.territory_id
"""


def collect(world):
    for domain in Domain.objects.filter(code__in=_NAMES):
        yield TopicInfo(
            code=f"creations:{domain.code}",
            name=_NAMES[domain.code],
            sector=CREATIONS,
            position=domain.position,
            # A small country may have none that is that well known.
            is_expected=False,
        )
    yield from world.entries(
        (f"creations:{domain}", source, key, first, None, count)
        for domain, source, key, first, count in world.query(_PLACES)
        if domain in _NAMES
    )

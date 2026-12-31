"""One topic for each category of events, wherever they come from."""

from django_events.models import Category

from worldincontext.progress.collect import TopicInfo
from worldincontext.providers.earthquakes import EARTHQUAKE
from worldincontext.providers.epidemics import EPIDEMIC
from worldincontext.providers.ucdp import FIGHTING
from worldincontext.providers.volcanoes import ACCIDENT, ERUPTION
from worldincontext.providers.wikipedia_news import NEWS
from worldincontext.themes import HAZARDS, HEALTH, HISTORY, MEDIA

#: The other categories are under the history, even one added later.
_SECTORS = {
    EPIDEMIC: HEALTH,
    EARTHQUAKE: HAZARDS,
    ERUPTION: HAZARDS,
    ACCIDENT: HAZARDS,
    NEWS: MEDIA,
}

#: The country of each event, by the rules of ``events.sql``: a place larger than three times the
#: country is not in it, such as a continent.
_EVENTS = """
    WITH spot AS MATERIALIZED (
        SELECT
            place.scheme, place.code, place.area_km2,
            CASE WHEN place.scheme IN ('epicentre', 'gvp-volcano') THEN 1 ELSE 0.1 END AS margin,
            ST_SetSRID(ST_MakePoint(place.longitude::float8, place.latitude::float8), 4326) AS point
        FROM django_temporal_core_place AS place
        WHERE place.latitude IS NOT NULL AND place.longitude IS NOT NULL
          -- The other subjects have many places too, such as every town of a country.
          AND (place.scheme, place.code) IN (
            SELECT wanted.item ->> 'scheme', wanted.item ->> 'code'
            FROM django_events_event AS event
            CROSS JOIN LATERAL jsonb_array_elements(event.places) AS wanted (item)
            WHERE event.known_to IS NULL
          )
    ),
    located AS MATERIALIZED (
        SELECT spot.scheme, spot.code, country.territory_id
        FROM spot
        {nearest}
        WHERE country.area_km2 >= coalesce(spot.area_km2, 0) / 3
    )
    SELECT
        -- The fights of a month are counted as the conflict that they are part of.
        CASE category.code WHEN 'fighting' THEN 'conflict' ELSE category.code END AS topic,
        source.code, located.territory_id,
        min(event.valid_from_earliest), max(event.valid_from_earliest),
        count(DISTINCT CASE category.code
            WHEN 'fighting' THEN event.part_of ->> 0
            ELSE coalesce(nullif(event.code, ''), event.id::text)
        END)
    FROM django_events_event AS event
    JOIN django_events_category AS category ON category.id = event.category_id
    JOIN django_temporal_core_source AS source ON source.id = event.source_id
    CROSS JOIN LATERAL jsonb_array_elements(event.places) AS wanted (item)
    JOIN located
      ON located.scheme = wanted.item ->> 'scheme' AND located.code = wanted.item ->> 'code'
    WHERE event.known_to IS NULL AND source.is_published
    GROUP BY topic, source.code, located.territory_id
"""


def collect(world):
    for category in Category.objects.exclude(code=FIGHTING):
        yield TopicInfo(
            code=f"event:{category.code}",
            name=category.name,
            sector=_SECTORS.get(category.code, HISTORY),
            # After the figures of the same sector.
            position=800 + category.position,
            # A country without any war lacks nothing.
            is_expected=False,
        )
    yield from world.entries((f"event:{category}", *row) for category, *row in world.query(_EVENTS))

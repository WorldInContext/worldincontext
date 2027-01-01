"""One topic for each kind of infrastructures: a new kind appears by itself."""

from django_infrastructures.models import Kind

from worldincontext.networks.infrastructures.kinds import (
    CABLES,
    MONUMENTS,
    MUSEUMS,
    PARKS,
    PORTS,
    POWER_PLANTS,
    RAILWAYS,
    STATIONS,
)
from worldincontext.progress.collect import TopicInfo
from worldincontext.themes import ENERGY, TOURISM, TRANSPORT

#: The sector of each kind. The others are means of transport.
_SECTORS = {POWER_PLANTS: ENERGY, MUSEUMS: TOURISM, MONUMENTS: TOURISM, PARKS: TOURISM}
#: A country without a coast has no port, and a small one has no railway.
_NOT_EVERYWHERE = (PORTS, RAILWAYS, STATIONS, CABLES, MUSEUMS, MONUMENTS, PARKS)

_POINTS = """
    WITH spot AS MATERIALIZED (
        SELECT
            item.category_id, item.source_id, item.valid_from_earliest, item.shape AS point,
            0.1 AS margin
        FROM django_infrastructures_infrastructure AS item
        WHERE item.known_to IS NULL AND ST_GeometryType(item.shape) = 'ST_Point'
    )
    SELECT
        kind.code, source.code, country.territory_id, min(spot.valid_from_earliest), count(*)
    FROM spot
    JOIN django_infrastructures_category AS category ON category.id = spot.category_id
    JOIN django_infrastructures_kind AS kind ON kind.id = category.kind_id
    JOIN django_temporal_core_source AS source ON source.id = spot.source_id
    {nearest}
    WHERE source.is_published
    GROUP BY kind.code, source.code, country.territory_id
"""
#: A line can cross several countries.
_LINES = """
    SELECT
        kind.code, source.code, outline.territory_id, min(item.valid_from_earliest),
        count(DISTINCT item.id)
    FROM {outlines} AS outline
    JOIN django_infrastructures_infrastructure AS item
      ON item.shape && outline.geometry AND ST_Intersects(item.shape, outline.geometry)
    JOIN django_infrastructures_category AS category ON category.id = item.category_id
    JOIN django_infrastructures_kind AS kind ON kind.id = category.kind_id
    JOIN django_temporal_core_source AS source ON source.id = item.source_id
    WHERE item.known_to IS NULL AND source.is_published
      AND ST_GeometryType(item.shape) <> 'ST_Point'
    GROUP BY kind.code, source.code, outline.territory_id
"""


def collect(world):
    for kind in Kind.objects.all():
        yield TopicInfo(
            code=f"infrastructure:{kind.code}",
            name=kind.name,
            sector=_SECTORS.get(kind.code, TRANSPORT),
            # After the figures of the same sector.
            position=800 + kind.position,
            is_expected=kind.code not in _NOT_EVERYWHERE,
        )
    for sql in (_POINTS, _LINES):
        # Without an end: they are still there, as far as the source knows.
        yield from world.entries(
            (f"infrastructure:{kind}", source, key, first, None, count)
            for kind, source, key, first, count in world.query(sql)
        )

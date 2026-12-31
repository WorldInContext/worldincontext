"""What a ``topics`` module uses to say what its package has recorded about each country.

Such a module has one function, ``collect(world)``, that yields ``TopicInfo``, ``SourceInfo`` and
``EntryInfo``. ``World`` knows the countries of today, their parts, and which one has a point.
"""

import logging
import pkgutil
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from importlib import import_module
from importlib.util import find_spec

from django.db import connection, transaction
from django.utils import timezone
from django_data_bridge.pipelines import get_pipelines
from django_geography_core.models import GeometryVersion, TerritoryRelation
from django_temporal_core.models import Source

import worldincontext
from worldincontext.geography.borders.setup import AUTHORITIES, LEVELS, REFERENCE
from worldincontext.progress.models import Level

YEAR = 365
logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class TopicInfo:
    """See ``models.Topic``. An administrator can change ``is_expected`` and ``recent_days``."""

    code: str
    name: str
    #: One of ``worldincontext.themes``, which also gives their order.
    sector: str
    #: Among the topics of its sector.
    position: int
    is_expected: bool = True
    recent_days: int | None = None
    #: Filled from its sector.
    line: str = ""


@dataclass(frozen=True, kw_only=True)
class SourceInfo:
    #: The code of its pipeline too.
    code: str
    name: str
    publisher: str = ""
    url: str = ""
    license: str = ""
    #: Filled from its pipeline.
    refresh_days: int | None = None


@dataclass(frozen=True, kw_only=True)
class EntryInfo:
    topic: str
    source: str
    territory_key: str
    level: str
    first_day: date | None
    last_day: date | None
    items: int | None = None


def _sources() -> Iterator[SourceInfo]:
    """Those that readers can see, whatever they are about."""
    for source in Source.objects.filter(is_published=True):
        yield SourceInfo(
            code=source.code,
            name=source.name,
            publisher=source.publisher,
            url=source.url,
            license=source.license,
        )


class World:
    def __init__(self, perspective=REFERENCE, today=None):
        self.perspective = perspective
        self.today = today or timezone.localdate()

    @cached_property
    def countries(self) -> set[str]:
        shapes = GeometryVersion.objects.as_of(self.today).filter(perspective__key=self.perspective)
        return {str(key) for key in shapes.values_list("territory_id", flat=True)}

    @cached_property
    def _wholes(self) -> dict[str, tuple[str, str]]:
        """What each place is part of, and its level. The last one, if it moved."""
        levels = {
            LEVELS[1]: Level.DIVISION,
            LEVELS[2]: Level.DIVISION,
            AUTHORITIES: Level.DIVISION,
            LEVELS[3]: Level.CITY,
        }
        parts = TerritoryRelation.objects.current().filter(
            type__key="part-of", perspective__key__in=levels
        )
        rows = parts.values_list(
            "subject_id", "object_id", "perspective__key", "valid_to_latest"
        ).iterator()
        ordered = sorted(rows, key=lambda row: (row[3] or date.max, str(row[1])))
        return {str(part): (str(whole), levels[key]) for part, whole, key, _ in ordered}

    def find(self, key) -> tuple[str, str] | None:
        """The country of a territory, and the level of the territory in it.

        None for a country of the past, or for one that is not on the map.
        """
        if key in self.countries:
            return key, Level.COUNTRY
        if key not in self._wholes:
            return None
        whole, level = self._wholes[key]
        for _ in range(5):  # A city has two or three levels above it.
            if whole in self.countries:
                return whole, level
            if whole not in self._wholes:
                return None
            whole, _ = self._wholes[whole]
        return None

    def entries(self, rows: Iterable[tuple]) -> Iterator[EntryInfo]:
        """Add up ``(topic, source, territory, first_day, last_day, items)``, whatever the level.

        For the parts of a country, ``items`` becomes the number of parts.
        """
        found = defaultdict(list)
        for topic, source, key, first, last, items in rows:
            if place := self.find(str(key)):
                found[topic, source, *place].append((str(key), first, last, items))
        for (topic, source, country, level), known in found.items():
            firsts = [first for _, first, _, _ in known]
            lasts = [last for _, _, last, _ in known]
            counts = [items for *_, items in known if items is not None]
            yield EntryInfo(
                topic=topic,
                source=source,
                territory_key=country,
                level=str(level),
                first_day=None if None in firsts else min(firsts),
                last_day=None if None in lasts else max(lasts),
                items=(
                    len({key for key, *_ in known})
                    if level != Level.COUNTRY
                    else sum(counts)
                    if counts
                    else None
                ),
            )

    @cached_property
    def _outlines(self) -> str:
        """The name of a temporary table with the countries of today, in small pieces."""
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS pg_temp.progress_outline")
            cursor.execute(
                """
                CREATE TEMPORARY TABLE progress_outline AS
                -- Otherwise the area would be computed again for each piece.
                WITH outline AS MATERIALIZED (
                    SELECT
                        shape.territory_id,
                        shape.geometry,
                        ST_Area(shape.geometry::geography) / 1000000 AS area_km2
                    FROM geography_geometryversion AS shape
                    JOIN geography_perspective AS perspective
                      ON perspective.id = shape.perspective_id
                    WHERE perspective.key = %(perspective)s
                      AND shape.known_to IS NULL
                      AND (
                          shape.valid_from_earliest IS NULL
                          OR shape.valid_from_earliest <= %(day)s
                      )
                      AND (shape.valid_to_latest IS NULL OR shape.valid_to_latest > %(day)s)
                )
                SELECT territory_id, area_km2, ST_Subdivide(geometry, 64) AS geometry
                FROM outline
                """,
                {"perspective": self.perspective, "day": self.today},
            )
            cursor.execute("CREATE INDEX ON progress_outline USING gist (geometry)")
            cursor.execute("ANALYZE progress_outline")
        return "progress_outline"

    def query(self, sql: str) -> list[tuple]:
        """Run ``sql``, where ``{outlines}`` is a table of the countries of today.

        Its columns are ``territory_id``, ``area_km2`` and ``geometry``. A country has several rows.
        ``{nearest}`` finds the country of a ``spot`` with a ``point`` and a ``margin`` in degrees:
        a port can be drawn in the sea, a little further than the coast.
        """
        nearest = f"""
            CROSS JOIN LATERAL (
                SELECT near.territory_id, near.area_km2
                FROM {self._outlines} AS near
                WHERE ST_DWithin(near.geometry, spot.point, spot.margin)
                ORDER BY near.geometry <-> spot.point, near.territory_id
                LIMIT 1
            ) AS country
        """
        with connection.cursor() as cursor:
            cursor.execute(sql.replace("{outlines}", self._outlines).replace("{nearest}", nearest))
            return cursor.fetchall()


class Nowhere(World):
    """A world without data, to only ask which topics there are."""

    countries: set[str] = set()

    def entries(self, rows):
        return iter(())

    def query(self, sql):
        return []


def declared() -> Iterator[TopicInfo]:
    """Every topic, even those that no import has filled yet.

    The kinds and the indicators are created by the ``prepare()`` of the pipelines, when they run
    for the first time. It is done here for all of them, then undone: only the topics are kept.
    """
    with transaction.atomic():
        for code, pipeline in get_pipelines().items():
            try:
                with transaction.atomic():
                    pipeline.prepare()
            except Exception:
                # It will fail on its own run too, where an administrator can see it.
                logger.warning("The topics of %s are not known yet.", code, exc_info=True)
        topics = list(known_topics())
        transaction.set_rollback(True)
    yield from topics


def known_topics() -> Iterator[TopicInfo]:
    """Those that the database can already name."""
    return (info for info in collect(Nowhere()) if isinstance(info, TopicInfo))


def collect(world: World) -> Iterator[TopicInfo | SourceInfo | EntryInfo]:
    """Ask every ``worldincontext.**.topics`` module, and add the sources that they share."""
    for package in pkgutil.walk_packages(worldincontext.__path__, "worldincontext."):
        path = f"{package.name}.topics"
        if package.ispkg and find_spec(path):
            yield from import_module(path).collect(world)
    yield from _sources()

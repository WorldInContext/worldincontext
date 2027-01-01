"""The countries, their divisions and their cities, under each name that they had."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import connection
from django_geography_core.models import (
    GeometryVersion,
    TerritoryName,
    TerritoryRelation,
    TypeAssignment,
)
from django_public_works.text import searchable

from worldincontext.search.collect import LANGUAGE, Found, weigh
from worldincontext.territories import CITY, DIVISION, LEVEL

from .setup import AUTHORITIES, GROUPS, LEVELS, PART_OF, REFERENCE


@dataclass(frozen=True)
class _Map:
    kind: str
    #: The weight of its territories, whatever their population.
    least: int
    #: The highest is the closest to a city.
    depth: int = 0


#: Where the territories are looked for. What a single source draws is there too.
MAPS = {
    REFERENCE: _Map(LEVEL, 950),
    GROUPS: _Map(LEVEL, 800),
    LEVELS[1]: _Map(DIVISION, 720, depth=1),
    AUTHORITIES: _Map(DIVISION, 600, depth=1),
    LEVELS[2]: _Map(DIVISION, 600, depth=2),
    LEVELS[3]: _Map(CITY, 0, depth=3),
}
#: What a country that is not on the map any more loses.
_FORMER = 100
#: When a name is not known in the language of the application.
_OTHER_LANGUAGES = ("en", "de")
#: The last figure of each place, whatever its source: it only orders the names.
_POPULATION = """
    SELECT DISTINCT ON (subject.key) subject.key, observation.value
    FROM django_indicators_series AS series
    JOIN django_indicators_subject AS subject
      ON subject.id = series.subject_id AND subject.kind = 'territory'
    JOIN django_indicators_indicatordefinition AS indicator
      ON indicator.id = series.indicator_id AND indicator.code = 'population'
    JOIN django_indicators_observation AS observation
      ON observation.series_id = series.id AND observation.known_to IS NULL
    WHERE series.dimensions = '{}' AND observation.value IS NOT NULL
    ORDER BY subject.key, observation.valid_from_earliest DESC NULLS LAST
"""


@dataclass
class _Place:
    """A territory. Without a limit, its days are the first and the last of the calendar."""

    map: _Map
    start: date = date.max
    end: date = date.min
    #: By language, ``(start, end, name)``.
    names: dict[str, list[tuple[date, date, str]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    @property
    def language(self):
        """The one of the name to show. None without any name."""
        order = (LANGUAGE, *_OTHER_LANGUAGES, *sorted(self.names))
        return next((one for one in order if one in self.names), None)

    def called(self, language, start=date.min, end=date.max):
        """The last name during a period. In another language if it has none in this one."""
        for one in (language, self.language):
            known = [said for said in self.names.get(one, ()) if said[0] < end and said[1] > start]
            if known:
                return max(known, key=lambda said: said[1])[2]
        return ""

    def periods(self):
        """``(name, start, end)`` for each name in the language shown, the last one at the end.

        Together they last as long as the territory: no source says how it was called in a gap.
        """
        named = {}
        for start, end, name in sorted(self.names[self.language]):
            start, end = max(start, self.start), min(end, self.end)
            if start < end:
                words = searchable(name)
                _, first, last = named.get(words, (name, start, end))
                named[words] = (name, min(first, start), max(last, end))
        if not named:  # Its names are not those of the time when it is drawn.
            return [(self.called(self.language), self.start, self.end)]
        periods = sorted(named.values(), key=lambda one: one[2])
        periods[-1] = (*periods[-1][:2], self.end)
        first = min(range(len(periods)), key=lambda index: periods[index][1])
        periods[first] = (periods[first][0], self.start, periods[first][2])
        return periods


def _places(maps):
    """The territories that these maps draw, by identifier."""
    places = {}
    shapes = GeometryVersion.objects.current().filter(perspective__key__in=maps)
    for key, drawn, start, end in shapes.values_list(
        "territory_id", "perspective__key", "valid_from_earliest", "valid_to_latest"
    ).iterator():
        place = places.setdefault(key, _Place(maps[drawn]))
        # A dependency can be a country and a division: it is found once, as a country.
        place.map = min(place.map, maps[drawn], key=lambda one: one.depth)
        place.start = min(place.start, start or date.min)
        place.end = max(place.end, end or date.max)
    names = TerritoryName.objects.current()
    for key, language, name, start, end in names.values_list(
        "territory_id", "language", "name", "valid_from_earliest", "valid_to_latest"
    ).iterator():
        if key in places:
            places[key].names[language].append((start or date.min, end or date.max, name))
    return places


def _wholes():
    """What each territory was part of, the last one at the end."""
    parts = TerritoryRelation.objects.current().filter(type__key=PART_OF)
    rows = parts.values_list("valid_to_latest", "subject_id", "object_id").iterator()
    wholes = defaultdict(list)
    for _, part, whole in sorted(rows, key=lambda row: (row[0] or date.max, str(row[2]))):
        wholes[part].append(whole)
    return wholes


def _around(key, places, wholes):
    """The division and the country of a city, or the country of a division."""
    around = []
    while len(around) < len(MAPS):
        depth = places[key].map.depth
        # A department is in its region and in its country: the region leads to the country too.
        known = [one for one in wholes[key] if one in places and places[one].map.depth < depth]
        if not known:
            break
        key = max(reversed(known), key=lambda one: places[one].map.depth)
        around.append(places[key])
    return around if len(around) < 2 else [around[0], around[-1]]


def _population():
    with connection.cursor() as cursor:
        cursor.execute(_POPULATION)
        return dict(cursor.fetchall())


def collect(reference):
    maps = MAPS | {reference: MAPS[REFERENCE]}
    places, wholes, population = _places(maps), _wholes(), _population()
    types = dict(
        TypeAssignment.objects.current()
        .order_by("valid_from_earliest")
        .values_list("territory_id", "type__key")
    )
    for key, place in places.items():
        if place.language is None:
            continue
        around = _around(key, places, wholes)

        def detail(language, around=around):
            return ", ".join(filter(None, (whole.called(language) for whole in around)))

        periods = place.periods()
        for position, (name, start, end) in enumerate(periods):
            others = {
                language: [one for first, last, one in said if first < end and last > start]
                for language, said in place.names.items()
                if language != place.language
            }
            if place.map.kind == LEVEL:
                weight = place.map.least - (0 if end == date.max else _FORMER)
            else:
                weight = weigh(population.get(str(key)), least=place.map.least)
            yield Found(
                kind=place.map.kind,
                # The last name is that of the territory itself.
                key=f"{key}#{position}" if position < len(periods) - 1 else str(key),
                nature=types.get(key, ""),
                name=name,
                other_names=tuple(one for said in others.values() for one in said),
                detail=detail(LANGUAGE),
                translations={
                    language: (place.called(language, start, end), detail(language))
                    for language, said in others.items()
                    if said
                },
                weight=weight,
                first_day=None if start == date.min else start,
                last_day=None if end == date.max else end - timedelta(days=1),
            )

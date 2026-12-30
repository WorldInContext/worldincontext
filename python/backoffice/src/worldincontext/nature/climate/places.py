"""The outlines to read on the grids.

A territory is read within its last limits, in the past too. Otherwise a year would seem colder
than another because the limits have moved, such as those of the colonial empires, or because
another source draws them.
"""

from datetime import date
from itertools import groupby
from operator import itemgetter

import shapely
from django.db.models import Q
from django_geography_core.models import GeometryVersion

from worldincontext.geography.borders.setup import LEVELS, REFERENCE
from worldincontext.society.population.pipelines import CITY, DIVISION, LEVEL

#: The maps whose territories have figures, with their level. A territory of several maps, such as
#: Puerto Rico, belongs to the first one.
MAPS = {REFERENCE: LEVEL, LEVELS[1]: DIVISION, LEVELS[2]: DIVISION, LEVELS[3]: CITY}


def get_levels():
    """The level of each territory, by key."""
    levels = {}
    for perspective, level in MAPS.items():
        shapes = GeometryVersion.objects.current().filter(perspective__key=perspective)
        for key in shapes.values_list("territory_id", flat=True).distinct():
            levels.setdefault(str(key), level)
    return levels


def get_outlines(wanted, since):
    """The key, label, periods and last shape of each territory drawn after ``since``.

    A period is a first day and a last one, excluded. ``wanted`` are the levels to keep.
    """
    levels = get_levels()
    for perspective, level in MAPS.items():
        if level not in wanted:
            continue
        shapes = GeometryVersion.objects.current().filter(
            Q(valid_to_latest__isnull=True) | Q(valid_to_latest__gt=since),
            perspective__key=perspective,
        )
        rows = shapes.order_by("territory_id", "valid_from_earliest").values_list(
            "territory_id", "territory__label", "valid_from_earliest", "valid_to_latest", "geometry"
        )
        for (key, label), versions in groupby(rows.iterator(chunk_size=500), itemgetter(0, 1)):
            if levels[str(key)] != level:
                continue
            periods = []
            for _, _, start, end, geometry in versions:  # noqa: B007
                periods.append((start or date.min, end or date.max))
            yield str(key), label, periods, shapely.from_wkb(bytes(geometry.wkb))

"""Find the territories that a source speaks of, by the codes that it gives them.

Every line of the application needs it, so nothing here is about one of them.
"""

from collections import defaultdict
from datetime import date

from django_geography_core.models import GeometryVersion, TerritoryCode

#: The schemes of the codes of countries: those of today, and the former ones.
ISO = "iso-3166-1-alpha-3"
WIKIDATA = "wikidata"

KIND = "territory"
LEVEL = "country"
#: Any part of a country: a region or a county.
DIVISION = "division"
#: The smallest ones: a municipality, a city or a village.
CITY = "city"
#: Codes that sources add to ISO 3166-1, for countries that have none on the map.
_ADDED_TO_ISO = {"XKX": ("Q1246", WIKIDATA)}  # Kosovo


def find_country(code, scheme=ISO):
    """Keys of the territories that have a code."""
    if scheme == ISO:
        code, scheme = _ADDED_TO_ISO.get(code, (code, scheme))
    codes = TerritoryCode.objects.current().filter(scheme__key=scheme, code=code)
    return sorted({str(key) for key in codes.values_list("territory_id", flat=True)})


class CodesOfTheDay:
    """The territories that have the codes of one scheme, and when.

    A code can pass from a place to another: 78 was Seine-et-Oise, and is now the Yvelines.
    """

    def __init__(self, scheme):
        self.by_code, self.by_territory = defaultdict(list), defaultdict(list)
        codes = TerritoryCode.objects.current().filter(scheme__key=scheme)
        for code, territory, start, end in codes.values_list(
            "code", "territory_id", "valid_from_earliest", "valid_to_latest"
        ):
            period = (start or date.min, end or date.max)
            self.by_code[code].append((period, str(territory)))
            self.by_territory[str(territory)].append(period)

    def find(self, code, day, *, is_present=False):
        """Keys of the territories designated by ``code`` on ``day``.

        ``is_present`` is for a source that gives a place its present code in the past too.
        """
        holders = self.by_code.get(code, [])
        found = {territory for period, territory in holders if _contains(period, day)}
        if not found and is_present:
            found = {
                territory
                for _, territory in holders
                if any(_contains(period, day) for period in self.by_territory[territory])
            }
        return sorted(found)


def _contains(period, day):
    return period[0] <= day < period[1]


def present_limits(perspective):
    """The first day of the present limits of each territory that still exists."""
    shapes = GeometryVersion.objects.current().filter(
        perspective__key=perspective, valid_to_latest__isnull=True
    )
    return {
        str(territory): start or date.min
        for territory, start in shapes.values_list("territory_id", "valid_from_earliest")
    }

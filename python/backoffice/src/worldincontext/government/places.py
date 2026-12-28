"""Find the territory that a code designated at a given time, and what kind of place it is."""

from collections import defaultdict

from django_geography_core.models import TerritoryCode
from django_temporal_core import TemporalRange

COUNTRY, REGION, TOWN = "country", "region", "town"
#: The role of the head of each level: see ``records.EXECUTIVE``.
EXECUTIVES = {COUNTRY: "head-of-government", REGION: "regional-executive", TOWN: "mayor"}
#: The level of a place, by the scheme of its code and the length of the code (0 for any).
#: To add a country, add its schemes. Any other scheme is one of countries.
LEVELS = {
    ("insee-region", 0): REGION,
    ("insee-departement", 0): REGION,
    ("insee-collectivite", 0): REGION,
    ("insee-commune", 0): TOWN,
    ("de-ags", 2): REGION,
    ("de-ags", 5): REGION,
    ("de-ags", 8): TOWN,
    ("us-fips", 2): REGION,
    ("us-fips", 5): REGION,
    ("us-fips", 7): TOWN,
}


def overlap(one: TemporalRange, other: TemporalRange):
    """Whether two periods may have a day in common."""

    def before(end, start):
        return end.latest and start.earliest and end.latest <= start.earliest

    return not before(one.end, other.start) and not before(other.end, one.start)


class Places:
    """The territories with a code, read once."""

    def __init__(self):
        self.found = defaultdict(list)
        self.levels = {}
        self.names = {}
        codes = TerritoryCode.objects.current().select_related("scheme", "territory")
        for code in codes.order_by("pk"):
            scheme, text = code.scheme.key, code.code
            self.found[scheme, text].append((code.territory_id, code.valid))
            self.names[code.territory_id] = code.territory.label
            for length in (0, len(text)):
                if level := LEVELS.get((scheme, length)):
                    self.levels[code.territory_id] = level

    def level(self, territory):
        return self.levels.get(territory, COUNTRY)

    def codes(self, scheme):
        return sorted(text for known, text in self.found if known == scheme)

    def schemes(self):
        return {scheme for scheme, _ in self.found}

    def having(self, scheme, code):
        return {territory for territory, _ in self.found.get((scheme, code), ())}

    def at(self, scheme, code, valid):
        """The territories that had this code during ``valid``.

        The only one that ever had it is right too: the map can start later than the office.
        """
        everyone = self.having(scheme, code)
        if len(everyone) < 2:
            return everyone
        versions = self.found[scheme, code]
        return {territory for territory, known in versions if overlap(known, valid)}

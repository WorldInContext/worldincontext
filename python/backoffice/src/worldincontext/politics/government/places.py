"""What kind of place a territory is, and so who heads it."""

from worldincontext.territories import Places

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


class GovernedPlaces(Places):
    """The territories with a code, their names and their levels."""

    def __init__(self):
        self.levels = {}
        self.names = {}
        super().__init__()

    def add(self, code):
        super().add(code)
        self.names[code.territory_id] = code.territory.label
        for length in (0, len(code.code)):
            if level := LEVELS.get((code.scheme.key, length)):
                self.levels[code.territory_id] = level

    def level(self, territory):
        return self.levels.get(territory, COUNTRY)

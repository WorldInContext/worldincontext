"""The Wikidata items of the towns and regions, which lead to their articles."""

from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_geography_core.loading import CodeFact, TerritoryLoader

from worldincontext.providers.wikidata_government import PLACE_PROPERTIES
from worldincontext.providers.wikidata_items import WikidataItemsProvider
from worldincontext.territories import Places

from .setup import DIVISION_ITEM, REGION_ITEM, TOWN_ITEM, ensure_vocabulary

#: Where the items of each scheme go, by the length of the codes. Those of towns are the others.
_SCHEMES = {
    ("insee-region", 2): REGION_ITEM,
    ("insee-departement", 2): DIVISION_ITEM,
    ("insee-departement", 3): DIVISION_ITEM,
    ("de-ags", 2): REGION_ITEM,
    ("de-ags", 5): DIVISION_ITEM,
    ("us-fips", 2): REGION_ITEM,
    ("us-fips", 5): DIVISION_ITEM,
}


class WikidataItems(Pipeline):
    """They are found by the code that the country gives to each place, never by its name.

    Their schemes are not the one of the countries: other imports ask Wikidata about every item of
    that one, and there are tens of thousands of towns.
    """

    code = "wikidata-items"
    name = "Identifiants des communes et des régions (Wikidata)"
    provider = WikidataItemsProvider()
    needs = ("natural-earth",)
    after = (
        "ign-france-divisions",
        "bkg-germany-divisions",
        "census-united-states-divisions",
        "ign-france-communes",
        "bkg-germany-gemeinden",
        "census-united-states-places",
    )
    refresh_every = timedelta(days=30)
    revision = 2  # One scheme for each level.
    keep_files = 1

    def fetch(self, dataset, path):
        known = Places().schemes()
        return self.provider.fetch(
            dataset, path, schemes=[scheme for scheme in PLACE_PROPERTIES if scheme in known]
        )

    def facts(self, records, dataset):
        places = Places()
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            # Wikidata speaks of the place of today, which can have taken the code of another one.
            present = [
                (territory, valid)
                for territory, valid in places.found.get((record.scheme, record.code), ())
                if valid.end.latest is None
            ]
            if len(present) != 1:
                continue  # Not on the map.
            territory, valid = present[0]
            yield Fact(
                f"{record.scheme}/{record.code}",
                CodeFact(
                    territory=territory,
                    scheme=_SCHEMES.get((record.scheme, len(record.code)), TOWN_ITEM),
                    code=record.item,
                    valid=valid,
                    source=f"https://www.wikidata.org/wiki/{record.item}",
                ),
            )

    def prepare(self):
        ensure_vocabulary()

    def get_sink(self):
        return TerritoryLoader(self.code)

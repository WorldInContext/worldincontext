"""The name, the middle and the size of the places where events happened."""

import hashlib
import json
import re
from decimal import Decimal
from itertools import batched

from data_bridge import Fact, Rejection
from django_temporal_core.places import PlaceFact

from worldincontext.providers.wikidata_query import WikidataQueryProvider, values_of

_BATCH = 500
#: The label of Wikidata is the name of the present state, too precise for the past.
_NAMES = {"Q148": "Chine"}


class WikidataPlacesProvider(WikidataQueryProvider):
    """Towns, regions, countries and battlefields, by Wikidata item."""

    name = "wikidata_places"
    display_name = "Wikidata, lieux"
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service"
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = "https://www.wikidata.org/"
    citation = "Wikidata, CC0 1.0, https://www.wikidata.org/"

    def fetch(self, dataset, path, *, items=()):
        found = {}
        with self._open() as session:
            for batch in batched(sorted(set(items)), _BATCH):
                labels = self._labels(session, batch)
                rows = self._ask(
                    session,
                    f"SELECT ?item ?point ?area WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                    " OPTIONAL { ?item wdt:P625 ?point }"
                    # Whatever the unit of the source, the service also gives square metres.
                    " OPTIONAL { ?item p:P2046 ?s . ?s a wikibase:BestRank ;"
                    " psn:P2046/wikibase:quantityAmount ?area } }",
                )
                # An item can have several points or areas: always keep the same.
                for row in sorted(rows, key=lambda row: sorted(row.items()), reverse=True):
                    found[row["item"]] = {
                        "label": labels.get(row["item"], ""),
                        "point": row.get("point"),
                        "area": row.get("area"),
                    }
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for item, place in json.loads(path.read_bytes()).items():
            if not place["label"]:
                yield Rejection(item, "Wikidata has no name for it in the languages read.")
                continue
            latitude, longitude = degrees(place["point"])
            yield Fact(
                item,
                PlaceFact(
                    scheme="wikidata",
                    code=item,
                    name=_NAMES.get(item, place["label"]),
                    latitude=latitude,
                    longitude=longitude,
                    area_km2=_square_kilometres(place["area"]),
                    citation=self.citation,
                ),
            )


def degrees(point):
    """The latitude and the longitude of `Point(2.35 48.85)`, or nothing if it is elsewhere."""
    match = re.fullmatch(r"Point\((-?[\d.]+(?:E-?\d+)?) (-?[\d.]+(?:E-?\d+)?)\)", point or "")
    if match is None:
        return None, None  # Not known, or not on Earth.
    longitude, latitude = (Decimal(text).quantize(Decimal("0.000001")) for text in match.groups())
    return latitude, longitude


def _square_kilometres(square_metres):
    if not square_metres or Decimal(square_metres) <= 0:
        return None
    # Never rounded down to nothing.
    return max((Decimal(square_metres) / 1_000_000).quantize(Decimal("0.01")), Decimal("0.01"))

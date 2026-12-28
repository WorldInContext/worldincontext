"""The name, the middle and the size of the places where events happened."""

import hashlib
import json
from decimal import Decimal

import requests
from data_bridge import Fact, Rejection
from django_events.loading import PlaceFact

from worldincontext.providers.wikidata import WikidataProvider
from worldincontext.providers.wikidata_companies import _best, _claims, _entities, _label

_POSITION, _AREA = "P625", "P2046"
#: Units of an area, in square kilometres.
_UNITS = {
    "Q712226": Decimal(1),
    "Q35852": Decimal("0.01"),  # Hectare.
    "Q25343": Decimal("0.000001"),  # Square metre.
    "Q232291": Decimal("2.589988"),  # Square mile.
}
#: The label of Wikidata is the name of the present state, too precise for the past.
_NAMES = {"Q148": "Chine"}


class WikidataPlacesProvider(WikidataProvider):
    """Towns, regions and countries, by Wikidata item."""

    name = "wikidata_places"
    display_name = "Wikidata, lieux"

    def fetch(self, dataset, path, *, items=()):
        with requests.Session() as session:
            session.headers["User-Agent"] = (
                self._get_config_or_env("user_agent") or "python-data-bridge"
            )
            found = _entities(session, set(items), _content)
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for item, place in json.loads(path.read_bytes()).items():
            if not place["label"]:
                yield Rejection(item, "Wikidata has no name for it in the languages read.")
                continue
            point = place["point"]
            yield Fact(
                item,
                PlaceFact(
                    scheme="wikidata",
                    code=item,
                    name=_NAMES.get(item, place["label"]),
                    latitude=point and _degrees(point["latitude"]),
                    longitude=point and _degrees(point["longitude"]),
                    area_km2=_square_kilometres(place["area"]),
                    citation=self.citation,
                ),
            )


def _content(entity):
    claims = _claims(entity, (_POSITION, _AREA))
    point, area = (_best(claims.get(name, ())) for name in (_POSITION, _AREA))
    return {
        "label": _label(entity),
        "point": point and point["value"],
        "area": area and area["value"],
    }


def _degrees(value):
    return Decimal(str(value)).quantize(Decimal("0.000001"))


def _square_kilometres(area):
    unit = area and _UNITS.get(area["unit"].rpartition("/")[2])
    # Never rounded down to nothing.
    return unit and max((Decimal(area["amount"]) * unit).quantize(Decimal("0.01")), Decimal("0.01"))

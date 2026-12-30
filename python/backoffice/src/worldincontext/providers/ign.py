"""The administrative limits of France, published every year by its mapping agency."""

import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from data_bridge import DataProvider, download
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.records import OfficialOutline

#: Each edition gives the limits on 1 January of its year. Add the next ones here.
_EDITIONS = (2025, 2026)
_LAYER = "ADMINEXPRESS-COG-CARTO-PE.{year}:region"


class IgnProvider(DataProvider):
    """The regions of France, overseas included, simplified by IGN for small scales.

    The overseas collectivities, such as New Caledonia, are not in this product.
    """

    name = "ign"
    display_name = "IGN, ADMIN EXPRESS"
    site_url = "https://cartes.gouv.fr/"
    documentation_url = "https://www.data.gouv.fr/datasets/admin-express/"
    publisher = "Institut national de l'information géographique et forestière (IGN)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = f"COG CARTO PE {_EDITIONS[0]}-{_EDITIONS[-1]}"
    dataset_url = "https://data.geopf.fr/wfs/ows"
    citation = "IGN, ADMIN EXPRESS COG CARTO PE, Licence Ouverte 2.0 (regions united)"

    def fetch(self, dataset, path):
        regions = {}
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / "answer"
            for year in _EDITIONS:
                regions[year] = features(dataset.url, _LAYER.format(year=year), answer)
        content = json.dumps(regions, ensure_ascii=False).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        editions = json.loads(path.read_bytes())
        years = sorted(map(int, editions))
        for year, following in zip(years, [*years[1:], None], strict=True):
            yield OfficialOutline(
                country="FRA",
                valid=TemporalRange(
                    _first_day(year),
                    _first_day(following) if following else PartialDate.open(),
                ),
                parts=tuple(region["geometry"] for region in editions[str(year)]),
            )


#: The service never gives more features at once.
_PAGE = 5000


def features(url, layer, answer, only="", sort=""):
    """The features of a layer of the web service of IGN, or those that match a CQL filter.

    ``answer`` is a temporary file. ``sort`` is a column without duplicates, needed for the
    layers with more than 5,000 features.
    """
    query = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": layer,
        "SRSNAME": "EPSG:4326",
        "OUTPUTFORMAT": "application/json",
    }
    if only:
        query["CQL_FILTER"] = only
    if sort:
        query |= {"SORTBY": sort, "COUNT": _PAGE, "STARTINDEX": 0}
    found = []
    while True:
        download(f"{url}?{urlencode(query)}", answer)
        # Only the features: the rest of the answer contains the time of the request.
        page = json.loads(answer.read_bytes())["features"]
        found += page
        if not sort or len(page) < _PAGE:
            return sorted(found, key=lambda feature: feature["id"])
        query["STARTINDEX"] += _PAGE


def _first_day(year):
    return PartialDate.day(date(year, 1, 1))

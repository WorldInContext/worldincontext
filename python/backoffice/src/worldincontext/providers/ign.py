"""The administrative limits of France, published every year by its mapping agency."""

import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from data_bridge import DataProvider, download
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.borders.records import OfficialOutline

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
                query = {
                    "SERVICE": "WFS",
                    "VERSION": "2.0.0",
                    "REQUEST": "GetFeature",
                    "TYPENAMES": _LAYER.format(year=year),
                    "SRSNAME": "EPSG:4326",
                    "OUTPUTFORMAT": "application/json",
                }
                download(f"{dataset.url}?{urlencode(query)}", answer)
                # Only the regions: the rest of the answer contains the time of the request.
                found = json.loads(answer.read_bytes())["features"]
                regions[year] = sorted(found, key=lambda region: region["id"])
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


def _first_day(year):
    return PartialDate.day(date(year, 1, 1))

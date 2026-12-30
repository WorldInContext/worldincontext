"""The states and territories of the United States, published every year by its Census Bureau."""

import json
from datetime import date

from data_bridge import DataProvider
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.records import OfficialOutline

from .layers import surface, zipped_layer

#: The Census Bureau has published the same states and territories in each edition since the one of
#: 1 January 1990. The later ones only redraw the coasts: using each of them for its own period
#: would show changes that never happened, so the latest one stands for all.
SINCE = date(1990, 1, 1)
_FILE = "cb_2025_us_state_5m"
#: By FIPS code. The others are the states and the District of Columbia.
_TERRITORIES = {"60": "ASM", "66": "GUM", "69": "MNP", "72": "PRI", "78": "VIR"}


class CensusBordersProvider(DataProvider):
    """The United States and its inhabited territories, simplified for small scales."""

    name = "census_borders"
    display_name = "U.S. Census Bureau, Cartographic Boundary Files"
    site_url = "https://www.census.gov/"
    documentation_url = (
        "https://www.census.gov/geographies/mapping-files/time-series/geo/"
        "cartographic-boundary.2025.html"
    )
    publisher = "U.S. Census Bureau"
    # From the metadata in the file: "free to use in a product or publication, however
    # acknowledgement must be given to the U.S. Census Bureau as the source".
    license = "Free to use with acknowledgement"
    license_url = documentation_url
    dataset_version = "2025, 1:5,000,000"
    dataset_url = f"https://www2.census.gov/geo/tiger/GENZ2025/shp/{_FILE}.zip"
    dataset_sha256 = "8a45692bc532dbd38938a1924f445850cef2682ea67d750d7fd2f19cfe836903"
    citation = "U.S. Census Bureau, 2025 Cartographic Boundary Files, 1:5,000,000 (states united)"

    def read(self, path):
        parts = {}
        with zipped_layer(path, f"{_FILE}.shp") as states:
            for state in states:
                country = _TERRITORIES.get(state.get("STATEFP"), "USA")
                shape = surface(state)
                shape.transform(4326)
                parts.setdefault(country, []).append(json.loads(shape.geojson))
        for country, shapes in sorted(parts.items()):
            yield OfficialOutline(
                country=country,
                valid=TemporalRange(PartialDate.day(SINCE), PartialDate.open()),
                parts=tuple(shapes),
            )

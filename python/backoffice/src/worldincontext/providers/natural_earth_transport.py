"""The roads, railways and ports of Natural Earth, a map of the world without dates."""

from datetime import date

from data_bridge import DataProvider, Fact, read_geojson
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.networks.infrastructures.kinds import PORTS, RAILWAYS, ROADS

_FOLDER = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson"
#: Day of the edition. Nothing says when what it draws was opened, nor closed since.
_EDITION = date(2022, 5, 13)
_NO_DATES = TemporalRange(PartialDate.unknown(), PartialDate.unknown())

_ROADS = {
    "Major Highway": "major", "Beltway": "major", "Bypass": "major",
    "Secondary Highway": "secondary",
    "Road": "other", "Track": "other", "Unknown": "other",
    "Ferry Route": "ferry", "Ferry, seasonal": "ferry",
}  # fmt: skip


class _NaturalEarthLayer(DataProvider):
    abstract = True
    site_url = "https://www.naturalearthdata.com/"
    publisher = "Natural Earth"
    license = "Public domain"
    license_url = "https://www.naturalearthdata.com/about/terms-of-use/"
    dataset_version = "5.1.2"

    def read(self, path):
        for number, item in enumerate(read_geojson(path)):
            # Most lines have no identifier. The edition is fixed, so their order is too.
            yield Fact(
                str(number),
                InfrastructureFact(
                    shape=item["geometry"],
                    valid=_NO_DATES,
                    seen_on=_EDITION,
                    published_on=_EDITION,
                    **self.describe_item(item["properties"]),
                ),
            )

    def describe_item(self, row):
        """The other values of the fact."""
        raise NotImplementedError


class NaturalEarthRoadsProvider(_NaturalEarthLayer):
    name = "natural_earth_roads"
    display_name = "Natural Earth, roads 1:10m"
    documentation_url = "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/roads/"
    dataset_url = f"{_FOLDER}/ne_10m_roads.geojson"
    dataset_sha256 = "66a0c7b438e92fd124822cc5921cfa11042f48c294ade5e0f03f2c6640fd0248"
    citation = "Natural Earth 5.1.2, Roads 1:10m, https://www.naturalearthdata.com/"

    def describe_item(self, row):
        return {
            "kind": ROADS,
            "category": _ROADS[row["type"]],
            "name": row["name"] or "",
            "rank": 1 if row["scalerank"] <= 3 else 2,
        }


class NaturalEarthRailwaysProvider(_NaturalEarthLayer):
    name = "natural_earth_railways"
    display_name = "Natural Earth, railroads 1:10m"
    documentation_url = "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/railroads/"
    dataset_url = f"{_FOLDER}/ne_10m_railroads.geojson"
    dataset_sha256 = "a0962d7866060ae3e24df255f6d662389ac9ba7e0df40cf329c2281190b861e6"
    citation = "Natural Earth 5.1.2, Railroads 1:10m, https://www.naturalearthdata.com/"

    def describe_item(self, row):
        return {
            "kind": RAILWAYS,
            "category": "ferry" if row["featurecla"] == "Railroad ferry" else "railway",
            "rank": 1 if row["scalerank"] <= 4 else 2,
        }


class NaturalEarthPortsProvider(_NaturalEarthLayer):
    name = "natural_earth_ports"
    display_name = "Natural Earth, ports 1:10m"
    documentation_url = "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/ports/"
    dataset_url = f"{_FOLDER}/ne_10m_ports.geojson"
    dataset_sha256 = "c5a5028f5187a5e1b9fe7f0fab99804a8be7482099a2365d404fb7e9dd6b5457"
    citation = "Natural Earth 5.1.2, Ports 1:10m, https://www.naturalearthdata.com/"

    def describe_item(self, row):
        return {
            "kind": PORTS,
            "category": "seaport",
            "code": str(row["ne_id"]),
            "name": row["name"] or "",
            # From 3 for the largest to 8.
            "rank": row["scalerank"] - 2,
        }

"""The counties of the United States, to place what is only known by its county."""

import csv
import io
import zipfile
from decimal import Decimal

from data_bridge import DataProvider, Fact
from django_temporal_core.places import PlaceFact

from .files import download_all

COUNTY = "fips-county"
STATE = "fips-state"

_FOLDER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer"
#: The first one is right. The other has the counties that Connecticut no longer uses.
_YEARS = (2025, 2021)


class CensusPlacesProvider(DataProvider):
    """Counties, with the point that the Census Bureau draws inside each of them."""

    name = "census_places"
    display_name = "U.S. Census Bureau, Gazetteer Files"
    site_url = "https://www.census.gov"
    documentation_url = (
        "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"
    )
    publisher = "U.S. Census Bureau"
    license = "Domaine public (administration fédérale des États-Unis)"
    license_url = "https://www.census.gov/about/policies/citation.html"
    dataset_version = f"Gazetteer {_YEARS[0]}"
    dataset_url = f"{_FOLDER}/"
    citation = f"U.S. Census Bureau, {_YEARS[0]} Gazetteer Files, public domain"

    def fetch(self, dataset, path):
        name = "{0}_Gaz_counties_national.zip"
        return download_all(
            {f"{year}.zip": f"{_FOLDER}/{year}_Gazetteer/{name.format(year)}" for year in _YEARS},
            path,
        )

    def read(self, path):
        seen = set()
        with zipfile.ZipFile(path) as editions:
            for year in _YEARS:
                for row in _rows(editions.read(f"{year}.zip")):
                    code = row["GEOID"]
                    if code in seen:
                        continue
                    seen.add(code)
                    yield Fact(
                        f"{COUNTY}/{code}",
                        PlaceFact(
                            scheme=COUNTY,
                            code=code,
                            level="county",
                            name=f"{row['NAME']}, {row['USPS']}",
                            latitude=Decimal(row["INTPTLAT"]),
                            longitude=Decimal(row["INTPTLONG"]),
                            citation=self.citation,
                        ),
                    )


def _rows(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        text = archive.read(archive.namelist()[0]).decode("utf-8-sig")
    lines = [line.strip() for line in text.splitlines()]
    # The separator changed from one edition to the next.
    return csv.DictReader(lines, delimiter="|" if "|" in lines[0] else "\t")

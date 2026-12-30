import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .census import VINTAGE
from .census_divisions_population import (
    RESIDENTS_OF_PART,
    CensusDivisionsPopulationProvider,
    latest_vintage,
)
from .files import download_all, download_text

_NINETIES = "su-99-7_us.txt"
_TWO_THOUSANDS = "sub-est00int.csv"
_TWENTY_TENS = "sub-est2020int.csv"
_CURRENT = "sub-est{year}.csv"
#: A whole place. The other rows give its part in each county, and other kinds of areas.
_PLACE = "162"
#: "01 07000 Birmingham city, AL      249459    251657"
_LINE = re.compile(r"(\d\d) (\d{5}) (.+?), [A-Z]{2} +(\d[\d ]*)$")
_YEAR = re.compile(r"7/1/(\d\d)\b")
#: No estimates of the places in the 1990s agree with the census of 2000.
_BEFORE_CENSUS = f"{RESIDENTS_OF_PART}, estimée avant le recensement de 2000"


class CensusPlacesPopulationProvider(CensusDivisionsPopulationProvider):
    """The population of the incorporated places since 1990, from the U.S. Census Bureau.

    The places that only exist in the statistics (CDP) have no yearly estimates. Each file counts
    all its years within the limits of its last one.
    """

    name = "census_places_population"
    display_name = "U.S. Census Bureau, population of cities and towns"

    def fetch(self, dataset, path):
        datasets = f"{dataset.url}datasets/"
        vintages = sorted(set(VINTAGE.findall(download_text(datasets))), reverse=True)
        latest = latest_vintage(vintages, datasets, "cities")
        files = {
            _NINETIES: f"{dataset.url}tables/1990-2000/cities/totals/",
            _TWO_THOUSANDS: f"{datasets}2000-2010/intercensal/cities/",
            _TWENTY_TENS: f"{datasets}2010-2020/intercensal/cities/",
            _CURRENT.format(year=latest): f"{datasets}2020-{latest}/cities/totals/",
        }
        return download_all({n: folder + n for n, folder in files.items()}, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                try:
                    found = list(_figures(name, archive.read(name)))
                    if not found:
                        raise ValueError("no figure was found")
                except (KeyError, TypeError, ValueError) as error:
                    yield Rejection(name, f"The form of this file has changed: {error!r}")
                    continue
                names = defaultdict(set)
                for code, label, _, _ in found:
                    names[code].add(label)
                for code, labels in names.items():
                    if len(labels) > 1:
                        both = ", ".join(sorted(labels))
                        yield Rejection(f"{code}/{name}", f"The same code for {both}.")
                for code, label, year, value in found:
                    if len(names[code]) > 1:
                        continue
                    yield PopulationRecord(
                        key=f"{code}/{year}",
                        country=code,
                        scheme="us-fips",
                        label=label,
                        valid=TemporalRange.whole_year(year),
                        coded_on=date(year, 7, 1),
                        value=Decimal(value),
                        status="estimated",
                        population=_BEFORE_CENSUS if year < 2000 else RESIDENTS_OF_PART,
                    )


def _figures(name, content):
    """The code, name, year and population on 1 July. Each file gives the years of its decade."""
    if name == _NINETIES:
        yield from _nineties(content.decode("latin-1"))
        return
    first, last = {_TWO_THOUSANDS: (2000, 2009), _TWENTY_TENS: (2010, 2019)}.get(name) or (
        2020,
        int(name[7:11]),
    )
    for row in csv.DictReader(io.StringIO(content.decode("latin-1"))):
        if row["SUMLEV"] == _PLACE:
            for year in range(first, last + 1):
                value = int(row[f"POPESTIMATE{year}"])
                yield row["STATE"] + row["PLACE"], row["NAME"], year, value


def _nineties(text):
    """Two tables, one after the other: the last years, then the first ones."""
    years = []
    for line in text.splitlines():
        if line.startswith("FIPS"):
            years = [1900 + int(year) for year in _YEAR.findall(line)]
        elif found := _LINE.match(line.rstrip()):
            state, place, label, figures = found.groups()
            # The first table ends with 1994. The second one, with the census of April 1990.
            for year, value in zip(years, figures.split(), strict=False):
                yield state + place, label, year, int(value)

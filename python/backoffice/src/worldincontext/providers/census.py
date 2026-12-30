import csv
import io
import re
import zipfile
from decimal import Decimal

import openpyxl
from data_bridge import DataProvider, DownloadError, Rejection
from django_temporal_core import TemporalRange

from worldincontext.providers.files import download_all, download_text
from worldincontext.society.population.records import PopulationRecord

_HISTORY = "popclockest.txt"
_NINETIES = "us-est90int-07-{year}.csv"
_TWO_THOUSANDS = "us-est00int-tot.csv"
_TWENTY_TENS = "nst-est2020int-pop.xlsx"
_CURRENT = "NST-EST{year}-ALLDATA.csv"
VINTAGE = re.compile(r'href="2020-(\d{4})/"')

_ABROAD = "Population résidente et forces armées à l'étranger au 1er juillet"
_STATES = "50 États et district de Columbia"
_NOT_COUNTED = "sans Porto Rico ni les autres territoires"
RESIDENTS = f"Population résidente au 1er juillet, {_STATES}, {_NOT_COUNTED}"
#: Who is counted, from the notes of the source: first year, and words to show.
_SCOPES = (
    (1980, RESIDENTS),
    (1950, f"{_ABROAD}, Alaska et Hawaï compris, {_NOT_COUNTED}"),
    (1940, f"{_ABROAD}, sans l'Alaska ni Hawaï, {_NOT_COUNTED}"),
    (1900, f"Population résidente au 1er juillet, sans l'Alaska ni Hawaï, {_NOT_COUNTED}"),
)  # fmt: skip


class CensusPopulationProvider(DataProvider):
    """The population of the United States since 1900, from the U.S. Census Bureau.

    The API needs a key. These files do not. Each decade has its own file: once the next census
    is known, the Bureau publishes estimates that agree with both, and they are used here.
    """

    name = "census_population"
    display_name = "U.S. Census Bureau, population estimates"
    site_url = "https://www.census.gov/programs-surveys/popest.html"
    documentation_url = (
        "https://www.census.gov/programs-surveys/popest/technical-documentation/methodology.html"  # noqa: E501
    )
    publisher = "U.S. Census Bureau"
    license = "Domaine public (administration fédérale des États-Unis)"
    license_url = "https://www.census.gov/about/policies/citation.html"
    dataset_url = "https://www2.census.gov/programs-surveys/popest/"
    citation = "U.S. Census Bureau, Population Division, Population Estimates Program"

    def fetch(self, dataset, path):
        datasets, tables = f"{dataset.url}datasets/", f"{dataset.url}tables/"
        vintages = VINTAGE.findall(download_text(datasets))
        if not vintages:
            raise DownloadError(f"{datasets}: no estimates since 2020 were found.")
        latest = max(vintages)
        current = _CURRENT.format(year=latest)
        nineties = [_NINETIES.format(year=year) for year in range(1990, 2000)]
        return download_all(
            {
                _HISTORY: f"{tables}1900-1980/national/totals/{_HISTORY}",
                **{name: f"{tables}1990-2000/intercensal/national/{name}" for name in nineties},
                _TWO_THOUSANDS: f"{datasets}2000-2010/intercensal/national/{_TWO_THOUSANDS}",
                _TWENTY_TENS: f"{tables}2010-2020/intercensal/national/{_TWENTY_TENS}",
                current: f"{datasets}2020-{latest}/state/totals/{current}",
            },
            path,
        )

    def read(self, path):
        figures = {}
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                content = archive.read(name)
                try:
                    figures |= _figures(name, content)
                except (KeyError, LookupError, TypeError, ValueError) as error:
                    yield Rejection(name, f"The form of this file has changed: {error!r}")
        for year in range(min(figures, default=1900), max(figures, default=1900) + 1):
            if year not in figures:
                yield Rejection(str(year), "The source has no figure for this year.")
                continue
            yield PopulationRecord(
                key=str(year),
                country="USA",
                label="États-Unis",
                # An estimate at the middle of the year stands for the year.
                valid=TemporalRange.whole_year(year),
                value=Decimal(figures[year]),
                status="estimated",
                population=next(words for first, words in _SCOPES if year >= first),
            )


def _figures(name, content):
    """The population on 1 July by year. Each file only gives the years of its decade."""
    if name == _TWENTY_TENS:
        rows = list(openpyxl.load_workbook(io.BytesIO(content), read_only=True).active.values)
        (years,) = (row for row in rows if 2010 in row)
        (country,) = (row for row in rows if row[0] == "United States")
        found = {
            year: value for year, value in zip(years, country, strict=True) if type(year) is int
        }
        expected = range(2010, 2020)
    elif name == _HISTORY:
        lines = re.findall(r"July 1, (\d{4}) +([\d,]+)", content.decode("latin-1"))
        found = {int(year): _number(value) for year, value in lines}
        expected = range(1900, 1990)
    elif name == _TWO_THOUSANDS:
        rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        found = {int(row["YEAR"]): _number(row["TOT_POP"]) for row in rows if row["MONTH"] == "7"}
        expected = range(2000, 2010)
    elif name.startswith("NST-EST"):
        rows = csv.DictReader(io.StringIO(content.decode("latin-1")))
        (country,) = (row for row in rows if row["NAME"] == "United States")
        expected = range(2020, int(name[7:11]) + 1)
        found = {year: _number(country[f"POPESTIMATE{year}"]) for year in expected}
    else:
        # One file for each year of the 1990s, by month and age.
        year = int(name[-8:-4])
        rows = csv.reader(io.StringIO(content.decode("latin-1")))
        (total,) = (row[2] for row in rows if row[:2] == [f"July 1, {year}", "All Age"])
        found = {year: _number(total)}
        expected = [year]
    return {year: found[year] for year in expected}


def _number(text):
    return int(text.replace(",", ""))

import csv
import io
import zipfile
from collections import defaultdict
from datetime import datetime

from data_bridge import DataProvider, Rejection

from worldincontext.society.health.months import ends_of_months, of_each_month, rates
from worldincontext.society.population.records import ISO

from .files import download_all

_FILES = "https://raw.githubusercontent.com/CSSEGISandData/COVID-19/master/csse_covid_19_data/"
_PLACES = "UID_ISO_FIPS_LookUp_Table.csv"
_FIPS = "us-fips"
#: The source has its own code for Kosovo, which has none in ISO 3166-1.
_OTHER_CODES = {"XKS": "XKX"}


class JohnsHopkinsProvider(DataProvider):
    """Covid-19 from January 2020 to March 2023, when the university stopped its count.

    The files give the total since the start, for each day.
    """

    abstract = True
    site_url = "https://github.com/CSSEGISandData/COVID-19"
    documentation_url = f"{site_url}/blob/master/csse_covid_19_data/README.md"
    publisher = "Johns Hopkins University"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    citation = (
        "COVID-19 Data Repository by the Center for Systems Science and Engineering (CSSE) at "
        "Johns Hopkins University"
    )
    #: Name of the file of the figures.
    figures: str
    #: What is counted.
    counted: str

    def describe(self):
        self.dataset_url = f"{_FILES}csse_covid_19_time_series/{self.figures}"
        return super().describe()

    def fetch(self, dataset, path, **query):
        urls = {_PLACES: _FILES + _PLACES, self.figures: dataset.url}
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            places = list(_rows(archive, _PLACES))
            rows = list(_rows(archive, self.figures))
        days = {}
        for column in rows[0] if rows else ():
            try:
                days[datetime.strptime(column, "%m/%d/%y").date()] = column
            except ValueError:  # Not a day: what the source says about the place.
                continue
        columns = {end: days[end] for end in ends_of_months(days)}
        if not columns:
            yield Rejection(self.figures, "The file has no complete month.")
            return
        for (scheme, code), (label, residents, members) in self.group(rows, places).items():
            if not residents:
                yield Rejection(f"{scheme}/{code}", f"{label}: no population in the source.")
                continue
            totals = {
                end: sum(int(float(row[column] or 0)) for row in members)
                for end, column in columns.items()
            }
            added = of_each_month(totals, list(columns))
            yield from rates(code, scheme, label, added, residents, self.counted)

    def group(self, rows, places):
        """Label, population and rows of each territory, by scheme and code."""
        raise NotImplementedError


def _rows(archive, name):
    with archive.open(name) as file:
        yield from csv.DictReader(io.TextIOWrapper(file, "utf-8-sig", newline=""))


class _Countries(JohnsHopkinsProvider):
    abstract = True

    def group(self, rows, places):
        by_name = {(p["Country_Region"], p["Province_State"]): p for p in places if not p["Admin2"]}
        members, facts = defaultdict(list), {}
        for row in rows:
            country, province = row["Country/Region"], row["Province/State"]
            # A province of China or Australia has the code of its country, Martinique its own.
            place = by_name.get((country, province))
            if place is None or not place["iso3"]:  # A ship, or the Olympic Games.
                continue
            whole = by_name.get((country, ""))
            if whole and whole["iso3"] == place["iso3"]:
                place = whole
            code = _OTHER_CODES.get(place["iso3"], place["iso3"])
            label = place["Province_State"] or place["Country_Region"]
            facts[code] = label.rstrip("*"), int(place["Population"] or 0)
            members[code].append(row)
        return {(ISO, code): (*facts[code], members[code]) for code in members}


class _UnitedStates(JohnsHopkinsProvider):
    abstract = True

    def group(self, rows, places):
        residents = {place["UID"]: int(place["Population"] or 0) for place in places}
        states = {
            place["Province_State"]: place
            for place in places
            if place["iso2"] and place["FIPS"] and not place["Admin2"]
        }
        found, members = {}, defaultdict(list)
        for row in rows:
            state = states.get(row["Province_State"])
            if state is None:  # A ship.
                continue
            # Cases of an unknown county, or of another state, only count in the state.
            key = _FIPS, f"{int(state['FIPS']):02}"
            found[key] = row["Province_State"], residents[state["UID"]]
            members[key].append(row)
            fips = int(float(row["FIPS"] or 0))
            if 1000 < fips < 80000:
                key = _FIPS, f"{fips:05}"
                found[key] = f"{row['Admin2']}, {row['Province_State']}", residents[row["UID"]]
                members[key].append(row)
        return {key: (*found[key], members[key]) for key in found}


CASES = "Cas de Covid-19 confirmés et déclarés, sur la population donnée par la source"
DEATHS = "Décès dus au Covid-19 déclarés, sur la population donnée par la source"


class CountryCasesProvider(_Countries):
    name = "johns_hopkins_cases"
    display_name = "Johns Hopkins University, Covid-19 cases by country"
    figures = "time_series_covid19_confirmed_global.csv"
    counted = CASES


class CountryDeathsProvider(_Countries):
    name = "johns_hopkins_deaths"
    display_name = "Johns Hopkins University, Covid-19 deaths by country"
    figures = "time_series_covid19_deaths_global.csv"
    counted = DEATHS


class UnitedStatesCasesProvider(_UnitedStates):
    name = "johns_hopkins_us_cases"
    display_name = "Johns Hopkins University, Covid-19 cases by state and county"
    figures = "time_series_covid19_confirmed_US.csv"
    counted = CASES


class UnitedStatesDeathsProvider(_UnitedStates):
    name = "johns_hopkins_us_deaths"
    display_name = "Johns Hopkins University, Covid-19 deaths by state and county"
    figures = "time_series_covid19_deaths_US.csv"
    counted = DEATHS

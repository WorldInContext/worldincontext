import csv
import io
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider

from worldincontext.society.health.months import ends_of_months, of_each_month, rates
from worldincontext.society.population.records import ISO

from .files import download_all

_RESOURCE = "https://www.data.gouv.fr/api/1/datasets/r/"
_TESTS, _HOSPITALS = "tests.csv", "hospitals.csv"
_FILES = {
    _TESTS: f"{_RESOURCE}426bab53-e3f5-4c6a-9d54-dba4442b3dbc",
    # It also says in which region each department is.
    _HOSPITALS: f"{_RESOURCE}5c4e1452-3850-4b59-b11c-3dd51d7fb8b5",
}
_DEPARTMENT, _REGION = "insee-departement", "insee-region"


class SantePubliqueFranceProvider(DataProvider):
    """Covid-19 in the departments of France, until June 2023. The regions are their sums."""

    abstract = True
    documentation_url = "https://www.data.gouv.fr/datasets/60190d00a7273a8100dd4d38"
    dataset_url = _FILES[_TESTS]
    publisher = "Santé publique France"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    of_country = False
    counted: str

    def fetch(self, dataset, path, **query):
        return download_all({**_FILES, _TESTS: dataset.url}, path, compress=True)

    def read(self, path):
        tests, residents, regions = defaultdict(dict), defaultdict(dict), {}
        deaths = defaultdict(dict)
        with zipfile.ZipFile(path) as archive:
            for row in _rows(archive, _HOSPITALS, ","):
                regions[row["dep"]] = row["reg"], row["lib_dep"], row["lib_reg"]
                deaths[row["dep"]][date.fromisoformat(row["date"])] = int(row["dchosp"] or 0)
            for row in _rows(archive, _TESTS, ";"):
                if row["cl_age90"] == "0":  # Every age.
                    day = date.fromisoformat(row["jour"])
                    tests[row["dep"]][day] = _number(row["P"])
                    residents[row["dep"]][day] = _number(row["pop"])
        places = defaultdict(list)
        labels = {}
        for department, (region, label, region_label) in regions.items():
            if self.of_country:
                places[ISO, "FRA"].append(department)
                labels[ISO, "FRA"] = "France"
                continue
            places[_DEPARTMENT, department].append(department)
            places[_REGION, region].append(department)
            labels[_DEPARTMENT, department], labels[_REGION, region] = label, region_label
        added = self.count(tests, deaths)
        for (scheme, code), members in places.items():
            ends = sorted(set.intersection(*(set(added.get(member, ())) for member in members)))
            total = {end: sum(added[member][end] for member in members) for end in ends}
            for end, count in total.items():
                people = sum(_on(residents[member], end) for member in members)
                yield from rates(
                    code, scheme, labels[scheme, code], {end: count}, people, self.counted
                )

    def count(self, tests, deaths):
        """The count of each month, by department and last day of the month."""
        raise NotImplementedError


def _rows(archive, name, delimiter):
    with archive.open(name) as file:
        text = io.TextIOWrapper(file, "utf-8-sig", newline="")
        yield from csv.DictReader(text, delimiter=delimiter)


def _number(text):
    return int(Decimal(text.replace(",", ".")))


def _on(residents, day):
    """The population used by the source on a day, or the closest it has."""
    return residents[min(residents, key=lambda known: abs(known - day))]


class DivisionCasesProvider(SantePubliqueFranceProvider):
    name = "sante_publique_france_divisions_cases"
    display_name = "Santé publique France, Covid-19 des régions et départements"
    site_url = "https://www.data.gouv.fr/datasets/627bb8f730b66f355009d069"
    citation = "Santé publique France, SI-DEP, tests positifs au SARS-CoV-2"
    counted = "Personnes testées positives au SARS-CoV-2, au jour du prélèvement"

    def count(self, tests, deaths):
        added = {}
        for department, by_day in tests.items():
            months = defaultdict(int)
            for day, count in by_day.items():
                months[day.replace(day=1)] += count
            # The file starts and ends within a month.
            added[department] = {
                end: months[end.replace(day=1)]
                for end in ends_of_months(by_day)
                if end.replace(day=1) in by_day
            }
        return added


class CountryCasesProvider(DivisionCasesProvider):
    name = "sante_publique_france_cases"
    display_name = "Santé publique France, Covid-19 en France"
    of_country = True


class DivisionDeathsProvider(SantePubliqueFranceProvider):
    name = "sante_publique_france_divisions_deaths"
    display_name = "Santé publique France, décès du Covid-19 à l'hôpital"
    site_url = "https://www.data.gouv.fr/datasets/60190d00a7273a8100dd4d38"
    citation = "Santé publique France, Synthèse des indicateurs de suivi de l'épidémie de COVID-19"
    counted = "Décès dus au Covid-19 à l'hôpital seulement, sans ceux des Ehpad ni à domicile"

    def count(self, tests, deaths):
        added = {}
        for department, totals in deaths.items():
            # The first total, of 18 March 2020, holds the few deaths before that day.
            added[department] = of_each_month(totals, ends_of_months(totals), keep_last=True)
        return added

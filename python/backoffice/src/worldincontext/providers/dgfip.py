"""The accounts of the municipalities, departments and regions of France, from the tax office.

Free, without account nor key. There is one file for each year or group of years: the new ones are
found in the catalogue of the site.
"""

import csv
import io
import json
import re
import zipfile
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from data_bridge import DataProvider, DownloadError, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .files import download_all, download_text

_CATALOGUE = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets"
_NAMES = "comptes-individuels-des-"
_FILE = re.compile(_NAMES + r"(communes|departements|regions)\b.*-fichier-global-(\d{4})")
_COMMUNE, _DEPARTMENT, _REGION = "insee-commune", "insee-departement", "insee-region"
_COLLECTIVITY = "insee-collectivite"
#: The numbers that the tax office gives to the departments and regions overseas, with ours.
_OVERSEAS = {
    "101": ("971", "01"),
    "102": ("973", "03"),
    "103": ("972", "02"),
    "104": ("974", "04"),
    "106": ("976", "06"),
}
#: Where one authority has the powers of the department and of the region, and since when.
_BOTH = {"102": 2016, "103": 2016, "106": 2014}
_CORSICA, _CORSICA_MERGED = "02A", 2018
_ALSACE, _ALSACE_MERGED = "067", 2021


class DgfipProvider(DataProvider):
    """One amount of the main budget of each authority, in euros per inhabitant."""

    abstract = True
    site_url = "https://data.economie.gouv.fr/explore/?q=comptes+individuels"
    documentation_url = "https://data.economie.gouv.fr/api/explore/v2.1/console"
    publisher = "Direction générale des Finances publiques (DGFiP)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    #: What is counted.
    counted: str
    #: For each kind of file, the first year to ask for.
    since: dict[str, int]
    #: For each kind of file, the column of the total, then those of its parts with their codes.
    totals: dict[str, str]
    parts: dict[str, dict[str, str]] = {}
    dimension = ""

    def describe(self):
        wanted = {"select": "dataset_id", "limit": 100}
        wanted["where"] = f'startswith(dataset_id,"{_NAMES}")'
        self.dataset_url = f"{_CATALOGUE}?{urlencode(wanted)}"
        return super().describe()

    def fetch(self, dataset, path, **query):
        urls = {}
        for found in json.loads(download_text(dataset.url))["results"]:
            name = _FILE.match(found["dataset_id"])
            if name and int(name[2]) >= self.since.get(name[1], 9999):
                columns = ",".join([*_IDENTITY[name[1]], *self._columns(name[1])])
                chosen = urlencode({"delimiter": ";", "select": columns})
                urls[f"{name[1]}-{name[2]}.csv"] = (
                    f"{_CATALOGUE}/{found['dataset_id']}/exports/csv?{chosen}"
                )
        if not urls:
            raise DownloadError(f"{dataset.url}: no accounts were found.")
        return download_all(dict(sorted(urls.items())), path, compress=True)

    def _columns(self, kind):
        return {self.totals[kind]: "", **self.parts.get(kind, {})}

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for file_name in archive.namelist():
                kind = file_name.split("-")[0]
                year, *_, label = _IDENTITY[kind]
                with archive.open(file_name) as file:
                    rows = csv.DictReader(io.TextIOWrapper(file, "utf-8-sig"), delimiter=";")
                    for row in rows:
                        in_year, name = int(row[year][:4]), row[label].strip()
                        places = _PLACES[kind](row, in_year)
                        if not places:
                            yield Rejection(
                                f"{name}/{in_year}", f"Unknown department: {row['dep']}."
                            )
                        for scheme, code in places:
                            yield from self._read_row(row, kind, scheme, code, in_year, name)

    def _read_row(self, row, kind, scheme, code, year, label):
        for column, part in self._columns(kind).items():
            text = row[column]
            if not text:  # Such as a new municipality that has no accounts yet.
                continue
            key = "/".join(filter(None, [scheme, code, str(year), part]))
            try:
                value = Decimal(text)
            except InvalidOperation:
                yield Rejection(key, f"Unreadable figure: {text!r}.")
                continue
            if part and not value:  # It has often been counted in another part.
                continue
            yield PopulationRecord(
                key=key,
                country=code,
                scheme=scheme,
                label=label,
                valid=TemporalRange.whole_year(year),
                value=value,
                population=self.counted,
                dimensions=((self.dimension, part),) if part else (),
            )


#: The columns of the year, of the code and of the name.
_IDENTITY = {
    "communes": ("an", "dep", "icom", "inom"),
    "departements": ("exer", "dep", "lbudg"),
    "regions": ("exer", "reg", "lbudg"),
}


def _find_commune(row, year):
    department, number = row["dep"], row["icom"]
    # Overseas, the first digit of the number is the last one of the department.
    if department in _OVERSEAS:
        return [(_COMMUNE, "97" + number)]
    # In 2011 only, some municipalities of the Pacific have other numbers, that say nothing.
    return [(_COMMUNE, department[1:] + number)] if department.startswith("0") else []


def _find_department(row, year):
    code = row["dep"]
    if code in _OVERSEAS:
        department, region = _OVERSEAS[code]
        places = [(_DEPARTMENT, department)]
        return [*places, (_REGION, region)] if year >= _BOTH.get(code, 9999) else places
    if code == _CORSICA and year >= _CORSICA_MERGED:
        return [(_REGION, "94")]
    if code == _ALSACE and year >= _ALSACE_MERGED:
        return [(_COLLECTIVITY, "6AE")]
    return [(_DEPARTMENT, code[1:])]


def _find_region(row, year):
    code = row["reg"]
    return [(_REGION, _OVERSEAS[code][1] if code in _OVERSEAS else code[1:])]


_PLACES = {
    "communes": _find_commune,
    "departements": _find_department,
    "regions": _find_region,
}
_DIVISIONS = {"departements": 2008, "regions": 2008}
#: Thirty-five thousand figures a year: what is older is in the source, in the same form.
_COMMUNES = {"communes": 2011}
_BUDGET = "Budget principal, par habitant"


class DgfipDivisionsDebtProvider(DgfipProvider):
    name = "dgfip_divisions_debt"
    display_name = "DGFiP, dette des départements et des régions"
    citation = "DGFiP, Comptes individuels des départements et des régions, encours de la dette"
    counted = f"{_BUDGET}, au 31 décembre : dettes bancaires et assimilées"
    since = _DIVISIONS
    totals = {"departements": "fdba", "regions": "fdba"}


class DgfipDivisionsCostsProvider(DgfipProvider):
    name = "dgfip_divisions_costs"
    display_name = "DGFiP, charges de fonctionnement des départements et des régions"
    citation = (
        "DGFiP, Comptes individuels des départements et des régions, charges de fonctionnement"
    )
    counted = _BUDGET
    since = _DIVISIONS
    totals = {"departements": "ftcf", "regions": "ftcf"}
    dimension = "local-cost"
    parts = {
        "departements": {
            "fchp": "staff",
            "face": "purchases",
            "faid": "social-aid",
            "ffsh": "care-homes",
            "fsub": "subsidies",
            "fchf": "interest",
        },
        "regions": {
            "fchp": "staff",
            "face": "purchases",
            "fcop": "contributions",
            "fsub": "subsidies",
            "fchf": "interest",
        },
    }


class DgfipDivisionsEquipmentProvider(DgfipProvider):
    name = "dgfip_divisions_equipment"
    display_name = "DGFiP, dépenses d'équipement des départements et des régions"
    citation = "DGFiP, Comptes individuels des départements et des régions, dépenses d'équipement"
    counted = _BUDGET
    since = _DIVISIONS
    totals = {"departements": "fded", "regions": "fded"}


class DgfipCommunesDebtProvider(DgfipProvider):
    name = "dgfip_communes_debt"
    display_name = "DGFiP, dette des communes"
    citation = "DGFiP, Comptes individuels des communes, encours de la dette"
    counted = f"{_BUDGET}, au 31 décembre"
    since = _COMMUNES
    totals = {"communes": "fdette"}


class DgfipCommunesCostsProvider(DgfipProvider):
    name = "dgfip_communes_costs"
    display_name = "DGFiP, charges de fonctionnement des communes"
    citation = "DGFiP, Comptes individuels des communes, charges de fonctionnement"
    counted = _BUDGET
    since = _COMMUNES
    totals = {"communes": "fcharge"}


class DgfipCommunesEquipmentProvider(DgfipProvider):
    name = "dgfip_communes_equipment"
    display_name = "DGFiP, dépenses d'équipement des communes"
    citation = "DGFiP, Comptes individuels des communes, dépenses d'équipement"
    counted = _BUDGET
    since = _COMMUNES
    totals = {"communes": "fequip"}

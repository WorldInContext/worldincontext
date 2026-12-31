"""What the French State gives to associations, from the lists annexed to its budgets."""

import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import PurePath

import openpyxl
from data_bridge import DataProvider, Fact, Rejection
from django_public_works.amounts import Amount
from django_public_works.contractors import Contractor
from django_public_works.loading import AwardedWorkFact
from django_public_works.text import searchable
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from .files import download_all
from .ign_places import COMMUNE

_DATASETS = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets"
_EXPORT = "exports/csv?delimiter=%3B"
_LONG_NAME = "donnees-de-lannexe-jaune-effort-fin"
#: The file of each year of payments, which is two years before that of the budget. None was
#: published for 2022: the dataset only has a hundred lines.
_LISTS = {
    "2016.csv": f"projet-de-loi-de-finances-pour-2018-plf-2018-{_LONG_NAME}/{_EXPORT}",
    "2017.xlsx": f"projet-de-loi-de-finances-pour-2019-plf-2019-{_LONG_NAME}/attachments/"
    "plf2019_jaune_asso_liste_associations2017_xlsx",
    "2018.csv": f"projet-de-loi-de-finances-pour-2020-plf-2020-{_LONG_NAME}/{_EXPORT}",
    "2019.xlsx": f"projet-de-loi-de-finances-pour-2021-plf-2021-{_LONG_NAME}/attachments/"
    "plf_2021_credits_attribues_au_monde_associatif_2019_xlsx",
    "2020.csv": f"projet-de-loi-de-finances-pour-2022-plf-2022-{_LONG_NAME}/attachments/"
    "plf_2022_jaune_associations_csv",
    "2021.xlsx": "plf-2023-effort-financier-de-l-etat-en-faveur-des-associations-liste-des-credits"
    "/attachments/plf_2023_effort_financier_de_l_etat_en_faveur_des_associations_liste_des_"
    "credits_attribues_xlsx",
    "2023.csv": "plf25-donnees-de-l-annexe-jaune-effort-financier-de-l-etat-en-faveur-des-"
    f"associations/{_EXPORT}",
}
#: The names of the programmes, which the lists only number: the latest first.
_PROGRAMS = {
    "programs-2025.json": "plf25-depenses-2025-selon-destination/exports/json"
    "?select=programme%20as%20code%2Clibelle_programme%20as%20name"
    "&group_by=programme%2Clibelle_programme",
    "programs-2014.json": "plf-2014-nomenclature-par-destination/exports/json"
    "?select=code_programme%20as%20code%2Cprogramme%20as%20name"
    "&group_by=code_programme%2Cprogramme",
}
#: Start of the name of each column, in the words of ``searchable``.
_COLUMNS = {
    "program": ("programme",),
    "siren": ("siren",),
    "nic": ("nic",),
    "name": ("denomination",),
    "amount": ("montant",),
    "purpose": ("objet",),
    "form": ("categorie juridique", "nomenclature juridique"),
    "department": ("cog code departement",),
    "town": ("cog code",),
}
_CITIES = {"751": "75056", "6938": "69123", "132": "13055"}
_CENT = Decimal("0.01")
#: Associations, foundations and unions, in the legal forms of Insee. Nothing else is named: a
#: person who runs a business could be there.
_ASSOCIATION = "9"


class FrenchGrantsProvider(DataProvider):
    """One line per payment: association, amount, purpose and budget programme."""

    name = "french_grants"
    display_name = "Budget de l'État, effort financier en faveur des associations"
    site_url = "https://data.economie.gouv.fr/explore/?q=jaune+associations"
    documentation_url = "https://www.budget.gouv.fr/documentation/documents-budgetaires"
    publisher = "Direction du Budget"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = f"{_DATASETS}/"
    citation = (
        "Direction du Budget, annexes « Effort financier de l'État en faveur des associations » "
        "des projets de loi de finances"
    )

    def fetch(self, dataset, path, **query):
        files = {name: dataset.url + place for name, place in {**_PROGRAMS, **_LISTS}.items()}
        return download_all(files, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            programs = {}
            for name in _PROGRAMS:
                for found in json.loads(archive.read(name)):
                    programs.setdefault(str(found["code"]).lstrip("0"), found["name"])
            for name in _LISTS:
                year, seen, others = int(PurePath(name).stem), Counter(), Counter()
                for row in _rows(archive.read(name), PurePath(name).suffix):
                    form = row.get("form", "")
                    if not (form.startswith(_ASSOCIATION) and form.isdigit()):
                        others[form if form.isdigit() else "?"] += 1
                        continue
                    # The lists have no identifier, and the same line can be there twice.
                    said = "/".join(row.values())
                    seen[said] += 1
                    digest = hashlib.sha256(f"{said}/{seen[said]}".encode()).hexdigest()[:20]
                    yield _grant(f"{year}/{digest}", year, row, programs)
                for form, count in others.items():
                    yield Rejection(
                        f"{year}/form/{form}",
                        f"{count} payments to something else than an association, or not known "
                        f"to be one: legal form {form}.",
                    )


def _rows(content, kind):
    """The lines of a list as texts, under our names. Each year has its own columns."""
    if kind == ".xlsx":
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
        lines = book.worksheets[0].iter_rows(values_only=True)
    else:
        # That of 2020 was saved by a spreadsheet of Windows.
        encoding = "utf-8-sig" if _is_utf_8(content) else "cp1252"
        lines = csv.reader(io.StringIO(content.decode(encoding)), delimiter=";")
    columns = None
    for line in lines:
        cells = [_clean(cell) for cell in line]
        if columns:
            yield {name: cells[place] for name, place in columns.items() if place < len(cells)}
        elif any(cell.upper() == "SIREN" for cell in cells):
            columns = _find_columns([searchable(cell.replace("_", " ")) for cell in cells])
    if not columns:
        raise ValueError("A list of grants has no header.")


def _is_utf_8(content):
    try:
        content.decode()
    except UnicodeDecodeError:
        return False
    return True


def _find_columns(titles):
    found = {}
    for name, starts in _COLUMNS.items():
        matching = [
            place
            for place, title in enumerate(titles)
            if title.startswith(starts) and place not in found.values()
        ]
        if matching:
            found[name] = matching[0]
    return found


def _clean(cell):
    return " ".join(str("" if cell is None else cell).split())


def _grant(key, year, row, programs):
    name, siren = row["name"], row["siren"].zfill(9)
    if not name:
        return Rejection(key, "No name.")
    try:
        amount = Decimal(re.sub(r"\s", "", row["amount"]).replace(",", ".")).quantize(_CENT)
    except InvalidOperation:
        return Rejection(key, f"Unreadable amount: {row['amount']!r}.")
    if amount <= 0:
        return Rejection(key, "A repayment, not a grant.")
    is_registered = bool(re.fullmatch(r"\d{9}", siren)) and siren != "0" * 9
    number = row["program"].removesuffix(".0").lstrip("0")
    title = f"{name} : {row['purpose']}" if len(row["purpose"]) > 1 else name
    return Fact(
        key,
        AwardedWorkFact(
            title=title,
            valid=TemporalRange.whole_year(year),
            place=_place(row),
            owner_name="État",
            program=" · ".join(filter(None, [number, programs.get(number, "")]))[:200],
            amounts=(Amount(kind="paid_grant", value=amount, currency="EUR"),),
            contractors=(
                Contractor(
                    name=name,
                    scheme="siren" if is_registered else "",
                    code=siren if is_registered else "",
                ),
            ),
        ),
    )


def _place(row):
    code = row.get("town", "")
    if department := row.get("department"):
        code = department.zfill(2) + code.zfill(3)
    code = code.zfill(5)
    # A number that starts with 99 is a foreign country.
    if not re.fullmatch(r"\d[\dAB]\d{3}", code) or code.startswith(("99", "00")):
        return None
    code = next((city for start, city in _CITIES.items() if code.startswith(start)), code)
    return PlaceRef(scheme=COMMUNE, code=code, level="municipality")

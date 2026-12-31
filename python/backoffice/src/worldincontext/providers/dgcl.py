import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from data_bridge import DataProvider, DownloadError, Fact, Rejection
from django_public_works.amounts import Amount
from django_public_works.loading import WorkFact
from django_public_works.text import searchable
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from worldincontext.providers.files import download_all, download_text
from worldincontext.providers.ign_places import COMMUNE, DEPARTMENT

_FILE = re.compile(r"liste-projets-dotations-investissement-local-(\d{4})\.csv$", re.IGNORECASE)
_COLUMNS = {
    "exercice", "dispositif", "beneficiaire_siren", "beneficiaire_dep", "beneficiaire_nom",
    "beneficiaire_code_insee", "intitule", "cout_ht", "subvention",
}  # fmt: skip
_COMMUNE = re.compile(r"\d[\dAB]\d{3}")
_SIREN = re.compile(r"\d{9}")
#: Departments that the source writes in its own way: 067, 41-, 20A, and Alsace as one.
_DEPARTMENTS = {"20A": "2A", "20B": "2B", "67A": "6AE"}
_CENT = Decimal("0.01")


class DgclProvider(DataProvider):
    """Local public works in France that the State helped to pay for, one file a year since 2018."""

    name = "dgcl_works"
    display_name = "DGCL, projets financés par les dotations d'investissement"
    site_url = "https://www.data.gouv.fr/datasets/6176785207139a929a2776fe"
    documentation_url = site_url
    publisher = "Direction générale des collectivités locales (DGCL)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/6176785207139a929a2776fe/"
    citation = (
        "DGCL, Projets financés par les dotations de soutien à l'investissement "
        "des collectivités territoriales"
    )

    def fetch(self, dataset, path):
        files = {}
        for resource in json.loads(download_text(dataset.url))["resources"]:
            if found := _FILE.search(resource["url"]):
                published_on = resource["last_modified"][:10]
                files[f"{found[1]}_{published_on}.csv"] = resource["url"]
        if not files:
            raise DownloadError(f"{dataset.url}: no list of projects was found.")
        return download_all(dict(sorted(files.items())), path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                year, published_on = name.removesuffix(".csv").split("_")
                text = io.StringIO(archive.read(name).decode("utf-8-sig"), newline="")
                rows = csv.DictReader(text, delimiter=";")
                if missing := _COLUMNS - set(rows.fieldnames or ()):
                    yield Rejection(name, f"The form of this file has changed: no {missing}")
                    continue
                yield from _works(year, date.fromisoformat(published_on), rows)


def _works(year, published_on, rows):
    # Sorted, so that the works with the same title keep their numbers from one edition to the next.
    rows = sorted(rows, key=lambda row: tuple(value or "" for value in row.values()))
    seen, former = Counter(), None
    for row in rows:
        title = " ".join(row["intitule"].split())
        owner = " ".join(row["beneficiaire_nom"].split())
        siren = row["beneficiaire_siren"].strip()
        siren = siren if _SIREN.fullmatch(siren) else ""
        # The source has no identifier: these words are the closest to one.
        identity = "|".join(
            (row["beneficiaire_dep"], siren or searchable(owner), searchable(title))
        )
        digest = hashlib.sha256(identity.encode()).hexdigest()[:16]
        key = f"{year}/{row['dispositif']}/{siren or '-'}/{digest}"
        if row == former:
            yield Rejection(f"{key}/same", f"The source gives a line twice: {title[:80]}")
            continue
        former = row
        seen[key] += 1
        if seen[key] > 1:
            key = f"{key}/{seen[key]}"
        if not title or row["exercice"] != year:
            yield Rejection(key, f"No title, or not of {year}: {owner or 'no name'}, {title[:80]}")
            continue
        try:
            amounts = tuple(_amounts(row))
        except InvalidOperation:
            unreadable = f"{row['cout_ht']!r}, {row['subvention']!r}"
            yield Rejection(key, f"Unreadable amounts: {unreadable}")
            continue
        yield Fact(
            key,
            WorkFact(
                title=title,
                valid=TemporalRange.whole_year(int(year)),
                place=_place(row),
                owner_name=owner[:300],
                owner_scheme="siren" if siren else "",
                owner_code=siren,
                program=row["dispositif"],
                amounts=amounts,
                published_on=published_on,
            ),
        )


def _amounts(row):
    for kind, column in (("planned_cost", "cout_ht"), ("grant", "subvention")):
        text = row[column].strip().replace(",", ".")
        if not text:
            continue
        # Some are the result of a division, with up to 14 decimals.
        value = Decimal(text).quantize(_CENT, ROUND_HALF_UP)
        # The source writes 0 when it has no cost, such as for a correction of a former grant.
        if value > 0:
            # The source only says that the cost is without tax.
            without_tax = False if kind == "planned_cost" else None
            yield Amount(kind=kind, value=value, currency="EUR", with_tax=without_tax)


def _place(row):
    """The municipality, or else the department: the source does not say where in it."""
    code = row["beneficiaire_code_insee"].strip()
    if _COMMUNE.fullmatch(code):
        return PlaceRef(scheme=COMMUNE, code=code, level="municipality")
    code = row["beneficiaire_dep"].strip().rstrip("-")
    code = _DEPARTMENTS.get(code) or code.removeprefix("0").zfill(2)
    if re.fullmatch(r"\d{2,3}|2A|2B|6AE", code):
        return PlaceRef(scheme=DEPARTMENT, code=code, level="department")
    return None

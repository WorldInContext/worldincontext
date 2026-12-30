"""Who owns the French media, from the tables of Le Monde diplomatique."""

import csv
import io
import re
import zipfile
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider, Rejection
from django.utils.text import slugify
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.culture.press.records import OWNS, PUBLISHES
from worldincontext.links.records import MEDIA, ORGANIZATION, PERSON, LinkRecord, Partner

from .files import download_all

_FOLDER = "https://raw.githubusercontent.com/mdiplo/Medias_francais/master/"
_PAGE = "https://github.com/mdiplo/Medias_francais"
#: What the README says of the edition below. Change both together, with ``dataset_version``.
_EDITION = "Mise à jour en décembre 2024"
#: When it was true. Nothing says when it started.
_SINCE = PartialDate.between(date(2024, 12, 1), date(2024, 12, 31))
_OWNERSHIP = {
    "personne-media": (PERSON, MEDIA),
    "personne-organisation": (PERSON, ORGANIZATION),
    "organisation-organisation": (ORGANIZATION, ORGANIZATION),
    "organisation-media": (ORGANIZATION, MEDIA),
}
_FILES = ("README.md", "medias.tsv", *(f"{name}.tsv" for name in _OWNERSHIP))
_FRANCE = Partner("FRA", "France")
#: States that own media. The map knows them.
_STATES = {
    "République française": _FRANCE,
    "République fédérale d’Allemagne": Partner("DEU", "Allemagne"),
}
#: The few media of the tables that are not published in France.
_ELSEWHERE = {"Suisse": Partner("CHE", "Suisse"), "Monaco": Partner("MCO", "Monaco")}
_WORDS = {"contrôle": "contrôle", "participe": "participation"}
_COMPARED = {"égal à": "", "supérieur à": "plus de ", "inférieur à": "moins de "}


class FrenchMediaProvider(DataProvider):
    """The main news media and their main shareholders. Independent titles are not there."""

    name = "french_media"
    display_name = "Le Monde diplomatique, Médias français"
    site_url = _PAGE
    documentation_url = _PAGE
    publisher = "Le Monde diplomatique et Acrimed"
    license = "ODC-By 1.0"
    license_url = "https://opendatacommons.org/licenses/by/1-0/"
    dataset_version = "2024-12"
    dataset_url = _FOLDER
    citation = "Médias français : qui possède quoi ?, Le Monde diplomatique, décembre 2024"

    def fetch(self, dataset, path):
        return download_all({name: f"{dataset.url}{name}" for name in _FILES}, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            if _EDITION not in archive.read("README.md").decode():
                raise ValueError(f"Another edition than « {_EDITION} »: date it in the provider.")
            yield from _published(_rows(archive, "medias"))
            seen = set()
            for name, kinds in _OWNERSHIP.items():
                for row in _rows(archive, name):
                    yield from _owned(row, *kinds, seen)


def _rows(archive, name):
    text = archive.read(f"{name}.tsv").decode("utf-8-sig")
    for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
        yield {column: (value or "").strip() for column, value in row.items() if column}


def _published(rows):
    for row in rows:
        if row["Disparu"]:
            yield Rejection(f"media/{row['Nom']}", f"{row['Nom']}: closed, without a date.")
            continue
        media = _partner(row["Nom"], MEDIA)
        # « Presse (généraliste  politique  économique) »
        details = [re.sub(r"\s*\(.*\)", "", row["Type"]), row["Periodicite"], row["Echelle"]]
        yield LinkRecord(
            key=f"media/{media.code}",
            kind=PUBLISHES,
            origin=_ELSEWHERE.get(row["Echelle"], _FRANCE),
            destination=media,
            valid=TemporalRange(_SINCE, PartialDate.open()),
            title=", ".join(part for part in details if part),
            evidence=_PAGE,
        )


def _owned(row, owner_kind, owned_kind, seen):
    owner, owned = _partner(row["origine"], owner_kind), _partner(row["cible"], owned_kind)
    key = f"{owner_kind}/{owner.code}/{owned_kind}/{owned.code}"
    if key in seen:
        return  # The tables have the same line twice, under one number.
    seen.add(key)
    try:
        share = _share(row["qualificatif"], row["valeur"])
    except ValueError as error:
        yield Rejection(key, f"{owner.label} → {owned.label}: {error}")
        return
    yield LinkRecord(
        key=key,
        kind=OWNS,
        origin=owner,
        destination=owned,
        valid=TemporalRange(_SINCE, PartialDate.open()),
        title=share,
        evidence=_PAGE,
    )


def _partner(name, kind):
    return _STATES.get(name) or Partner(slugify(name), name, kind)


def _share(qualifier, value):
    """« 24,5 % », « plus de 50 % », or « contrôle » when there is no number."""
    if qualifier in _WORDS:
        return _WORDS[qualifier]
    if qualifier not in _COMPARED:
        raise ValueError(f"unknown words: {qualifier}")
    percent = Decimal(value.removesuffix("%"))
    if not percent:
        raise ValueError("a share of 0 %, no longer an owner.")
    return f"{_COMPARED[qualifier]}{percent.normalize():f} %".replace(".", ",")

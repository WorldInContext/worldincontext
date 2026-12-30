"""The governments of the French Fifth Republic, collected from the decrees by a contributor."""

import csv
import io
import re
import unicodedata
import zipfile
from datetime import date

from data_bridge import DataProvider, Rejection
from django_temporal_core import PartialDate

from worldincontext.politics.government.records import OfficeRecord

from .files import download_all

_FILES = "https://static.data.gouv.fr/resources/historique-des-gouvernements-de-la-veme-republique/"
_EDITION = "20250313-105416"
_MONTHS = (
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
).split()
#: File, role, and columns of the dates.
_LISTS = {
    "presidents": ("head-of-state", "date_debut_mandat", "date_fin_mandat"),
    "premiers-ministres": ("head-of-government", "date_debut_fonction", "date_fin_fonction"),
    "membres-gouvernements": ("government-member", "date_debut_fonction", "date_fin_fonction"),
}


class FrenchGovernmentsProvider(DataProvider):
    """Presidents, prime ministers and ministers from 1959 to 2024.

    The file has not changed since March 2025. A term without an end was going on then, and
    nothing tells when it ended: it is left to the other sources.
    """

    name = "french_governments"
    display_name = "Gouvernements de la Ve République"
    site_url = (
        "https://www.data.gouv.fr/datasets/historique-des-gouvernements-de-la-veme-republique"
    )
    documentation_url = site_url
    publisher = "Adrien Rosi-dit-Rozzi, d'après Légifrance"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = _EDITION
    dataset_url = _FILES + _EDITION
    citation = "Historique des gouvernements de la Ve République (data.gouv.fr, mars 2025)"

    def fetch(self, dataset, path):
        names = (f"liste-{name}-5eme-republique.csv" for name in _LISTS)
        return download_all({name: f"{dataset.url}/{name}" for name in names}, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name, (role, start, end) in _LISTS.items():
                text = archive.read(f"liste-{name}-5eme-republique.csv").decode("utf-8-sig")
                seen = {}
                for line in csv.DictReader(io.StringIO(text), delimiter=";"):
                    if line.get("code_fonction") == "PM":
                        continue  # Already in the list of the prime ministers.
                    given, family = line["prenom"].strip(), line["nom"].strip()
                    person, title = f"{given} {family}", (line.get("fonction") or "").strip()
                    key = f"{name}/{line['id']}/{person}/{title}/{line[start]}"
                    seen[key] = seen.get(key, 0) + 1
                    if seen[key] > 1:
                        continue  # The same line twice.
                    try:
                        first, last = _day(line[start]), _day(line[end])
                    except ValueError as error:
                        yield Rejection(key, str(error))
                        continue
                    if last is None:
                        yield Rejection(
                            key,
                            f"{person} was in office when the file was last updated, in March "
                            "2025: it does not say until when.",
                        )
                        continue
                    yield OfficeRecord(
                        key=key,
                        scheme="iso-3166-1-alpha-3",
                        code="FRA",
                        label="France",
                        role=role,
                        person=person,
                        given_name=given,
                        family_name=family,
                        codes=(("gouvernements-5e-republique", _slug(person)),),
                        start=first,
                        end=last,
                        # Every line has an end: nothing follows from the next one.
                        seat=key,
                        title=title,
                    )


def _day(text):
    """``jeudi 8 janvier 1959``, or None if empty."""
    if not text.strip():
        return None
    match = re.fullmatch(r"(?:\w+ )?(\d+)(?:er)? (\w+) (\d{4})", text.strip())
    if match is None or match[2].lower() not in _MONTHS:
        raise ValueError(f"Unreadable date: {text!r}")
    return PartialDate.day(date(int(match[3]), _MONTHS.index(match[2].lower()) + 1, int(match[1])))


def _slug(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "-".join(re.findall(r"[a-z0-9]+", plain))

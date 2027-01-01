"""The museums of France and their visitors, from the open data of the ministry of culture.

Only the museums with the label "musée de France". Free, without account nor key.
"""

import csv
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import TextIOWrapper

from data_bridge import DataProvider, Fact, Rejection
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.networks.infrastructures.kinds import MUSEUMS

from .files import download_all
from .ign_divisions import department_of, region_of

_FILES = "https://ministere-culture.s3.sbg.io.cloud.ovh.net"
_MUSEUMS = f"{_FILES}/POP/museofile.csv"
_VISITS = f"{_FILES}/FREQ_MUSEES/ENTREES_ET_CATEGORIES_DE_PUBLIC.csv"
_DEPARTMENT, _REGION = "insee-departement", "insee-region"
#: The number of a museum in the lists of the ministry, such as M5031.
MUSEOFILE = "museofile"
#: The source never says when a museum opened. The present borders are used from this day too.
_SINCE = date(2025, 1, 1)
#: The category and the rank of a museum, from the visits of its best year.
_SIZES = ((200_000, "large", 1), (20_000, "medium", 2), (1, "small", 3), (0, "unknown", 3))


class _MinistryProvider(DataProvider):
    abstract = True
    publisher = "Ministère de la Culture"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    documentation_url = "https://www.data.gouv.fr/organizations/ministere-de-la-culture/"

    def fetch(self, dataset, path, **query):
        return download_all({"museums.csv": _MUSEUMS, "visits.csv": _VISITS}, path, compress=True)


class FrenchMuseumsProvider(_MinistryProvider):
    name = "french_museums"
    display_name = "Ministère de la Culture, Muséofile"
    site_url = "https://pop.culture.gouv.fr/search/list?base=%5B%22Mus%C3%A9ofile%22%5D"
    dataset_url = _MUSEUMS
    citation = "Ministère de la Culture, Muséofile : répertoire des musées de France"

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            best = defaultdict(int)
            for (museum, _), (visits, _, _) in _add_up(archive).items():
                best[museum] = max(best[museum], visits)
            for row in _rows(archive, "museums.csv", "|"):
                code, name = row["Identifiant"], row["Nom_officiel"].strip()
                try:
                    latitude, longitude = map(float, row["Coordonnees"].split(","))
                except ValueError:
                    yield Rejection(code, f"{name}: no position.")
                    continue
                category, rank = next(
                    (category, rank) for least, category, rank in _SIZES if best[code] >= least
                )
                yield Fact(
                    code,
                    InfrastructureFact(
                        kind=MUSEUMS,
                        category=category,
                        shape={"type": "Point", "coordinates": [longitude, latitude]},
                        valid=TemporalRange(PartialDate.unknown(), PartialDate.open()),
                        seen_on=_SINCE,
                        code=code,
                        name=name[:1].upper() + name[1:],
                        place=row["Ville"],
                        rank=rank,
                        evidence=f"https://pop.culture.gouv.fr/notice/museo/{code}",
                    ),
                )


class FrenchMuseumVisitsProvider(_MinistryProvider):
    """The visits of each year, by museum, or added up by department and region."""

    name = "french_museum_visits"
    display_name = "Ministère de la Culture, fréquentation des musées de France"
    site_url = "https://www.data.gouv.fr/organizations/ministere-de-la-culture/"
    dataset_url = _VISITS
    citation = "Ministère de la Culture, Patrimostat : fréquentation des musées de France"

    def __init__(self, *, by_museum):
        super().__init__()
        self.by_museum = by_museum

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            found = _add_up(archive)
        sums, elsewhere = defaultdict(int), {}
        for (museum, year), (visits, name, commune) in found.items():
            if not visits:  # Closed in that year, or without an answer.
                continue
            if self.by_museum:
                yield _record(MUSEOFILE, museum, name, year, visits)
            elif department := department_of(commune):
                sums[_DEPARTMENT, department, year] += visits
                sums[_REGION, region_of(department, year), year] += visits
            else:
                elsewhere[museum] = f"{name} is not in a department: {commune}."
        for museum, reason in elsewhere.items():
            yield Rejection(museum, reason)
        for (scheme, code, year), visits in sums.items():
            yield _record(scheme, code, code, year, visits)


def _rows(archive, name, delimiter):
    with archive.open(name) as file:
        yield from csv.DictReader(TextIOWrapper(file, "utf-8-sig", newline=""), delimiter=delimiter)


def _add_up(archive):
    """The visits, the name and the municipality of each museum and year.

    A museum in several buildings has a row for each, and the same number.
    """
    found = {}
    for row in _rows(archive, "visits.csv", ";"):
        # Without this number, a museum has lost its label.
        key = row["IDMuseofile"] or row["IDPatrimostat"], int(row["annee"])
        visits, name, commune = found.get(
            key, (0, row["nom_du_musee"].strip(), row["codeInseeCommune"])
        )
        found[key] = visits + int(row["total"] or 0), name, commune
    return found


def _record(scheme, code, label, year, visits):
    return FigureRecord(
        key=f"{scheme}/{code}/{year}",
        country=code,
        scheme=scheme,
        label=label,
        valid=TemporalRange.whole_year(year),
        value=Decimal(visits),
        population="Entrées payantes et gratuites",
    )

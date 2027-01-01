"""The national monuments of France and their visitors, from the open data of the ministry of
culture. Free, without account nor key.
"""

import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path

from data_bridge import DataProvider, Fact, Rejection
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.links.records import (
    MONUMENT,
    ORGANIZATION,
    RUNS_MONUMENT,
    LinkRecord,
    Partner,
)
from worldincontext.networks.infrastructures.kinds import MONUMENTS, size_of

#: The Wikidata item, a clear name and the position of each monument, by the name of the source.
#: ``is_part`` when only a part of the item is counted, such as the towers of a cathedral.
_KNOWN = Path(__file__).with_name("french_monuments.csv")
_SINCE = date(2025, 1, 1)
WIKIDATA = "wikidata"
#: SIREN 180 046 013.
_MANAGER = Partner("Q2945551", "Centre des monuments nationaux", ORGANIZATION)


@cache
def get_known_monuments():
    with _KNOWN.open(encoding="utf-8", newline="") as file:
        return {row["source"]: row for row in csv.DictReader(file)}


class _NationalMonumentsProvider(DataProvider):
    """The ones in the care of the Centre des monuments nationaux."""

    abstract = True
    site_url = "https://www.data.gouv.fr/datasets/frequentation-des-monuments-nationaux"
    documentation_url = site_url
    publisher = "Ministère de la Culture, Centre des monuments nationaux"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/r/4b6182c9-1989-456f-925c-d98bd363cee7"

    def _rows(self, path):
        """The name, the year, the municipality and the visits. None when it was closed."""
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file, delimiter=";"):
                if visits := int(Decimal(row["Total"] or 0)):
                    name = row["Nom de l'établissement"].strip()
                    town = row["Libellé géographique commune"]
                    yield name, int(row["Année"]), town, visits


class NationalMonumentsProvider(_NationalMonumentsProvider):
    name = "french_national_monuments"
    display_name = "Centre des monuments nationaux, monuments"
    citation = (
        "Ministère de la Culture, fréquentation des monuments nationaux ; "
        "positions : Wikidata, CC0 1.0"
    )

    def read(self, path):
        best, towns = defaultdict(int), {}
        for name, _, town, visits in self._rows(path):
            best[name], towns[name] = max(best[name], visits), town
        for name, visits in best.items():
            known = get_known_monuments().get(name)
            if known is None:
                yield Rejection(name, f"{name}: no position. Add it to {_KNOWN.name}.")
                continue
            yield monument(
                known["item"],
                known["name"],
                [float(known["longitude"]), float(known["latitude"])],
                visits=visits,
                place=towns[name],
                evidence=self.site_url,
            )


class NationalMonumentVisitsProvider(_NationalMonumentsProvider):
    name = "french_national_monument_visits"
    display_name = "Centre des monuments nationaux, fréquentation"
    citation = "Ministère de la Culture, fréquentation des monuments nationaux"

    def read(self, path):
        for name, year, _, visits in self._rows(path):
            # The ones that are not known are put aside by the import of the monuments.
            if known := get_known_monuments().get(name):
                yield visits_of(known["item"], known["name"], year, visits)


class NationalMonumentManagerProvider(_NationalMonumentsProvider):
    """Who runs them. The source is the list of the monuments of this public body."""

    name = "french_national_monument_manager"
    display_name = "Centre des monuments nationaux, gestion"
    citation = "Ministère de la Culture, liste des monuments nationaux"

    def read(self, path):
        for name in sorted({name for name, *_ in self._rows(path)}):
            # The ones that are not known are put aside by the import of the monuments.
            if known := get_known_monuments().get(name):
                yield LinkRecord(
                    key=f"{known['item']}/{name}",
                    kind=RUNS_MONUMENT,
                    origin=_MANAGER,
                    destination=Partner(known["item"], known["name"], MONUMENT),
                    # The source only says how many people came each year.
                    valid=TemporalRange(PartialDate.unknown(), PartialDate.open()),
                    code=name[:100] if known["is_part"] else "",
                    title=name if known["is_part"] else "",
                    evidence=self.site_url,
                )


def monument(item, name, coordinates, *, visits, place, evidence):
    """A monument with the code of its Wikidata item. ``visits`` are those of its best year."""
    category, rank = size_of(visits)
    return Fact(
        item,
        InfrastructureFact(
            kind=MONUMENTS,
            category=category,
            shape={"type": "Point", "coordinates": coordinates},
            valid=TemporalRange(PartialDate.unknown(), PartialDate.open()),
            seen_on=_SINCE,
            code=item,
            name=name[:1].upper() + name[1:],
            place=place,
            rank=rank,
            evidence=evidence,
        ),
    )


def visits_of(item, label, year, visits):
    return FigureRecord(
        key=f"{WIKIDATA}/{item}/{year}",
        country=item,
        scheme=WIKIDATA,
        label=label,
        valid=TemporalRange.whole_year(year),
        value=Decimal(visits),
        population="Entrées payantes et gratuites",
    )

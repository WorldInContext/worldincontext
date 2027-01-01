"""The national parks of the United States and their visitors, from the National Park Service.

It publishes its figures in one package for each year, free and without account.
"""

import csv
import json
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider, Fact, Rejection
from defusedxml.ElementTree import iterparse
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.networks.infrastructures.kinds import PARKS

from .files import download_all
from .wikidata_places import degrees
from .wikidata_query import WikidataQueryProvider

#: The edition, to change every spring: its year, the number of the package and of its two files.
_EDITION, _PACKAGE, _FIGURES, _DESCRIPTION = "2025", "2317666", "756959", "756961"
_FILE = "https://irma.nps.gov/DataStore/DownloadFile/{}?Reference=" + _PACKAGE
#: The four letters that the service gives to each park, such as YELL.
UNIT = "nps-unit"
#: Recreation visits. The others go through the park to work or to get home.
_VISITS = "TRV"
_SINCE = date(2025, 1, 1)
_LINK = "NPS Content Unit Link: "
#: Those that Wikidata does not give with their letters.
_NAMES = {
    "BEPA": "Belmont-Paul Women's Equality National Monument",
    "CONG": "Congaree National Park",
    "FRDE": "Franklin Delano Roosevelt Memorial",
    "JEFM": "Thomas Jefferson Memorial",
    "MAMC": "Mary McLeod Bethune Council House National Historic Site",
    "MEMY": "Medgar and Myrlie Evers Home National Monument",
    "MISP": "Mill Springs Battlefield National Monument",
    "PERL": "Pearl Harbor National Memorial",
    "PRPA": "President's Park",
    "SPAR": "Springfield Armory National Historic Site",
    "TULE": "Tule Lake National Monument",
    "WWII": "World War II Memorial",
    "WWIM": "World War I Memorial",
}
#: The category and the rank, from the first of these words that its names have.
_CATEGORIES = (
    ("Histor", "history", 3),
    ("National Park", "park", 1),
    ("National and State Parks", "park", 1),
    ("National Monument", "monument", 2),
    ("Memorial", "history", 2),
    ("Battlefield", "history", 3),
    ("Military", "history", 3),
    ("Fort ", "history", 3),
)


class _ParkServiceProvider(DataProvider):
    abstract = True
    site_url = f"https://irma.nps.gov/DataStore/Reference/Profile/{_PACKAGE}"
    documentation_url = "https://www.nps.gov/subjects/socialscience/visitor-use-statistics.htm"
    publisher = "National Park Service"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = _EDITION
    citation = f"National Park Service, Visitor Use Statistics Data Package, {_EDITION}"


class NationalParksProvider(_ParkServiceProvider, WikidataQueryProvider):
    """The service only gives the letters of a park and the limits of its land, so its name and
    its position come from Wikidata, which knows these letters."""

    name = "nps_parks"
    display_name = "National Park Service and Wikidata, parks"
    dataset_url = _FILE.format(_DESCRIPTION)
    citation = f"{_ParkServiceProvider.citation}; names: Wikidata, CC0 1.0"

    def fetch(self, dataset, path, **query):
        with self._open() as session:
            rows = self._ask(
                session,
                "SELECT ?item ?code ?point ?english WHERE { ?item wdt:P4083 ?code"
                " OPTIONAL { ?item wdt:P625 ?point }"
                " OPTIONAL { ?item rdfs:label ?english FILTER(LANG(?english) = 'en') } }",
            )
            labels = self._labels(session, sorted({row["item"] for row in rows}))
        known = {}
        # Of two items with the same letters, the first one is the park itself.
        for row in sorted(rows, key=lambda row: (int(row["item"][1:]), row.get("point", ""))):
            known.setdefault(
                row["code"].upper(),
                {
                    "name": labels.get(row["item"], ""),
                    "english": row.get("english", ""),
                    "point": row.get("point", ""),
                },
            )
        text = json.dumps(known, ensure_ascii=False, sort_keys=True, indent=0)
        return download_all(
            {"parks.xml": dataset.url}, path, compress=True, texts={"names.json": text}
        )

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            known = json.loads(archive.read("names.json"))
            with archive.open("parks.xml") as file:
                limits = _limits(file)
        if not limits:
            raise ValueError("The description of the package has no park.")
        for code, centre in sorted(limits.items()):
            park = known.get(code, {})
            name = park.get("name") or _NAMES.get(code)
            if not name:
                yield Rejection(code, "No name for these letters.")
                continue
            category, rank = _category(f"{park.get('english', '')} / {name}")
            latitude, longitude = degrees(park.get("point"))
            if latitude is not None:  # Better than the middle of a park in several parts.
                centre = [float(longitude), float(latitude)]
            yield Fact(
                code,
                InfrastructureFact(
                    kind=PARKS,
                    category=category,
                    shape={"type": "Point", "coordinates": centre},
                    valid=TemporalRange(PartialDate.unknown(), PartialDate.open()),
                    seen_on=_SINCE,
                    code=code,
                    name=name[:1].upper() + name[1:],
                    rank=rank,
                    evidence=f"https://www.nps.gov/{code.lower()}/",
                ),
            )


def _limits(file):
    """The middle of the land of each park, by its letters."""
    found = {}
    for _, element in iterparse(file):
        if element.tag != "geographicCoverage":
            continue
        name = element.findtext("geographicDescription", "")
        if name.startswith(_LINK):
            west, east, north, south = (
                float(element.findtext(f"boundingCoordinates/{side}BoundingCoordinate"))
                for side in ("west", "east", "north", "south")
            )
            found[name.removeprefix(_LINK)] = [(west + east) / 2, (north + south) / 2]
    return found


def _category(name):
    for words, category, rank in _CATEGORIES:
        if words in name:
            return category, rank
    return "other", 2


class ParkVisitsProvider(_ParkServiceProvider):
    """The visits of each park since 1979, from those of each month."""

    name = "nps_visits"
    display_name = "National Park Service, visitor use statistics"
    dataset_url = _FILE.format(_FIGURES)

    def read(self, path):
        visits, months = defaultdict(Decimal), defaultdict(int)
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                if row["Statistic"] == _VISITS and row["Value"]:
                    key = row["UnitCode"], int(row["Year"])
                    visits[key] += Decimal(row["Value"])
                    months[key] += 1
        if not visits:
            raise ValueError("The file has no visit.")
        for (code, year), count in visits.items():
            # A park counted for a part of the year only, or closed.
            if months[code, year] == 12 and count:
                yield FigureRecord(
                    key=f"{code}/{year}",
                    country=code,
                    scheme=UNIT,
                    label=code,
                    valid=TemporalRange.whole_year(year),
                    value=count.quantize(Decimal(1)),
                    population="Visites de loisir",
                )

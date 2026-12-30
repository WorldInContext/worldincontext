"""The airports of the world, from a list that volunteers keep up to date."""

import csv
from datetime import date

from data_bridge import DataProvider, Fact, Rejection
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.networks.infrastructures.kinds import AIRPORTS

#: The categories, and the rank of one with scheduled flights.
_TYPES = {
    "large_airport": ("large", 1),
    "medium_airport": ("medium", 2),
    "small_airport": ("small", 4),
    "seaplane_base": ("seaplane", 4),
    "heliport": ("heliport", 4),
}
#: Those kept without scheduled flights. The others are mostly private airstrips.
_ALWAYS_KEPT = {"large_airport", "medium_airport"}
#: The source never says when an airport opened. The present borders are used from this day too.
_SINCE = date(2025, 1, 1)
_VALID = TemporalRange(PartialDate.unknown(), PartialDate.open())


class OurAirportsProvider(DataProvider):
    name = "ourairports"
    display_name = "OurAirports"
    site_url = "https://ourairports.com/"
    documentation_url = "https://ourairports.com/help/data-dictionary.html"
    publisher = "OurAirports"
    license = "Public domain"
    license_url = "https://ourairports.com/data/"
    dataset_version = "live"
    # The repository that the source itself writes every day.
    dataset_url = (
        "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
    )
    citation = "OurAirports, public domain, https://ourairports.com/data/"

    def read(self, path):
        with path.open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                scheduled = row["scheduled_service"] == "yes"
                known = _TYPES.get(row["type"])  # None for a closed one or a balloon port.
                if known is None or not (scheduled or row["type"] in _ALWAYS_KEPT):
                    continue
                category, rank = known
                try:
                    point = [float(row["longitude_deg"]), float(row["latitude_deg"])]
                except ValueError:
                    yield Rejection(row["id"], "No position.")
                    continue
                yield Fact(
                    row["id"],
                    InfrastructureFact(
                        kind=AIRPORTS,
                        category=category,
                        shape={"type": "Point", "coordinates": point},
                        valid=_VALID,
                        seen_on=_SINCE,
                        code=row["iata_code"] or row["icao_code"] or row["ident"],
                        name=row["name"],
                        place=row["municipality"],
                        rank=rank if scheduled else rank + 1,
                        evidence=f"https://ourairports.com/airports/{row['ident']}/",
                    ),
                )

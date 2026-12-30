"""The power stations of the world, as the World Resources Institute knew them in 2021."""

import csv
from datetime import date
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Fact, Rejection
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.networks.infrastructures.kinds import POWER_PLANTS

_FUELS = {
    "Nuclear": "nuclear", "Coal": "coal", "Gas": "gas", "Oil": "oil", "Petcoke": "oil",
    "Hydro": "hydro", "Wind": "wind", "Solar": "solar", "Biomass": "biomass", "Waste": "waste",
    "Geothermal": "geothermal", "Wave and Tidal": "marine", "Storage": "storage",
    "Cogeneration": "other", "Other": "other",
}  # fmt: skip
#: The last edition is of 2021, and there will be no other.
_EDITION = date(2021, 12, 31)


class WriPowerPlantsProvider(DataProvider):
    name = "wri_power_plants"
    display_name = "WRI, Global Power Plant Database"
    site_url = "https://datasets.wri.org/dataset/globalpowerplantdatabase"
    documentation_url = "https://github.com/wri/global-power-plant-database"
    publisher = "World Resources Institute"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "1.3.0"
    dataset_url = (
        "https://raw.githubusercontent.com/wri/global-power-plant-database/master/"
        "output_database/global_power_plant_database.csv"
    )
    dataset_sha256 = "4b1f93e0fd93664f18684d9b05d0a52ed9658c6a8cf0d21ff2520791379ba7fc"
    citation = (
        "Global Energy Observatory, Google, KTH Royal Institute of Technology in Stockholm, "
        "Enipedia, World Resources Institute, Global Power Plant Database v1.3.0, CC BY 4.0"
    )

    def read(self, path):
        with path.open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                key = row["gppd_idnr"]
                try:
                    yield Fact(key, _plant(row))
                except (InvalidOperation, KeyError, ValueError) as error:
                    yield Rejection(key, f"Unreadable power station: {error!r}")


def _plant(row):
    # The year is an average when the units of the station are not of the same age.
    opened = row["commissioning_year"] and int(float(row["commissioning_year"]))
    counted = row["year_of_capacity_data"]
    url = row["url"]
    return InfrastructureFact(
        kind=POWER_PLANTS,
        category=_FUELS[row["primary_fuel"]],
        shape={"type": "Point", "coordinates": [float(row["longitude"]), float(row["latitude"])]},
        # Nobody has looked since at whether it closed.
        valid=TemporalRange(
            PartialDate.year(opened) if opened else PartialDate.unknown(), PartialDate.unknown()
        ),
        seen_on=date(int(counted), 12, 31) if counted else _EDITION,
        code=row["gppd_idnr"],
        name=row["name"],
        owner=row["owner"],
        size=Decimal(row["capacity_mw"]).quantize(Decimal("0.001")),
        evidence=url if url.startswith("http") and len(url) <= 500 else "",
        published_on=_EDITION,
    )

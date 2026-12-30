import csv
import io
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .files import download_all

#: The last twelve months: the years are enough, and are final.
_LATEST = "TTM"
#: The CDC only gives an estimate when there were 1 to 9 deaths, to protect the families, and
#: this number when it has no estimate either.
_UNKNOWN = -999
_ESTIMATED = "1"
_COLUMNS = "geoid,name,period,rate,rate_m,data_as_of"


class HomicidesProvider(DataProvider):
    """The homicides of the states and counties of the United States since 2019, from the CDC.

    They come from the death certificates, by the county where the victim lived.
    """

    name = "cdc_homicides"
    display_name = "CDC, homicides by state and county"
    site_url = "https://data.cdc.gov/d/psx4-wq38"
    documentation_url = "https://www.cdc.gov/injury-violence-data/data-vis/index.html"
    publisher = "Centers for Disease Control and Prevention"
    license = "Domaine public"
    license_url = "https://www.usa.gov/government-works"
    dataset_url = "https://data.cdc.gov/resource/"
    citation = "CDC, Mapping Injury, Overdose, and Violence (fpsi-y8tj, psx4-wq38)"

    def fetch(self, dataset, path):
        # A state is never modeled: its table has no such column.
        tables = {"states": ("fpsi-y8tj", _COLUMNS.replace("rate_m,", "")),
                  "counties": ("psx4-wq38", _COLUMNS)}  # fmt: skip
        urls = {
            f"{name}.csv": f"{dataset.url}{table}.csv?"
            + urlencode(
                {
                    "$select": columns,
                    "$where": f"intent='All_Homicide' AND period!='{_LATEST}'",
                    "$order": "geoid,period",
                    "$limit": 500_000,
                }
            )
            for name, (table, columns) in tables.items()
        }
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                with archive.open(name) as file:
                    for row in csv.DictReader(io.TextIOWrapper(file, "utf-8", newline="")):
                        yield _read_row(row)


def _read_row(row):
    key = f"{row['geoid']}/{row['period']}"
    try:
        value = Decimal(row["rate"])
        is_estimated = row.get("rate_m") and Decimal(row["rate_m"]) == Decimal(_ESTIMATED)
        is_unknown = value == _UNKNOWN
        if value < 0 and not is_unknown:
            raise ValueError(value)
        return PopulationRecord(
            key=key,
            country=row["geoid"],
            scheme="us-fips",
            label=row["name"],
            valid=TemporalRange.whole_year(int(row["period"])),
            value=None if is_unknown else value.quantize(Decimal("0.1")),
            status="suppressed" if is_unknown else "estimated" if is_estimated else "reported",
            population="Victimes d'homicide, selon le lieu où elles habitaient",
            published_on=datetime.fromisoformat(row["data_as_of"]).date(),
        )
    except (InvalidOperation, ValueError) as error:
        return Rejection(key, f"Unreadable figure: {error!r}")

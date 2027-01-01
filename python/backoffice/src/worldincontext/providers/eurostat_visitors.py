"""Where the guests of the hotels, the campsites and other accommodations of Europe come from."""

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.links.records import LinkRecord, Partner

from .eurostat import COUNTRIES

VISITORS = "visitors"
_API = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data"
_TABLE = "tour_occ_arnraw"
#: The countries of residence outside Europe, and those of Europe that do not answer themselves.
#: The other codes are groups, such as "ASI_OTH", the rest of Asia.
_COUNTRIES = COUNTRIES | {
    "AL": "ALB", "AU": "AUS", "BR": "BRA", "CA": "CAN", "CH_LI": "CHE", "CN": "CHN", "JP": "JPN",
    "KR": "KOR", "LI": "LIE", "ME": "MNE", "MK": "MKD", "RS": "SRB", "RU": "RUS", "TR": "TUR",
    "UA": "UKR", "US": "USA", "ZA": "ZAF",
}  # fmt: skip


class EurostatVisitorsProvider(DataProvider):
    """Every guest is counted again in each place where they sleep."""

    name = "eurostat_visitors"
    display_name = "Eurostat, arrivals at tourist accommodation by country of origin"
    site_url = f"https://ec.europa.eu/eurostat/databrowser/view/{_TABLE}/default/table"
    documentation_url = "https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access"
    publisher = "Eurostat"
    license = "CC BY 4.0"
    license_url = "https://ec.europa.eu/eurostat/help/copyright-notice"
    dataset_url = f"{_API}/{_TABLE}/A.NR..I551-I553.?format=SDMX-CSV"
    citation = (
        "Eurostat, Arrivals at tourist accommodation establishments by country of origin of the "
        f"tourist, {_TABLE}"
    )

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            # An extraction that takes too long is answered with a message in XML.
            if "c_resid" not in (rows.fieldnames or ()):
                raise ValueError("The answer of Eurostat is not a table: ask again later.")
            unknown = set()
            for row in rows:
                home, place = row["c_resid"], row["geo"]
                if home not in _COUNTRIES or place.startswith(("EA", "EU")):
                    continue
                if place not in _COUNTRIES:
                    if place not in unknown:
                        unknown.add(place)
                        yield Rejection(place, "Unknown country.")
                # The residents who travel in their own country are not a link. A zero is only
                # seen where the country no longer tells this origin apart.
                elif _COUNTRIES[home] != _COUNTRIES[place] and row["OBS_VALUE"] not in ("", "0"):
                    yield _read_row(row)


def _read_row(row):
    home, place, year = row["c_resid"], row["geo"], row["TIME_PERIOD"]
    key = f"{home}/{place}/{year}"
    try:
        return LinkRecord(
            key=key,
            kind=VISITORS,
            origin=Partner(_COUNTRIES[home], home),
            destination=Partner(_COUNTRIES[place], place),
            valid=TemporalRange.whole_year(int(year)),
            value=int(Decimal(row["OBS_VALUE"])),
            published_on=datetime.strptime(row["LAST UPDATE"], "%d/%m/%y %H:%M:%S").date(),
        )
    except (InvalidOperation, ValueError) as error:
        return Rejection(key, f"Unreadable figure: {error!r}")

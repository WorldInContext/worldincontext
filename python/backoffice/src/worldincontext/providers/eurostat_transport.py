"""Passengers and goods by air and by sea in Europe, from Eurostat.

The total of a country comes from the table of its airports or ports, the only one that says which
figures are doubtful. The table by region is less precise, but the only one with regions.
"""

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.territories import ISO

from .eurostat import COUNTRIES

_API = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data"
_VIEW = "https://ec.europa.eu/eurostat/databrowser/view"
#: Countries that the accounts of public administrations do not have.
_COUNTRIES = COUNTRIES | {
    "BA": "BIH", "ME": "MNE", "MK": "MKD", "RS": "SRB", "TR": "TUR", "XK": "XKX",
}  # fmt: skip
_GROUPS = ("EA", "EU")
_STATUSES = {"": "reported", "b": "reported", "p": "provisional", "e": "estimated"}
#: Until then, Eurostat marks the figures by air as unreliable: smaller airports were left out.
#: Its table by region does not say it.
_LAST_DOUBTFUL_YEAR = 2003

with Path(__file__).with_name("german_nuts.csv").open(encoding="utf-8", newline="") as _file:
    #: The present code of each Land, by European code.
    _LANDER = {row["nuts"]: row["ags"] for row in csv.DictReader(_file) if len(row["nuts"]) == 3}
#: The regions of France, by European code. Eurostat still counts by the former ones, and adds
#: them up to those of 2016.
_FRENCH_REGIONS_UNTIL_2015 = {
    "FR10": "11", "FRB0": "24", "FRC1": "26", "FRC2": "43", "FRD1": "25", "FRD2": "23",
    "FRE1": "31", "FRE2": "22", "FRF1": "42", "FRF2": "21", "FRF3": "41", "FRG0": "52",
    "FRH0": "53", "FRI1": "72", "FRI2": "74", "FRI3": "54", "FRJ1": "91", "FRJ2": "73",
    "FRK1": "83", "FRK2": "82", "FRL0": "93", "FRM0": "94",
}  # fmt: skip
_FRENCH_REGIONS_SINCE_2016 = {
    "FR1": "11", "FRB": "24", "FRC": "27", "FRD": "28", "FRE": "32", "FRF": "44", "FRG": "52",
    "FRH": "53", "FRI": "75", "FRJ": "76", "FRK": "84", "FRL": "93", "FRM": "94",
}  # fmt: skip
_FRENCH_REGIONS_OVERSEAS = {
    "FRY1": "01", "FRY2": "02", "FRY3": "03", "FRY4": "04", "FRY5": "06",
}  # fmt: skip

#: The first year when a country counts nearly everything. Before, some leave out the flights
#: inside the country or the main airports, and the figure then jumps by a third or more.
_AIR_PASSENGERS_SINCE = {
    "AT": 2002, "DE": 1998, "DK": 2004, "ES": 1999, "FI": 1998, "FR": 1997, "IT": 2001,
    "PL": 2006, "SE": 2004,
}  # fmt: skip
_AIR_FREIGHT_SINCE = {"AT": 2002, "DK": 2008, "ES": 1999, "IT": 2001, "SE": 2008}
_SEA_PASSENGERS_SINCE = {"EL": 2002, "PT": 1998}
#: Half of the goods of France, everywhere: the table by region only has one direction that year.
_SEA_FREIGHT_WITHOUT = {("FR", 2016)}


def _country(area, year):
    if len(area) == 2 and area not in _GROUPS:
        return _COUNTRIES.get(area), ISO


def _region(area, year):
    """The Länder of Germany and the regions of France: the map has no region elsewhere."""
    if area in _LANDER:
        return _LANDER[area], "de-ags"
    regions = _FRENCH_REGIONS_UNTIL_2015 if year < 2016 else _FRENCH_REGIONS_SINCE_2016
    if code := regions.get(area) or _FRENCH_REGIONS_OVERSEAS.get(area):
        return code, "insee-region"


def _airport(area, year):
    """An airport is ``FR_LFPG``: its country, then its ICAO code."""
    _, _, code = area.partition("_")
    if len(code) == 4:
        return code, "icao"


class EurostatTransportProvider(DataProvider):
    """One yearly figure, from one table."""

    name = "eurostat_transport"
    display_name = "Eurostat, air and sea transport"
    documentation_url = "https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access"
    publisher = "Eurostat"
    license = "CC BY 4.0"
    license_url = "https://ec.europa.eu/eurostat/help/copyright-notice"

    def __init__(
        self, table, rows, *, title, counted, place_of=_country, column="geo", times=1,
        since=None, without=frozenset(), is_air=False,
    ):  # fmt: skip
        """``place_of`` gives the code and scheme of an area in a year, or None to skip it.

        ``times`` is 1000 for a table in thousands. ``since`` is the first complete year of each
        country, and ``without`` the countries and years whose figures are wrong.
        """
        super().__init__()
        self.table = table
        self.counted = counted
        self.place_of = place_of
        self.column = column
        self.times = times
        self.since = since or {}
        self.without = without
        self.is_air = is_air
        self.dataset_url = f"{_API}/{table}/{rows}?format=SDMX-CSV"
        self.site_url = f"{_VIEW}/{table}/default/table"
        self.citation = f"Eurostat, {title}, {table}"

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            # An extraction that takes too long is answered with a message in XML.
            if "OBS_FLAG" not in (rows.fieldnames or ()):
                raise ValueError("The answer of Eurostat is not a table: ask again later.")
            for row in rows:
                if row["OBS_VALUE"] and (found := self._read_row(row)):
                    yield found

    def _read_row(self, row):
        area, key = row[self.column], f"{row[self.column]}/{row['TIME_PERIOD']}"
        try:
            year, value = int(row["TIME_PERIOD"]), Decimal(row["OBS_VALUE"]) * self.times
            place = self.place_of(area, year)
            if place is None or not self._is_complete(area[:2], year, value):
                return None
            code, scheme = place
            if code is None:
                return Rejection(key, "Unknown country.")
            is_doubtful = self.is_air and year <= _LAST_DOUBTFUL_YEAR
            return FigureRecord(
                key=key,
                country=code,
                scheme=scheme,
                label=area,
                valid=TemporalRange.whole_year(year),
                value=value.quantize(Decimal(1)),
                status="estimated" if is_doubtful else _STATUSES[row["OBS_FLAG"]],
                population=self.counted,
                published_on=datetime.strptime(row["LAST UPDATE"], "%d/%m/%y %H:%M:%S").date(),
            )
        except (InvalidOperation, KeyError, ValueError) as error:
            return Rejection(key, f"Unreadable figure: {error!r}")

    def _is_complete(self, country, year, value):
        # A table of airports has a 0 when the country sent nothing that year.
        is_empty = self.is_air and value == 0
        since = self.since.get(country, year)
        return not is_empty and year >= since and (country, year) not in self.without


_AIR_PASSENGERS = {
    "counted": "Passagers arrivés et partis, sans ceux en transit direct",
    "since": _AIR_PASSENGERS_SINCE,
    "is_air": True,
}
_AIR_FREIGHT = {
    "counted": "Fret et courrier chargés et déchargés",
    "since": _AIR_FREIGHT_SINCE,
    "is_air": True,
}

AIR_PASSENGERS = EurostatTransportProvider(
    "avia_paoc",
    "A.PAS.PAS_CRD.TOTAL.TOTAL.",
    title="Air passenger transport by reporting country",
    **_AIR_PASSENGERS,
)
AIR_FREIGHT = EurostatTransportProvider(
    "avia_gooc",
    "A.T.FRM_LD_NLD.TOTAL.TOTAL.",
    title="Freight and mail air transport by reporting country",
    **_AIR_FREIGHT,
)
SEA_PASSENGERS = EurostatTransportProvider(
    "mar_pa_aa",
    "A.TOTAL.THS_PAS.",
    title="Passengers embarked and disembarked in all ports",
    column="rep_mar",
    counted="Passagers embarqués et débarqués, additionnés port par port",
    times=1000,
    since=_SEA_PASSENGERS_SINCE,
)
SEA_FREIGHT = EurostatTransportProvider(
    "mar_go_aa",
    "A.TOTAL.THS_T.",
    title="Gross weight of goods handled in all ports",
    column="rep_mar",
    counted="Marchandises chargées et déchargées, additionnées port par port",
    times=1000,
)
REGION_AIR_PASSENGERS = EurostatTransportProvider(
    "tran_r_avpa_nm",
    "A.PAS_CRD.THS_PAS.",
    title="Air transport of passengers by region",
    place_of=_region,
    times=1000,
    **_AIR_PASSENGERS,
)
REGION_AIR_FREIGHT = EurostatTransportProvider(
    "tran_r_avgo_nm",
    "A.THS_T.FRM_LD_NLD.",
    title="Air transport of freight by region",
    place_of=_region,
    times=1000,
    **_AIR_FREIGHT,
)
REGION_SEA_PASSENGERS = EurostatTransportProvider(
    "tran_r_mapa_nm",
    "A.PAS.THS_PAS.",
    title="Maritime transport of passengers by region",
    place_of=_region,
    counted="Passagers embarqués et débarqués",
    times=1000,
)
REGION_SEA_FREIGHT = EurostatTransportProvider(
    "tran_r_mago_nm",
    "A.FR_LD_NLD.THS_T.",
    title="Maritime transport of freight by region",
    place_of=_region,
    counted="Marchandises chargées et déchargées",
    times=1000,
    without=_SEA_FREIGHT_WITHOUT,
)
AIRPORT_PASSENGERS = EurostatTransportProvider(
    "avia_paoa",
    "A.PAS.PAS_CRD..TOTAL.TOTAL",
    title="Air passenger transport by main airports",
    place_of=_airport,
    column="rep_airp",
    **_AIR_PASSENGERS,
)
AIRPORT_FREIGHT = EurostatTransportProvider(
    "avia_gooa",
    "A.T.FRM_LD_NLD.TOTAL.TOTAL.",
    title="Freight and mail air transport by main airports",
    place_of=_airport,
    column="rep_airp",
    **_AIR_FREIGHT,
)

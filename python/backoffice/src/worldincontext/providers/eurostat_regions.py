"""The figures that Eurostat gives for whole countries and for the parts of Germany."""

import csv
import io
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.territories import ISO

from .eurostat import COUNTRIES
from .files import download_all

_API = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data"
_AGS = "de-ags"
#: The present code of each Land and district in Germany, by European code, from the BKG
#: (VG250, 2026) and, for Thuringia before 2024, from the former European codes.
_GERMAN_CODES = Path(__file__).with_name("german_nuts.csv")
#: Countries that the accounts of public administrations do not have.
_COUNTRIES = COUNTRIES | {
    "AL": "ALB", "BA": "BIH", "LI": "LIE", "ME": "MNE", "MK": "MKD", "RS": "SRB", "TR": "TUR",
    "XK": "XKX",
}  # fmt: skip
#: What happened in Germany at no known place.
_NOWHERE = "DEZZZ"
#: Each letter of a flag: a break in the series or another definition leave the figure final.
_STATUSES = {"p": "provisional", "e": "estimated", "u": "estimated"}
_KNOWN_FLAGS = set("bdpeu")
#: The files of ``EurostatNightsProvider``. The second one has the name of its dataset.
_NIGHTS, _RESIDENTS = "nights", "demo_r_pjanaggr3"


class EurostatAreasProvider(DataProvider):
    """A yearly figure, either of the countries or of the Länder and districts of Germany."""

    abstract = True
    documentation_url = "https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access"
    publisher = "Eurostat"
    license = "CC BY 4.0"
    license_url = "https://ec.europa.eu/eurostat/help/copyright-notice"
    #: Code of the dataset, and which of its rows to ask for.
    table: str
    rows: str

    def __init__(self, *, counted, in_germany=False):
        super().__init__()
        self.counted = counted
        self.in_germany = in_germany

    def describe(self):
        self.dataset_url = f"{_API}/{self.table}/{self.rows}?format=SDMX-CSV"
        return super().describe()

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            yield from self._read_rows(_rows(file))

    def _read_rows(self, rows):
        with _GERMAN_CODES.open(encoding="utf-8", newline="") as file:
            german = {row["nuts"]: (_AGS, row["ags"], row["name"]) for row in csv.DictReader(file)}
        for row in rows:
            area = row["geo"]
            if not row["OBS_VALUE"] or area == _NOWHERE:
                continue
            if self.in_germany:
                # The administrative regions between a Land and its districts are on no map.
                if area.startswith("DE") and len(area) in (3, 5):
                    yield self._read_row(row, german)
            elif len(area) == 2 and area not in ("EA", "EU"):
                yield self._read_row(row, {area: (ISO, _COUNTRIES.get(area), area)})

    def _read_row(self, row, codes):
        area, year = row["geo"], row["TIME_PERIOD"]
        key = f"{area}/{year}"
        scheme, code, label = codes.get(area, (None, None, area))
        if code is None:
            return Rejection(key, "Unknown area.")
        flags = set(row["OBS_FLAG"])
        try:
            if flags - _KNOWN_FLAGS:
                raise ValueError(row["OBS_FLAG"])
            statuses = [_STATUSES[flag] for flag in sorted(flags) if flag in _STATUSES]
            return FigureRecord(
                key=key,
                country=code,
                scheme=scheme,
                label=label,
                valid=TemporalRange.whole_year(int(year)),
                value=Decimal(row["OBS_VALUE"]),
                status=statuses[0] if statuses else "reported",
                population=self.counted,
                published_on=datetime.strptime(row["LAST UPDATE"], "%d/%m/%y %H:%M:%S").date(),
            )
        except (InvalidOperation, ValueError) as error:
            return Rejection(key, f"Unreadable figure: {error!r}")


def _rows(file):
    rows = csv.DictReader(file)
    # An extraction that takes too long is answered with a message in XML.
    if "OBS_FLAG" not in (rows.fieldnames or ()):
        raise ValueError("The answer of Eurostat is not a table: ask again later.")
    return rows


class EurostatCrimeProvider(EurostatAreasProvider):
    """The crimes recorded by the police, sorted in the same way in every country."""

    name = "eurostat_crime"
    display_name = "Eurostat, police-recorded offences"
    citation = "Eurostat, Police-recorded offences by NUTS 3 region, crim_gen_reg"
    site_url = "https://ec.europa.eu/eurostat/databrowser/view/crim_gen_reg/default/table"
    table = "crim_gen_reg"

    def __init__(self, kind, **options):
        """``kind`` is a code of the international classification of crime (ICCS)."""
        super().__init__(**options)
        self.rows = f"A.P_HTHAB.{kind}."


class EurostatUnemploymentProvider(EurostatAreasProvider):
    name = "eurostat_unemployment"
    display_name = "Eurostat, unemployment rates by region"
    citation = "Eurostat, Unemployment rates by region, lfst_r_lfu3rt"
    site_url = "https://ec.europa.eu/eurostat/databrowser/view/lfst_r_lfu3rt/default/table"
    table = "lfst_r_lfu3rt"
    rows = "A.TOTAL.T.Y15-74.PC."


class EurostatNightsProvider(EurostatAreasProvider):
    """The nights spent in hotels or on campsites, for each resident.

    Eurostat only divides the nights of all the accommodations together: this uses its own
    population for the same area and year.
    """

    name = "eurostat_nights"
    display_name = "Eurostat, nights spent at tourist accommodation establishments"
    citation = (
        "Eurostat, Nights spent at tourist accommodation establishments, tour_occ_nin2, and "
        "Population on 1 January, demo_r_pjanaggr3"
    )
    site_url = "https://ec.europa.eu/eurostat/databrowser/view/tour_occ_nin2/default/table"
    table = "tour_occ_nin2"

    def __init__(self, activity, **options):
        """``activity`` is a code of the European classification of activities (NACE)."""
        super().__init__(**options)
        self.rows = f"A.TOTAL.NR.{activity}."

    def fetch(self, dataset, path, **query):
        residents = f"{_API}/{_RESIDENTS}/A.NR.T.TOTAL.?format=SDMX-CSV"
        return download_all({_NIGHTS: dataset.url, _RESIDENTS: residents}, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            residents = {
                (row["geo"], row["TIME_PERIOD"]): Decimal(row["OBS_VALUE"])
                for row in _rows(_open(archive, _RESIDENTS))
                if row["OBS_VALUE"]
            }
            # Without its population, such as that of a former region, an area has no figure.
            yield from self._read_rows(
                row | {"OBS_VALUE": str(per_resident(row["OBS_VALUE"], people))}
                for row in _rows(_open(archive, _NIGHTS))
                if row["OBS_VALUE"] and (people := residents.get((row["geo"], row["TIME_PERIOD"])))
            )


def _open(archive, name):
    return io.TextIOWrapper(archive.open(name), "utf-8-sig", newline="")


def per_resident(nights, residents):
    """Two decimals: campsites can have less than a night for ten residents."""
    return (Decimal(nights) / residents).quantize(Decimal("0.01"))

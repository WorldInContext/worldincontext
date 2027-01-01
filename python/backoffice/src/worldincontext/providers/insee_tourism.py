"""The nights spent in the hotels and on the campsites of France, for each resident."""

import csv
import io
import zipfile
from decimal import Decimal

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.territories import ISO

from .eurostat_regions import per_resident
from .files import download_all
from .insee import STATUSES
from .insee_communes import InseeCommunesProvider

HOTELS, CAMPSITES = "I551", "I553"
_NIGHTS, _RESIDENTS = "DS_TOUR_FREQ", "DS_ESTIMATION_POPULATION"
#: The rows with every night: whoever the guest, and whatever the rank or the kind of the place.
_EVERYONE = {
    "TOUR_MEASURE": "NIGHT_SPENT",
    "FREQ": "A",
    "TOUR_RESID": "_T",
    "HOTEL_STA": "_T",
    "UNIT_LOC_RANKING": "_T",
    "EQUIP": "_Z",
}
#: The campsites are only asked from April to September.
_SEASONS = {HOTELS: "FULL_YEAR", CAMPSITES: "HIGH_SEASON"}
_ALL_RESIDENTS = {"EP_MEASURE": "POP_JAN_1ST", "AGE": "_T", "SEX": "_T"}
_SCHEMES = {"DEP": "insee-departement", "REG": "insee-region"}
#: Overseas, the region and the department are the same land.
_OVERSEAS = {"971": "01", "972": "02", "973": "03", "974": "04"}


class InseeNightsProvider(InseeCommunesProvider):
    """From the Melodi API of Insee: free, without account nor key."""

    name = "insee_nights"
    display_name = "Insee, fréquentation des hébergements touristiques"
    site_url = "https://catalogue-donnees.insee.fr/fr/catalogue/recherche/DS_TOUR_FREQ"
    dataset_url = f"https://api.insee.fr/melodi/file/{_NIGHTS}/{_NIGHTS}_CSV_FR"
    citation = (
        "Insee, Fréquentation des hébergements touristiques, et Estimations localisées de "
        "population"
    )

    def __init__(self, activity, *, counted, whole_country=False):
        super().__init__()
        self.activity = activity
        self.counted = counted
        self.whole_country = whole_country

    def fetch(self, dataset, path, **query):
        residents = f"https://api.insee.fr/melodi/file/{_RESIDENTS}/{_RESIDENTS}_CSV_FR"
        return download_all({_NIGHTS: dataset.url, _RESIDENTS: residents}, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            residents = {
                _place(row): Decimal(row["OBS_VALUE"])
                for row in _rows(archive, _RESIDENTS, _ALL_RESIDENTS)
                if row["OBS_VALUE"]
            }
            wanted = _EVERYONE | {"ACTIVITY": self.activity, "SEASONALITY": _SEASONS[self.activity]}
            found = False
            for row in _rows(archive, _NIGHTS, wanted):
                level, code, _ = _place(row)
                is_wanted = (
                    (level, code) == ("FRANCE", "F") if self.whole_country else (level in _SCHEMES)
                )
                if is_wanted:
                    found = True
                    # Without a figure, the nights are not known or are a secret.
                    if row["OBS_VALUE"]:
                        yield from self._read_row(row, residents)
        if not found:
            yield Rejection("nights", "The source no longer has these nights.")

    def _read_row(self, row, residents):
        level, code, year = _place(row)
        key = f"{level}/{code}/{year}"
        places = [(ISO, "FRA") if level == "FRANCE" else (_SCHEMES[level], code)]
        if level == "DEP" and code in _OVERSEAS:
            places.append((_SCHEMES["REG"], _OVERSEAS[code]))
        try:
            nights = Decimal(row["OBS_VALUE"]).scaleb(int(row["UNIT_MULT"]))
            value = per_resident(nights, residents[level, code, year])
            for scheme, place in places:
                yield FigureRecord(
                    key=f"{scheme}/{place}/{year}",
                    country=place,
                    scheme=scheme,
                    label="France" if scheme == ISO else place,
                    valid=TemporalRange.whole_year(int(year)),
                    value=value,
                    status=STATUSES[row["OBS_STATUS"]],
                    population=self.counted,
                )
        except (ArithmeticError, KeyError, ValueError) as error:
            yield Rejection(key, f"Unreadable figure: {error!r}")


def _place(row):
    return row["GEO_OBJECT"], row["GEO"], row["TIME_PERIOD"]


def _rows(archive, name, wanted):
    """The wanted rows of one of the archives of Insee, which is in ours."""
    with (
        archive.open(name) as member,
        zipfile.ZipFile(member) as inner,
        inner.open(f"{name}_data.csv") as file,
    ):
        for row in csv.DictReader(io.TextIOWrapper(file, "utf-8-sig"), delimiter=";"):
            if all(row[column] == value for column, value in wanted.items()):
                yield row

import csv
import io
import zipfile
from datetime import date, timedelta
from decimal import Decimal

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .insee import InseePopulationProvider

_NAME = "DS_POPULATIONS_HISTORIQUES"
#: The day of each general census. Since 2006, the figures are those of 1 January.
_CENSUSES = {
    1968: date(1968, 3, 1),
    1975: date(1975, 2, 20),
    1982: date(1982, 3, 4),
    1990: date(1990, 3, 5),
    1999: date(1999, 3, 8),
}
_MEASURES = {
    "PSDC": "Population sans double compte, recensement",
    "PMUN": "Population municipale au 1er janvier",
}


class InseeCommunesProvider(InseePopulationProvider):
    """The population of the municipalities of France since 1968, from the Melodi API of Insee.

    Free, without account nor key. The source counts every year within the present limits: the
    figure of a municipality that absorbed others includes theirs, even before.
    """

    name = "insee_communes_population"
    display_name = "Insee, populations municipales"
    documentation_url = "https://portail-api.insee.fr/"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = f"https://api.insee.fr/melodi/file/{_NAME}/{_NAME}_CSV_FR"
    citation = "Insee, Populations municipales depuis 1968 (recensements de la population)"

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            labels = {
                row["COD_MOD"]: row["LIB_MOD"]
                for row in _rows(archive, "metadata")
                if row["COD_VAR"] == "GEO" and row["GEO_OBJECT"] == "COM"
            }
            for row in _rows(archive, "data"):
                # The districts of Paris, Lyon and Marseille are a part of their municipality.
                if row["GEO_OBJECT"] == "COM":
                    yield _read_row(row, labels)


def _rows(archive, kind):
    with archive.open(f"{_NAME}_{kind}.csv") as file:
        yield from csv.DictReader(io.TextIOWrapper(file, "utf-8-sig"), delimiter=";")


def _read_row(row, labels):
    code = row["GEO"]
    key = f"{code}/{row['TIME_PERIOD']}"
    try:
        year = int(row["TIME_PERIOD"])
        day = _CENSUSES.get(year) or date(year, 1, 1)
        return PopulationRecord(
            key=key,
            country=code,
            scheme="insee-commune",
            label=labels.get(code, code),
            valid=TemporalRange(day, day + timedelta(days=1)),
            value=Decimal(int(row["OBS_VALUE"])),
            population=_MEASURES[row["POPREF_MEASURE"]],
        )
    except (KeyError, TypeError, ValueError) as error:
        return Rejection(key, f"Unreadable figure: {error!r}")

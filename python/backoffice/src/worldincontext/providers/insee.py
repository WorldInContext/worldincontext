from datetime import date
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Rejection
from defusedxml import ElementTree

from worldincontext.society.population.records import PopulationRecord, on_first_day

WHOLE_FRANCE = "Population au 1er janvier, France (avec Mayotte à partir de 2014)"
#: What each series of the BDM counts, the widest area first.
_SERIES = {
    "001641586": WHOLE_FRANCE,
    "000067670": "Population au 1er janvier, France métropolitaine",
}
#: OBS_STATUS, in the documentation of the service. The status O has no figure.
STATUSES = {
    "A": "reported",
    "R": "reported",
    "P": "provisional",
    "SD": "provisional",
    "E": "estimated",
}


class InseePopulationProvider(DataProvider):
    """The population of France on 1 January, from the macro-economic database (BDM) of Insee.

    The service is free, without account nor key, for up to 30 requests per minute.
    """

    name = "insee_population"
    display_name = "Insee, population au 1er janvier"
    site_url = "https://www.insee.fr/"
    documentation_url = "https://www.insee.fr/fr/information/2862759"
    publisher = "Insee"
    license = "Réutilisation libre, avec mention de la source"
    license_url = "https://www.insee.fr/fr/information/2381855"
    dataset_url = "https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/" + "+".join(_SERIES)
    citation = "Insee, Population totale au 1er janvier (séries 001641586 et 000067670 de la BDM)"

    def read(self, path):
        found = {}
        for series in ElementTree.parse(path).iter("Series"):
            found[series.get("IDBANK")] = series
        for idbank, population in _SERIES.items():
            if idbank not in found:
                yield Rejection(idbank, "The source no longer has this series.")
                continue
            yield from self._read_series(idbank, population, found[idbank])

    def _read_series(self, idbank, population, series):
        form = tuple(series.get(name) for name in ("FREQ", "UNIT_MEASURE", "UNIT_MULT"))
        if form != ("A", "INDIVIDUS", "0"):
            yield Rejection(idbank, f"Not a yearly number of persons: {form}")
            return
        published_on = date.fromisoformat(series.get("LAST_UPDATE"))
        for figure in series.iter("Obs"):
            year, value, status = (
                figure.get(name) for name in ("TIME_PERIOD", "OBS_VALUE", "OBS_STATUS")
            )
            if status == "O":
                continue
            key = f"{idbank}/{year}"
            try:
                number = Decimal(value)
                if not number.is_finite():
                    raise ValueError(value)
                yield PopulationRecord(
                    key=key,
                    country="FRA",
                    label="France",
                    valid=on_first_day(int(year)),
                    value=number,
                    status=STATUSES[status],
                    population=population,
                    published_on=published_on,
                )
            except (InvalidOperation, KeyError, TypeError, ValueError) as error:
                yield Rejection(key, f"Unreadable figure: {error!r}")

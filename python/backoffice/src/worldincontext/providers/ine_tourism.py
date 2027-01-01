"""The tourists who come to Spain, from its national institute of statistics, INE."""

import json
from collections import defaultdict
from decimal import Decimal

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord

_TABLE = "10822"
#: The tourists of each month, from every country.
_SERIES = "FREG337"
_DEFINITIVE = 1


class IneArrivalsProvider(DataProvider):
    """From the survey at the borders, FRONTUR, month after month since October 2015.

    The API needs neither account nor key.
    """

    name = "ine_arrivals"
    display_name = "INE, Movimientos turísticos en fronteras (FRONTUR)"
    site_url = f"https://www.ine.es/jaxiT3/Tabla.htm?t={_TABLE}"
    documentation_url = "https://www.ine.es/dyngs/DAB/index.htm?cid=1099"
    publisher = "Instituto Nacional de Estadística (INE)"
    license = "CC BY 4.0"
    license_url = "https://www.ine.es/dyngs/AYU/index.htm?cid=125"
    dataset_url = f"https://servicios.ine.es/wstempus/js/ES/DATOS_TABLA/{_TABLE}?date=20150101:"
    citation = "Elaboración propia con datos extraídos del sitio web del INE: www.ine.es (FRONTUR)"

    def read(self, path):
        series = {one["COD"]: one for one in json.loads(path.read_bytes(), parse_float=Decimal)}
        years = defaultdict(dict)
        for figure in series[_SERIES]["Data"]:
            if figure["Valor"] is not None:
                years[figure["Anyo"]][figure["FK_Periodo"]] = figure
        for year, months in sorted(years.items()):
            if len(months) < 12:  # The first year, and the present one.
                continue
            is_final = all(month["FK_TipoDato"] == _DEFINITIVE for month in months.values())
            yield FigureRecord(
                key=f"ESP/{year}",
                country="ESP",
                label="España",
                valid=TemporalRange.whole_year(year),
                value=sum(month["Valor"] for month in months.values()).quantize(Decimal(1)),
                status="reported" if is_final else "provisional",
                population="Touristes qui passent au moins une nuit, comptés aux frontières",
            )

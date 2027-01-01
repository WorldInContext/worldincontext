"""The tourists who come to Canada, from its national institute of statistics."""

import json
from collections import defaultdict
from decimal import Decimal

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord

_TABLE = "2410005301"
#: Table 24-10-0053: visitors who live elsewhere and stay at least one night, from every country.
_SERIES = "1296956468"
_API = "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorByReferencePeriodRange"


class StatCanArrivalsProvider(DataProvider):
    """Counted at the border, month after month since 1972.

    The API needs neither account nor key. The whole table is 450 MB; this series is 150 KB.
    """

    name = "statcan_arrivals"
    display_name = "Statistique Canada, tableau 24-10-0053"
    site_url = f"https://www150.statcan.gc.ca/t1/tbl1/fr/tv.action?pid={_TABLE}"
    documentation_url = "https://www.statcan.gc.ca/en/developers/wds/user-guide"
    publisher = "Statistique Canada"
    license = "Licence ouverte de Statistique Canada"
    license_url = "https://www.statcan.gc.ca/en/terms-conditions/open-licence"
    # The end is far away: always up to the last month.
    dataset_url = (
        f"{_API}?vectorIds=%22{_SERIES}%22&startRefPeriod=1972-01-01&endReferencePeriod=2100-01-01"
    )
    citation = (
        "Adapté de Statistique Canada, tableau 24-10-0053. "
        "Cela ne constitue pas une approbation de ce produit par Statistique Canada."
    )

    def read(self, path):
        (answer,) = json.loads(path.read_bytes(), parse_float=Decimal)
        series = answer["object"]
        if str(series["vectorId"]) != _SERIES:
            raise ValueError(f"Series {series['vectorId']} instead of {_SERIES}.")
        years = defaultdict(dict)
        for figure in series["vectorDataPoint"]:
            if figure["value"] is not None:
                year, month, _ = figure["refPer"].split("-")
                years[int(year)][month] = figure["value"]
        for year, months in sorted(years.items()):
            if len(months) < 12:  # The present year.
                continue
            yield FigureRecord(
                key=f"CAN/{year}",
                country="CAN",
                label="Canada",
                valid=TemporalRange.whole_year(year),
                value=Decimal(sum(months.values())).quantize(Decimal(1)),
                population="Visiteurs qui passent au moins une nuit, comptés aux frontières",
            )

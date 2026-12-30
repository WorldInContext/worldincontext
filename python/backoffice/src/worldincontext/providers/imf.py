"""Public money of the whole world, from the DataMapper of the International Monetary Fund.

The service is free, without account nor key. The IMF asks for its written permission before a
commercial use of its figures.
"""

import json
import re
import zipfile
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .files import download_all

_API = "https://www.imf.org/external/datamapper/api/v1"
_FIGURES, _SERIES, _COUNTRIES = "figures.json", "series.json", "countries.json"
#: The IMF has its own codes for these two.
_OTHER_CODES = {"UVK": "XKX", "KOS": "XKX", "WBG": "PSE"}
_HUNDREDTH = Decimal("0.01")
_ALL_ADMINISTRATIONS = (
    "Toutes les administrations publiques : État, collectivités et sécurité sociale"
)


class ImfProvider(DataProvider):
    """One series of the IMF in % of the GDP, for each country and year."""

    abstract = True
    documentation_url = "https://www.imf.org/external/datamapper/api/help"
    publisher = "International Monetary Fund"
    license = "Terms of the IMF (permission needed for a commercial use)"
    license_url = "https://www.imf.org/en/About/copyright-and-terms"
    #: Code of the series, and of the dataset it comes from.
    series: str
    dataset: str
    counted = _ALL_ADMINISTRATIONS

    def describe(self):
        self.dataset_url = f"{_API}/{self.series}"
        self.site_url = f"https://www.imf.org/external/datamapper/{self.series}@{self.dataset}"
        return super().describe()

    def fetch(self, dataset, path, **query):
        urls = {
            _FIGURES: dataset.url,
            _SERIES: f"{_API}/indicators",
            _COUNTRIES: f"{_API}/countries",
        }
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            figures = json.loads(archive.read(_FIGURES), parse_float=Decimal, parse_int=Decimal)
            series = json.loads(archive.read(_SERIES))["indicators"][self.series]
            countries = json.loads(archive.read(_COUNTRIES))["countries"]
        published_on = date.fromisoformat(series["last-modified"][:10])
        edition = self.find_edition(series["source"])
        for code, years in figures["values"][self.series].items():
            if code not in countries:  # A group of countries.
                continue
            for year, value in years.items():
                key = f"{code}/{year}"
                if value is None:
                    continue
                if not isinstance(value, Decimal):
                    yield Rejection(key, f"Unreadable figure: {value!r}.")
                    continue
                yield PopulationRecord(
                    key=key,
                    country=_OTHER_CODES.get(code, code),
                    label=countries[code]["label"],
                    valid=TemporalRange.whole_year(int(year)),
                    value=value.quantize(_HUNDREDTH),
                    status=self.find_status(int(year), edition),
                    population=self.counted,
                    published_on=published_on,
                )

    def find_edition(self, source):
        """The year of the edition, such as 2026 in "World Economic Outlook (October 2026)"."""
        return int(re.search(r"(\d{4})\)$", source)[1])

    def find_status(self, year, edition):
        """The IMF does not say which of its last figures are final: none is presented as such."""
        if year >= edition:
            return "forecast"
        return "provisional" if year == edition - 1 else "reported"


class ImfDebtProvider(ImfProvider):
    name = "imf_debt"
    display_name = "IMF, general government gross debt"
    series, dataset = "GGXWDG_NGDP", "WEO"
    citation = "International Monetary Fund, World Economic Outlook, gross debt (GGXWDG_NGDP)"


class ImfBalanceProvider(ImfProvider):
    name = "imf_balance"
    display_name = "IMF, general government net lending or borrowing"
    series, dataset = "GGXCNL_NGDP", "WEO"
    citation = "International Monetary Fund, World Economic Outlook, net lending (GGXCNL_NGDP)"


class ImfRevenueProvider(ImfProvider):
    name = "imf_revenue"
    display_name = "IMF, general government revenue"
    series, dataset = "GGR_G01_GDP_PT", "FM"
    citation = "International Monetary Fund, Fiscal Monitor, revenue (GGR_G01_GDP_PT)"


class ImfSpendingProvider(ImfProvider):
    name = "imf_spending"
    display_name = "IMF, general government expenditure"
    series, dataset = "G_X_G01_GDP_PT", "FM"
    citation = "International Monetary Fund, Fiscal Monitor, expenditure (G_X_G01_GDP_PT)"


class ImfHistoryProvider(ImfProvider):
    """The same amounts since 1800, gathered by economists from many sources."""

    abstract = True
    dataset = "FPP"
    counted = "Administrations publiques ; l'État seul pour certains pays et certaines années"

    def find_status(self, year, edition):
        return "estimated"


class ImfDebtHistoryProvider(ImfHistoryProvider):
    name = "imf_debt_history"
    display_name = "IMF, gross public debt since 1800"
    series = "d"
    citation = "International Monetary Fund, Public Finances in Modern History, gross debt (d)"


class ImfRevenueHistoryProvider(ImfHistoryProvider):
    name = "imf_revenue_history"
    display_name = "IMF, government revenue since 1800"
    series = "rev"
    citation = "International Monetary Fund, Public Finances in Modern History, revenue (rev)"


class ImfSpendingHistoryProvider(ImfHistoryProvider):
    name = "imf_spending_history"
    display_name = "IMF, government expenditure since 1800"
    series = "exp"
    citation = "International Monetary Fund, Public Finances in Modern History, expenditure (exp)"

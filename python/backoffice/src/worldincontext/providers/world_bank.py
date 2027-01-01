import json
import zipfile
from dataclasses import replace
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord

from .files import download_all

MID_YEAR_RESIDENTS = "Population résidente, estimée au milieu de l'année"


class WorldBankPopulationProvider(DataProvider):
    """The population of every country since 1960, from the World Development Indicators.

    The service is free, without account nor key.
    """

    name = "world_bank_population"
    display_name = "World Bank, total population"
    site_url = "https://data.worldbank.org/indicator/SP.POP.TOTL"
    documentation_url = "https://datahelpdesk.worldbank.org/knowledgebase/articles/889392"
    publisher = "World Bank"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_url = (
        "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&per_page=30000"
    )
    citation = "The World Bank: World Development Indicators: Population, total (SP.POP.TOTL)"
    #: What is counted.
    counted = MID_YEAR_RESIDENTS

    def read(self, path):
        page, rows = json.loads(path.read_bytes(), parse_float=Decimal)
        if page["pages"] != 1:
            raise ValueError(f"The answer has {page['pages']} pages: increase per_page.")
        published_on = date.fromisoformat(page["lastupdated"])
        for row in rows:
            code = row["countryiso3code"]
            # Without a code, it is a group of countries. Without a value, nothing is known.
            if not code or row["value"] is None:
                continue
            yield FigureRecord(
                key=f"{code}/{row['date']}",
                country=code,
                label=row["country"]["value"],
                valid=TemporalRange.whole_year(int(row["date"])),
                value=Decimal(row["value"]),
                population=self.counted,
                published_on=published_on,
            )


class WorldBankGdpProvider(WorldBankPopulationProvider):
    """What every country produces in a year since 1960, in dollars of that year."""

    name = "world_bank_gdp"
    display_name = "World Bank, gross domestic product"
    site_url = "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD"
    dataset_url = (
        "https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.CD"
        "?format=json&per_page=30000"
    )
    citation = "The World Bank: World Development Indicators: GDP, current US$ (NY.GDP.MKTP.CD)"
    counted = "Production du pays, au taux de change de l'année"

    def read(self, path):
        for record in super().read(path):
            # Converted from other currencies: what is under a dollar means nothing.
            yield replace(record, value=record.value.quantize(Decimal(1)))


_TRAVEL_SHARE, _SERVICES, _GDP = "BX.GSR.TRVL.ZS", "BX.GSR.NFSV.CD", "NY.GDP.MKTP.CD"


class WorldBankTravelProvider(DataProvider):
    """What the visitors from abroad spend in each country, from the balance of payments.

    The World Bank no longer updates its own series on tourism, which end in 2020. It still gives
    the services that each country sells, and the part of them that are bought by travellers.
    """

    name = "world_bank_travel"
    display_name = "World Bank, travel services in the balance of payments"
    site_url = f"https://data.worldbank.org/indicator/{_TRAVEL_SHARE}"
    documentation_url = WorldBankPopulationProvider.documentation_url
    publisher = "World Bank"
    license = WorldBankPopulationProvider.license
    license_url = WorldBankPopulationProvider.license_url
    dataset_url = "https://api.worldbank.org/v2/country/all/indicator/"
    citation = (
        "The World Bank: World Development Indicators: Travel services "
        f"({_TRAVEL_SHARE}), Service exports ({_SERVICES}) and GDP ({_GDP}), from the IMF"
    )

    def __init__(self, *, counted, in_gdp=False):
        """In dollars of the year, or ``in_gdp``: in percentage of the GDP."""
        super().__init__()
        self.counted = counted
        self.in_gdp = in_gdp

    def fetch(self, dataset, path, **query):
        series = [_TRAVEL_SHARE, _SERVICES, *([_GDP] if self.in_gdp else [])]
        urls = {name: f"{dataset.url}{name}?format=json&per_page=30000" for name in series}
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            published_on, shares = _values(archive, _TRAVEL_SHARE)
            _, services = _values(archive, _SERVICES)
            gdp = _values(archive, _GDP)[1] if self.in_gdp else {}
        for (code, year), (label, share) in shares.items():
            _, sold = services.get((code, year), ("", None))
            _, produced = gdp.get((code, year), ("", None))
            # A share above 100 % or under 0 is a mistake in the accounts of the country.
            if sold is None or (self.in_gdp and not produced) or not 0 <= share <= 100:
                continue
            spent = sold * share / 100
            yield FigureRecord(
                key=f"{code}/{year}",
                country=code,
                label=label,
                valid=TemporalRange.whole_year(int(year)),
                value=(
                    (100 * spent / produced).quantize(Decimal("0.01"))
                    if self.in_gdp
                    else spent.quantize(Decimal(1))
                ),
                population=self.counted,
                published_on=published_on,
            )


def _values(archive, name):
    """The day of the edition, then the name of the country and the value, by country and year."""
    page, rows = json.loads(archive.read(name), parse_float=Decimal, parse_int=Decimal)
    if page["pages"] != 1:
        raise ValueError(f"{name} has {page['pages']} pages: increase per_page.")
    return date.fromisoformat(page["lastupdated"]), {
        (row["countryiso3code"], row["date"]): (row["country"]["value"], row["value"])
        for row in rows
        if row["countryiso3code"] and row["value"] is not None
    }

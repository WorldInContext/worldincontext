import json
from dataclasses import replace
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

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
            yield PopulationRecord(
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

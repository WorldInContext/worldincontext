"""The accounts of the public administrations of Europe, from Eurostat.

The service is free, without account nor key. A series that is only a total needs no code: see
"Ajouter une source sans code" in the README of the back office.
"""

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

_API = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data"
#: The codes of Eurostat are ISO 3166-1 alpha-2, except EL for Greece and UK.
COUNTRIES = {
    "AT": "AUT", "BE": "BEL", "BG": "BGR", "CH": "CHE", "CY": "CYP", "CZ": "CZE", "DE": "DEU",
    "DK": "DNK", "EE": "EST", "EL": "GRC", "ES": "ESP", "FI": "FIN", "FR": "FRA", "HR": "HRV",
    "HU": "HUN", "IE": "IRL", "IS": "ISL", "IT": "ITA", "LT": "LTU", "LU": "LUX", "LV": "LVA",
    "MT": "MLT", "NL": "NLD", "NO": "NOR", "PL": "POL", "PT": "PRT", "RO": "ROU", "SE": "SWE",
    "SI": "SVN", "SK": "SVK", "UK": "GBR",
}  # fmt: skip
#: The European Union and the euro area, whatever their members.
_GROUPS = ("EA", "EU")
#: "b" is a break in the series: the figure itself is final.
_STATUSES = {"": "reported", "b": "reported", "p": "provisional", "e": "estimated"}
_MISSING = "m"


class EurostatBreakdownProvider(DataProvider):
    """A yearly amount in % of the GDP, in total and by category."""

    abstract = True
    documentation_url = "https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access"
    publisher = "Eurostat"
    license = "CC BY 4.0"
    license_url = "https://ec.europa.eu/eurostat/help/copyright-notice"
    #: Code of the dataset, and which of its rows to ask for.
    table: str
    rows: str
    #: What is counted.
    counted: str
    #: Column of the category, code of the total, and our code for each category.
    column: str
    total: str
    dimension: str
    categories: dict[str, str]

    def describe(self):
        wanted = "+".join([self.total, *self.categories])
        rows = self.rows.format(categories=wanted)
        self.dataset_url = f"{_API}/{self.table}/{rows}?format=SDMX-CSV"
        return super().describe()

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            # An extraction that takes too long is answered with a message in XML.
            if self.column not in (rows.fieldnames or ()):
                raise ValueError("The answer of Eurostat is not a table: ask again later.")
            for row in rows:
                if not row["geo"].startswith(_GROUPS) and row["OBS_FLAG"] != _MISSING:
                    yield self._read_row(row)

    def _read_row(self, row):
        area, year, category = row["geo"], row["TIME_PERIOD"], row[self.column]
        key = f"{area}/{year}/{category}"
        try:
            is_total = category == self.total
            return PopulationRecord(
                key=key,
                country=COUNTRIES[area],
                label=area,
                valid=TemporalRange.whole_year(int(year)),
                value=Decimal(row["OBS_VALUE"]),
                status=_STATUSES[row["OBS_FLAG"]],
                population=self.counted,
                published_on=datetime.strptime(row["LAST UPDATE"], "%d/%m/%y %H:%M:%S").date(),
                dimensions=() if is_total else ((self.dimension, self.categories[category]),),
            )
        except (InvalidOperation, KeyError, ValueError) as error:
            return Rejection(key, f"Unreadable figure: {error!r}")


class EurostatSpendingProvider(EurostatBreakdownProvider):
    name = "eurostat_public_spending"
    display_name = "Eurostat, general government expenditure by function"
    citation = "Eurostat, Government expenditure by function (COFOG), gov_10a_exp"
    site_url = "https://ec.europa.eu/eurostat/databrowser/view/gov_10a_exp/default/table"
    table = "gov_10a_exp"
    rows = "A.PC_GDP.S13.{categories}.TE."
    counted = "Toutes les administrations publiques : État, collectivités et sécurité sociale"
    column = "cofog99"
    total = "TOTAL"
    dimension = "public-function"
    categories = {
        "GF01": "general-services",
        "GF02": "defence",
        "GF03": "public-order",
        "GF04": "economic-affairs",
        "GF05": "environment",
        "GF06": "housing",
        "GF07": "health",
        "GF08": "recreation-culture",
        "GF09": "education",
        "GF10": "social-protection",
    }


class EurostatTaxesProvider(EurostatBreakdownProvider):
    name = "eurostat_taxes"
    display_name = "Eurostat, taxes and social contributions"
    citation = "Eurostat, Main national accounts tax aggregates, gov_10a_taxag"
    site_url = "https://ec.europa.eu/eurostat/databrowser/view/gov_10a_taxag/default/table"
    table = "gov_10a_taxag"
    rows = "A.PC_GDP.S13_S212.{categories}."
    counted = "Impôts et cotisations reçus par les administrations publiques et l'Union européenne"
    column = "na_item"
    # Eurostat takes away the amounts that will not be collected (D995) from the total only.
    total = "D2_D5_D91_D61_M_D995"
    dimension = "tax"
    # Together they make the total, and none is counted in another.
    categories = {
        "D211": "vat",
        "D212": "customs",
        "D214": "other-products",
        "D29": "production",
        "D51A_C1": "household-income",
        "D51B_C2": "corporate-income",
        "D59": "other-current",
        "D91": "capital",
        "D61": "social-contributions",
    }

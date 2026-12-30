"""Development aid from one country to another, as the OECD counts it.

The World Bank publishes these figures again, with one indicator for each donor.
"""

import json
import zipfile
from datetime import date
from decimal import Decimal

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.links.records import ORGANIZATION, LinkRecord, Partner

from .files import download_all

AID = "aid"

_API = "https://api.worldbank.org/v2/country"
_COUNTRIES = "countries.json"

#: The donors, by the part of the code of their indicator that names them.
_DONORS = {
    "AUS": Partner("AUS", "Australie"),
    "AUT": Partner("AUT", "Autriche"),
    "BEL": Partner("BEL", "Belgique"),
    "CAN": Partner("CAN", "Canada"),
    "CEC": Partner("Q458", "Union européenne", ORGANIZATION),
    "CHE": Partner("CHE", "Suisse"),
    "CZE": Partner("CZE", "Tchéquie"),
    "DEU": Partner("DEU", "Allemagne"),
    "DNK": Partner("DNK", "Danemark"),
    "ESP": Partner("ESP", "Espagne"),
    "EST": Partner("EST", "Estonie"),
    "FIN": Partner("FIN", "Finlande"),
    "FRA": Partner("FRA", "France"),
    "GBR": Partner("GBR", "Royaume-Uni"),
    "GRC": Partner("GRC", "Grèce"),
    "HUN": Partner("HUN", "Hongrie"),
    "IRL": Partner("IRL", "Irlande"),
    "ISL": Partner("ISL", "Islande"),
    "ITA": Partner("ITA", "Italie"),
    "JPN": Partner("JPN", "Japon"),
    "KOR": Partner("KOR", "Corée du Sud"),
    "LTU": Partner("LTU", "Lituanie"),
    "LUX": Partner("LUX", "Luxembourg"),
    "NLD": Partner("NLD", "Pays-Bas"),
    "NOR": Partner("NOR", "Norvège"),
    "NZL": Partner("NZL", "Nouvelle-Zélande"),
    "POL": Partner("POL", "Pologne"),
    "PRT": Partner("PRT", "Portugal"),
    "SVK": Partner("SVK", "Slovaquie"),
    "SVN": Partner("SVN", "Slovénie"),
    "SWE": Partner("SWE", "Suède"),
    "USA": Partner("USA", "États-Unis"),
}


class WorldBankAidProvider(DataProvider):
    """What each donor gave to each country in a year since 1960, less what was paid back."""

    name = "world_bank_aid"
    display_name = "World Bank, net bilateral aid flows"
    site_url = "https://data.worldbank.org/indicator/DC.DAC.TOTL.CD"
    documentation_url = "https://datahelpdesk.worldbank.org/knowledgebase/articles/889392"
    publisher = "World Bank"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_url = f"{_API}/all/indicator/DC.DAC.TOTL.CD?format=json"
    citation = (
        "The World Bank: World Development Indicators: Net bilateral aid flows from DAC donors "
        "(DC.DAC), from the Development Assistance Committee of the OECD"
    )

    def fetch(self, dataset, path, **query):
        indicators = {
            f"{donor}.json": f"{_API}/all/indicator/DC.DAC.{donor}L.CD?format=json&per_page=30000"
            for donor in _DONORS
        }
        countries = {_COUNTRIES: f"{_API}?format=json&per_page=1000"}
        return download_all(countries | indicators, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            _, countries = _answer(archive, _COUNTRIES)
            # Groups of countries have a code of the same form.
            groups = {row["id"] for row in countries if row["region"]["value"] == "Aggregates"}
            for name, donor in _DONORS.items():
                published_on, rows = _answer(archive, f"{name}.json")
                for row in rows:
                    code = row["countryiso3code"]
                    if not code or code in groups or not row["value"]:
                        continue
                    yield LinkRecord(
                        key=f"{name}/{code}/{row['date']}",
                        kind=AID,
                        origin=donor,
                        destination=Partner(code, row["country"]["value"]),
                        valid=TemporalRange.whole_year(int(row["date"])),
                        # The source counts in tens of thousands of dollars: the cents mean nothing.
                        value=round(row["value"]),
                        published_on=published_on,
                    )


def _answer(archive, name):
    page, rows = json.loads(archive.read(name), parse_float=Decimal)
    if page["pages"] != 1:
        raise ValueError(f"{name} has {page['pages']} pages: increase per_page.")
    updated = page.get("lastupdated")
    return updated and date.fromisoformat(updated), rows

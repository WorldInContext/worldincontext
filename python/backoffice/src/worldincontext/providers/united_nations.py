import csv
import gzip
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

#: The last year that this edition estimates. The following ones are projections.
_LAST_ESTIMATE = 2023
#: The edition goes up to 2100. Projections only fill the years that the World Bank also has:
#: after them, the last known figure of a country says more than a projection.
_LAST_YEAR = 2025
UN_TOTAL = "Population totale au 1er juillet, estimée par l'ONU"
#: The notes of the source on who is counted, for the areas where another source may differ. From
#: https://population.un.org/wpp/assets/Excel%20Files/4_Metadata/WPP2024_F01_LOCATIONS.xlsx
_SCOPES = {
    "3": "avec Zanzibar",
    "5": "sans Hong Kong, Macao ni Taïwan",
    "10": "avec le Haut-Karabagh",
    "11": "l'île entière",
    "12": "avec l'Abkhazie et l'Ossétie du Sud",
    "13": "avec Jérusalem-Est",
    "14": "avec la Transnistrie",
    "15": "avec la Crimée",
    "16": "sans les îles Féroé ni le Groenland",
    "18": "avec les îles d'Åland",
    "21": "sans les îles Anglo-Normandes, l'île de Man ni les territoires d'outre-mer",
    "24": "sans le Kosovo",
    "25": "avec les Canaries, Ceuta et Melilla",
    "26": "France métropolitaine seulement",
    "27": "sans les îles des Caraïbes",
    "32": "sans Porto Rico ni les autres territoires",
    "33": "avec les îles Christmas, Cocos et Norfolk",
    "34": "sans les îles Cook, Niue ni Tokelau",
}


class UnitedNationsPopulationProvider(DataProvider):
    """The population of every country and area since 1950, by the United Nations.

    It covers areas that the World Bank leaves out. No account nor key is needed.
    """

    name = "un_population"
    display_name = "United Nations, World Population Prospects"
    site_url = "https://population.un.org/wpp/"
    documentation_url = "https://population.un.org/wpp/assets/Files/WPP2024_Release-Note-rev1.pdf"
    publisher = "United Nations"
    license = "CC BY 3.0 IGO"
    license_url = "https://creativecommons.org/licenses/by/3.0/igo/"
    dataset_version = "2024"
    dataset_url = (
        "https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/CSV_FILES/"
        "WPP2024_Demographic_Indicators_Medium.csv.gz"
    )
    citation = (
        "United Nations, Department of Economic and Social Affairs, Population Division (2024). "
        "World Population Prospects 2024"
    )

    def read(self, path):
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                code, year = row["ISO3_code"], int(row["Time"])
                # Without a code, it is a group of countries.
                if not code or year > _LAST_YEAR:
                    continue
                key, thousands = f"{code}/{year}", row["TPopulation1July"]
                try:
                    value = Decimal(thousands) * 1000
                except InvalidOperation:
                    yield Rejection(key, f"Unreadable figure: {thousands!r}.")
                    continue
                scope = _SCOPES.get(row["Notes"])
                yield PopulationRecord(
                    key=key,
                    country=code,
                    label=row["Location"],
                    valid=TemporalRange.whole_year(year),
                    value=value.quantize(Decimal(1)),
                    status="estimated" if year <= _LAST_ESTIMATE else "forecast",
                    population=f"{UN_TOTAL} ; {scope}" if scope else UN_TOTAL,
                )

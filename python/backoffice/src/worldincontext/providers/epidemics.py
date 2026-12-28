"""The great epidemics since 1500, from the dataset of an American and Italian university team."""

import csv
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from data_bridge import DataProvider, Fact, Rejection
from django_events.loading import EventFact
from django_temporal_core import PartialDate, TemporalRange
from openpyxl import load_workbook

EPIDEMIC = "epidemic"
WIKIDATA = "wikidata"

#: Each location of the source, with the Wikidata items of the places that it surely names, what
#: is left out and why, and the usual name of the epidemic when it has one.
_PLACES = Path(__file__).with_name("epidemic_places.csv")
#: Rows that cannot be right, by location and first year.
_WRONG = {("USA Civil War", 1716): "The American Civil War was not in 1716."}
#: The source writes these instead of a number of deaths.
_UNKNOWN, _FEW = -999, 0
#: "The number of deaths is less than 10k, even though this number is not exactly known."
_BELOW = 10_000
_DISEASES = {
    "Cholera": "Choléra",
    "Cocolitzli": "Cocoliztli",
    "Dengue": "Dengue",
    "Diphtheria": "Diphtérie",
    "Dysentery": "Dysenterie",
    "Ebola": "Ebola",
    "Encephalitis": "Encéphalite",
    "Hemorragic Fever": "Fièvre hémorragique",
    "Influenza": "Grippe",
    "Kyasanur Forest Disease": "Maladie de la forêt de Kyasanur",
    "Legionnaires' Disease": "Légionellose",
    "MERS": "Syndrome respiratoire du Moyen-Orient (MERS)",
    "Measles": "Rougeole",
    "Meningitis": "Méningite",
    "Miliary Fever": "Suette miliaire",
    "Mumps": "Oreillons",
    "Murray Valley Encephalitis": "Encéphalite de la vallée de Murray",
    "NA": "Maladie inconnue",
    "Plague": "Peste",
    "Pneumonia": "Pneumonie",
    "Polio": "Poliomyélite",
    "Relapsing fever": "Fièvre récurrente",
    "Rift Valley Fever": "Fièvre de la vallée du Rift",
    "Rubella": "Rubéole",
    "SARS": "Syndrome respiratoire aigu sévère (SRAS)",
    "Scarlet Fever": "Scarlatine",
    "Schistosomiasis": "Bilharziose",
    "Sleeping Sickness": "Maladie du sommeil",
    "Smallpox": "Variole",
    "Smallpox, etc.": "Variole et autres maladies",
    "Sweating Sickness": "Suette anglaise",
    "Tuberculosis": "Tuberculose",
    "Typhoid": "Fièvre typhoïde",
    "Typhus": "Typhus",
    "Typhus, Disentery": "Typhus et dysenterie",
    "Typhus, Relapsing Fever, Dysentery": "Typhus, fièvre récurrente et dysenterie",
    "Typhus, Typhoid, Disentery": "Typhus, fièvre typhoïde et dysenterie",
    "Unknown": "Maladie inconnue",
    "Venereal Disease": "Maladie vénérienne",
    "Visceral Leishmaniasis": "Leishmaniose viscérale",
    "West Nile": "Fièvre du Nil occidental",
    "Whooping Cough": "Coqueluche",
    "Yellow Fever": "Fièvre jaune",
}


def places():
    """The rows of the table of places, by location."""
    with _PLACES.open(encoding="utf-8", newline="") as file:
        return {row["location"]: row for row in csv.DictReader(file)}


def items_of(row):
    """The Wikidata items of a row of the table of places."""
    return tuple(re.findall(r"\bQ\d+\b", row["places"]))


class EpidemicsProvider(DataProvider):
    """Epidemics from 1500 to 2018, with their disease, their years, and often their deaths."""

    name = "marani_epidemics"
    display_name = "A Global Epidemics Dataset (1500-2020)"
    site_url = "https://zenodo.org/records/4626111"
    documentation_url = "https://doi.org/10.5281/zenodo.4626111"
    publisher = "Marani, Katul, Pan, Parolari"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "21 March 2021"
    dataset_url = (
        "https://zenodo.org/api/records/4626111/files/"
        "Epidemics%20dataset%2021%20March%202021.xlsx/content"
    )
    citation = (
        "Marani M., Katul G., Pan W., Parolari A., A Global Epidemics Dataset (1500-2020), 2021"
    )
    published_on = date(2021, 3, 21)

    def read(self, path):
        with path.open("rb") as file:
            book = load_workbook(file, read_only=True, data_only=True)
            rows = [row[:10] for row in book.active.iter_rows(min_row=2, values_only=True)]
        table, seen, incomplete = places(), Counter(), {}
        for location, start, end, deaths, _, _, _, disease, citation, note in rows:
            if not isinstance(start, int):
                continue  # The legend, below the table.
            location, disease = _text(location), _text(disease)
            key = f"{location}/{start}-{end}/{disease}"
            seen[key] += 1
            if seen[key] > 1:
                key += f"/{seen[key]}"
            if reason := _WRONG.get((location, start)):
                yield Rejection(key, reason)
                continue
            if location not in table or disease not in _DISEASES:
                yield Rejection(key, "This location or this disease is not in our tables yet.")
                continue
            found = table[location]
            if found["left_out"]:
                incomplete[location] = found["left_out"]
            try:
                yield Fact(
                    key,
                    EventFact(
                        category=EPIDEMIC,
                        title=found["title"] or _DISEASES[disease],
                        valid=_years(start, end),
                        location=location,
                        places=tuple((WIKIDATA, item) for item in items_of(found)),
                        **_deaths(deaths),
                        citation=_text(citation),
                        note=_text(note),
                        published_on=self.published_on,
                    ),
                )
            except (TypeError, ValueError) as error:
                yield Rejection(key, f"Unreadable row: {error}")
        for location, reason in incomplete.items():
            yield Rejection(f"place/{location}", f"Not on the map: {reason}")


def _text(value):
    return " ".join(str(value or "").split())


def _years(start, end):
    """The source only gives the first and the last years."""
    return TemporalRange(
        PartialDate.year(start),
        PartialDate.between(date(end, 1, 2), date(end + 1, 1, 1)),
    )


def _deaths(thousands):
    if thousands == _UNKNOWN:
        return {}
    if thousands == _FEW:
        return {"deaths_below": _BELOW}
    if thousands < 0:
        raise ValueError(f"{thousands} thousand deaths")
    return {"deaths": round(Decimal(str(thousands)) * 1000)}
